# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the Remotes status on the real page with a made-up radio state.

Run with Playwright and Chromium. No kit server or hardware is needed.
"""

from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Route, expect, sync_playwright


def main() -> None:
    html = Path(__file__).resolve().parents[2] / 'share/index.html'
    state = {'mode': {'mode': 'idle'}, 'data': {}, 'tx': {'radios': ['test radio']}}

    def reply(route: Route) -> None:
        path = urlparse(route.request.url).path
        if not route.request.url.startswith('http://spectral.test/'):
            route.abort()
        elif path == '/':
            route.fulfill(path=html, content_type='text/html; charset=utf-8')
        elif path == '/api/state':
            route.fulfill(json=state)
        elif path == '/api/meta':
            route.fulfill(json={})
        else:
            route.abort()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 720})
        page.route('**/*', reply)
        page.goto('http://spectral.test/#remotes')

        status = page.locator('#rm-2')
        expect(page.locator('#rmv-tx')).to_have_text('test radio')
        expect(page.locator('#rmv-run')).to_have_text('off')
        expect(status).to_have_text('not listening')
        for width, height in ((1280, 720), (854, 480)):
            page.set_viewport_size({'width': width, 'height': height})
            assert status.evaluate("""element => {
                const range = document.createRange();
                range.selectNodeContents(element);
                const text = range.getClientRects();
                return text.length === 1 && text[0].right <= element.getBoundingClientRect().right;
            }"""), f'Remotes idle status wraps or clips at {width}x{height}'

        state.update(mode={'mode': 'remotes', 'detail': '433.92 MHz'}, data={'packets': 2})
        expect(status).to_have_text('2 press(es) heard · 0 different code(s)')
        print('PASS Remotes status fits when idle and counts presses while listening')
        browser.close()


if __name__ == '__main__':
    main()
