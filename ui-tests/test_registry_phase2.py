"""Offline checks for the UI distribution. Only generated records and loopback."""
import csv
import hashlib
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'ui'))
import web_ui
from src import automation, registry_sync as sync
from src.registry_csv import ID, NAME
from src.user_scope import UserScope

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
URL = f'https://e.data.gov.il/dataset/{sync.PACKAGE}/resource/{sync.RESOURCE}/download/{sync.RESOURCE}.csv'


def sample(ids=(1, 2), *, suffix='', bad=False):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream)
    writer.writerow([ID, NAME, 'תאריך רישום עמותה', 'סטטוס עמותה', 'שם עמותה באנגלית',
                     'מטרות עמותה', *map(str, range(16))])
    for i in ids:
        writer.writerow([str(580000000+i), 'עמותת בדיקה '+str(i)+suffix] + ['']*20)
    if bad:
        writer.writerow(['invalid', 'שגיאה'] + ['']*20)
    return stream.getvalue().encode('utf-8-sig')


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(sync, 'MIN_RECORDS', 2)


def metadata():
    return dict(id=sync.RESOURCE, package_id=sync.PACKAGE, state='active', format='CSV',
                size=len(sample()), hash=hashlib.sha256(sample()).hexdigest(), url=URL,
                last_modified='2026-01-01', datastore_active=True,
                datastore_contains_all_records_of_source_file=True)


def test_redirects():
    def redirect(location):
        headers = Message()
        headers['Location'] = location
        return HTTPError(sync.METADATA_URL, 302, 'Found', headers, io.BytesIO())
    with patch.object(sync, 'build_opener') as factory:
        factory.return_value.open.side_effect = [redirect(URL), redirect('/final'), io.BytesIO()]
        with sync._open(sync.METADATA_URL) as result:
            assert result.read()==b''
        assert factory.return_value.open.call_args.args[0]=='https://e.data.gov.il/final'
    with patch.object(sync, 'build_opener') as factory, pytest.raises(sync.SourceError):
        factory.return_value.open.side_effect = [redirect(URL) for _ in range(5)]
        sync._open(URL)
    for other in ('http://e.data.gov.il', 'https://@data.gov.il', 'https://data.gov.il:444',
                  'https://e.data.gov.il.example.invalid', 'https://evil.gov.il', URL+'#fragment',
                  'https://localhost', 'https://data.gov.il\\@localhost'):
        with patch.object(sync, 'build_opener') as factory, pytest.raises(sync.SourceError):
            factory.return_value.open.side_effect = redirect(other)
            sync._open(URL)
        factory.return_value.open.assert_called_once()


def test_transfer_boundaries():
    for status, length, raw in [(206, 3, b'abc'), (200, 3, b'ab'), (200, 4, b'abcd'), (200, None, b'abcd')]:
        response = io.BytesIO(raw)
        response.headers = Message()
        response.status = status
        response.geturl = lambda: URL
        if length:
            response.headers['Content-Length'] = str(length)
        with patch.object(sync, 'build_opener') as opener, pytest.raises(ValueError):
            opener.return_value.open.return_value = response
            sync._get(URL, 3, expected_size=3)


def test_metadata_and_digest():
    for change in ({'package_id':'wrong'}, {'id':'wrong'}, {'url':URL+'x'}, {'size':0},
                   {'format':'html'}, {'hash':'0'*64}, {'url':'http://data.gov.il'}):
        body = json.dumps(dict(success=True, result={**metadata(), **change})).encode()
        with patch.object(sync, '_get', side_effect=[body, sample()]), pytest.raises(ValueError):
            sync.download_registry()


