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
    for site in ['Riverside Works','Northgate Court','Canal Yard']:
        page.get_by_label('Completed site').select_option(label=site)
        page.get_by_role('button',name='Publish handover').click()
        expect(page.locator('#ledger .site').filter(has_text=site)).to_contain_text('Handover published')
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
    browser.close()
