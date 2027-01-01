"""No real scheduler, mail, network, credentials or installed household."""
from datetime import datetime, timedelta
import json

import pytest

from test_review_phase3 import scope, seed
from tests.test_sync import env
from src import automation as daily, product
from src.private_runtime import atomic_json, file_lock, operational_lock
from src.sync_state import SyncError
from src.user_scope import annual_report
import web_ui as ui


def test_wall_clock_slots():
    status = dict(time='09:00', boundary='2026-12-30')
    first = datetime(2026,12,30,9)
    assert daily.due(status, {}, first-timedelta(seconds=1)) is None
    assert daily.due(status, {}, first) == (first.isoformat(), 1)
    assert daily.due(status, {}, first+timedelta(hours=22)) == (first.isoformat(), 1)
    for outcome in ('failed','success','partial','success_with_pending','authentication_required'):
        record = dict(start=first.isoformat(), status=outcome)
        assert daily.due(status, record, first+timedelta(hours=23)) is None
        assert daily.due(status, record, datetime(2027,1,3,13)) == ('2027-01-03T09:00:00', 1)
    record.update(status='running')
    assert daily.due(status, record, first)[1] == 2
    record.update(attempt=2)
    assert daily.due(status, record, first) is None


@pytest.fixture
def scheduled(scope,monkeypatch):
    for suffix in ('PRIVATE_ROOT','REGISTRY_ROOT','PREVIOUS_ROOT'):
        monkeypatch.delenv('DONATION_RECEIPTS_'+suffix,raising=False)
    monkeypatch.setattr(daily.UserScope,'open',lambda user:scope)
    monkeypatch.setattr(daily,'GmailProvider',lambda *a,**kw:object())
    monkeypatch.setattr(daily,'task',lambda scope,**kw:dict(enabled=True,conflict=False,time='00:00'))
    monkeypatch.setattr(daily.registry_sync,'refresh',lambda root:dict(status='not_due'))
    monkeypatch.setattr(product,'_potential_years',lambda *args:[])
    monkeypatch.setattr(product,'run_manual',lambda *args,**kwargs:{})
    for account in ('box','second'):
        if account!='box':
            scope.configure(account,account+'@example.invalid')
        (scope.account(account)/'token.json').write_bytes(b'fixture')
        atomic_json(scope.runtime/f'delta-{account}.json',dict(version=1,account=account,
                    documents={},messages={},checkpoint=None,discovery_floor='2026-01-01T00:00:00+02:00'))
    return scope


def test_headless_catchup_and_overlap(scheduled,monkeypatch):
    scope = scheduled
    key = daily.binding(scope)
    path = scope.runtime/'automatic-delta.json'
    old = dict(start='2020-12-01T09:00:00',status='success')
    atomic_json(path,old)
    status = dict(enabled=True,running=False,time='00:00')
    daily.decorate(scope,status,datetime.now())
    assert status['missed']
    with file_lock(scope.runtime/'.automatic.lock'):
        assert daily.main(key)==0
    with operational_lock(scope.runtime):
        assert daily.main(key)==2
    assert daily.history(scope)==old
    called = []
    def delta(**kw):
        called.append(kw['account'])
        if kw['account']=='box':
            raise SyncError('authentication_required','PRIVATE')
        return dict(messages_checked=5,new_messages=2,published=1,receipts_reused=4,
                    receipts_corrected=1,merged_copies=1,pending_review=2,private='PRIVATE')
    monkeypatch.setattr(product,'run_delta',delta)
    assert daily.main(key)==1
    raw = path.read_bytes()
    record = daily.history(scope)
    assert record['status']=='partial' and record['problems']=={'box':'authentication_required'}
    assert b'PRIVATE' not in raw and b'@' not in raw
    stage = record['stages'][2]
    assert stage['status']=='success_with_pending' and stage['account']=='second'
    assert (stage['published'],stage['pending_review'],stage['new_messages'])==(1,2,2)
    assert daily.main(key)==0 and called==['box','second'] and path.read_bytes()==raw
    daily.decorate(scope,status,datetime.now())
    assert not status['missed'] and status['run']['stages'][2]==stage


