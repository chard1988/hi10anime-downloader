"""Real Downloads UI with disposable metadata and a transfer spy, no remote downloads."""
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
    os.environ.pop('HI10_RECONCILIATION', None)
    with tempfile.TemporaryDirectory() as directory:
        app = Application(Path(directory) / 'config', Path(directory) / 'downloads', password='test-password')
        projects = []
        for name in ('Failed project', 'New project'):
            url = 'https://hi10anime.com/' + name.replace(' ', '-')
            p = parse_project(f'<h1>{name}</h1><a href="https://fixture.invalid/{name.replace(" ", "_")}_-_01_(1080p).mkv">1080p</a>', url)
            p.update(id=ident(url), scanned=True, choices={})
            projects.append(p)
        app.catalog['projects'] = projects
        app.save_catalog()
        app.queue([p['id'] for p in projects])
        app.items[0].update(status='failed', message='HTTP 404 fixture')
        app.save_queue()
        save_json(app.state_path, {'cookies': []})
        app.connected, app.session_status = True, 'connected'
        app.verify = lambda *args, **kwargs: None
        batches = []
        app.run_downloads = lambda targets: batches.append([e['project_id'] for e in targets])
        server = create_server(application(app), host='127.0.0.1', port=0)
        Thread(target=server.run, daemon=True).start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.effective_port}')
                page.get_by_label('Web interface password', exact=True).fill('test-password')
                page.get_by_role('button', name='Unlock library', exact=True).click()
                page.get_by_role('button', name='Downloads', exact=False).first.click()
                page.get_by_role('checkbox', name='Select project Failed project', exact=True).check()
                page.get_by_role('button', name='Disable selected projects', exact=True).click()
                expect(page.get_by_text('Disabled', exact=True)).to_be_visible()
                assert app.items[0]['message'] == 'HTTP 404 fixture' and len(app.items) == 2
                page.get_by_role('button', name='Start downloads', exact=True).click()
                expect(page.get_by_role('button', name='Start downloads', exact=True)).to_be_enabled()
                assert batches == [[projects[1]['id']]], batches
                page.reload()
                page.get_by_role('button', name='Downloads', exact=False).first.click()
                expect(page.get_by_text('Disabled', exact=True)).to_be_visible()
                page.get_by_role('checkbox', name='Select project Failed project', exact=True).check()
                page.get_by_role('button', name='Enable selected projects', exact=True).click()
                expect(page.get_by_text('Disabled', exact=True)).to_have_count(0)
                assert app.pending_count() == 2 and len(app.items) == 2
                assert not errors, errors
                browser.close()
                print('Downloads UI passed: disable persists on reload, new batch skips disabled failed project, enable retains queue. No transfers performed.')
        finally:
            app.shutdown.set()
            app.cancel.set()
            server.close()


if __name__ == '__main__':
    main()
