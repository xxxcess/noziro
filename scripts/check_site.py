"""Optional local browser check against in-memory catalogs. No remote requests."""
from pathlib import Path
from shutil import which
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from test_products import packages

SITE = Path(__file__).resolve().parents[1] / 'site'
BASE = 'https://example.org/noziro/'
MAC = 'aarch64-apple-darwin'
INTEL = 'x86_64-apple-darwin'
LINUX = 'x86_64-unknown-linux-gnu'


def check(browser, width, height):
    page = browser.new_page(viewport={'width': width, 'height': height})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    feed = dict(format=3, channel='stable', expires='2099-01-01T00:00:00Z', packages=[])
    desktop = dict(format=1, tag='v2.0.0', packages=[dict(
        name='Fleetworks-desktop.zip', bytes=512, target=MAC, sha256='a'*64)])

    def route(request):
        path = urlsplit(request.request.url).path.removeprefix('/noziro/')
        if path == 'catalog/products.json':
            request.fulfill(json=feed)
        elif path == 'catalog/index.json':
            request.fulfill(json=desktop)
        elif request.request.url.startswith(BASE) and (SITE / path).is_file():
            request.fulfill(path=SITE / path)
        else:
            request.abort()

    page.route('**/*', route)
    links = page.locator('#products a.cta')

    def fits():
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), (width, height)

    def platform():
        page.goto(BASE + 'index.html', wait_until='networkidle')
        page.select_option('#platform', MAC)
        assert not page.locator('.shot, #preview, img[src$=".webp"], img[src$="studio.png"]').count()
        fits()

    def availability(*available):
        for product in ('vigil', 'bbk'):
            status = page.locator(f'#{product} .status').text_content().strip()
            if product in available:
                assert 'Available in Venture' in status, (product, status)
            else:
                assert not status, (product, status)

    def toggle_details(section):
        details = page.locator(section + ' details')
        summary = details.locator('summary')
        assert details.count() == 1 and not details.evaluate('node => node.open')
        summary.focus()
        page.keyboard.press('Enter')
        assert details.evaluate('node => node.open')
        assert details.locator('code').first.is_visible() and 'SHA-256' in details.inner_text()
        assert all(link.is_visible() for link in details.locator('a').all())
        fits()
        page.keyboard.press('Space')
        assert not details.evaluate('node => node.open')
        assert summary.evaluate('node => node === document.activeElement')
        fits()

    platform()
    assert page.locator('#fallback').is_visible()
    assert links.count() == 0 and 'Combined desktop archive' in page.text_content('#combined')
    availability()
    toggle_details('#combined')
    # Only one optional product is available per platform in this display fixture.
    feed['packages'] = (packages('venture')
                        + [p for p in packages('bbk') if p['os'] == 'macos']
                        + [p for p in packages('vigil') if p['os'] == 'linux'])
    for item in feed['packages']:
        item['mirror_url'] = ('https://github.com/xxxcess/noziro/releases/download/'
                              + item['product'] + '-v' + item['version'] + '/' + item['signature'])
    platform()
    for target in (MAC, INTEL):
        page.select_option('#platform', target)
        assert links.count() == 1 and links.is_visible() and 'Download Venture' in links.inner_text()
        assert links.get_attribute('href').endswith(target + '.dmg')
        assert page.locator('#fallback').is_hidden()
        availability('bbk')
        toggle_details('#products')
        fits()

    page.select_option('#platform', LINUX)
    availability('vigil')
    assert links.count() == 2 and not page.text_content('#combined').strip()
    assert page.locator('#products a.cta:visible').count() == 1
    assert {link.get_attribute('href').split('.')[-1] for link in links.all()} == {'deb', 'run'}
    fits()
    assert page.locator('#products a.cta:visible').get_attribute('href').endswith(LINUX + '.run')
    toggle_details('#products')

    for item in feed['packages']:
        item['rollout'] = 'paused'
    platform()
    assert links.count() == 0
    availability()
    urls = [item['mirror_url'] for item in feed['packages']]
    for item in feed['packages']:
        item['rollout'] = 'active'
        item['mirror_url'] = 'https://example.org/bad'
    platform()
    assert links.count() == 0
    availability()
    for item, url in zip(feed['packages'], urls):
        item['mirror_url'] = url
    feed['expires'] = '2000-01-01T00:00:00Z'
    platform()
    assert page.locator('#fallback').is_visible()
    assert links.count() == 0 and 'could not be verified' in page.inner_text('#availability')
    availability()
    assert not errors, errors
    page.close()


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=which('chromium'))
        for size in ((1280, 800), (640, 480), (375, 740)):
            check(browser, *size)
        browser.close()
