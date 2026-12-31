"""Scan planning through the dispatcher with synthetic local accounts."""
from types import SimpleNamespace

import pytest

from test_review_phase3 import scope
import web_ui


@pytest.fixture
def plan_scope(scope, monkeypatch):
    scope.configure('second', 'second@example.invalid')
    for account in ('box', 'second'):
        (scope.account(account) / 'token.json').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(web_ui, 'GmailProvider',
                        lambda account_dir, **kwargs: SimpleNamespace(account_dir=account_dir))
    monkeypatch.setattr(web_ui, 'ticket', None)
    return scope


@pytest.mark.parametrize('account', ['box', 'second', '*'])
def test_dispatch_full_plan(plan_scope, account):
    request = dict(mode='full', account=account, year=2025)
    expected, _ = web_ui.preview(request)
    result = web_ui.dispatch('plan', request)
    targets = ['box', 'second'] if account == '*' else [account]
    assert result['token'] == web_ui.ticket[0]
    assert web_ui.ticket[2] == expected
    assert expected['year'] == 2025 and expected['annual_targets'] == targets
    for target in targets:
        assert web_ui.mailbox_label(target) in result['text']
    assert not web_ui.gate.locked()
    assert not list(plan_scope.reports.rglob('*.xlsx'))


@pytest.mark.parametrize('account', ['box', 'second', '*'])
def test_dispatch_delta_plan(plan_scope, account):
    request = dict(mode='delta', account=account)
    expected, _ = web_ui.preview(request)
    result = web_ui.dispatch('plan', request)
    targets = ['box', 'second'] if account == '*' else [account]
    assert result['token'] == web_ui.ticket[0]
    assert web_ui.ticket[2] == expected
    assert expected['account'] == (None if account == '*' else account)
    assert [entry[0] for entry in expected['expected']] == targets
    for target in targets:
        assert web_ui.mailbox_label(target) in result['text']
    assert not web_ui.gate.locked()
    assert not list(plan_scope.runtime.glob('delta-*.json'))
