"""Loopback-only, single-operator demonstration on a fictional PostgreSQL dataset."""
import json
import weekly
from threading import Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg.rows import dict_row

CONTRACT = '00000000-0000-0000-0000-00000000c001'
STAFF = 'demo-supervisor'
BUYER = 'demo-buyer'
HOST = '127.0.0.1:8765'
# The contracted areas in the fictional London Estates fixture.
SITE_AREAS = {
    'Riverside Works': ['Reception', 'First-floor corridor', 'Additional floor'],
    'Northgate Court': ['Entrance lobby', 'Communal stairs'],
    'Canal Yard': ['Main office', 'Meeting room'],
}


def principal(db, name):
    db.execute("select set_config('app.principal', %s, true)", (name,))


def sites(db):
    return db.execute('''select s.id, s.name, q.id revision, q.total_pence, w.id job,
        (select first_quote.total_pence from quote_revision first_quote
         where first_quote.site_id=s.id order by first_quote.revision limit 1) as original_pence,
        coalesce((select bool_and((area->>'complete')::boolean) from
          (select areas from handover_snapshot where work_order_id=w.id order by version desc limit 1) last,
          lateral jsonb_array_elements(last.areas) area), false) as complete
        from contract_site cs join site s on s.id=cs.site_id
        join quote_revision q on q.id=s.current_revision_id
        left join work_order w on w.revision_id=q.id
        where cs.contract_id=%s order by s.name''', (CONTRACT,)).fetchall()


def state(db):
    contract = db.execute('select name, extra_sqm from service_contract where id=%s', (CONTRACT,)).fetchone()
    invoice = db.execute('select id,total_pence,lines from contract_invoice where contract_id=%s', (CONTRACT,)).fetchone()
    rows = sites(db)
    for row in rows:
        row['areas'] = SITE_AREAS.get(row['name'], [row['name'] + ' · contracted areas'])
    return {**contract, 'sites': rows, 'invoice': invoice, 'improvements':weekly.active(db,CONTRACT)}


def mutate(db, data):
    action = data.get('action')
    contract = db.execute('select extra_sqm from service_contract where id=%s for update', (CONTRACT,)).fetchone()
    rows = sites(db)
    if action == 'measure':
        sqm = data.get('sqm')
        if type(sqm) is not int or not 1 <= sqm <= 2000:
            raise ValueError('Enter a whole area between 1 and 2,000 m².')
        if contract['extra_sqm'] == sqm:
            return
        if 'surveys_changed' in weekly.active(db,CONTRACT) and data.get('floors_checked') is not True:
            raise ValueError('Confirm the additional floors have been measured.')
        if any(r['job'] for r in rows):
            raise ValueError('An accepted scope is locked.')
        riverside = next(r for r in rows if r['name'] == 'Riverside Works')
        if str(riverside['revision']) != data.get('revision'):
            raise ValueError('The scope has changed. Refresh before revising it.')
        db.execute('insert into survey_change(revision_id,extra_sqm) select create_revision(%s,gross_pence),%s from helix_quote_amounts(126500,%s,4250,2000)', (riverside['id'], sqm, sqm))
        db.execute('update service_contract set extra_sqm=%s where id=%s', (sqm, CONTRACT))
    elif action == 'accept':
        submitted = data.get('revisions')
        if contract['extra_sqm'] is None or not isinstance(submitted,list) or len(submitted)!=len(rows):
            raise ValueError('Review the current measured quote before accepting.')
        if submitted != [str(r['revision']) for r in rows]:
            principal(db, BUYER)
            for site, prior in zip(rows,submitted):
                if not isinstance(prior,str) or prior==str(site['revision']):
                    continue
                revision = db.execute('select id,total_pence from quote_revision where site_id=%s and id::text=%s',(site['id'],prior)).fetchone()
                if revision:
                    db.execute('select * from accept_quote(%s,%s,%s,%s)',(site['id'],revision['id'],revision['total_pence'],'stale-review-'+prior))
            return 'Review the current measured quote before accepting.'
        principal(db, BUYER)
        for r in rows:
            result = db.execute('select * from accept_quote(%s,%s,%s,%s)', (r['id'], r['revision'], r['total_pence'], str(r['revision']))).fetchone()
            if not result['r_work_order_id']:
                raise ValueError('The quote changed before acceptance.')
    elif action == 'publish':
        r = next((r for r in rows if str(r['id']) == data.get('site')), None)
        if not r or not r['job']:
            raise ValueError('Select an accepted site.')
        if not r['complete']:
            note = data.get('note', 'Supervisor confirmed completion.')
            if not isinstance(note, str) or len(note.strip()) > 1000:
                raise ValueError('Use a client note of up to 1,000 characters.')
            if 'handovers_blank_note' in weekly.active(db,CONTRACT) and not data.get('note','').strip():
                raise ValueError('Add a client readiness note before publishing.')
            scope = SITE_AREAS.get(r['name'], [r['name'] + ' · contracted areas'])
            areas = json.dumps([{'name': name, 'complete': True} for name in scope])
            version = db.execute('select coalesce(max(version),0) v from handover_draft where work_order_id=%s',(r['job'],)).fetchone()['v']
            db.execute('select handover_save(%s,%s,%s::jsonb,%s)',(r['job'],version,areas,note.strip()))
            db.execute('select * from handover_publish(%s,%s)',(r['job'],version+1))
    elif action == 'invoice':
        db.execute('select draft_contract_invoice(%s)', (CONTRACT,))
    else:
        raise ValueError('Unknown contract action.')


