"""Synthetic coverage, queue recovery and operational state contracts."""
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import Mock

from googleapiclient.errors import HttpError
from httplib2 import Response
from openpyxl import load_workbook
import pytest

from src.delta_sync import plan_delta, record_full_discovery
from src.private_runtime import operational_lock
from src.sync_state import read_run_state, track_run
from tests.test_delta_sync import env, run, state
from tests.test_potential_receipts import detail, request
from tests.test_user_scope import register


def moment(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def seconds(text):
    return int(moment(text).timestamp())


def plan(root, account='first', now='2027-05-01', floor='2027-01-01T00:00:00+00:00'):
    return plan_delta(root / f'delta-{account}.json', account, moment(now), 'UTC',
                      {2027}, initial_floor=floor)[1]


def test_contiguous_full_handoff_and_independent_accounts(tmp_path):
    spans = [('2025-01-01', '2026-01-01'), ('2027-01-01', '2027-02-01'),
             ('2027-03-01', '2027-04-01')]
    root = tmp_path / 'runtime'
    with operational_lock(root):
        for left, right in spans:
            record_full_discovery(root, 'first', seconds(left), seconds(right), [])
    assert plan(root)['search_start'].startswith('2027-01-29')
    assert plan(root, 'second')['search_start'].startswith('2027-01-01')
    with operational_lock(root):
        record_full_discovery(root, 'first', seconds('2027-02-01'), seconds('2027-03-01'), [])
    assert plan(root)['search_start'].startswith('2027-03-29')


@pytest.mark.parametrize('now', ['2027-01-01T00:00:01', '2027-01-03', '2027-01-08', '2027-05-01'])
def test_first_use_cutoff_and_offline_plan(tmp_path, now):
    root = tmp_path / 'unused'
    result = plan(root, now=now)
    assert result['search_start'].startswith('2027-01-01')
    assert result['query'] == f'has:attachment after:{seconds("2027-01-01") - 1} before:{seconds(now) + 1}'
    assert not root.exists()


def test_unproven_manifest_item_survives_outside_overlap(env, monkeypatch):
    base, _, _, _ = env
    (base / 'manifest.json').write_text(json.dumps([
        {'account': 'primary', 'message_id': 'older', 'saved_files': ['unavailable']}
    ]))
    assert run(env, monkeypatch)['legacy_publication_pending'] == 1
    assert state(env)['messages']['older']['reason'] == 'publication_unproven'
    assert run(env, monkeypatch)['legacy_publication_pending'] == 1


def test_run_stamps_keep_unchanged_report_version(tmp_path):
    report = {'content_digest': 'semantic', 'workbook_sha256': 'bytes'}
    with operational_lock(tmp_path):
        with track_run(tmp_path, 'combined', [2027]) as (_, reports):
            reports['report.xlsx'] = {**report, 'changed': True}
        before = read_run_state(tmp_path)
        with track_run(tmp_path, 'combined', [2027]) as (stages, reports):
            reports['report.xlsx'] = report
            stages['pending'] = 1
        after = read_run_state(tmp_path)
    assert before['reports'] == after['reports']
    assert before['reports']['report.xlsx']['last_change']
    assert next(iter(after['runs'].values()))['outcome'] == 'success_with_pending'


def test_potential_checkpoint_replay_restores_status_and_retries_404(tmp_path, monkeypatch):
    from src import potential_receipts as discovery

    scope = register(tmp_path, 'alpha')
    users = Mock()
    messages = users.messages.return_value
    users.getProfile.return_value = request({'emailAddress': (scope.account('primary') / 'mailbox.txt').read_text().strip()})
    monkeypatch.setattr(discovery, 'build', lambda *a, **kw: Mock(users=lambda: users))
    monkeypatch.setattr(discovery, 'get_gmail_credentials', lambda _: None)
    messages.list.return_value = request({'messages': [{'id': 'aa'}]})
    messages.get.return_value = request(detail('aa', '<p>קבלה מספר 19473</p><button>לצפייה</button>'))
    args = (scope.accounts, scope.reports, 'primary', 2026)
    now = moment('2026-03-05')
    assert discovery.run_discovery(*args, scoped=True, now=now) == 1
    path = scope.reports / 'manual/2026/potential_receipts_2026.xlsx'
    wb = load_workbook(path)
    wb.active['G2'] = 'טופל'
    wb.save(path)
    wb.close()
    before = path.read_bytes()

    def scan(when):
        return discovery.run_discovery(*args, scoped=True, now=when, delta=True, runtime=scope.runtime)

    assert scan(now + timedelta(days=1)) == 0
    assert path.read_bytes() == before
    messages.list.side_effect = TimeoutError('synthetic temporary provider failure')
    with pytest.raises(TimeoutError):
        scan(now + timedelta(days=2))
    interrupted_query = messages.list.call_args.kwargs['q']
    messages.list.side_effect = None
    assert scan(now + timedelta(days=3)) == 0
    assert messages.list.call_args.kwargs['q'] == interrupted_query
    assert path.read_bytes() == before
    messages.list.return_value = request({'messages': [{'id': 'bb'}]})
    messages.get.return_value = Mock()
    messages.get.return_value.execute.side_effect = HttpError(Response({'status': '404'}), b'{}')
    assert scan(now + timedelta(days=4)) == 0
    assert path.read_bytes() == before
    path.unlink()
    messages.list.return_value = request({})
    messages.get.return_value = request(detail('bb', '<p>קבלה מספר 19474</p><button>לצפייה</button>'))
    assert scan(now + timedelta(days=90)) == 1
    wb = load_workbook(path)
    try:
        assert wb.active['G2'].value == 'טופל'
        assert wb.active['H3'].value == 'bb'
    finally:
        wb.close()

    # A restored older queue can gain its missing saved row without
    # overwriting the review choices already present in the restored copy.
    path.write_bytes(before)
    assert scan(now + timedelta(days=91)) == 0
    wb = load_workbook(path)
    try:
        assert wb.active['G2'].value == 'טופל'
        assert wb.active['H3'].value == 'bb'
    finally:
        wb.close()

    # Model a crash after replacing the workbook but before acknowledgement.
    private = scope.runtime / 'potential-primary-2026.json'
    older = json.loads(private.read_bytes())
    older['rows'] = ['aa']
    private.write_text(json.dumps(older))
    workbook_ahead = path.read_bytes()
    assert scan(now + timedelta(days=92)) == 0
    assert path.read_bytes() == workbook_ahead
    assert json.loads(private.read_bytes())['rows'] == ['aa', 'bb']


def test_potential_respects_existing_user_lock(tmp_path, monkeypatch):
    from src import potential_receipts as discovery

    scope = register(tmp_path, 'alpha')
    provider = Mock()
    monkeypatch.setattr(discovery, 'build', provider)
    with operational_lock(scope.runtime), pytest.raises(OSError):
        discovery.run_discovery(scope.accounts, scope.reports, 'primary', 2026,
                                scoped=True, runtime=scope.runtime, now=moment('2026-03-05'))
    provider.assert_not_called()


def test_full_runner_records_only_completed_discovery(env, monkeypatch):
    from src import sync

    base, root, provider, _ = env

    def discover(*args, on_discovery, **kwargs):
        on_discovery([{'message_id': 'annual'}])
        return []

    monkeypatch.setattr(sync, 'run_gmail', discover)
    publisher = Mock(side_effect=OSError('synthetic publication failure'))
    monkeypatch.setattr(sync, 'publish', publisher)
    args = dict(provider=provider, receipts_dir=base / 'receipts', reports_dir=base / 'reports',
                accounts_dir=base / 'accounts', manifest_path=base / 'manifest.json',
                account='primary', year=2026, root=root, full_report=True,
                full_coverage=(seconds('2026-01-01'), seconds('2026-03-01')))
    with pytest.raises(OSError):
        sync.run_sync(**args)
    assert 'attachment_coverage' not in state(env)
    assert state(env)['messages']['annual']['stage'] == 'discovered'
    publisher.side_effect = None
    publisher.return_value = {'reports_updated': 0}
    sync.run_sync(**args)
    persisted = state(env)
    assert persisted['attachment_coverage'] == [[seconds('2026-01-01'), seconds('2026-03-01')]]
    assert persisted['messages']['annual']['stage'] == 'discovered'


def test_expired_page_token_preserves_query_and_ids(tmp_path, monkeypatch):
    from src.providers.gmail_provider import GmailProvider

    provider = GmailProvider(tmp_path)
    api = Mock()
    messages = api.users.return_value.messages.return_value
    monkeypatch.setattr(provider, '_service', lambda: api)
    query = 'has:attachment after:10 before:21'
    progress = {'query': query, 'next_page': 'expired', 'ids': {'aa': None}}
    failure = Mock()
    failure.execute.side_effect = HttpError(Response({'status': '400'}), b'{}')
    messages.list.side_effect = [failure, request({'messages': [{'id': 'aa'}, {'id': 'bb'}]})]
    messages.get.side_effect = [request(detail('aa', '')), request(detail('bb', ''))]
    persist = Mock()
    result = provider.fetch_emails_resumable(progress, persist)
    assert {item['message_id'] for item in result} == {'aa', 'bb'}
    assert messages.list.call_args_list[0].kwargs['pageToken'] == 'expired'
    assert all(call.kwargs['q'] == query for call in messages.list.call_args_list)
    assert progress['listed'] and progress['token_reset']
    assert persist.call_count >= 3


def test_no_arrival_plan_includes_private_review_and_missing_combined(tmp_path):
    root = tmp_path / 'runtime'
    root.mkdir()
    (root / 'sync-manual.json').write_text(json.dumps({
        'version': 1, 'documents': {'fixture': {'verified_identifier_updates': {'amount': {}}}}
    }))
    (root / 'manual-intake.json').write_text(json.dumps({
        'version': 1, 'documents': {'fixture': {'stage': 'review'}}
    }))
    reports = tmp_path / 'reports'
    source = reports / 'manual' / '2027' / 'manual_receipts_2027.xlsx'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'synthetic source version')
    _, output = plan_delta(root / 'delta-first.json', 'first', moment('2027-03-01'), 'UTC',
                           {2027}, reports_dir=reports, initial_floor='2027-01-01T00:00:00+00:00')
    assert output['pending_messages'] == 0
    assert output['reconciliation']['pending'] == 1
    assert output['reconciliation']['approved_corrections']
    assert output['reconciliation']['untracked_sources'] == [('manual', 2027)]
    assert output['reconciliation']['combined_candidates'] == [2027]


