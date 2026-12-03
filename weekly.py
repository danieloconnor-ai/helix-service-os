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
    volumes={}
    for table,stamp,keys in [('quote_revision','created_at',['surveys_changed']),('acceptance','created_at',['quotes_stale']),('handover_snapshot','published_at',['handovers_partial','handovers_blank_note'])]:
        activity=db.execute(f'select count(*) n from {table} e join contract_site c on c.site_id=e.site_id where c.contract_id=%s and e.{stamp}>=%s and e.{stamp}<%s',(contract,*window)).fetchone()['n']
        volumes.update({key:activity for key in keys})
    return dict(volumes=volumes,start=start.isoformat(),end=(end-timedelta(days=1)).isoformat(),counts=counts,proposals=proposals)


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


CHANGES = {
    'surveys_changed': ('Area only', 'Surveyor confirms all additional floors have been measured before saving.'),
    'quotes_stale': ('Manual refresh after a stale acceptance', 'A stale acceptance opens the latest quote for another review.'),
    'handovers_partial': ('Scope list only', 'The handover sheet prompts the supervisor to record the next visit for unfinished areas.'),
    'handovers_blank_note': ('Client note optional', 'A client readiness note is required before handover publication.'),
}


def now():
    return datetime.now(LONDON)


def compare_weeks(baseline, following):
    for name,value in [('baseline',baseline),('following',following)]:
        if name=='following' and value is None:
            continue
        if isinstance(value,bool) or not isinstance(value,int):
            raise TypeError(f'{name} must be an integer count')
        if value < 0:
            raise ValueError(f'{name} must be nonnegative')
    if following is None:
        return {'status':'pending','delta':None,'direction':None}
    delta = following - baseline
    return {'status':'complete','delta':delta,'direction':'lower' if delta<0 else 'higher' if delta>0 else 'equal'}


def active(db,contract):
    return [row['source'] for row in db.execute('select source from improvement_approval where contract_id=%s order by source',(contract,))]


def approve(db,contract,source,week):
    if not isinstance(source,str) or source not in CHANGES or not isinstance(week,str):
        raise ValueError('Choose a recommendation from a closed review.')
    db.execute('select id from service_contract where id=%s for update',(contract,))
    if not db.execute("select bool_and(exists(select 1 from site_member m where m.site_id=c.site_id and m.principal=app_principal() and m.role='staff')) ok from contract_site c where contract_id=%s",(contract,)).fetchone()['ok']:
        raise ValueError('Operator access required.')
    stamp = now()
    latest = db.execute('select week_start,report from weekly_review where contract_id=%s and week_start < %s order by week_start desc limit 1',(contract,monday(stamp.date()))).fetchone()
    if not latest or latest['week_start'].isoformat()!=week or not any(p['source']==source for p in latest['report']['proposals']):
        raise ValueError('Refresh and choose a recommendation from the last closed week.')
    db.execute('insert into improvement_approval values (%s,%s,%s,%s,app_principal(),%s,%s,%s) on conflict do nothing',(contract,source,latest['week_start'],stamp,monday(stamp.date())+WEEK,*CHANGES[source]))


def changes(db,contract,current):
    rows=db.execute('''select a.source,a.baseline_week,a.follow_week,a.approved_at,a.approved_by,a.before_text,a.after_text,
        b.report baseline,f.report following from improvement_approval a
        join weekly_review b on (b.contract_id,b.week_start)=(a.contract_id,a.baseline_week)
        left join weekly_review f on (f.contract_id,f.week_start)=(a.contract_id,a.follow_week) and f.week_start < %s
        where a.contract_id=%s order by a.approved_at desc''',(current,contract)).fetchall()
    for row in rows:
        key=row['source']; baseline=row.pop('baseline'); following=row.pop('following')
        row['baseline_count']=baseline['counts'][key]
        row['following_count']=following['counts'][key] if following else None
        row['comparison']=compare_weeks(row['baseline_count'],row['following_count'])
        row['volumes']=[period.get('volumes',{}).get(key) if period else None for period in [baseline,following]]
    return rows


def dashboard(db,contract):
    current = monday(now().date())
    live = report(db,contract,current)
    last = db.execute('select report from weekly_review where contract_id=%s and week_start < %s order by week_start desc limit 1',(contract,current)).fetchone()
    return {'live':live,'previous':last['report'] if last else None,'changes':changes(db,contract,current),'options':CHANGES}
