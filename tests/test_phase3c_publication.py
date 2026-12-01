"""Synthetic financial publication tests for shared Phase 3C entry points."""
from contextlib import closing
from datetime import datetime, timezone
import json

import pytest

from src import combined_report
from src.delta_sync import run_delta
from src.manual_receipts import run_manual
from src.sync import run_sync
from src.sync_state import read_run_state
from src.sync_workbook import load
from src.user_scope import annual_report
from tests.test_manual_combined import pdf, real_extractors
from tests.test_sync import document, env, mail, put, total
from tests.test_user_scope import register


def test_scoped_annual_full_retains_pending_and_later_delta_routes_verified_years(env, monkeypatch):
    base, registry, provider, network = env
    user = register(base, 'alpha')
    provider.account_dir = user.account('primary')
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    monkeypatch.setattr('src.delta_sync.LiveSection46', lambda path, cache: __import__(
        'src.section46_live', fromlist=['LiveSection46']).LiveSection46(path, cache, transport=network))
    mail(provider, document('72101', '101', '01/01/2026'), msg='current')
    current = provider.fetch_emails.return_value[0]
    mail(provider, document('72102', '102', '31/12/2025'), msg='historical')
    historical = provider.fetch_emails.return_value[0]
    mail(provider, document('72103', '103', ''), msg='pending')
    pending = provider.fetch_emails.return_value[0]
    provider.fetch_emails.return_value = [current, historical, pending]
    data = {
        'current': document('72101', '101', '01/01/2026'),
        'historical': document('72102', '102', '31/12/2025'),
        'pending': document('72103', '103', ''),
    }
    provider.download_attachment.side_effect = lambda message_id, _: data[message_id]
    kwargs = dict(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                  reports_dir=user.reports, manifest_path=user.manifest, account='primary',
                  root=user.runtime, public_registry=user.registry, user=user.user,
                  identity_scope=user.identity_scope('primary'))
    counts = run_sync(**kwargs, year=2026, full_report=True)
    assert counts['published'] == 1 and counts['pending_date'] == 1 and counts['pending_year'] == 1
    current_report = annual_report(user.reports, 'primary', 2026)
    historical_report = annual_report(user.reports, 'primary', 2025)
    assert not historical_report.exists()

    provider.fetch_emails.return_value = []
    now = datetime(2026, 11, 28, tzinfo=timezone.utc)
    delta = run_delta(**kwargs, now=now)
    assert delta['published'] == 1 and delta['pending_date'] == 1
    for path, value in [(current_report, 101), (historical_report, 102)]:
        with closing(load(path)) as wb:
            assert total(wb) == value
    before = [path.read_bytes() for path in (current_report, historical_report)]
    assert run_delta(**kwargs, now=now)['published'] == 0
    assert before == [path.read_bytes() for path in (current_report, historical_report)]


