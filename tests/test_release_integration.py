from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.main import _run_product
from src.potential_receipts import run_discovery
from src.providers.gmail_provider import GmailProvider
from src.receipt_metadata_extractor import ReceiptMetadata


def test_product_preflights_every_account_before_running_full(tmp_path, monkeypatch):
    from tests.test_user_scope import register
    from src.user_scope import UserScope

    scope = register(tmp_path, 'synthetic')
    scope.configure('secondary', 'secondary@example.test')
    monkeypatch.setattr(UserScope, 'require_account', Mock(side_effect=[None, ValueError('invalid account')]))
    run = Mock()
    monkeypatch.setattr('src.product.run_annual_full', run)
    with pytest.raises(ValueError, match='invalid account'):
        _run_product(scope, 2026, None)
    run.assert_not_called()


def test_product_runs_full_and_potential_then_manual_and_combined(tmp_path, monkeypatch):
    from src import product
    from src.private_runtime import atomic_json, operational_lock
    from tests.test_user_scope import register

    scope = register(tmp_path, 'synthetic')
    calls, owners = [], []

    def record(name, user, owner):
        calls.append((name, user))
        owners.append(owner)
        with pytest.raises(OSError), operational_lock(scope.runtime):
            pass

    def full(selected, account, year, provider, *, now, lock_owner):
        record('full', selected.user, lock_owner)
        return {}

    def potential(accounts, reports, account, year, *, runtime, lock_owner, **kwargs):
        record('potential-receipts', reports.name, lock_owner)
        atomic_json(runtime / f'potential-{account}-{year}.json', {'checkpoint': None, 'pending': []})
        return 0

    def manual(selected, year, *, lock_owner, **kwargs):
        record('manual', selected.user, lock_owner)
        return {}

    def combined(selected, year, *, lock_owner):
        record('combined', selected.user, lock_owner)
        return {}

    for name, method in [('run_annual_full', full), ('run_discovery', potential),
                         ('run_manual', manual), ('run_combined', combined)]:
        monkeypatch.setattr(product, name, method)
    assert _run_product(scope, 2026, None)['status'] == 'success'
    assert calls == [(name, 'synthetic') for name in ('full', 'potential-receipts', 'manual', 'combined')]
    assert len(set(owners)) == 1


def test_full_discovery_rejects_mismatched_message_after_transient_retry(monkeypatch):
    provider = GmailProvider(Path('synthetic'))
    service = Mock()
    messages = service.users.return_value.messages.return_value
    messages.list.return_value.execute.return_value = {'messages': [{'id': 'expected'}]}
    messages.get.return_value.execute.side_effect = [
        TimeoutError(), {'id': 'different'}]
    monkeypatch.setattr(provider, '_service', lambda: service)
    monkeypatch.setattr('src.providers.gmail_provider.time.sleep', lambda _: None)
    with pytest.raises(ValueError, match='Gmail identity changed'):
        provider.fetch_emails()
    assert messages.get.return_value.execute.call_count == 2


def test_scoped_discovery_rejects_linked_mailbox_before_credentials(tmp_path, monkeypatch):
    accounts = tmp_path / 'accounts'
    folder = accounts / 'primary'
    folder.mkdir(parents=True)
    target = tmp_path / 'mailbox-fixture'
    target.write_text('synthetic@example.invalid', encoding='utf-8')
    try:
        (folder / 'mailbox.txt').symlink_to(target)
    except OSError:
        pytest.skip('symbolic links unavailable')
    credentials = Mock()
    monkeypatch.setattr('src.potential_receipts.get_gmail_credentials', credentials)
    with pytest.raises(ValueError, match='Link in operational path'):
        run_discovery(accounts, tmp_path / 'reports', 'primary', 2026, scoped=True)
    credentials.assert_not_called()


def test_phase5_scope_metadata_loads_without_inventing_proof():
    meta = ReceiptMetadata(receipt_series='fixture', receipt_terminal='terminal')
    assert (meta.receipt_series, meta.receipt_terminal) == ('fixture', 'terminal')
    assert not meta.receipt_scope_checked