@pytest.mark.parametrize('elapsed', [timedelta(hours=1), timedelta(days=2),
                                    timedelta(days=7), timedelta(days=90)])
def test_arrival_at_cutoff_and_during_listing_replays_across_cadences(env, monkeypatch, elapsed):
    _, _, provider, _ = env
    now = moment('2026-08-01T10:00:00')
    cutoff = int(now.timestamp())
    mail = [('before', cutoff - 1), ('edge', cutoff)]
    requests = []

    def fetch():
        query = dict(term.split(':', 1) for term in provider._query.split())
        requests.append(query)
        if len(requests) == 1:
            mail.append(('during', cutoff + 1))
        return [{'message_id': key} for key, arrived in mail
                if int(query['after']) < arrived < int(query['before'])]

    provider.fetch_emails.side_effect = fetch
    run(env, monkeypatch, now=now)
    assert set(state(env)['messages']) == {'before', 'edge'}
    run(env, monkeypatch, now=now + elapsed)
    assert set(state(env)['messages']) == {'before', 'edge', 'during'}
    assert int(requests[1]['after']) < cutoff + 1


def test_user_scoped_potential_pending_recovery_and_locks(tmp_path, monkeypatch):
    from src import potential_receipts as discovery

    left = register(tmp_path, 'alpha')
    right = register(tmp_path, 'beta')
    left.configure('second', 'second@example.test')
    active = Mock()
    users = active.users.return_value
    messages = users.messages.return_value
    monkeypatch.setattr(discovery, 'build', lambda *a, **kw: active)
    monkeypatch.setattr(discovery, 'get_gmail_credentials', lambda _: None)
    messages.list.return_value = request({'messages': [{'id': 'aa'}]})
    raw = '<p>קבלה מספר 19473</p><button>לצפייה</button>'
    missing = Mock()
    missing.execute.side_effect = HttpError(Response({'status': '404'}), b'{}')

    def scan(scope, account, day):
        users.getProfile.return_value = request({
            'emailAddress': (scope.account(account) / 'mailbox.txt').read_text().strip(),
        })
        return discovery.run_discovery(scope.accounts, scope.reports, account, 2026,
                                       delta=True, scoped=True, runtime=scope.runtime,
                                       now=moment(f'2026-03-{day:02d}'))

    messages.get.return_value = missing
    assert scan(left, 'primary', 5) == 0
    left_queue = left.runtime / 'potential-primary-2026.json'
    before = left_queue.read_bytes()
    assert json.loads(before)['pending'] == ['aa']
    messages.get.return_value = request(detail('aa', raw))
    with operational_lock(left.runtime):
        assert scan(right, 'primary', 6) == 1
    assert scan(left, 'second', 7) == 1
    assert left_queue.read_bytes() == before

    right_queue = right.runtime / left_queue.name
    right_before = right_queue.read_bytes()
    right_state = read_run_state(right.runtime)
    assert not json.loads(right_before)['pending']
    assert json.loads(right_before)['owner'] != json.loads(before)['owner']
    assert scan(left, 'primary', 8) == 1
    assert not json.loads(left_queue.read_bytes())['pending']
    assert right_queue.read_bytes() == right_before
    assert read_run_state(right.runtime) == right_state
    assert read_run_state(left.runtime)['reports'] != right_state['reports']