def test_official_first_run(tmp_path, small):
    with patch.object(sync, '_get', side_effect=[json.dumps(dict(success=True, result=metadata())).encode(),
                                                sample()]) as get:
        assert not list(tmp_path.iterdir())
        result = sync.refresh(tmp_path)
        assert result['verified'] == 2 and result['mode'] == 'official_download'
        get.assert_called_with(URL, sync.MAX_CSV_BYTES, expected_size=len(sample()))
        assert sync.refresh(tmp_path)['status'] == 'not_due'
        assert get.call_count == 2


@pytest.mark.parametrize('fault', ['duplicate','estimated','short','changed','incomplete',None])
def test_403_fallback(tmp_path, small, monkeypatch, fault):
    monkeypatch.setattr(sync, 'PAGE', 1)
    def page(i):
        rows = [{'_id': i, ID: str(580000000+i), NAME:'עמותה'}]
        if fault == 'short':
            rows = []
        return json.dumps(dict(success=True,result=dict(records=rows, total=2,
            total_was_estimated=fault=='estimated',resource_id=sync.RESOURCE))).encode()
    resource = metadata()
    if fault == 'incomplete':
        resource['datastore_contains_all_records_of_source_file'] = False
    last = {**resource, 'hash':'changed'} if fault=='changed' else resource
    denied = HTTPError(URL, 403, 'Forbidden', {}, io.BytesIO())
    with patch.object(sync, '_metadata', side_effect=[resource,last]), patch.object(
            sync, '_get', side_effect=[denied, page(1), page(1 if fault=='duplicate' else 2)]):
        result = sync.refresh(tmp_path)
    if fault:
        assert result['status'] == 'unavailable'
        assert not (tmp_path/'organizations.json').exists()
    else:
        assert result['mode'] == 'official_api' and result['verified'] == 2


def test_floor_and_damaged_cache(tmp_path):
    assert sync.refresh(tmp_path, manual_csv=sample())['status'] == 'unavailable'
    path = tmp_path/'organizations.json'
    path.write_bytes(b'broken')
    result = sync.refresh(tmp_path, downloader=Mock(side_effect=AssertionError))
    assert result['reason'] == 'cache_invalid' and path.read_bytes() == b'broken'


def test_manual_and_weekly_preserve_tax_and_last_good(tmp_path, small):
    path = tmp_path/'organizations.json'
    old = sync.OrganizationCache(path, clock=lambda:NOW)
    old.store_tax_evidence(dict(registration_number='580000001',tax_file_number='580000001',
        verification='operator_attested_official_intervals',source_url='https://www.gov.il/',
        retrieved_at=NOW.isoformat(),evidence_sha256='0'*64,approval_periods=[['2020-01-01','2020-12-31']],
        denial_periods=[]))
    initial = json.loads(path.read_bytes())['tax_evidence']
    result = sync.refresh(tmp_path, manual_csv=sample((1,2,3),bad=True),clock=lambda:NOW)
    assert result['mode']=='manual_csv' and result['quarantined']==1
    data = path.read_bytes()
    state = tmp_path/'sync-state.json'
    stamp = state.read_bytes()
    assert json.loads(data)['tax_evidence']==initial
    def status():
        return sync.registry_status(tmp_path, sync.OrganizationCache(path)._registry)
    assert status()['source']=='manual_csv'
    for corrupt in [b'', b'<html>', sample()+b'"bad', sample((1,2)), sample((1,2,4)),
                    sample((1,2,3,3)), sample()[:35]]:
        assert sync.refresh(tmp_path, manual_csv=corrupt, clock=lambda:NOW)['status']=='unavailable'
        assert path.read_bytes()==data and state.read_bytes()==stamp
    # A manual import must not postpone the next official check.
    good = sample((1,2,3),bad=True)
    assert sync.refresh(tmp_path, downloader=lambda:good, clock=lambda:NOW)['status']=='success'
    stamp = state.read_bytes()
    due = NOW+timedelta(days=7)
    fetch = Mock(side_effect=[TimeoutError(), sample((1,2,3,4))])
    assert sync.refresh(tmp_path, downloader=fetch, clock=lambda:due-timedelta(seconds=1))['status']=='not_due'
    fetch.assert_not_called()
    assert sync.refresh(tmp_path, downloader=fetch, clock=lambda:due)['status']=='unavailable'
    assert status()['error']=='network_or_input_unavailable' and status()['updated']==NOW.isoformat()
    assert path.read_bytes()==data and state.read_bytes()==stamp
    assert sync.refresh(tmp_path, downloader=fetch, clock=lambda:due)['verified']==4
    assert status()['error'] is None and status()['source']=='official_download'
    assert json.loads(path.read_bytes())['tax_evidence']==initial


