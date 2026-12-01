"""Real React reconciliation workflow against disposable local state only."""
import hashlib
import os
from pathlib import Path
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from waitress.server import create_server

from hi10_downloader.cli import save_json
from hi10_downloader.parsing import parse_project
from hi10_downloader.server import application
from hi10_downloader.web import Application, ident


def main():
    os.environ['HI10_RECONCILIATION'] = '1'
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        app = Application(root / 'config', root / 'downloads', password='test-password')
        project = parse_project('<h1>Reconciliation fixture</h1><a href="https://fixture.invalid/Show_-_01_(1080p).mkv">1080p</a><a href="https://fixture.invalid/Show_-_02_(1080p).mkv">1080p</a>', 'https://hi10anime.com/reconcile-fixture')
        project.update(id=ident(project['url']), scanned=True, choices={})
        app.catalog['projects'] = [project]
        app.save_catalog()
        folder = app.output / project['folder']
        folder.mkdir()
        data = b'\x1a\x45\xdf\xa3fixture-video'
        for item in project['files']:
            (folder / item['filename']).write_bytes(data)
        known = project['files'][0]
        save_json(app.output / 'hi10-manifest.json', {str((folder / known['filename']).relative_to(app.output)): {'url': known['url'], 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}})
        server = create_server(application(app), host='127.0.0.1', port=0)
        Thread(target=server.run, daemon=True).start()
        screenshots = Path(os.environ.get('HI10_E2E_ARTIFACTS', '/tmp/hi10-reconciliation-e2e'))
        screenshots.mkdir(parents=True, exist_ok=True)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                unlocked = [False]
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('console', lambda message: errors.append(message.text) if message.type == 'error' and not message.text.startswith('Failed to load resource:') else None)
                page.on('response', lambda response: errors.append(f'HTTP {response.status}: {response.url}')
                    if response.status >= 400 and not (response.status == 401 and '/api/state' in response.url and not unlocked[0]) else None)
                page.goto(f'http://127.0.0.1:{server.effective_port}')
                page.get_by_label('Web interface password', exact=True).fill('test-password')
                page.get_by_role('button', name='Unlock library', exact=True).click()
                unlocked[0] = True
                page.get_by_role('heading', name='Dashboard', exact=True).wait_for()
                page.get_by_role('button', name='Project library', exact=False).first.click()
                page.get_by_role('button', name='Library tools', exact=True).click()
                sheet = page.get_by_role('dialog', name='Reconcile existing downloads', exact=True)
                sheet.get_by_role('checkbox', name='I confirm /downloads contains my existing library and is mounted correctly.', exact=True).check()
                sheet.get_by_role('button', name='Discover and match', exact=True).click()
                expect(sheet.get_by_text('awaiting review', exact=True)).to_be_visible(timeout=20000)
                expect(sheet.get_by_text('recorded complete', exact=True)).to_be_visible()
                expect(sheet.get_by_text('needs verification', exact=True)).to_be_visible()
                page.screenshot(path=str(screenshots / 'review-light.png'), full_page=True)
                # A new browser page restores the server job rather than starting another.
                page.reload()
                page.get_by_role('button', name='Project library', exact=False).first.click()
                page.get_by_role('button', name='Library tools', exact=True).click()
                sheet = page.get_by_role('dialog', name='Reconcile existing downloads', exact=True)
                expect(sheet.get_by_text('awaiting review', exact=True)).to_be_visible()
                sheet.get_by_role('button', name='Back up and apply reviewed results', exact=True).click()
                expect(sheet.get_by_text('complete', exact=True)).to_be_visible(timeout=20000)
                summary = app.summary_for(app.get_project(project['id']))
                assert summary['complete'] == 1 and summary['needs_verification'] == 1 and summary['eligible_missing'] == 0, summary
                assert app.items == []
                page.keyboard.press('Escape')
                page.get_by_role('button', name='Review files for Reconciliation fixture', exact=True).click()
                detail = page.get_by_role('dialog', name='Reconciliation fixture', exact=True)
                detail.get_by_role('button', name='Save choices', exact=True).click()
                expect(detail).to_be_hidden()
                page.get_by_role('button', name='Library tools', exact=True).click()
                sheet = page.get_by_role('dialog', name='Reconcile existing downloads', exact=True)
                expect(sheet.get_by_text('complete', exact=True)).to_be_visible()
                page.emulate_media(color_scheme='dark')
                expect(page.locator('html')).to_have_class('dark')
                page.screenshot(path=str(screenshots / 'applied-dark.png'), full_page=True)
                page.set_viewport_size({'width': 390, 'height': 844})
                page.screenshot(path=str(screenshots / 'applied-mobile.png'), full_page=True)
                page.keyboard.press('Escape')
                page.set_viewport_size({'width': 1440, 'height': 1000})
                page.get_by_role('button', name='Dashboard', exact=True).click()
                page.get_by_role('button', name='Refresh storage', exact=True).click()
                expect(page.get_by_text('Anime files (mixed)', exact=True)).to_be_visible(timeout=20000)
                expect(page.get_by_text('Movies and series are mixed.', exact=False)).to_be_visible()
                page.screenshot(path=str(screenshots / 'dashboard-storage.png'), full_page=True)
                video_before = {str(p): p.read_bytes() for p in folder.glob('*.mkv')}
                page.get_by_role('button', name='Project library', exact=False).first.click()
                expect(page.get_by_text('Partially downloaded', exact=True)).to_be_visible()
                extra = parse_project('<h1>Selected removal fixture</h1>', 'https://hi10anime.com/remove-fixture')
                extra.update(id=ident(extra['url']), scanned=True, choices={})
                with app.lock:
                    app.catalog['projects'].append(extra)
                    app.save_catalog()
                page.reload()
                page.get_by_role('button', name='Project library', exact=False).first.click()
                page.get_by_role('checkbox', name='Select Selected removal fixture', exact=True).check()
                page.get_by_role('button', name='Remove Projects', exact=True).click()
                page.get_by_role('menuitem', name='Remove selected', exact=True).click()
                selected_reset = page.get_by_role('dialog', name='Remove selected projects', exact=True)
                expect(selected_reset.get_by_text('Selected removal fixture', exact=True)).to_be_visible()
                selected_reset.get_by_label('Type REMOVE PROJECTS to confirm', exact=True).fill('REMOVE PROJECTS')
                selected_reset.get_by_role('button', name='Back up and remove projects', exact=True).click()
                expect(selected_reset).to_be_hidden()
                expect(page.get_by_role('checkbox', name='Select Selected removal fixture', exact=True)).to_have_count(0, timeout=20000)
                expect(page.get_by_role('checkbox', name='Select Reconciliation fixture', exact=True)).to_be_visible()
                assert [p['id'] for p in app.catalog['projects']] == [project['id']]
                assert app.get_project(project['id'])['scanned']
                assert video_before == {str(p): p.read_bytes() for p in folder.glob('*.mkv')}
                page.get_by_role('button', name='Remove Projects', exact=True).click()
                page.get_by_role('menuitem', name='Remove all', exact=True).click()
                reset = page.get_by_role('dialog', name='Remove all projects', exact=True)
                expect(reset.get_by_role('button', name='Back up and remove projects', exact=True)).to_be_disabled()
                reset.get_by_label('Type REMOVE PROJECTS to confirm', exact=True).fill('REMOVE PROJECTS')
                reset.get_by_role('button', name='Back up and remove projects', exact=True).click()
                expect(reset).to_be_hidden()
                expect(page.get_by_text('Connect your session, then refresh projects to build your library.', exact=True)).to_be_visible(timeout=20000)
                assert app.catalog['projects'] == []
                assert video_before == {str(p): p.read_bytes() for p in folder.glob('*.mkv')}
                assert app.items == []
                page.screenshot(path=str(screenshots / 'catalog-cleared.png'), full_page=True)
                assert not errors, errors
                browser.close()
                print('Real React reconcile, evidence badges, reload, apply, no-download, theme and mobile smoke checks passed.', flush=True)
        finally:
            app.shutdown.set()
            app.cancel.set()
            server.close()


if __name__ == '__main__':
    main()