@pytest.mark.parametrize('failure,reason', [
    (HttpError(Response({'status': '404'}), b'{}'), 'message_not_found'),
    (HttpError(Response({'status': '410'}), b'{}'), 'message_unavailable'),
    (TimeoutError('synthetic provider timeout'), 'provider_retry'),
])
def test_queued_provider_failure_does_not_block_other_ingestion(env, monkeypatch, failure, reason):
    from src.delta_sync import ingest
    from tests.test_sync import document, mail

    base, root, provider, _ = env
    mail(provider, document())
    fresh = provider.fetch_emails.return_value[0]
    monkeypatch.setattr(type(provider), 'fetch_message', Mock(side_effect=failure), raising=False)
    queue = {'account': 'primary', 'documents': {}, 'messages': {
        'retry': {'stage': 'discovered', 'reason': 'ingestion_retry', 'message': {'message_id': 'retry'}},
        fresh['message_id']: {'stage': 'discovered', 'message': fresh},
    }}
    path = root / 'queue.json'
    ingest(queue, path, provider, base / 'receipts', base / 'manifest.json', None, moment('2026-08-01'))
    saved = json.loads(path.read_bytes())
    assert saved['messages']['retry']['reason'] == reason
    assert saved['messages'][fresh['message_id']]['stage'] == 'ingested'
    assert next(iter(saved['documents'].values()))['stage'] == 'extracted'