def test_daily_reuses_cache_and_continues_after_failure(tmp_path, small):
    scope = UserScope.open('local', tmp_path)
    scope.create()
    scope.runtime.mkdir(parents=True,exist_ok=True)
    with patch.object(sync,'download_registry',side_effect=[(sample(),'official_download'),TimeoutError()]) as get, \
         patch.object(automation,'connected_accounts',return_value=['one']), \
         patch.object(automation,'run_product',side_effect=[{'accounts':[dict(initializing=False,extended=False)]},{'status':'success','stages':{}}]*3) as run, \
         patch.object(automation,'task') as schedule:
        assert automation.execute(scope)==0
        before = scope.registry.read_bytes()
        assert automation.execute(scope)==0 and get.call_count==1
        state = scope.registry.parent/'sync-state.json'
        info = json.loads(state.read_bytes())
        info['last_official_success'] = '2001-01-01T00:00:00+00:00'
        state.write_text(json.dumps(info))
        assert automation.execute(scope)==1 and get.call_count==2
        assert run.call_count==6 and before==scope.registry.read_bytes()
        assert json.loads((scope.runtime/'automatic-delta.json').read_bytes())['registry']['status']=='unavailable'
        schedule.assert_not_called()



def test_manual_endpoint(tmp_path, monkeypatch, small):
    from http.client import HTTPConnection
    from threading import Thread
    scope = UserScope.open('local', tmp_path)
    scope.create()
    monkeypatch.setattr(web_ui, 'scope', scope)
    monkeypatch.setattr(web_ui, 'job', {'busy':False, 'log':[]})
    with web_ui.LocalServer(('127.0.0.1',0), web_ui.Request) as server:
        host = f'127.0.0.1:{server.server_port}'
        monkeypatch.setattr(web_ui, 'HOST', host)
        monkeypatch.setattr(web_ui, 'ORIGIN', 'http://'+host)
        thread = Thread(target=server.serve_forever)
        thread.start()
        def send(payload, key=web_ui.key, mime='application/octet-stream'):
            conn = HTTPConnection(host, timeout=5)
            try:
                conn.request('POST','/registry-csv',payload,{'Origin':web_ui.ORIGIN,
                             'Content-Type':mime, 'X-Local':key})
                return conn.getresponse().status
            finally:
                conn.close()
        try:
            # Refusal happens before reading the body. Avoid a TCP reset from
            # Windows when the server closes with unread bytes.
            assert send(b'', key='wrong')==403
            assert send(b'', mime='application/json')==403
            assert send(b'')==400
            assert send(sample())==200
            assert web_ui.gate.acquire(timeout=10)
            web_ui.gate.release()
            assert web_ui.job['result'].startswith('הפעולה הושלמה')
            snapshot = sync.OrganizationCache(scope.registry)._registry
            assert sync.registry_status(scope.registry.parent,snapshot)['source']=='manual_csv'
        finally:
            server.shutdown()
            thread.join()


def test_damaged_cache_reports_problem_without_writing(tmp_path, monkeypatch):
    scope = UserScope.open('local',tmp_path)
    scope.create()
    scope.registry.parent.mkdir(parents=True, exist_ok=True)
    scope.registry.write_bytes(b'damaged')
    monkeypatch.setattr(web_ui,'scope',scope)
    info = web_ui.dispatch('view', {'year':2026})
    assert info['registryFailure']==web_ui.registry_error('cache_invalid')
    assert scope.registry.read_bytes()==b'damaged'