def test_legacy_handoff_is_published_once_without_new_arrivals(env, monkeypatch):
    base, registry, provider, _ = env
    user = register(base, 'alpha')
    provider.account_dir = user.account('primary')
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    source = put(base, document('72345', '107'), filename='legacy.pdf')
    target = user.receipts / 'primary/2026/01_January/legacy.pdf'
    target.parent.mkdir(parents=True)
    target.write_bytes(source.read_bytes())
    user.runtime.mkdir(parents=True)
    user.manifest.write_text(json.dumps([{'account': 'primary', 'message_id': 'legacy', 'saved_files': [str(target)]}]))
    provider.fetch_emails.return_value = []
    kwargs = dict(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                  reports_dir=user.reports, manifest_path=user.manifest, account='primary',
                  root=user.runtime, public_registry=user.registry, user=user.user,
                  identity_scope=user.identity_scope('primary'),
                  now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    result = run_delta(**kwargs)
    assert result['published'] == 1 and result['legacy_publication_pending'] == 0
    path = annual_report(user.reports, 'primary', 2026)
    original = path.read_bytes()
    assert run_delta(**kwargs)['published'] == 0
    assert path.read_bytes() == original
    provider.download_attachment.assert_not_called()


def test_manual_all_affected_scans_once_and_routes_renamed_repeat(env, monkeypatch):
    base, registry, _, _ = env
    real_extractors(monkeypatch)
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    scope = register(base, 'alpha')
    inbox = scope.receipts / 'manual' / 'inbox'
    inbox.mkdir(parents=True)
    first = pdf(number='73101', amount=71, date='31/12/2025')
    second = pdf(number='73102', amount=72, date='01/01/2026')
    (inbox / 'first.pdf').write_bytes(first)
    (inbox / 'second.pdf').write_bytes(second)
    counts = run_manual(scope, 2026, all_affected=True)
    assert counts['affected_years'] == [2025, 2026]
    assert counts['manual_ingested'] == 2
    (inbox / 'renamed.pdf').write_bytes(first)
    (inbox / 'first.pdf').write_bytes(pdf(number='73103', amount=73))
    repeat = run_manual(scope, 2026, all_affected=True)
    assert repeat['manual_ingested'] == 1 and repeat['manual_duplicates'] == 1
    for year, value in [(2025, 71), (2026, 145)]:
        with closing(load(annual_report(scope.reports, 'manual', year))) as wb:
            assert total(wb) == value


def test_combined_recovers_exact_ack_and_preserves_missing_evidence_per_user(env, monkeypatch):
    base, registry, _, _ = env
    real_extractors(monkeypatch)
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    users = [register(base, name) for name in ('alpha', 'beta')]
    raw = pdf()
    for user in users:
        inbox = user.receipts / 'manual' / 'inbox'
        inbox.mkdir(parents=True)
        (inbox / 'same.pdf').write_bytes(raw)
        run_manual(user, 2026)
    left, right = users
    combined_report.run_combined(right, 2026)
    right_path = annual_report(right.reports, 'combined', 2026)
    right_before = right_path.read_bytes()
    right_state = read_run_state(right.runtime)
    commit = combined_report.replace_verified

    def crash(*args, **kwargs):
        commit(*args, **kwargs)
        raise KeyboardInterrupt

    with monkeypatch.context() as interrupted:
        interrupted.setattr(combined_report, 'replace_verified', crash)
        with pytest.raises(KeyboardInterrupt):
            combined_report.run_combined(left, 2026)
    left_path = annual_report(left.reports, 'combined', 2026)
    left_before = left_path.read_bytes()
    intent = json.loads((left.runtime / 'combined-2026-intent.json').read_bytes())
    relative = left_path.relative_to(left.reports).as_posix()
    assert relative not in read_run_state(left.runtime)['reports']
    source = next((left.receipts / 'manual' / '2026').rglob('*.pdf'))
    source.unlink()
    assert combined_report.run_combined(left, 2026)['combined_pending'] == 1
    ack = read_run_state(left.runtime)['reports'][relative]
    assert ack['consumed_sources'] == intent['report']['consumed_sources']
    assert left_path.read_bytes() == left_before
    assert right_path.read_bytes() == right_before
    assert read_run_state(right.runtime) == right_state
    source.write_bytes(raw)
    assert combined_report.run_combined(left, 2026)['combined_donations'] == 1
    manual = annual_report(left.reports, 'manual', 2026)
    manual.unlink()
    assert combined_report.run_combined(left, 2026)['combined_pending'] == 1
    assert left_path.read_bytes() == left_before


def test_no_arrival_delta_applies_approved_amount_and_preserves_publication_id(env, monkeypatch):
    from src.delta_sync import managed_rows
    from src.report_layout import _report_field_columns
    from src.sync_state import digest, review_identifiers

    base, registry, provider, _ = env
    real_extractors(monkeypatch)
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    user = register(base, 'alpha')
    provider.account_dir = user.account('primary')
    raw = pdf(number='74101', amount=93)
    mail(provider, raw)
    args = dict(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                reports_dir=user.reports, manifest_path=user.manifest, account='primary',
                root=user.runtime, public_registry=user.registry, user=user.user,
                identity_scope=user.identity_scope('primary'))
    run_sync(**args, year=2026, full_report=True)
    path = annual_report(user.reports, 'primary', 2026)
    with closing(load(path)) as wb:
        _, rows = managed_rows(wb)
        key, (sheet, row) = next(iter(rows.items()))
        sheet.cell(row, _report_field_columns(sheet)['amount']).value = None
        wb.save(path)
    review_identifiers(user.receipts, 'primary', user.runtime, 2026,
                       amounts=[(digest(raw), key, '93', '')], reports_dir=user.reports)
    provider.fetch_emails.return_value = []
    provider.download_attachment.reset_mock()
    counts = run_delta(**args, now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    assert counts['corrections_published'] == 1
    provider.download_attachment.assert_not_called()
    with closing(load(path)) as wb:
        _, rows = managed_rows(wb)
        assert set(rows) == {key}
        assert total(wb) == 93


def test_combined_deduplicates_two_mailboxes_and_manual_then_honors_exclusion(env, monkeypatch):
    from src.manual_exclusion import record_exclusion
    from src.sync_state import digest

    base, registry, provider, _ = env
    real_extractors(monkeypatch)
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    user = register(base, 'alpha')
    user.configure('extra', 'extra@example.test')
    raw = pdf()
    for account in ('primary', 'extra'):
        provider.account_dir = user.account(account)
        mail(provider, raw)
        run_sync(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                 reports_dir=user.reports, manifest_path=user.manifest, account=account, year=2026,
                 root=user.runtime, public_registry=user.registry, user=user.user,
                 identity_scope=user.identity_scope(account), full_report=True)
    inbox = user.receipts / 'manual/inbox'
    inbox.mkdir(parents=True)
    (inbox / 'same.pdf').write_bytes(raw)
    run_manual(user, 2026)
    assert combined_report.run_combined(user, 2026)['combined_donations'] == 1
    path = annual_report(user.reports, 'combined', 2026)
    with closing(load(path)) as wb:
        sources = [(row[0], row[1]) for row in wb[combined_report._PROVENANCE].iter_rows(
            min_row=2, max_col=2, values_only=True) if row[0] is not None]
        assert {name for _, name in sources} == {'primary', 'extra', 'manual'}
        assert len({key for key, _ in sources}) == 1
    record_exclusion(user, 2026, digest(raw), True, 'Synthetic operator decision')
    assert combined_report.run_combined(user, 2026)['combined_donations'] == 1
    stamp = read_run_state(user.runtime)['reports'][path.relative_to(user.reports).as_posix()]
    assert stamp['consumed_sources']['manual/2026/manual_receipts_2026.xlsx']['availability'] == 'excluded'
    before = path.read_bytes()
    combined_report.run_combined(user, 2026)
    assert path.read_bytes() == before


def test_section46_recheck_runs_with_no_new_mail(env, monkeypatch):
    from datetime import timedelta
    from src.section46_live import LiveSection46
    from src.sync_workbook import LIVE_HEADERS, donation_sheets, headers

    base, registry, provider, network = env
    user = register(base, 'alpha')
    provider.account_dir = user.account('primary')
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    clock = [datetime(2026, 11, 20, tzinfo=timezone.utc)]
    monkeypatch.setattr('src.sync.LiveSection46', lambda path, cache: LiveSection46(
        path, cache, clock=lambda: clock[0], transport=network, sleep=lambda _: None))
    network.side_effect = TimeoutError('Synthetic temporary service failure')
    mail(provider, document())
    args = dict(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                reports_dir=user.reports, manifest_path=user.manifest, account='primary',
                root=user.runtime, public_registry=user.registry, user=user.user,
                identity_scope=user.identity_scope('primary'))
    first = run_delta(**args, now=clock[0])
    assert first['published'] == 1 and first['pending_recheck'] == 1
    provider.fetch_emails.return_value = []
    network.side_effect = None
    clock[0] += timedelta(days=2)
    network.return_value = json.dumps({'Status': 200, 'Message': {
        'start_date': '2025-01-01', 'end_date': '2030-12-31', 'as_of_date': clock[0].date().isoformat()
    }}).encode()
    result = run_delta(**args, now=clock[0])
    assert result['published'] == 0 and result['pending_recheck'] == 0
    with closing(load(annual_report(user.reports, 'primary', 2026))) as wb:
        month = next(donation_sheets(wb))
        assert month.cell(2, headers(month)[LIVE_HEADERS[0]]).value == 'מאושר'


def test_ambiguous_new_source_cannot_displace_previously_consumed_contributor(env, monkeypatch):
    from src.receipt_metadata_extractor import ReceiptMetadata
    from src.sync_state import digest

    project, _, _, _ = env
    user = register(project, 'alpha')
    primary = []

    def synthetic(account, key, amount):
        path = user.receipts / account / f'{key}.pdf'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pdf(extra=key))
        meta = ReceiptMetadata(receipt_number='1234', registration_number='580000001',
                               receipt_date='22/03/2026', amount=amount)
        return combined_report.PublishedDonation(account, key, meta, '', set(),
                                                 frozenset({digest(path.read_bytes())}), (path,), False)

    manual = [synthetic('manual', 'manual-source', '100')]
    monkeypatch.setattr(combined_report, '_read', lambda _, account, year: (
        primary if account == 'primary' else manual, []))
    combined_report.run_combined(user, 2026)
    path = annual_report(user.reports, 'combined', 2026)
    old = path.read_bytes()
    primary.append(synthetic('primary', 'primary-source', '200'))
    assert combined_report.run_combined(user, 2026)['combined_pending'] == 1
    assert path.read_bytes() == old


@pytest.mark.parametrize('second, expected', [('123C.pdf', 1), ('0123C.pdf', 2)])
def test_oc_pair_full_then_delta(env, monkeypatch, second, expected):
    from src.delta_sync import managed_rows

    base, registry, provider, _ = env
    real_extractors(monkeypatch)
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    scope = register(base, 'alpha')
    provider.account_dir = scope.account('primary')
    args = dict(provider=provider, receipts_dir=scope.receipts, reports_dir=scope.reports,
                accounts_dir=scope.accounts, manifest_path=scope.manifest, account='primary',
                root=scope.runtime, user=scope.user, public_registry=scope.registry,
                identity_scope=scope.identity_scope('primary'))
    mail(provider, pdf(extra='Original PDF'), msg='one')
    provider.fetch_emails.return_value[0]['attachments'][0]['filename'] = '123O.pdf'
    run_sync(**args, year=2026, full_report=True)
    path = annual_report(scope.reports, 'primary', 2026)
    with closing(load(path)) as wb:
        _, rows = managed_rows(wb)
        original_id = next(iter(rows))
    mail(provider, pdf(extra='Copy PDF'), msg='two')
    provider.fetch_emails.return_value[0]['attachments'][0]['filename'] = second
    run_delta(**args, now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    with closing(load(path)) as wb:
        entries, rows = managed_rows(wb)
        assert original_id in rows
        assert len(rows) == expected
        assert len(entries[original_id]['documents']) == (2 if expected == 1 else 1)


def test_filename_only_date_stays_pending_while_verified_peer_publishes(env, monkeypatch):
    base, registry, provider, _ = env
    user = register(base, 'alpha')
    provider.account_dir = user.account('primary')
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    directory = user.receipts / 'primary/2026/01_January'
    directory.mkdir(parents=True)
    filename_only = directory / '15_01_26__receipt.pdf'
    filename_only.write_bytes(document('74901', '100', ''))
    original = directory / 'explicit.pdf'
    original.write_bytes(document('74901', '100', '15/01/2026'))
    provider.fetch_emails.return_value = []
    from src.sync_state import digest

    user.runtime.mkdir(parents=True)
    user.manifest.write_text(json.dumps([
        {'account': 'primary', 'message_id': name, 'saved_files': [str(path)]}
        for name, path in [('filename-only', filename_only), ('explicit', original)]
    ]))
    result = run_delta(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                       reports_dir=user.reports, manifest_path=user.manifest, account='primary',
                       root=user.runtime, public_registry=user.registry, user=user.user,
                       identity_scope=user.identity_scope('primary'),
                       now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    assert result['published'] == 1 and result['pending_date'] == 1
    entries = json.loads((user.runtime / 'delta-primary.json').read_bytes())['documents']
    assert entries[digest(filename_only.read_bytes())]['reason'] == 'unverified_donation_date'


def test_stale_queue_decision_cannot_revert_protected_catalog_override(env, monkeypatch):
    base, registry, provider, _ = env
    user = register(base, 'alpha')
    provider.account_dir = user.account('primary')
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    mail(provider, document())
    args = dict(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                reports_dir=user.reports, manifest_path=user.manifest, account='primary',
                root=user.runtime, public_registry=user.registry, user=user.user,
                identity_scope=user.identity_scope('primary'),
                now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    run_delta(**args)
    catalog_path = user.runtime / 'sync-primary.json'
    queue_path = user.runtime / 'delta-primary.json'
    for path, timestamp, amount in [(catalog_path, '2026-11-22T00:00:00+00:00', '100'),
                                    (queue_path, '2026-11-21T00:00:00+00:00', '77')]:
        raw = json.loads(path.read_bytes())
        item = next(iter(raw['documents'].values()))
        item['review_decision'] = {'action': 'correct-fields', 'reviewed_at': timestamp}
        item['donation_amount_override'] = amount
        path.write_text(json.dumps(raw))
    provider.fetch_emails.return_value = []
    run_delta(**args)
    retained = next(iter(json.loads(catalog_path.read_bytes())['documents'].values()))
    assert retained['donation_amount_override'] == '100'
    assert retained['review_decision']['reviewed_at'].startswith('2026-11-22')


def test_scoped_full_retains_unreadable_attachment_while_legacy_sync_keeps_retry_contract(env, monkeypatch):
    from src.sync import AttachmentDownloadRetry

    base, registry, provider, _ = env
    user = register(base, 'alpha')
    provider.account_dir = user.account('primary')
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    mail(provider, document(), msg='valid')
    valid = provider.fetch_emails.return_value[0]
    mail(provider, b'unreadable', msg='invalid')
    invalid = provider.fetch_emails.return_value[0]
    provider.fetch_emails.return_value = [valid, invalid]
    provider.download_attachment.side_effect = lambda key, _: document() if key == 'valid' else b'unreadable'
    args = dict(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                reports_dir=user.reports, manifest_path=user.manifest, account='primary', year=2026,
                root=user.runtime, public_registry=user.registry, user=user.user,
                identity_scope=user.identity_scope('primary'))
    result = run_sync(**args, full_report=True)
    assert result['attachment_pending'] == 1 and result['published'] == 1
    state = json.loads((user.runtime / 'delta-primary.json').read_bytes())
    assert state['messages']['invalid']['stage'] == 'discovered'
    mail(provider, document('74001'), msg='another', date='bad-arrival-date')
    with pytest.raises(AttachmentDownloadRetry):
        run_sync(**args)
