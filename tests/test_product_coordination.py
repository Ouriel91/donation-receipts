"""End-to-end synthetic coverage for coordinated Product execution."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from src import combined_report, main, potential_receipts, product
from src.private_runtime import operational_lock
from src.sync_state import SyncError, read_run_state
from src.sync_workbook import load
from src.user_scope import UserScope, annual_report
from tests.test_manual_combined import pdf, real_extractors
from tests.test_potential_receipts import request
from tests.test_sync import env, total
from tests.test_user_scope import register


def dt(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def financial(scope):
    return {p.relative_to(scope.reports).as_posix(): p.read_bytes() for p in scope.reports.rglob('*.xlsx')
            if not p.name.startswith('potential_receipts_')}


@pytest.fixture
def setup_product(env, monkeypatch):
    base, registry, _, _ = env
    real_extractors(monkeypatch)
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    mailboxes = {}

    def provider_factory(path, *, query):
        provider = Mock()
        provider.account_dir = path
        provider._query = query

        def fetch():
            terms = dict(term.split(':', 1) for term in provider._query.split())
            return [{'message_id': key, 'subject': 'Donation receipt', 'body': 'Thank you for your donation',
                     'date': arrival.date().isoformat(), 'attachments': [
                        {'filename': 'receipt.pdf', 'attachment_id': key}]} for key, (arrival, _) in
                    mailboxes.get(path, {}).items()
                    if int(terms['after']) < int(arrival.timestamp()) < int(terms['before'])]

        provider.fetch_emails.side_effect = fetch
        provider.download_attachment.side_effect = lambda key, _: mailboxes[path][key][1]
        return provider

    def fake_potential(_, __, *, credentials):
        client = Mock()
        address = (credentials / 'mailbox.txt').read_text().strip()
        client.users.return_value.getProfile.return_value = request({'emailAddress': address})
        client.users.return_value.messages.return_value.list.return_value = request({})
        return client

    monkeypatch.setattr(potential_receipts, 'build', fake_potential)
    monkeypatch.setattr(potential_receipts, 'get_gmail_credentials', lambda path: path)
    return base, provider_factory, mailboxes


def test_plan_requires_floor_and_does_not_create_state(setup_product):
    base, _, _ = setup_product
    scope = register(base, 'first')
    provider = Mock(side_effect=AssertionError('Provider called'))
    before = {p.relative_to(base): p.read_bytes() for p in base.rglob('*') if p.is_file()}
    proposed = product.run_product(scope, provider, now=dt('2026-01-03'), plan=True)
    assert proposed['status'] == 'plan_only' and proposed['discovery_floor_required'] == [1]
    plan = product.run_product(scope, provider, now=dt('2026-01-03'), plan=True,
                               initial_floor='2025-12-28T00:00:00+00:00')
    assert plan['accounts'][0]['potential_arrival_years'] == [2025, 2026]
    assert {p.relative_to(base): p.read_bytes() for p in base.rglob('*') if p.is_file()} == before
    with pytest.raises(SyncError, match='Supply --discovery-floor'):
        product.run_product(scope, provider, now=dt('2026-01-03'))
    provider.assert_not_called()
    assert not scope.runtime.exists()


@pytest.mark.parametrize('finish', ['2026-01-02', '2026-04-15'])
def test_annual_then_delta_multiyear_cross_source_and_no_change(setup_product, finish):
    base, factory, mailboxes = setup_product
    first = register(base, 'first')
    first.configure('second', 'second@example.test')
    other = register(base, 'other')
    december = pdf(number='75001', amount=103, date='30/12/2025')
    january = pdf(number='75002', amount=204, date='01/01/2026')
    history = pdf(number='75003', amount=305, date='31/12/2024')
    undated = pdf(number='75004', amount=406, date='')
    primary = mailboxes[first.account('primary')] = {'dec': (dt('2025-12-31T08:00:00'), december)}
    secondary = mailboxes[first.account('second')] = {}
    annual = product.run_product(first, factory, year=2025, now=dt('2025-12-31T10:00:00'))
    assert annual['status'] == 'success' and annual['financial_years'] == [2025]
    for account in ('primary', 'second'):
        product.run_product(first, factory, now=dt('2026-01-01'), account=account,
                            initial_floor='2025-12-01T00:00:00+00:00')
    other_before = financial(other)
    primary.update(jan=(dt('2026-01-01T09:00:00'), january),
                   historical=(dt('2026-01-01T10:00:00'), history),
                   undated=(dt('2026-01-01T11:00:00'), undated))
    secondary['same'] = (dt('2026-01-01T12:00:00'), january)
    inbox = first.receipts / 'manual/inbox'
    (inbox / 'repeated.pdf').write_bytes(january)
    summary = product.run_product(first, factory, now=dt(finish))
    assert summary['status'] == 'success_with_pending'
    assert summary['account_count'] == 2
    assert summary['financial_years'] == [2024, 2025, 2026]
    for year, expected in [(2024, 305), (2025, 103), (2026, 204)]:
        with closing(load(annual_report(first.reports, 'combined', year))) as workbook:
            assert total(workbook) == expected
    assert financial(other) == other_before
    assert not other.runtime.exists()
    before = financial(first)
    (inbox / 'renamed.pdf').write_bytes(january)
    again = product.run_product(first, factory, now=dt(finish))
    assert again['stages']['manual']['manual_duplicates'] == 1
    # A newly discovered renamed duplicate adds a durable MANUAL review entry.
    stable = financial(first)
    product.run_product(first, factory, now=dt(finish))
    assert financial(first) == stable
    assert before['combined/2026/donation_2026_combined.xlsx'] == stable['combined/2026/donation_2026_combined.xlsx']

    mailboxes[other.account('primary')] = {'same': (dt('2026-01-01T12:00:00'), january)}
    other_run = product.run_product(other, factory, now=dt(finish),
                                    initial_floor='2025-12-31T00:00:00+00:00')
    assert other_run['status'] == 'success'
    with closing(load(annual_report(other.reports, 'combined', 2026))) as workbook:
        assert total(workbook) == 204
    assert financial(first) == stable


def test_recovery_from_stage_failure_and_combined_interrupt(setup_product, monkeypatch):
    base, factory, mailboxes = setup_product
    scope = register(base, 'first')
    raw = pdf()
    mailboxes[scope.account('primary')] = {'one': (dt('2026-04-01'), raw)}
    options = dict(now=dt('2026-04-02'), initial_floor='2026-03-01T00:00:00+00:00')
    with monkeypatch.context() as failed:
        failed.setattr(product, 'run_manual', Mock(side_effect=OSError('synthetic')))
        with pytest.raises(product.ProductFailure) as failure:
            product.run_product(scope, factory, **options)
    assert failure.value.summary['stages']['account_1_primary']['published'] == 1
    state = read_run_state(scope.runtime)['runs']['["product_delta",[]]']
    assert state['outcome'] == 'integrity_failure' and 'last_success' not in state
    assert state['stages']['steps']['manual']['status'] == 'failed'

    replace = combined_report.replace_verified
    def interrupt(*args, **kwargs):
        replace(*args, **kwargs)
        raise KeyboardInterrupt

    with monkeypatch.context() as interrupted:
        interrupted.setattr(combined_report, 'replace_verified', interrupt)
        with pytest.raises(KeyboardInterrupt):
            product.run_product(scope, factory, **options)
    state = read_run_state(scope.runtime)['runs']['["product_delta",[]]']
    assert state['outcome'] == 'interrupted' and 'last_success' not in state
    assert state['stages']['steps']['combined_2026']['status'] == 'interrupted'
    before = financial(scope)
    recovered = product.run_product(scope, factory, **options)
    assert recovered['status'] == 'success'
    assert recovered['stages']['combined_2026']['publication_recovered']
    assert recovered['stages']['account_1_primary']['published'] == 0
    assert financial(scope) == before
    last_success = read_run_state(scope.runtime)['runs']['["product_delta",[]]']['last_success']
    source = next(scope.receipts.rglob('*.pdf'))
    source.unlink()
    # Existing standalone source absence is detected by shared COMBINED.
    # Simulate only a provider interruption so the protected output is checked.
    with monkeypatch.context() as unavailable:
        unavailable.setattr(product, 'run_delta', Mock(side_effect=TimeoutError()))
        partial = product.run_product(scope, factory, **options)
    assert partial['status'] == 'partial'
    assert partial['stages']['combined_2026']['combined_pending'] == 1
    assert financial(scope) == before
    assert read_run_state(scope.runtime)['runs']['["product_delta",[]]']['last_success'] == last_success


def test_native_process_same_user_lock_and_other_user_completion(tmp_path):
    first = UserScope.open('first', tmp_path)
    second = UserScope.open('second', tmp_path)
    for scope in (first, second):
        scope.create()
    program = ('import sys; from src.private_runtime import operational_lock\n'
               'with operational_lock(sys.argv[1]):\n'
               ' print("held", flush=True); sys.stdin.readline()\n')
    with subprocess.Popen([sys.executable, '-B', '-c', program, str(first.runtime)],
                          cwd=Path(__file__).resolve().parents[1], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as held:
        try:
            assert held.stdout.readline() == 'held\n'
            with pytest.raises(OSError):
                product.run_product(first, Mock(), now=dt('2026-01-03'))
            assert product.run_product(second, Mock(), now=dt('2026-01-03'))['status'] == 'success'
        finally:
            held.communicate('\n', timeout=10)
    with operational_lock(first.runtime):
        pass


def test_cli_requires_explicit_user_and_rejects_delta_year(tmp_path, monkeypatch, capsys):
    scope = UserScope.open('sample', tmp_path)
    scope.create()
    monkeypatch.setattr(main.UserScope, 'open', lambda _: scope)
    for args in ([], ['--user', 'sample', '--year', '2026']):
        monkeypatch.setattr('sys.argv', ['receipts', '--mode', 'product-delta', *args])
        with pytest.raises(SystemExit) as error:
            main.main()
        assert error.value.code == 2
    monkeypatch.setattr('sys.argv', ['receipts', '--mode', 'product-delta', '--user', 'sample', '--plan'])
    main.main()
    assert json.loads(capsys.readouterr().out)['status'] == 'plan_only'
    assert not scope.runtime.exists()


def test_floor_for_new_account_does_not_skip_established_account_gap(setup_product):
    base, factory, _ = setup_product
    user = register(base, 'first')
    product.run_product(user, factory, now=dt('2025-12-24T23:59:59'),
                        initial_floor='2025-12-01T00:00:00+00:00')
    user.configure('second', 'second@example.test')
    now = dt('2026-01-10')
    floor = '2026-01-02T00:00:00+00:00'
    result = product.run_product(user, factory, plan=True, now=now,
                                 account='second', initial_floor=floor)
    assert result['accounts'][0]['primary']['search_start'] == floor
    assert not (user.runtime / 'delta-second.json').exists()

    product.run_product(user, factory, now=now, account='second', initial_floor=floor)
    first, added = product.run_product(user, factory, plan=True, now=now)['accounts']
    assert first['primary']['search_start'].startswith('2025-12-22')
    assert added['floor'] == floor


def test_windows_candidate_manifest_and_preparation_contract():
    from hashlib import sha256

    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / 'production-source-manifest.json').read_bytes())
    assert 'src/product.py' in manifest
    assert 'scripts/Register-DonationReceiptsDelta.ps1' in manifest
    assert all(sha256((root / path).read_bytes()).hexdigest() == expected for path, expected in manifest.items())
    launch = (root / 'scripts/Run-DonationReceipts.ps1').read_text()
    assert "ProductDelta     {\n        $cli += @('--mode', 'product-delta')" in launch
    assert "if ($PSBoundParameters.ContainsKey('Account')) { $cli += @('--account', $Account) }" in launch
    assert 'Product requires an explicit -Year' in launch
    assert 'exit $LASTEXITCODE' in launch
    prepare = (root / 'scripts/Register-DonationReceiptsDelta.ps1').read_text()
    assert '-User $User -Action ProductDelta' in prepare
    assert 'IgnoreNew -StartWhenAvailable' in prepare
    assert ('if ($ProductDelta) {\n    $batterySettings.AllowStartIfOnBatteries = $true\n'
            '    $batterySettings.DontStopIfGoingOnBatteries = $true\n}') in prepare
    assert '-StartWhenAvailable @batterySettings' in prepare
    assert '-LogonType Interactive -RunLevel Limited' in prepare and '-WakeToRun' not in prepare
    assert '-ScheduledPrivateRoot $privateArgument -ScheduledRegistryRoot $registryArgument' in prepare
    assert '[pscustomobject]@{ TaskName = $name; Definition = $definition }\n    return' in prepare
    assert prepare.index('Definition = $definition') < prepare.index('Register-ScheduledTask -TaskName')


def test_annual_potential_widens_prior_incremental_bound(setup_product, monkeypatch):
    from zoneinfo import ZoneInfo

    base, factory, _ = setup_product
    user = register(base, 'first')
    build = potential_receipts.build
    queries = []

    def capture(*args, **kwargs):
        client = build(*args, **kwargs)

        def listing(**options):
            queries.append(options['q'])
            return request({})

        client.users.return_value.messages.return_value.list.side_effect = listing
        return client

    monkeypatch.setattr(potential_receipts, 'build', capture)
    product.run_product(user, factory, now=dt('2026-04-04'),
                        initial_floor='2026-04-01T00:00:00+00:00')
    assert f'after:{int(dt("2026-04-01").timestamp()) - 1}' in queries[-1]
    product.run_product(user, factory, year=2026, now=dt('2026-04-05'))
    start = datetime(2026, 1, 1, tzinfo=ZoneInfo('Asia/Jerusalem'))
    assert f'after:{int(start.timestamp()) - 1}' in queries[-1]


def test_yearless_manual_avoids_empty_year_but_explicit_year_remains_supported(setup_product):
    from src.manual_receipts import run_manual

    base, _, _ = setup_product
    user = register(base, 'first')
    assert run_manual(user, all_affected=True)['affected_years'] == []
    path = annual_report(user.reports, 'manual', 2026)
    assert not path.exists()
    assert run_manual(user, 2026, all_affected=True)['affected_years'] == [2026]
    assert path.is_file()


def test_git_guard_accepts_only_pinned_lock_source():
    from src.private_git_guard import check_blob

    raw = (Path(__file__).resolve().parents[1] / 'src/private_runtime.py').read_bytes()
    assert check_blob('src/private_runtime.py', raw) is None
    assert check_blob('src/private_runtime.py', raw + b'\n# different exact bytes\n') == 'operational_python_literal'
    assert check_blob('runtime/private_runtime.py', raw) == 'private_path_or_mode'


@pytest.mark.parametrize('exit_code', [0, 1, 2, 130])
def test_scheduled_product_uses_selected_roots_logs_and_exit_status(tmp_path, monkeypatch, exit_code):
    scope = register(tmp_path / 'project', 'first')
    register(scope.project, 'other')
    monkeypatch.setattr(UserScope, 'open', classmethod(
        lambda cls, name: cls(name.lower(), scope.project)))
    monkeypatch.setenv('DONATION_RECEIPTS_PRIVATE_ROOT', str(tmp_path / 'unintended'))
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(tmp_path / 'other-registry'))
    private = tmp_path / 'private runtime'
    registry = tmp_path / 'public registry'

    def run(command, *, cwd, env, stdout, stderr):
        assert command == [sys.executable, '-u', '-B', '-m', 'src.main',
                           '--mode', 'product-delta', '--user', 'first']
        assert cwd == scope.project
        assert env['DONATION_RECEIPTS_PRIVATE_ROOT'] == str(private)
        assert env['DONATION_RECEIPTS_REGISTRY_ROOT'] == str(registry)
        stdout.write(b'product output')
        stderr.write(b'product diagnostic')
        return Mock(returncode=exit_code)

    monkeypatch.setattr(subprocess, 'run', run)
    for _ in range(2):
        assert product.run_scheduled_product('FIRST', private, registry) == exit_code
    logs = private / 'users' / 'first' / 'logs'
    stdout = sorted(logs.glob('product-delta-*.stdout.log'))
    stderr = sorted(logs.glob('product-delta-*.stderr.log'))
    assert len(stdout) == len(stderr) == 2
    assert [item.name.removesuffix('.stdout.log') for item in stdout] == [
        item.name.removesuffix('.stderr.log') for item in stderr]
    assert {item.read_bytes() for item in stdout} == {b'product output'}
    assert {item.read_bytes() for item in stderr} == {b'product diagnostic'}
    assert not (private / 'users' / 'other').exists()
    assert not (tmp_path / 'unintended').exists()
    with pytest.raises(ValueError, match='must be absolute'):
        product.run_scheduled_product('FIRST', Path('relative'), registry)
