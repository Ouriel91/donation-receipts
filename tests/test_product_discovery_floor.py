"""Synthetic regressions for account-specific ProductDelta discovery floors."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import MagicMock

import openpyxl
import pytest

from src.product import run_product
from src.sync_state import SyncError
from src.user_scope import UserScope, annual_report
from tests.test_sync import document, env, mail, total


@pytest.fixture
def product_env(env, monkeypatch):
    base, registry, provider, _ = env
    monkeypatch.setenv('DONATION_RECEIPTS_PRIVATE_ROOT', str(base / 'runtime'))
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    scope = UserScope.open('example', project=base)
    scope.create()
    scope.configure('primary', 'primary@example.test')
    service = MagicMock()
    profile = service.users.return_value.getProfile.return_value.execute
    profile.return_value = {'emailAddress': 'primary@example.test'}
    listing = service.users.return_value.messages.return_value.list
    listing.return_value.execute.return_value = {'messages': []}
    monkeypatch.setattr('src.potential_receipts.get_gmail_credentials', lambda account_dir: None)
    monkeypatch.setattr('src.potential_receipts.build', lambda *args, **kwargs: service)

    def factory(account_dir, *, query):
        provider.account_dir = account_dir
        provider._query = query
        profile.return_value = {'emailAddress': f'{account_dir.name}@example.test'}
        return provider

    return scope, provider, factory


def test_annual_product_keeps_established_delta_discovery_in_2026(product_env):
    scope, provider, factory = product_env
    cutoff = datetime(2026, 12, 2, 10, tzinfo=timezone.utc)
    floor = '2026-01-01T00:00:00+02:00'
    mail(provider, document(), date='2026-11-10')
    run_product(scope, factory, now=cutoff, initial_floor=floor)
    state_path = scope.runtime / 'delta-primary.json'
    before = json.loads(state_path.read_bytes())
    current_report = annual_report(scope.reports, 'combined', 2026)
    current_publication = current_report.read_bytes()

    mail(provider, document('2002', '40', '03/02/2020'), msg='old-message', date='2020-11-10')
    next_run = cutoff + timedelta(days=1)
    run_product(scope, factory, year=2020, now=next_run)
    after_annual = json.loads(state_path.read_bytes())
    assert after_annual['discovery_floor'] == floor
    assert after_annual['checkpoint'] == before['checkpoint']
    assert after_annual['attachment_coverage'][1:] == before['attachment_coverage']
    assert len(after_annual['attachment_coverage']) == 2
    for key in before['documents']:
        assert after_annual['documents'][key] == before['documents'][key]
    historical_report = annual_report(scope.reports, 'combined', 2020)
    assert historical_report.is_file()

    plan = run_product(scope, factory, plan=True, now=next_run)
    entry = plan['accounts'][0]
    assert entry['floor'] == floor
    assert entry['primary']['checkpoint'] == cutoff.isoformat()
    assert entry['primary']['search_start'] == (cutoff - timedelta(days=2)).isoformat()
    assert entry['potential_arrival_years'] == [2026]
    assert plan['known_financial_years'] == [2020, 2026]

    mail(provider, document('3003', '75', '04/03/2020'), msg='late-message', date='2026-12-03')
    result = run_product(scope, factory, now=next_run)
    assert provider._query == entry['primary']['query']
    assert result['financial_years'] == [2020, 2026]
    assert 'account_1_potential_2026' in result['stages']
    assert not list(scope.runtime.glob('potential-primary-202[1-5].json'))
    assert current_report.read_bytes() == current_publication
    with closing(openpyxl.load_workbook(historical_report)) as workbook:
        assert total(workbook) == 115


def test_product_delta_floor_is_explicit_and_account_scoped(product_env):
    scope, provider, factory = product_env
    now = datetime(2026, 12, 13, 10, tzinfo=timezone.utc)
    primary_floor = '2026-01-01T00:00:00+02:00'
    second_floor = '2025-06-01T00:00:00+03:00'
    run_product(scope, factory, now=now, initial_floor=primary_floor)
    primary_state = scope.runtime / 'delta-primary.json'
    primary_before = primary_state.read_bytes()
    scope.configure('second', 'second@example.test')
    run_product(scope, factory, year=2020, account='second', now=now)
    second_state = scope.runtime / 'delta-second.json'
    second_before = json.loads(second_state.read_bytes())
    assert second_before['attachment_coverage']
    plan = run_product(scope, factory, now=now, plan=True)
    assert plan['discovery_floor_required'] == [2]
    with pytest.raises(SyncError) as exc:
        run_product(scope, factory, now=now, initial_floor=second_floor)
    assert exc.value.code == 'discovery_account_required'
    plan = run_product(scope, factory, now=now, plan=True, account='second', initial_floor=second_floor)
    assert plan['accounts'][0]['potential_arrival_years'] == [2025, 2026]
    assert json.loads(second_state.read_bytes()) == second_before
    run_product(scope, factory, now=now, account='second', initial_floor=second_floor)
    assert provider.account_dir.name == 'second'
    assert primary_state.read_bytes() == primary_before
    assert json.loads(second_state.read_bytes())['attachment_coverage'][0] == second_before['attachment_coverage'][0]
    routine = run_product(scope, factory, now=now, plan=True)
    assert routine['discovery_floor_required'] == []
    assert [entry['floor'] for entry in routine['accounts']] == [primary_floor, second_floor]


def test_explicit_product_delta_backfill_survives_interruption(product_env):
    scope, provider, factory = product_env
    cutoff = datetime(2026, 12, 2, 10, tzinfo=timezone.utc)
    floor = '2026-01-01T00:00:00+02:00'
    backfill = '2023-01-01T00:00:00+02:00'
    run_product(scope, factory, now=cutoff, initial_floor=floor)
    state_path = scope.runtime / 'delta-primary.json'
    before = json.loads(state_path.read_bytes())
    next_run = cutoff + timedelta(days=1)
    provider.fetch_emails.side_effect = TimeoutError
    assert run_product(scope, factory, now=next_run, initial_floor=backfill)['status'] == 'partial'
    assert json.loads(state_path.read_bytes()) == {**before, 'discovery_floor': backfill}
    plan = run_product(scope, factory, plan=True, now=next_run)['accounts'][0]
    assert plan['primary']['search_start'] == backfill
    provider.fetch_emails.side_effect = None
    run_product(scope, factory, now=next_run)
    assert provider._query == plan['primary']['query']
    assert json.loads(state_path.read_bytes())['checkpoint'] == next_run.isoformat()
