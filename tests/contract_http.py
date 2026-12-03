import json
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = 'http://127.0.0.1:8765'

def request(data=None, expected=200):
    body = json.dumps(data).encode() if data is not None else None
    req = Request(BASE+'/api/contract', data=body, headers={'Origin':BASE, 'Content-Type':'application/json'})
    try:
        with urlopen(req) as response:
            assert response.status == expected
            return json.load(response)
    except HTTPError as error:
        if error.code != expected:
            raise

state = request()
assert len(state['sites']) == 3 and state['extra_sqm'] is None
riverside = next(s for s in state['sites'] if s['name']=='Riverside Works')
request({'action':'measure','sqm':0,'revision':riverside['revision']},409)
previous = [s['revision'] for s in state['sites']]
state = request({'action':'measure','sqm':100,'revision':riverside['revision']})
request({'action':'accept','revisions':previous},409)
state = request({'action':'accept','revisions':[s['revision'] for s in state['sites']]})
assert all(s['job'] for s in state['sites'])
for site in state['sites']:
    request({'action':'invoice'},409)
    request({'action':'publish','site':site['id']})
with ThreadPoolExecutor(max_workers=8) as pool:
    invoices = list(pool.map(lambda _:request({'action':'invoice'})['invoice'],range(16)))
assert len({i['id'] for i in invoices}) == 1
invoice = invoices[0]
assert invoice['total_pence'] == 996600 and len(invoice['lines']) == 3
assert request()['invoice'] == invoice
print('Three completed sites, one £9,966 invoice, sixteen concurrent requests and a fresh read passed.')