class Console(BaseHTTPRequestHandler):
    def reply(self, code, body, kind='application/json'):
        payload = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.headers.get('Host') != HOST:
            return self.reply(403, {})
        path = urlsplit(self.path).path
        if path == '/':
            return self.reply(200, Path(__file__).with_name('docs').joinpath('index.html').read_bytes(), 'text/html; charset=utf-8')
        if path == '/weekly':
            return self.reply(200, Path(__file__).with_name('docs').joinpath('weekly.html').read_bytes(), 'text/html; charset=utf-8')
        if path == '/api/weekly':
            try:
                with psycopg.connect(row_factory=dict_row) as db:
                    db.execute('set transaction isolation level repeatable read read only')
                    result = weekly.dashboard(db,CONTRACT)
                return self.reply(200,result)
            except psycopg.Error:
                return self.reply(503,{'error':'Weekly report unavailable.'})
        if path != '/api/contract':
            return self.reply(404, {})
        self.transaction(None)

    def do_POST(self):
        if self.path not in ('/api/contract','/api/weekly/approve') or self.headers.get('Host') != HOST or self.headers.get('Origin') != 'http://' + HOST:
            return self.reply(403, {})
        if self.headers.get_content_type() != 'application/json':
            return self.reply(415, {})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 4096:
                return self.reply(413, {})
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError()
        except (ValueError, UnicodeError):
            return self.reply(400, {'error': 'Invalid request.'})
        if self.path == '/api/weekly/approve':
            try:
                with psycopg.connect(row_factory=dict_row) as db:
                    principal(db,STAFF)
                    weekly.approve(db,CONTRACT,data.get('source'),data.get('week'))
                    result = weekly.dashboard(db,CONTRACT)
                return self.reply(200,result)
            except ValueError as error:
                return self.reply(409,{'error':str(error)})
            except psycopg.Error:
                return self.reply(503,{'error':'Could not confirm approval. Refresh before retrying.'})
        self.transaction(data)

    def transaction(self, data):
        try:
            with psycopg.connect(row_factory=dict_row) as db:
                db.execute('set transaction isolation level repeatable read' if data is None else 'set transaction isolation level read committed')
                principal(db, STAFF)
                if data is not None:
                    conflict = mutate(db, data)
                else:
                    conflict = None
                result = state(db) if not conflict else {'error':conflict, 'review_latest': 'quotes_stale' in weekly.active(db,CONTRACT)}
        except ValueError as error:
            return self.reply(409, {'error': str(error)})
        except psycopg.Error as error:
            if error.sqlstate in ('P0001','P0409','55000','23514','22023','42501'):
                return self.reply(409, {'error': 'All three current site handovers must be complete.'})
            self.log_error('Database request failed: %s', error.sqlstate)
            return self.reply(503, {'error': 'Database unavailable. Retry after refreshing the contract.'})
        self.reply(409 if conflict else 200, result)


def client_invoice_pack(db):
    """Return the frozen invoice evidence only to a customer of every billed site."""
    rows = db.execute('''select i.id, i.created_at, i.total_pence,
            line->>'name' site, (line->>'total_pence')::bigint amount,
            h.areas, h.client_note note, h.published_at published
        from contract_invoice i cross join lateral jsonb_array_elements(i.lines) line
        join handover_snapshot h on h.id=(line->>'snapshot_id')::uuid
          and h.site_id=(line->>'site_id')::uuid and h.work_order_id=(line->>'work_order_id')::uuid
        join site_member m on m.site_id=h.site_id and m.principal=app_principal() and m.role='customer'
        where i.contract_id=%s order by site''', (CONTRACT,)).fetchall()
    if len(rows) != 3:
        return None
    first = rows[0]
    return {'reference': str(first['id'])[:8].upper(), 'created': first['created_at'],
            'total_pence': first['total_pence'],
            'sites': [{key: row[key] for key in ('site','amount','areas','note','published')} for row in rows]}


class ClientView(BaseHTTPRequestHandler):
    reply = Console.reply

    def do_GET(self):
        if self.headers.get('Host') != '127.0.0.1:8766':
            return self.reply(403, {})
        if self.path == '/':
            return self.reply(200, Path(__file__).with_name('docs').joinpath('client.html').read_bytes(), 'text/html; charset=utf-8')
        if self.path != '/api/handovers':
            return self.reply(404, {})
        try:
            with psycopg.connect(row_factory=dict_row) as db:
                db.execute('set transaction isolation level repeatable read read only')
                principal(db, BUYER)
                members = db.execute('''select s.name, w.id job from contract_site c
                    join site s on s.id=c.site_id join site_member m on m.site_id=s.id
                    left join work_order w on w.site_id=s.id and w.revision_id=s.current_revision_id
                    where c.contract_id=%s and m.principal=app_principal() and m.role='customer'
                    order by s.name''', (CONTRACT,)).fetchall()
                reports = []
                for site in members:
                    if site['job']:
                        report = db.execute('''select r_note note, r_areas areas, r_published_at published
                            from handover_read(%s)''', (site['job'],)).fetchone()
                        if report:
                            reports.append({'site':site['name'], **report})
                pack = client_invoice_pack(db)
            self.reply(200, {'invoice_pack': pack, 'site_count':len(members), 'reports':sorted(reports, key=lambda item:item['published'], reverse=True)})
        except psycopg.Error:
            self.reply(503, {'error':'Updates temporarily unavailable.'})


if __name__ == '__main__':
    Thread(target=weekly.review_loop,args=(CONTRACT,),daemon=True).start()
    client = ThreadingHTTPServer(('127.0.0.1', 8766), ClientView)
    Thread(target=client.serve_forever, daemon=True).start()
    ThreadingHTTPServer(('127.0.0.1', 8765), Console).serve_forever()