@pytest.mark.parametrize('failure,outcome', [(KeyboardInterrupt(), 'interrupted'),
                                               (SystemExit(1), 'interrupted'),
                                               (TimeoutError(), 'retryable')])
def test_failed_run_preserves_previous_success(tmp_path, failure, outcome):
    with track_run(tmp_path, 'primary', ['fixture']):
        pass
    previous = next(iter(read_run_state(tmp_path)['runs'].values()))
    with pytest.raises(type(failure)):
        with track_run(tmp_path, 'primary', ['fixture']):
            raise failure
    current = next(iter(read_run_state(tmp_path)['runs'].values()))
    assert current['last_success'] == previous['last_success']
    assert current['run_id'] != previous['run_id']
    assert current['outcome'] == outcome


def test_unproven_legacy_source_is_staged_without_publication(env, monkeypatch):
    from tests.test_sync import document, put

    base, _, provider, _ = env
    path = put(base, document())
    (base / 'manifest.json').write_text(json.dumps([
        {'account': 'primary', 'message_id': 'legacy', 'saved_files': [str(path)]},
        {'account': 'primary', 'message_id': 'empty', 'saved_files': []},
    ]))
    provider.fetch_emails.return_value = []
    result = run(env, monkeypatch)
    assert result['published'] == 0
    queue = state(env)
    assert queue['messages']['legacy']['reason'] == 'legacy_publication_handoff'
    assert queue['messages']['empty']['ingestion_result'] == 'no_saved_attachments'
    assert next(iter(queue['documents'].values()))['stage'] == 'legacy_handoff'


def test_ambiguous_legacy_checkpoint_requires_floor(tmp_path):
    from src.sync_state import SyncError

    root = tmp_path / 'runtime'
    root.mkdir()
    path = root / 'delta-first.json'
    path.write_text(json.dumps({'version': 1, 'account': 'first',
                                'messages': {}, 'documents': {},
                                'checkpoint': '2026-12-20T00:00:00+00:00',
                                'annual_completed': {'year': 2026}}))
    with pytest.raises(SyncError, match='supply --discovery-floor'):
        plan(root, now='2027-01-10', floor=None)
    result = plan(root, now='2027-01-10', floor='2026-12-01T00:00:00+00:00')
    assert result['search_start'].startswith('2026-12-01')


def test_recorded_review_history_and_potential_stamp_do_not_schedule_financial_work(tmp_path):
    root = tmp_path / 'runtime'
    reports = tmp_path / 'reports'
    root.mkdir()
    with track_run(root, 'potential', ['first', 2027]) as (_, stamped):
        stamped['manual/2027/potential_receipts_2027.xlsx'] = {
            'content_digest': 'semantic', 'workbook_sha256': 'bytes', 'changed': True,
        }
    (root / 'sync-manual.json').write_text(json.dumps({'manual_exclusion_history': {'fixture': []}}))
    _, info = plan_delta(root / 'delta-first.json', 'first', moment('2027-03-01'), 'UTC', {2027},
                         reports_dir=reports)
    findings = info['reconciliation']
    assert findings['recorded_decisions']
    assert not findings['approved_corrections']
    assert not findings['combined_candidates']
    assert not findings['standalone_changes']