def test_reopen_read_only_and_resume(scheduled,monkeypatch):
    scope = scheduled
    key = daily.binding(scope)
    record = dict(start=datetime.now().isoformat(),status='running',attempt=1)
    atomic_json(scope.runtime/'automatic-delta.json',record)
    monkeypatch.setattr(ui,'snapshot',lambda year, **kwargs:dict(year=year))
    observed = []
    def delta(**kw):
        for _ in range(2):
            view = ui.dispatch('status',{})
            assert view['automatic'] and view['busy']
            assert view['stages'][-1]['account']==kw['account']
            assert ui.dispatch('view',dict(year=2026))==dict(year=2026)
            with pytest.raises(BlockingIOError):
                ui.dispatch('finding',dict(year=2026))
        observed.append(view['stages'])
        return dict(messages_checked=3,new_messages=0)
    monkeypatch.setattr(product,'run_delta',delta)
    assert daily.main(key)==0
    assert observed[1][1]['messages_checked']==3
    assert daily.history(scope)['attempt']==2 and not ui.dispatch('status',{})['busy']
    assert daily.main(key)==0 and len(observed)==2


def test_report_metrics_real_publications(scope):
    request,_,_ = seed(scope,'box',day='',amount='400')
    ui.dispatch('review-fields',request)
    path = annual_report(scope.reports,'combined',2023)
    before = path.read_bytes()
    result = product.run_combined(scope,2023)
    assert result['combined_donations']==1 and result['combined_copies']==0
    assert result['reports_checked']==result['unchanged_reports']==1
    assert result['reports_updated']==0 and before==path.read_bytes()
    item = daily.stage_info('combined_2023',dict(result,status='success'),[])
    assert 'published' not in item and 'messages_checked' not in item
    assert 'changed_years' not in item


def test_skip_unconfirmed_mailbox(scheduled,monkeypatch):
    scope = scheduled
    unconfirmed = scope.runtime/'delta-box.json'
    unconfirmed.unlink()
    seen = []
    def source(**kw):
        seen.append(kw['account'])
        return dict(published=0)
    monkeypatch.setattr(product,'run_delta',source)
    assert daily.main(daily.binding(scope))==1
    assert daily.history(scope)['problems']=={'box':'preview_required'}
    assert not unconfirmed.exists() and seen==['second']


def test_transient_all_mailboxes_bounded(scheduled,monkeypatch):
    scope = scheduled
    seen = []
    def offline(**kw):
        seen.append(kw['account'])
        raise SyncError('gmail_discovery_interrupted','private')
    monkeypatch.setattr(product,'run_delta',offline)
    assert [daily.main(daily.binding(scope)) for _ in range(4)]==[1,1,0,0]
    assert seen==['box','second']*2 and daily.history(scope)['attempt']==2


