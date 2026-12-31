"""Browser regression against the loopback HTTP handler and dispatcher gate."""
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ui'))


@pytest.mark.skipif(not os.environ.get('RECEIPT_BROWSER'), reason='requires Playwright')
def test_quality_coordination(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    import web_ui
    from src import historical_review

    revision = 1
    failure = False
    calls = []
    delay = threading.Event()
    delay.set()

    def view(year):
        row = dict(id='receipt', receipt='', sources=[['manual', 'receipt', 'synthetic']],
                   iso=f'{year}-01-01', day=f'01/01/{year}', month=1, money=300,
                   number='', org='Synthetic Foundation', proof=[], eligible=False, status='review')
        return dict(revision=f'{year}.{revision}', publicationTrusted=True,
                    warning='Unrelated report warning', rows=[row], files=['combined'],
                    accounts=[], workspace={'name': 'Demo', 'owner': 'Demo'},
                    people={}, creditInfo={'year': year, 'rule': None}, credit=None, potential=[], review=[])

    def check_publication(year, expected):
        if expected != view(year)['revision']:
            raise web_ui.Notice('Publication changed')

    def inspection(scope, year):
        calls.append(year)
        assert delay.wait(35), 'browser did not release inspection'
        if failure:
            raise web_ui.Notice('Synthetic inspection failure')
        return [dict(account='manual', counts={}, rows=[dict(publication='receipt', issues=[],
                     edit_token=f'{year}.{revision}')])]

    original_dispatch = web_ui.dispatch

    def dispatch(action, data):
        nonlocal revision, failure
        if action == 'test-control':
            if data.get('pause'):
                delay.clear()
            elif data.get('resume'):
                delay.set()
            if 'failure' in data:
                failure = data['failure']
            if data.get('publish'):
                revision += 1
            return dict(calls=list(calls), gate=web_ui.gate.locked())
        if action == 'pdf':
            return b'%PDF-synthetic'
        return original_dispatch(action, data)

    monkeypatch.setattr(web_ui, 'scope', SimpleNamespace(project=tmp_path, user='demo', runtime=tmp_path))
    monkeypatch.setattr(web_ui, 'snapshot', view)
    monkeypatch.setattr(web_ui, 'files', lambda year: {})
    monkeypatch.setattr(web_ui, 'check_publication', check_publication)
    monkeypatch.setattr(web_ui, 'dispatch', dispatch)
    monkeypatch.setattr(web_ui, 'key', '0' * 64, raising=False)
    monkeypatch.setattr(historical_review, 'installation', inspection)
    with ThreadingHTTPServer(('127.0.0.1', 0), web_ui.Request) as server:
        host = f'127.0.0.1:{server.server_port}'
        monkeypatch.setattr(web_ui, 'HOST', host)
        monkeypatch.setattr(web_ui, 'ORIGIN', f'http://{host}')
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            subprocess.run(['node', str(Path(__file__).with_name('browser.cjs')), '--quality',
                            web_ui.ORIGIN], check=True, timeout=120)
        finally:
            delay.set()
            server.shutdown()
            worker.join()


def test_quality_cache_validates_workbook_access(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    import web_ui
    from src import historical_review
    from src.user_scope import annual_report

    scope = SimpleNamespace(project=tmp_path, user='demo', runtime=tmp_path, reports=tmp_path)
    path = annual_report(scope.reports, 'manual', 2025)
    path.parent.mkdir(parents=True)
    path.touch()
    calls = []

    def inspect(scope, year):
        calls.append(year)
        return [dict(account='manual', counts={}, rows=[])]

    monkeypatch.setattr(web_ui, 'scope', scope)
    monkeypatch.setattr(web_ui, '_last_quality', None)
    monkeypatch.setattr(web_ui, 'files', lambda year: {'manual': path})
    monkeypatch.setattr(web_ui, 'check_publication', lambda year, revision: None)
    monkeypatch.setattr(historical_review, 'installation', inspect)

    request = dict(year=2025, revision='synthetic', reuse=True)
    web_ui.dispatch('quality', request)
    web_ui.dispatch('quality', request)
    assert calls == [2025]

    excel_lock = path.with_name('~$' + path.name)
    excel_lock.touch()
    with pytest.raises(web_ui.Notice, match='Excel'):
        web_ui.dispatch('quality', request)
    excel_lock.unlink()
    marker = tmp_path / 'delta-repair-pending.json'
    marker.touch()
    with pytest.raises(web_ui.Notice, match='delta-repair-pending'):
        web_ui.dispatch('quality', request)
    marker.unlink()
    assert calls == [2025]

    web_ui.invalidate_views()
    web_ui.dispatch('quality', request)
    web_ui.dispatch('quality', {**request, 'revision': 'new'})
    identity, checked, result = web_ui._last_quality
    monkeypatch.setattr(web_ui, '_last_quality', (identity, checked - 31, result))
    web_ui.dispatch('quality', {**request, 'revision': 'new'})
    assert calls == [2025, 2025, 2025, 2025]
