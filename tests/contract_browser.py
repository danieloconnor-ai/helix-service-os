"""Drive the connected console in Chrome, then capture the same committed state twice."""
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

out = Path('preview')
out.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(channel='chrome', args=['--no-sandbox'])
    page = browser.new_page(viewport={'width':390,'height':844}, reduced_motion='reduce')
    page.goto('http://127.0.0.1:8765')
    area = page.get_by_label('Additional floor area (m²)')
    area.fill('100')
    area.press('Tab')
    button = page.get_by_role('button',name='Save revised quote')
    expect(button).to_be_focused()
    page.screenshot(path=out/'mobile-survey.png')
    button.press('Enter')
    review = page.locator('#comparison')
    expect(review.locator('dd')).to_have_text(['£4,866.00','£5,100.00','£9,966.00'])
    page.reload()
    expect(review).to_be_visible()
    for width,height,name in [(390,844,'mobile'),(1440,960,'desktop')]:
        page.set_viewport_size({'width':width,'height':height})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=out/(name+'-quote.png'), full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    page.get_by_role('button',name='Accept £9,966.00').click()
    client = browser.new_page(viewport={'width':390,'height':844})
    client.goto('http://127.0.0.1:8766')
    expect(client.locator('#count')).to_have_text('0 / 3 sites signed off')
    assert client.request.get('http://127.0.0.1:8766/api/contract').status == 404
    assert client.request.post('http://127.0.0.1:8766/api/contract',data={'action':'publish'}).status == 501
    notes = ['Reception, corridor and the additional floor are ready for use.', 'The entrance lobby and communal stairs have been checked.', 'The main office and meeting room are ready for the morning team.']
    order = ['Riverside Works','Northgate Court','Canal Yard']
    for index,site in enumerate(order):
        page.get_by_label('Completed site').select_option(label=site)
        page.get_by_label('Client note (optional)').fill(notes[index])
        if index == 0:
            page.screenshot(path=out/'supervisor-signoff.png',full_page=True)
        page.get_by_role('button',name='Publish handover').click()
        expect(page.locator('#ledger .site').filter(has_text=site)).to_contain_text('Handover published')
        expect(client.locator('#count')).to_have_text(f'{index+1} / 3 sites signed off',timeout=15000)
        assert client.request.get('http://127.0.0.1:8766/api/handovers').json()['invoice_pack'] is None
        client.reload()
        expect(client.locator('article h3')).to_have_text(list(reversed(order[:index+1])))
        expect(client.locator('article').first).to_contain_text(notes[index])
        expect(client.get_by_role('button')).to_have_count(0)
        for width,height,device in [(390,844,'mobile'),(1440,960,'desktop')]:
            client.set_viewport_size({'width':width,'height':height})
            assert client.evaluate('document.documentElement.scrollWidth <= innerWidth')
            client.screenshot(path=out/f'client-{index+1}-{device}.png',full_page=True)
    page.get_by_role('button',name='Create invoice draft').click()
    heading = page.get_by_role('heading',name='Contract invoice drafted')
    expect(heading).to_be_visible()
    page.reload()
    expect(heading).to_be_visible()
    expect(page.locator('#total')).to_have_text('£9,966.00')
    expect(page.locator('#receipt')).to_contain_text('Invoice lines3')
    for width,height,name in [(390,844,'mobile'),(1440,960,'desktop')]:
        page.set_viewport_size({'width':width,'height':height})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=out/(name+'.png'),full_page=True)
    expect(client.locator('#packTotal')).to_have_text('£9,966.00',timeout=15000)
    client.reload()
    expect(client.locator('.entry h3 span')).to_have_text(['£1,140.00','£2,208.00','£6,618.00'])
    expect(client.locator('.entry .areas li')).to_have_count(7)
    for name,note in zip(order,notes):
        expect(client.locator('.entry').filter(has_text=name)).to_contain_text(note)
    for width,height,device in [(390,844,'mobile'),(1440,960,'desktop')]:
        client.set_viewport_size({'width':width,'height':height})
        assert client.evaluate('document.documentElement.scrollWidth <= innerWidth')
        client.screenshot(path=out/f'invoice-pack-{device}.png',full_page=True)
    client.pdf(path=out/'helix-evidence-pack.pdf',prefer_css_page_size=True,print_background=True)
    browser.close()