def test_full_published_sha_is_not_reingested_or_rewritten(env, monkeypatch):
    from src.sync import run_sync
    from tests.test_sync import document, mail, report

    base, root, provider, _ = env
    mail(provider, document())
    run_sync(provider=provider, receipts_dir=base / 'receipts', reports_dir=base / 'reports',
             accounts_dir=base / 'accounts', manifest_path=base / 'manifest.json', account='primary',
             year=2026, root=root, full_report=True,
             full_coverage=(seconds('2026-01-01'), seconds('2026-04-01')))
    output = report(base)
    before = output.read_bytes()
    provider.download_attachment.reset_mock()
    assert run(env, monkeypatch, now=moment('2026-11-01'))['published'] == 0
    provider.download_attachment.assert_not_called()
    assert output.read_bytes() == before
    assert not state(env)['documents']


def test_potential_relative_reports_dir_stamps_committed_workbook(tmp_path, monkeypatch):
    from src import potential_receipts as discovery
    from pathlib import Path

    scope = register(tmp_path, 'alpha')
    monkeypatch.chdir(tmp_path)
    service = Mock()
    users = service.users.return_value
    users.getProfile.return_value = request({'emailAddress': 'alpha@example.test'})
    users.messages.return_value.list.return_value = request({})
    monkeypatch.setattr(discovery, 'build', lambda *a, **kw: service)
    monkeypatch.setattr(discovery, 'get_gmail_credentials', lambda _: None)
    assert discovery.run_discovery(scope.accounts, Path('reports/alpha'), 'primary', 2026,
                                   scoped=True, runtime=scope.runtime, now=moment('2026-03-05')) == 0
    assert 'manual/2026/potential_receipts_2026.xlsx' in read_run_state(scope.runtime)['reports']


def test_validated_legacy_interval_preserves_december_overlap(tmp_path):
    root = tmp_path / 'runtime'
    root.mkdir()
    (root / 'delta-first.json').write_text(json.dumps({
        'version': 1, 'account': 'first', 'messages': {}, 'documents': {},
        'checkpoint': '2026-12-20T00:00:00+00:00',
        'attachment_coverage': [[seconds('2026-12-01'), seconds('2026-12-21')]],
    }))
    assert plan(root, now='2027-01-10', floor=None)['search_start'].startswith('2026-12-18')


def test_delta_dns_failure_retains_progress_and_retryable_stamp(env, monkeypatch):
    import socket
    from src.sync_state import SyncError

    _, root, provider, _ = env
    monkeypatch.setattr(type(provider), 'fetch_emails_resumable',
                        Mock(side_effect=socket.gaierror('synthetic')), raising=False)
    with pytest.raises(SyncError, match='network_failure'):
        run(env, monkeypatch)
    saved = state(env)
    assert saved['discovery']['boundary']
    assert saved['checkpoint'] is None
    assert next(iter(read_run_state(root)['runs'].values()))['outcome'] == 'retryable'


def test_delta_resumes_own_ingestion_after_manifest_commit(env, monkeypatch):
    from src import delta_sync
    from tests.test_sync import document, mail

    base, root, provider, _ = env
    mail(provider, document())
    persist = delta_sync.atomic_json

    def interrupt_after_manifest(path, data):
        if (path == root / 'delta-primary.json'
                and data.get('messages', {}).get('new-message', {}).get('stage') == 'ingested'):
            assert (base / 'manifest.json').is_file()
            raise KeyboardInterrupt
        persist(path, data)

    with monkeypatch.context() as interrupted:
        interrupted.setattr(delta_sync, 'atomic_json', interrupt_after_manifest)
        with pytest.raises(KeyboardInterrupt):
            run(env, monkeypatch)
    queued = state(env)['messages']['new-message']
    assert queued['stage'] == 'discovered'
    assert queued['ingest_started']

    provider.fetch_emails.return_value = []
    result = run(env, monkeypatch, now=moment('2026-11-25'))
    assert result['published'] == 1
    assert result['legacy_publication_pending'] == 0
    assert run(env, monkeypatch, now=moment('2026-11-26'))['published'] == 0