def test_quarantine_refuses_link_even_without_windows_link_privilege(tmp_path, monkeypatch):
    raw = b'quarantined'
    recovery = dict(artifact='example.bin', byte_start=0, byte_end=len(raw),
                    sha256=hashlib.sha256(raw).hexdigest())
    cache = sync.OrganizationCache(tmp_path/'organizations.json')
    original = Path.is_symlink
    monkeypatch.setattr(Path, 'is_symlink', lambda p: p.name=='example.bin' or original(p))
    with pytest.raises(ValueError):
        cache._preserve_quarantine(raw, recovery)
    assert not (tmp_path/'example.bin').exists()


def test_full_sized_manual_import_and_calendar_gate(tmp_path):
    data = sample(range(1, sync.MIN_RECORDS+1))
    start = NOW.replace(hour=9,second=30)
    assert sync.refresh(tmp_path, manual_csv=data, clock=lambda:start)['verified']==sync.MIN_RECORDS
    assert sync.refresh(tmp_path, downloader=lambda:data, clock=lambda:start)['status']=='success'
    check = start+timedelta(days=7,seconds=-30)
    assert sync.refresh(tmp_path, downloader=lambda:data, clock=lambda:check)['status']=='success'


@pytest.mark.parametrize('mode', ['official_download', 'official_api'])
def test_confirmed_official_turnover(tmp_path, small, monkeypatch, mode):
    base = sample(range(1, 5001))
    new = sample(range(2, 5003))
    assert sync.refresh(tmp_path, manual_csv=base)['verified'] == 5000
    path = tmp_path/'organizations.json'
    before = path.read_bytes()
    stamp = (tmp_path/'sync-state.json').read_bytes()
    monkeypatch.setattr(sync, '_metadata', metadata)
    fetch = Mock(return_value=(new, 'official_api'))
    confirm = Mock(return_value=sample(range(2, 5003), suffix=' mismatch'))
    monkeypatch.setattr(sync, 'download_registry', fetch)
    monkeypatch.setattr(sync, '_datastore', confirm)
    assert sync.refresh(tmp_path, manual_csv=new)['status'] == 'unavailable'
    fetch.return_value = (sample(range(3, 5004)), 'official_api')
    assert sync.refresh(tmp_path)['reason'] == 'registry_identity_loss'
    confirm.assert_not_called()
    fetch.return_value = (new, mode)
    assert sync.refresh(tmp_path)['reason'] == 'registry_identity_loss'
    assert path.read_bytes() == before and (tmp_path/'sync-state.json').read_bytes() == stamp
    pairs = io.StringIO(newline='')
    csv.writer(pairs).writerows(row[:2] for row in csv.reader(io.StringIO(new.decode('utf-8-sig'))))
    confirm.return_value = pairs.getvalue().encode('utf-8-sig')
    result = sync.refresh(tmp_path)
    assert result['confirmed_removals'] == 1 and result['verified'] == 5001
    assert confirm.call_args.kwargs['page_size'] < sync.PAGE
    previous, = (tmp_path/'snapshots').glob('*.registry.json')
    assert json.loads(previous.read_bytes()) == json.loads(before)['registry']
    assert sync.refresh(tmp_path)['status'] == 'not_due'


def test_refresh_refuses_concurrent_replacement(tmp_path, small):
    assert sync.refresh(tmp_path, manual_csv=sample())['verified'] == 2
    path = tmp_path/'organizations.json'
    def change():
        sync.OrganizationCache(path).import_registry(sample((1, 2, 3)))
        return sample((1, 2, 4))
    assert sync.refresh(tmp_path, downloader=change)['reason'] == 'cache_import_failed'
    assert '580000003' in sync.OrganizationCache(path)._registry['records']
