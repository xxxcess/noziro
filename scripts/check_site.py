"""Optional local browser check against in-memory catalogs. No remote requests."""
from pathlib import Path
from shutil import which
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from test_products import packages

SITE = Path(__file__).resolve().parents[1] / 'site'
BASE = 'https://example.org/noziro/'


def check(browser, width, height):
    page = browser.new_page(viewport={'width': width, 'height': height})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    feed = dict(format=3, channel='stable', expires='2099-01-01T00:00:00Z', packages=[])
    desktop = dict(format=1, tag='v2.0.0', packages=[dict(
        name='Fleetworks-desktop.zip', bytes=512, target='aarch64-apple-darwin', sha256='a'*64)])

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

    def platform():
        page.goto(BASE + 'index.html', wait_until='networkidle')
        page.select_option('#platform', 'aarch64-apple-darwin')

    def count():
        return page.locator('#products a.cta').count()

    platform()
    assert count() == 0 and 'Combined desktop archive' in page.inner_text('#combined')
    feed['packages'] = packages('venture') + packages('bbk')
    for item in feed['packages']:
        item['mirror_url'] = ('https://github.com/xxxcess/noziro/releases/download/'
                              + item['product'] + '-v' + item['version'] + '/' + item['signature'])
    platform()
    assert count() == 1 and 'Download Venture' in page.inner_text('#products')
    assert 'Available in Venture' in page.inner_text('#products')
    assert 'No stable package' in page.inner_text('#products')
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    page.select_option('#platform', 'x86_64-unknown-linux-gnu')
    assert count() == 2 and page.inner_text('#combined') == ''
    for item in feed['packages']:
        item['rollout'] = 'paused'
    platform()
    assert count() == 0
    for item in feed['packages']:
        item['rollout'] = 'active'
        item['mirror_url'] = 'https://example.org/bad'
    platform()
    assert count() == 0
    feed['expires'] = '2000-01-01T00:00:00Z'
    platform()
    assert count() == 0 and 'could not be verified' in page.inner_text('#availability')
    assert not errors, errors
    page.close()


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=which('chromium'))
        for size in ((1280, 800), (640, 480), (375, 740)):
            check(browser, *size)
        browser.close()
