"""Optional local browser check against in-memory catalogs. No remote requests."""
import json
from pathlib import Path
from shutil import which
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from test_products import packages
from test_pin_suite import preview

SITE = Path(__file__).resolve().parents[1] / 'site'
BASE = 'https://example.org/noziro/'
MAC = 'aarch64-apple-darwin'
INTEL = 'x86_64-apple-darwin'
LINUX = 'x86_64-unknown-linux-gnu'


def single(target, number):
    record = preview(number)
    record['packages'] = [item for item in record['packages'] if item['target'] == target]
    return record


def mount_catalogs(page, feed, desktop, suite, singles):
    def route(request):
        path = urlsplit(request.request.url).path.removeprefix('/noziro/')
        if path == 'catalog/products.json':
            request.fulfill(json=feed)
        elif path == 'catalog/venture-nightly.json':
            request.fulfill(json=suite)
        elif path == 'catalog/venture-platforms.json':
            request.fulfill(json=singles)
        elif path == 'catalog/index.json':
            request.fulfill(json=desktop)
        elif request.request.url.startswith(BASE) and (SITE / path).is_file():
            request.fulfill(path=SITE / path)
        else:
            request.abort()

    page.route('**/*', route)


def check_detection(browser):
    entries = {target: single(target, number) for number, target in enumerate((MAC, INTEL, LINUX), 8)}
    feed = dict(format=3, channel='stable', packages=[])
    desktop = dict(format=1, packages=[])
    singles = dict(format=1, platforms=entries)

    def verify(page, target):
        record = entries[target]
        tag = f"venture-platform-{target}-v{record['version']}"
        item = record['packages'][0]
        assert page.input_value('#platform') == target
        assert page.locator('#fallback').is_visible()
        assert page.get_attribute('#fallback', 'href') == (
            f"https://github.com/xxxcess/argos-osint/releases/download/{tag}/{item['name']}")
        assert item['sha256'] in page.text_content('#combined code')
        page.locator('.orbit').click()
        assert page.get_attribute('#changes article a', 'href') == (
            'https://github.com/xxxcess/argos-osint/releases/tag/' + tag)
        page.keyboard.press('Escape')

    def scenario(os, platform, expected, *, hints=None, touch=0, delayed=False, gpu=None):
        ua = f'Mozilla/5.0 ({os}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36'
        page = browser.new_page(user_agent=ua, reduced_motion='reduce')
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        mount_catalogs(page, feed, desktop, preview(), singles)
        config = dict(platform=platform, touch=touch, hints=hints, delayed=delayed, gpu=gpu)
        page.add_init_script("""(({platform, touch, hints, delayed, gpu}) => {
            // Do not inherit the test runner's CPU or GPU identity.
            const getContext = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function(kind, ...args) {
                if (!kind.includes('webgl')) return getContext.call(this, kind, ...args);
                return gpu && {
                    getExtension: name => name === 'WEBGL_debug_renderer_info'
                        ? {UNMASKED_RENDERER_WEBGL: 0x9246} : null,
                    getParameter: key => key === 0x9246 ? gpu : null
                };
            };
            const data = hints && {
                platform: hints.platform,
                mobile: hints.mobile || false,
                getHighEntropyValues: async keys => {
                    window.requestedHints = keys;
                    if (delayed) await new Promise(resolve => window.finishHints = resolve);
                    return Object.fromEntries(keys.map(key => [key, hints[key]]));
                }
            };
            Object.defineProperties(navigator, {
                platform: {value: platform},
                maxTouchPoints: {value: touch},
                userAgentData: {value: data || undefined}
            });
        })(""" + json.dumps(config) + ")")
        page.goto(BASE + 'index.html', wait_until='domcontentloaded')
        if delayed:
            page.wait_for_function("typeof window.finishHints === 'function'")
            page.select_option('#platform', INTEL)
            page.evaluate('window.finishHints()')
        page.wait_for_load_state('networkidle')
        if hints and hints['platform'] == 'macOS' and not touch:
            assert {'architecture', 'bitness'} <= set(page.evaluate('window.requestedHints') or []), os
        assert page.input_value('#platform') == expected, (os, hints, page.input_value('#platform'))
        if expected:
            verify(page, expected)
        else:
            assert page.locator('#fallback').is_hidden() and not page.get_attribute('#fallback', 'href')
            assert not page.locator('#products a, #combined code').count()
        if expected == INTEL and not delayed:
            href = page.get_attribute('#fallback', 'href')
            name = entries[INTEL]['packages'][0]['name']
            page.route(href, lambda request: request.fulfill(
                headers={'Content-Disposition': f'attachment; filename="{name}"'},
                content_type='application/octet-stream', body=b'preview'))
            with page.expect_download(timeout=5000) as download:
                page.locator('#fallback').click()
            assert download.value.suggested_filename == name
            assert download.value.path().read_bytes() == b'preview'
            assert 'browser’s downloads' in page.inner_text('#availability')
            assert page.locator('#combined a').first.get_attribute('href').endswith(
                f"/venture-platform-{INTEL}-v" + entries[INTEL]['version'])
        manual = INTEL if expected == MAC else MAC
        page.select_option('#platform', manual)
        verify(page, manual)
        assert 'browser’s downloads' not in page.inner_text('#availability')
        assert not errors, errors
        page.close()

    # Mac Chrome advertises Intel in its reduced user agent even on Apple silicon.
    mac = 'Macintosh; Intel Mac OS X 10_15_7'
    arm = dict(platform='macOS', architecture='arm', bitness='64')
    x86 = dict(platform='macOS', architecture='x86', bitness='64')
    scenario(mac, 'MacIntel', MAC, hints=arm)
    scenario(mac, 'MacIntel', INTEL, hints=x86)
    scenario(mac, 'MacIntel', INTEL, hints=arm, delayed=True)
    scenario('Macintosh; arm64 Mac OS X 14_5', 'MacIntel', MAC)
    scenario(mac, 'MacIntel', '')
    scenario(mac, 'MacIntel', '', gpu='Apple GPU')
    scenario(mac, 'MacIntel', MAC, gpu='ANGLE (Apple, Apple M3 Pro, Metal)')
    scenario(mac, 'MacIntel', INTEL, gpu='Intel Iris Plus Graphics')
    scenario('X11; Linux x86_64', 'Linux x86_64', LINUX)
    scenario('X11; Linux x86_64', 'Linux x86_64', '',
             hints=dict(platform='Linux', architecture='arm', bitness='64'))
    scenario('X11; Linux aarch64', 'Linux aarch64', '',
             hints=dict(platform='Linux', architecture='arm', bitness='64'))
    scenario('Windows NT 10.0; Win64; x64', 'Win32', '',
             hints=dict(platform='Windows', architecture='x86', bitness='64'))
    scenario('Linux x86_64; Android 14; Pixel', 'Linux x86_64', '', touch=5,
             hints=dict(platform='Android', mobile=True, architecture='x86', bitness='64'))
    scenario('iPad; CPU OS 17_0 like Mac OS X', 'iPad', '', touch=5)
    scenario(mac, 'MacIntel', '', touch=5, hints=arm)  # iPadOS desktop mode