def test_worker_status_and_corrupt_history(scope,monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(daily.installation,'require_root',lambda:scope.project)
    mock = SimpleNamespace(returncode=0,stdout=b'{"exists":true,"enabled":true,"running":true,"time":"09:00","conflict":false}')
    monkeypatch.setattr(daily.subprocess,'run',lambda *a,**kw:mock)
    atomic_json(scope.runtime/'automatic-delta.json',dict(start='2025-12-31T00:00:00',status='running'))
    with file_lock(scope.runtime/'.automatic.lock'):
        assert 'run' not in daily.task(scope,worker=True)
        mock.stdout = b'{"exists":true,"enabled":false,"running":false,"time":"09:00","conflict":false}'
        disabled = daily.task(scope,'disable')
        assert not disabled['running'] and disabled['run']['status']=='interrupted'
    assert daily.task(scope)['run']['status']=='interrupted'
    atomic_json(scope.runtime/'automatic-delta.json',dict(binding='foreign',start='2026-01-01',status='success'))
    assert daily.task(scope)['historyError']
    with pytest.raises(ValueError):
        daily.history(scope)


def test_failed_registry_stage_is_terminal(scheduled,monkeypatch):
    def fail(*a):
        raise ValueError('PRIVATE')
    monkeypatch.setattr(daily.registry_sync,'refresh',fail)
    assert daily.main(daily.binding(scheduled))==1
    assert daily.history(scheduled)['stages'][0]['status']=='failed'


def test_real_empty_delta_per_mailbox(scheduled,monkeypatch):
    from types import SimpleNamespace
    from datetime import timezone
    now = datetime.now(timezone.utc).replace(microsecond=0)
    previous = {}
    for index, account in enumerate(('box','second')):
        path = scheduled.runtime/f'delta-{account}.json'
        state = json.loads(path.read_bytes())
        cursor = now-timedelta(days=5+index)
        previous[account] = cursor
        state.update(checkpoint=cursor.isoformat(),discovery_floor=(now-timedelta(days=20)).isoformat(),
                     attachment_coverage=[[int((now-timedelta(days=20)).timestamp()),int(cursor.timestamp())+1]])
        atomic_json(path,state)
    monkeypatch.setattr(daily,'GmailProvider',lambda path,**kw:SimpleNamespace(account_dir=path,fetch_emails=lambda:[]))
    assert daily.main(daily.binding(scheduled))==0
    stages = daily.history(scheduled)['stages']
    for account,cursor in previous.items():
        stage = next(item for item in stages if item.get('account')==account)
        assert stage['messages_checked']==stage['new_messages']==0
        record = json.loads((scheduled.runtime/f'delta-{account}.json').read_bytes())
        assert datetime.fromisoformat(record['checkpoint'])>=now
        from src.sync_state import read_run_state
        run = read_run_state(scheduled.runtime)['runs']['["product_delta",[]]']
        result = run['stages']['steps'][stage['name']]
        assert datetime.fromisoformat(result['discovery_start'])==cursor-timedelta(hours=48)
        assert result['messages_checked']==stage['messages_checked']


def test_real_manual_reuse(scope,monkeypatch):
    from datetime import timezone
    fake = dict(start_date='2016-01-01',end_date='2029-12-31',
                as_of_date=datetime.now(timezone.utc).date().isoformat())
    monkeypatch.setattr('src.section46_live._request_official_once',
                        lambda number:json.dumps(dict(Status=200,Message=fake)).encode())
    request,_,_ = seed(scope,'manual',day='',amount='400')
    ui.dispatch('review-fields',request)
    path = annual_report(scope.reports,'manual',2023)
    product.run_manual(scope,2023)
    before = path.read_bytes()
    result = product.run_manual(scope,2023)
    assert result['receipts_reused']==1 and result['receipts_corrected']==0
    assert result.get('published',0)==0
    assert result['reports_checked']==result['unchanged_reports']==1
    assert result.get('reports_updated',0)==0 and before==path.read_bytes()


def test_idle_probe_does_not_block_unrelated_writes(scheduled,monkeypatch):
    def probe(scope,*,worker):
        assert worker
        with operational_lock(scope.runtime):
            pass
        with pytest.raises(BlockingIOError):
            ui.dispatch('schedule',dict(mode='disable'))
        return dict(enabled=True,conflict=False,time='00:00')
    monkeypatch.setattr(daily,'task',probe)
    atomic_json(scheduled.runtime/'automatic-delta.json',dict(start=datetime.now().isoformat(),status='success'))
    assert daily.main(daily.binding(scheduled))==0


def test_potential_failure_preserves_completed_scan(scheduled,monkeypatch):
    calls = []
    def primary(**kw):
        calls.append(kw['account'])
        return dict(messages_checked=1,new_messages=0)
    def transient(*args,**kw):
        raise SyncError('gmail_discovery_interrupted','private')
    monkeypatch.setattr(product,'_potential_years',lambda *a:[2026])
    monkeypatch.setattr(product,'run_delta',primary)
    monkeypatch.setattr(product,'run_discovery',transient)
    key = daily.binding(scheduled)
    assert daily.main(key)==1 and daily.main(key)==0
    assert calls==['box','second']
    run = daily.history(scheduled)
    assert run['status']=='partial' and run['stages'][2]['status']=='retryable'


@pytest.mark.parametrize('old', [2026, 2028])
def test_jerusalem_rollover(env, monkeypatch, old):
    from zoneinfo import ZoneInfo
    from tests.test_delta_sync import run, messages, state, report
    from src import delta_sync
    zone = ZoneInfo('Asia/Jerusalem')
    before = datetime(old, 12, 31, 23, 59, tzinfo=zone)
    after = before + timedelta(minutes=2)
    new = after.year
    status = dict(time='09:00')
    previous = dict(start=before.replace(tzinfo=None).isoformat(), status='success')
    assert daily.due(status, previous, after.replace(tzinfo=None)) is None
    assert daily.due(status, previous, after.replace(tzinfo=None, hour=9)) == (f'{new}-01-01T09:00:00', 1)
    assert ui.approved_credit(new, 500) is None
    messages(env, [('pending', '1001', f'31/12/{old}')])
    with monkeypatch.context() as interrupted:
        def fail(*args, **kwargs):
            raise OSError('interrupted write')
        interrupted.setattr(delta_sync, 'replace_verified', fail)
        with pytest.raises(OSError):
            run(env, interrupted, now=before, year=None)
    assert next(iter(state(env)['documents'].values()))['stage'] in ('validated','enriched')
    plan = run(env, monkeypatch, now=after, year=None, plan=True)
    assert plan['authorized_years'] == [old, new]
    assert not report(env[0], new).exists()
    messages(env, [('late', '1002', f'30/12/{old}'), ('new', '1003', f'01/01/{new}')])
    first = after.replace(hour=9)
    assert run(env, monkeypatch, now=first, year=None)['published'] == 3
    assert all(report(env[0], year).exists() for year in (old, new))
    assert run(env, monkeypatch, now=first+timedelta(days=1), year=None)['published'] == 0
    assert datetime.fromisoformat(state(env)['checkpoint']) >= first


def test_new_year_scheduled_product(scheduled, monkeypatch):
    from datetime import timezone
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    zone = ZoneInfo('Asia/Jerusalem')
    first = datetime(2027, 1, 1, 0, 1, tzinfo=zone)
    cursor = first - timedelta(minutes=2)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return first.astimezone(tz) if tz else first.replace(tzinfo=None)

    for account in ('box', 'second'):
        path = scheduled.runtime / f'delta-{account}.json'
        queue = json.loads(path.read_bytes())
        queue['checkpoint'] = cursor.isoformat()
        atomic_json(path, queue)
    monkeypatch.setattr(daily, 'datetime', Clock)
    monkeypatch.setattr(daily, 'GmailProvider', lambda path, **kw: SimpleNamespace(account_dir=path, fetch_emails=lambda: []))
    monkeypatch.setattr(daily, 'run_product', lambda *args, **kw: product.run_product(
        *args, **kw, now=first.astimezone(timezone.utc)))
    assert daily.main(daily.binding(scheduled)) == 0
    record = daily.history(scheduled)
    assert record['status'] == 'success' and record['finished'] and record['slot'].startswith('2027-01-01')
    for account in ('box', 'second'):
        queue = json.loads((scheduled.runtime / f'delta-{account}.json').read_bytes())
        assert datetime.fromisoformat(queue['checkpoint']) == first
        assert not annual_report(scheduled.reports, account, first.year).exists()
    for year in range(2020, 2027):
        path = annual_report(scheduled.reports, 'manual', year)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()  # discovery checks presence only
    assert product._known_years(scheduled, ['box','second']) == list(range(2020, 2027))
