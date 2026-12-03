"""Contract-scoped review of Monday-to-Monday Europe/London reporting periods."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
import logging
from time import sleep

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from weekly_ops_review import recommend

LONDON = ZoneInfo('Europe/London')
WEEK = timedelta(days=7)
SIGNALS = ('surveys_changed','quotes_stale','handovers_partial','handovers_blank_note')


def monday(day):
    return day - timedelta(days=day.weekday())


def report(db, contract, start):
    end = start + WEEK
    window = (datetime.combine(start,time.min,LONDON),datetime.combine(end,time.min,LONDON))
    rows = db.execute('''with events as (
        select q.site_id, q.created_at at_time, q.id record_id, 'surveys_changed' signal,
               concat(sc.extra_sqm,' m² measured · quote revision ',q.revision) detail
        from survey_change sc join quote_revision q on q.id=sc.revision_id
        union all
        select a.site_id,a.created_at,a.id,'quotes_stale',concat('Acceptance held · revision ',q.revision)
        from acceptance a join quote_revision q on q.id=a.revision_id where a.outcome='held_stale'
        union all
        select h.site_id,h.published_at,h.id,'handovers_partial',concat('Published handover v',h.version,' · ',
               (select count(*) from jsonb_array_elements(h.areas) e where e->>'complete'='false'),' areas open')
        from handover_snapshot h where exists(select 1 from jsonb_array_elements(h.areas) e where e->>'complete'='false')
        union all
        select site_id,published_at,id,'handovers_blank_note',concat('Published handover v',version,' · empty note')
        from handover_snapshot where btrim(client_note)='')
        select e.signal,e.detail,s.name site,e.record_id::text reference,e.at_time stamp from events e
        join contract_site cs on cs.site_id=e.site_id join site s on s.id=e.site_id
        where cs.contract_id=%s and e.at_time >= %s and e.at_time < %s
        order by e.at_time,e.record_id,e.signal''',(contract,*window)).fetchall()
    evidence = {key:[] for key in SIGNALS}
    for row in rows:
        row['stamp'] = row['stamp'].isoformat()
        evidence[row.pop('signal')].append(row)
    counts = {key:len(records) for key,records in evidence.items()}
    proposals = recommend(counts)
    for item in proposals:
        item['records'] = evidence[item['source']]
    return dict(start=start.isoformat(),end=(end-timedelta(days=1)).isoformat(),counts=counts,proposals=proposals)


def close_weeks(db,contract,today):
    current = monday(today)
    # Serialize writers; a restart fills any weeks missed since the contract began.
    db.execute('select id from service_contract where id=%s for update',(contract,))
    last = db.execute('select max(week_start) last from weekly_review where contract_id=%s',(contract,)).fetchone()['last']
    first = db.execute("select min((s.created_at at time zone 'Europe/London')::date) first from contract_site c join site s on s.id=c.site_id where c.contract_id=%s",(contract,)).fetchone()['first']
    if not first:
        return
    cursor = last + WEEK if last else monday(first)
    while cursor < current:
        db.execute('insert into weekly_review values (%s,%s,%s) on conflict do nothing',(contract,cursor,Jsonb(report(db,contract,cursor))))
        cursor += WEEK


def review_loop(contract):
    while True:
        try:
            with psycopg.connect(row_factory=dict_row) as db:
                close_weeks(db,contract,datetime.now(LONDON).date())
        except psycopg.Error:
            logging.exception('Weekly close will retry')
        sleep(60)


def dashboard(db,contract):
    current = monday(datetime.now(LONDON).date())
    live = report(db,contract,current)
    last = db.execute('select report from weekly_review where contract_id=%s and week_start < %s order by week_start desc limit 1',(contract,current)).fetchone()
    return {'live':live,'previous':last['report'] if last else None}