def check(browser, width, height):
    page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    feed = dict(format=3, channel='stable', expires='2099-01-01T00:00:00Z', packages=[])
    suite = dict(format=1, packages=[])
    singles = dict(format=1, platforms={})
    desktop = dict(format=1, tag='v2.0.0', packages=[dict(
        name='Fleetworks-desktop.zip', bytes=512, target=MAC, sha256='a'*64)])

    mount_catalogs(page, feed, desktop, suite, singles)
    links = page.locator('#products a.cta')

    def fits():
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), (width, height)

    def platform():
        page.goto(BASE + 'index.html', wait_until='networkidle')
        page.select_option('#platform', MAC)
        assert not page.locator('.shot, #preview, img[src$=".webp"], img[src$="studio.png"]').count()
        assert not page.locator('#bbk, #vigil, .art, .apps, .hero h1, .hero p, a[href="#vigil"], a[href="#bbk"]').count()
        assert page.locator('.mark').is_visible()
        assert page.locator('img').count() == 1
        assert 'fleetworks' not in (page.title() + page.inner_text('body')).lower()
        assert page.locator('#download canvas').is_visible()
        fits()

    def toggle_details(section):
        details = page.locator(section + ' details')
        summary = details.locator('summary')
        assert details.count() == 1 and not details.evaluate('node => node.open')
        summary.click(trial=True)
        summary.focus()
        page.keyboard.press('Enter')
        assert details.evaluate('node => node.open')
        assert details.locator('code').first.is_visible() and 'SHA-256' in details.inner_text()
        for link in details.locator('a').all():
            link.click(trial=True)
        fits()
        page.keyboard.press('Space')
        assert not details.evaluate('node => node.open')
        assert summary.evaluate('node => node === document.activeElement')
        fits()

    platform()
    scene = page.locator('#download canvas').evaluate('''async canvas => {
        const pixels = () => canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
        await new Promise(requestAnimationFrame);
        const start = pixels();
        let red = 0, cyan = 0;
        for (let i = 0; i < start.length; i += 4) {
            if (!start[i + 3]) continue;
            const r = start[i], g = start[i + 1], b = start[i + 2];
            if (r > g && r > b) red++;
            if (Math.max(g, b) > r + 24) cyan++;
        }
        await new Promise(resolve => setTimeout(resolve, 300));
        const end = pixels();
        return {red, cyan, still: start.length === end.length && start.every((v,i) => v === end[i])};
    }''')
    assert scene['cyan'] > 100 and scene['red'] == 0 and scene['still'], scene
    page.locator('.orbit').click()
    assert page.locator('#changes').is_visible()
    assert page.locator('.hero').evaluate('e => e.inert')
    assert page.locator('#changes').bounding_box()['y'] == 0
    for button in page.locator('.builds button').all():
        button.click()
        assert button.get_attribute('aria-pressed') == 'true'
        assert page.locator('#changes article a').get_attribute('href').startswith(
            'https://github.com/xxxcess/argos-osint/releases/tag/fleetworks-nightly-')
        fits()
    page.keyboard.press('Escape')
    assert page.locator('.orbit').evaluate('e => e === document.activeElement')
    page.locator('#history').click()
    page.locator('.back').click()
    assert page.locator('#install').is_visible()
    page.locator('#platform').click(trial=True)
    assert page.locator('#fallback').is_hidden()
    assert links.count() == 0 and 'Combined desktop archive' in page.text_content('#combined')
    toggle_details('#combined')
    saved = desktop.copy()
    desktop.clear()
    desktop.update(format=1, packages=[])
    platform()
    fallback = page.locator('#fallback')
    for target in (MAC, INTEL, LINUX):
        page.select_option('#platform', target)
        assert fallback.is_hidden() and fallback.get_attribute('href') is None
        assert 'No verified Venture download' in page.inner_text('#availability')
        fits()
    page.select_option('#platform', '')
    assert fallback.is_hidden() and fallback.get_attribute('href') is None
    assert page.get_by_text('View releases').count() == 0
    picker = page.locator('.picker').bounding_box()
    assert abs(picker['x'] + picker['width']/2 - width/2) < 2
    suite.update(preview())
    platform()
    for entry in suite['packages']:
        page.select_option('#platform', entry['target'])
        assert fallback.inner_text() == 'Download Venture nightly'
        assert fallback.get_attribute('href') == ('https://github.com/xxxcess/argos-osint/releases/download/'
                                                   'venture-suite-v' + suite['version'] + '/' + entry['name'])
        assert 'Suite preview 7' in page.inner_text('#availability')
        details = page.text_content('#combined')
        assert 'BBK and Vigil' in details and entry['sha256'] in details
        for text in ('original DMG', 'macOS 14', 'Do not override', 'Open Anyway for Venture'):
            assert (text in details) == (entry['target'] != LINUX)
        fallback.click(trial=True)
        toggle_details('#combined')
    page.locator('.orbit').click()
    assert page.locator('.builds button').count() == 3
    assert 'Venture suite preview' in page.inner_text('#changes article')
    assert page.locator('#changes article a').get_attribute('href').endswith('venture-suite-v' + suite['version'])
    page.keyboard.press('Escape')
    suite['packages'][0]['name'] = '../unexpected.zip'
    platform()
    assert fallback.is_hidden() and fallback.get_attribute('href') is None
    suite.update(preview())
    def check_preview(target, record, combined=False):
        page.select_option('#platform', target)
        tag = ('venture-suite-v' if combined else f'venture-platform-{target}-v') + record['version']
        archive = next(item for item in record['packages'] if item['target'] == target)
        assert fallback.get_attribute('href') == (
            f"https://github.com/xxxcess/argos-osint/releases/download/{tag}/{archive['name']}")
        assert archive['sha256'] in page.text_content('#combined')
        page.locator('.orbit').click()
        assert page.locator('#changes article a').get_attribute('href').endswith('/' + tag)
        assert page.locator('.builds button').first.get_attribute('aria-pressed') == 'true'
        assert page.locator('.builds button').count() == 3
        fits()
        page.keyboard.press('Escape')

    # Numeric ordering, independent targets, and a newer combined fallback.
    entries = singles['platforms']
    entries.update({MAC: single(MAC, 9), INTEL: single(INTEL, 6), LINUX: single(LINUX, 10)})
    entries[LINUX]['published_at'] = '2026-12-22T18:00:00Z'
    platform()
    check_preview(MAC, entries[MAC])
    check_preview(INTEL, suite, combined=True)
    check_preview(LINUX, entries[LINUX])
    page.select_option('#platform', '')
    assert fallback.is_hidden() and page.get_by_text('View releases').count() == 0
    page.locator('#history').click()
    assert page.locator('.builds button').first.inner_text() == 'Nightly 10'
    assert page.locator('#changes time').inner_text().lower() == '22 dec 2026'
    assert page.locator('#changes article a').get_attribute('href').endswith(
        f"/venture-platform-{LINUX}-v" + entries[LINUX]['version'])
    page.keyboard.press('Escape')

    # A mismatched target, invalid checksum, or broken envelope must never
    # introduce an unrelated download or suppress other valid platforms.
    entries[MAC] = single(INTEL, 12)
    entries[INTEL] = single(INTEL, 11)
    entries[INTEL]['packages'][0]['sha256'] = 'bad'
    platform()
    check_preview(MAC, suite, combined=True)
    check_preview(INTEL, suite, combined=True)
    check_preview(LINUX, entries[LINUX])
    singles['format'] = 2
    platform()
    check_preview(LINUX, suite, combined=True)
    singles['format'] = 1
    suite.clear()
    entries[MAC] = preview(13)  # Single-platform records cannot contain a full suite.
    del entries[INTEL]
    platform()
    for target in (MAC, INTEL):
        page.select_option('#platform', target)
        assert fallback.is_hidden() and fallback.get_attribute('href') is None
        page.locator('.orbit').click()
        assert '/fleetworks-nightly-v' in page.locator('#changes article a').get_attribute('href')
        page.keyboard.press('Escape')
    check_preview(LINUX, entries[LINUX])
    suite.update(preview())
    entries[MAC] = single(MAC, 9)
    desktop.update(saved)
    # Companion entries must never appear as desktop downloads.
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
        links.click(trial=True)
        assert links.get_attribute('href').endswith(target + '.dmg')
        assert page.locator('#fallback').is_hidden()
        toggle_details('#products')
        fits()

    page.select_option('#platform', LINUX)
    assert links.count() == 2 and not page.text_content('#combined').strip()
    assert page.locator('#products a.cta:visible').count() == 1
    assert {link.get_attribute('href').split('.')[-1] for link in links.all()} == {'deb', 'run'}
    fits()
    assert page.locator('#products a.cta:visible').get_attribute('href').endswith(LINUX + '.run')
    page.locator('#products a.cta:visible').click(trial=True)
    toggle_details('#products')

    for item in feed['packages']:
        item['rollout'] = 'paused'
    platform()
    assert links.count() == 0
    urls = [item['mirror_url'] for item in feed['packages']]
    for item in feed['packages']:
        item['rollout'] = 'active'
        item['mirror_url'] = 'https://example.org/bad'
    platform()
    assert links.count() == 0
    for item, url in zip(feed['packages'], urls):
        item['mirror_url'] = url
    feed['expires'] = '2000-01-01T00:00:00Z'
    platform()
    assert page.locator('#fallback').is_hidden()
    assert links.count() == 0 and 'could not be verified' in page.inner_text('#availability')
    assert not errors, errors
    page.close()


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=which('chromium'))
        check_detection(browser)
        for size in ((1280, 800), (640, 480), (375, 740)):
            check(browser, *size)
        browser.close()
