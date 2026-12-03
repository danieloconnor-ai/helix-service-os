"""Isolated synthetic three-week journey. The report dates advance only in this test."""
from datetime import datetime, time, timedelta
from pathlib import Path
import sys
from threading import Thread

import psycopg
from psycopg.rows import dict_row
from psycopg import sql
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app
import weekly

ROOT = 'http://127.0.0.1:8771'
app.HOST = '127.0.0.1:8771'
start = weekly.monday(weekly.now().date())
approval_day = start + timedelta(days=8)
follow = start + timedelta(days=14)
clock = datetime.combine(approval_day,time(10),weekly.LONDON)
weekly.now = lambda: clock
server = app.ThreadingHTTPServer(('127.0.0.1',8771),app.Console)
Thread(target=server.serve_forever,daemon=True).start()

with psycopg.connect(row_factory=dict_row) as db:
    app.principal(db,app.STAFF)
    rows=app.sites(db)
    riverside=next(r for r in rows if r['name']=='Riverside Works')
    app.mutate(db,{'action':'measure','sqm':100,'revision':str(riverside['revision'])})
    app.mutate(db,{'action':'accept','revisions':[str(r['revision']) for r in app.sites(db)]})
    app.principal(db,app.STAFF)
    for index,site in enumerate(app.sites(db)):
        note='Supervisor returns tomorrow.' if index==0 else ''
        db.execute('select handover_save(%s,0,%s::jsonb,%s)',(site['job'],'[{"name":"Reception","complete":false}]',note))
        db.execute('select handover_publish(%s,1)',(site['job'],))
    weekly.close_weeks(db,app.CONTRACT,approval_day)

out=Path('preview');out.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',args=['--no-sandbox'])
    page=browser.new_page()
    def capture(name):
        for width,height,device in [(390,844,'mobile'),(1440,960,'desktop')]:
            page.set_viewport_size({'width':width,'height':height})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=out/f'{name}-{device}.png',full_page=True)
    page.goto(ROOT+'/weekly');page.get_by_role('button',name='Last closed week').click()
    proposal=page.locator('article').filter(has_text='no client note')
    expect(proposal).to_contain_text('2 published updates')
    proposal.locator('summary').click()
    capture('approval-decision')
    proposal.get_by_role('button',name='Approve change').click()
    expect(page.locator('.change')).to_contain_text('Pending')
    headers={'Origin':ROOT}
    again=page.request.post(ROOT+'/api/weekly/approve',headers=headers,data={'source':'handovers_blank_note','week':start.isoformat()})
    assert again.ok and len(again.json()['changes'])==1
    invalid=page.request.post(ROOT+'/api/weekly/approve',headers=headers,data={'source':'quotes_stale','week':start.isoformat()})
    assert invalid.status==409
    page.goto(ROOT);field=page.get_by_label('Client readiness note (required)');expect(field).to_be_visible()
    page.get_by_label('Completed site').select_option(label='Riverside Works')
    s=page.request.get(ROOT+'/api/contract').json(); site=next(r for r in s['sites'] if r['name']=='Riverside Works')
    rejected=page.request.post(ROOT+'/api/contract',headers=headers,data={'action':'publish','site':site['id'],'note':''});assert rejected.status==409
    field.fill('Reception and the additional floor are ready for use.');capture('approved-workflow')
    # Stamp the next three real publications in the simulated follow-up week.
    clock=datetime.combine(follow+timedelta(days=2),time(9),weekly.LONDON)
    with psycopg.connect() as db:
        db.execute(sql.SQL('alter table handover_snapshot alter column published_at set default {}').format(sql.Literal(clock)))
    for name,note in [('Riverside Works','Reception and the additional floor are ready for use.'),('Canal Yard','Meeting room ready for use.'),('Northgate Court','Lobby and stairs ready for use.')]:
        page.get_by_label('Completed site').select_option(label=name)
        field.fill(note);page.get_by_role('button',name='Publish handover').click()
        expect(page.locator('#ledger .site').filter(has_text=name)).to_contain_text('Handover published')
    page.goto(ROOT+'/weekly');expect(page.locator('.change')).to_contain_text('Pending')
    clock=datetime.combine(follow+weekly.WEEK,time(9),weekly.LONDON)
    with psycopg.connect(row_factory=dict_row) as db:
        weekly.close_weeks(db,app.CONTRACT,clock.date());weekly.close_weeks(db,app.CONTRACT,clock.date())
    page.reload();expect(page.locator('.change')).to_contain_text('2 fewer recorded')
    change=page.request.get(ROOT+'/api/weekly').json()['changes'][0]
    assert change['baseline_count']==2 and change['following_count']==0 and change['volumes']==[3,3]
    assert weekly.compare_weeks(1,2)['direction']=='higher' and weekly.compare_weeks(1,1)['direction']=='equal'
    capture('improvement-result');browser.close()
server.shutdown()
