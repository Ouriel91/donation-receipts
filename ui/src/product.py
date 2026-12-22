"""Coordinate the existing financial and discovery workflows for one user."""
from datetime import datetime, timezone
import json
import re
from zoneinfo import ZoneInfo

from src.account_config import load_account_config
from src.combined_report import run_combined
from src.delta_sync import OVERLAP, coverage_intervals, plan_delta, read_state, run_delta
from src.manual_receipts import run_manual
from src.potential_receipts import run_discovery
from src.private_runtime import atomic_json, operational_lock, safe_path
from src.sync import run_annual_full
from src.sync_state import SyncError, digest, provider_retryable, read_run_state, stamp_running_progress, track_run
from src.user_scope import annual_report, identifier


def _accounts(scope, account=None):
    scope.require()
    accounts = [account] if account else sorted(
        identifier(path.name) for path in scope.accounts.iterdir()
        if not path.name.startswith('.') and path.is_dir())
    for source in accounts:
        scope.require_account(source)
    return accounts


def _known_years(scope, accounts):
    """Canonical financial publications and recovery records, excluding POTENTIAL."""
    years = set()
    for account in (*accounts, 'manual', 'combined'):
        base = safe_path(scope.reports / account)
        if base.is_dir():
            for folder in base.iterdir():
                if re.fullmatch(r'[0-9]{4}', folder.name) and 1900 <= int(folder.name) <= 9998:
                    year = int(folder.name)
                    if annual_report(scope.reports, account, year).is_file():
                        years.add(year)
    for name in read_run_state(scope.runtime)['reports']:
        match = re.fullmatch(r'combined/([0-9]{4})/donation_\1_combined\.xlsx', name)
        if match:
            years.add(int(match[1]))
    for path in scope.runtime.glob('combined-*-intent.json'):
        match = re.fullmatch(r'combined-([0-9]{4})-intent\.json', path.name)
        if match:
            years.add(int(match[1]))
    return sorted(year for year in years if 1900 <= year <= 9998)


def _potential_years(scope, account, floor, now, zone):
    current = now.astimezone(zone).year
    years = set(range(floor.astimezone(zone).year, current + 1))
    state_paths = {}
    for path in scope.runtime.glob(f'potential-{account}-*.json'):
        match = re.fullmatch(rf'potential-{re.escape(account)}-([0-9]{{4}})\.json', path.name)
        if match and 1900 <= int(match[1]) <= current:
            state_paths[int(match[1])] = safe_path(path)
    for year, path in state_paths.items():
        state = json.loads(path.read_bytes())
        if (state.get('version'), state.get('account'), state.get('year')) != (1, account, year):
            raise SyncError('invalid_potential_checkpoint', 'Invalid private POTENTIAL scope')
        workbook = safe_path(scope.reports / 'manual' / str(year) / f'potential_receipts_{year}.xlsx')
        key = workbook.relative_to(scope.reports).as_posix()
        stamp = read_run_state(scope.runtime)['reports'].get(key, {})
        recovery = (state.get('active') or state.get('pending') or not workbook.is_file()
                    or stamp.get('workbook_sha256') != digest(workbook.read_bytes()))
        if recovery:
            years.add(year)
        elif year < current and state.get('checkpoint'):
            end = datetime(year + 1, 1, 1, tzinfo=zone)
            start = datetime.fromisoformat(state['scope_floor']) if state.get('scope_floor') else datetime(year, 1, 1, tzinfo=zone)
            if datetime.fromisoformat(state['checkpoint']) == end and start <= max(floor, datetime(year, 1, 1, tzinfo=zone)):
                years.discard(year)
    return sorted(years)


def connected(folder):
    if not safe_path(folder/'token.json').is_file():
        return False
    display = safe_path(folder/'display.json')
    info = json.loads(display.read_bytes()) if display.exists() else {}
    # Older authorized installations can predate display metadata. A pending
    # or failed explicit verification is different from absent metadata.
    return 'verified' not in info or info['verified'] == safe_path(folder/'mailbox.txt').read_text('utf8').strip()


def connected_accounts(scope):
    return [a for a in _accounts(scope) if connected(scope.account(a))]


def first_start(state, now, zone):
    start = datetime(now.astimezone(zone).year, 1, 1, tzinfo=zone)
    # Only a prior Delta cursor can bridge New Year. Annual coverage alone
    # must never authorize searching an earlier year.
    active = state.get('discovery') or {}
    if active.get('workflow') == 'delta':
        start = min(start, datetime.fromisoformat(active['start']))
    if state.get('checkpoint'):
        cursor = datetime.fromisoformat(state['checkpoint'])
        if cursor.utcoffset() is None or cursor > now:
            raise SyncError('future_delta_checkpoint', 'Invalid previous checkpoint')
        for left, right in coverage_intervals(state):
            if left <= int(cursor.timestamp()) < right:
                cursor = max(datetime.fromtimestamp(left, timezone.utc), cursor.astimezone(timezone.utc)-OVERLAP)
                break
        start = min(start, cursor)
    return start


def _delta_plan(scope, accounts, now, initial_floor, *, account=None):
    entries = []
    requested = None
    if initial_floor is not None:
        if account is None and len(accounts) > 1:
            raise SyncError('discovery_account_required', 'Select --account when setting a discovery floor for a multi-account user')
        try:
            requested = datetime.fromisoformat(initial_floor)
            if requested.utcoffset() is None or requested > now or not 1900 <= requested.year <= 9998:
                raise ValueError
        except (TypeError, ValueError):
            raise SyncError('invalid_discovery_floor', 'Use an ISO 8601 timestamp with timezone at or before the run') from None
    if account is not None and account not in accounts:
        raise SyncError('invalid_account', 'Select a configured account')
    for source in accounts if account is None else [account]:
        config = load_account_config(scope.accounts, source)
        zone = ZoneInfo(config.operating_timezone if config else 'Asia/Jerusalem')
        path = safe_path(scope.runtime / f'delta-{source}.json')
        state = read_state(path, source)
        # Annual Full records completed intervals here too. Those intervals
        # can cover a search window, but they cannot authorize its floor.
        floor = state.get('discovery_floor')
        try:
            saved = datetime.fromisoformat(floor) if floor is not None else None
            if saved is not None and (saved.utcoffset() is None or saved > now):
                raise ValueError
        except (TypeError, ValueError):
            raise SyncError('invalid_discovery_floor', 'Restore the saved discovery floor') from None
        base = saved or first_start(state, now, zone)
        start = min(base, requested) if requested is not None else base
        if not 1900 <= start.astimezone(zone).year <= 9998:
            raise SyncError('invalid_discovery_floor', 'Select a supported discovery year')
        floor = start.isoformat()
        _, plan = plan_delta(path, source, now, zone.key, set(), initial_floor=floor, reports_dir=scope.reports)
        entries.append({'account_slot': len(entries) + 1, 'floor': floor, 'primary': plan,
                        'initializing': saved is None, 'extended': start < base,
                        'resuming': bool(state.get('discovery')),
                        'end': (state.get('discovery') or {}).get('boundary', now.isoformat()),
                        'potential_arrival_years': _potential_years(scope, source, start, now, zone)})
    return {'user': scope.user, 'account_count': len(entries), 'accounts': entries,
            'discovery_floor_required': [], 'known_financial_years': _known_years(scope, accounts),
            'manual_intake': 'inspect_on_execution', 'new_arrivals': 'unknown_without_discovery'}


def _controlled_error(exc):
    return exc.code if isinstance(exc, SyncError) else type(exc).__name__


def discovery_signature(scope, selected, inspected):
    return [(source, safe_path(scope.account(source)/'mailbox.txt').read_text('utf8').strip(),
             item['floor'], item['initializing'], item['extended'],
             item['end'] if item['resuming'] else None, item['primary']['checkpoint'],
             item['primary']['search_start'], item['primary']['operating_timezone'])
            for source, item in zip(selected, inspected['accounts'], strict=True)]


def run_product(scope, provider_factory, *, year=None, account=None, plan=False, initial_floor=None,
                now=None, expected=None, annual_targets=None, on_step=None, on_result=None, lock_owner=None,
                scheduled_accounts=None):
    from src.providers.gmail_auth import auth_code
    incremental = year is None
    workflow = 'product_delta' if incremental else 'product'
    run_scope = ([account] if account is not None else []) if incremental else [year, account]

    def prepare():
        connected = connected_accounts(scope)
        if not connected or (account is not None and account not in connected):
            raise SyncError('authentication_required', 'Connect the mailbox before discovery')
        selected = [account] if account is not None else connected
        inspected = _delta_plan(scope, connected, now, initial_floor, account=account)
        if scheduled_accounts is not None:
            ready = [(source, entry) for source, entry in zip(selected, inspected['accounts'], strict=True)
                     if not entry['initializing'] and not entry['extended']]
            selected = [source for source, _ in ready]
            if not selected or selected != scheduled_accounts:
                raise SyncError('stale_preview', 'Scheduled accounts changed')
            inspected['accounts'] = [entry for _, entry in ready]
            inspected['account_count'] = len(selected)
        # Bind the UI confirmation to mailbox identities, floors and discovery state.
        signature = discovery_signature(scope, selected, inspected)
        if expected is not None and signature != expected:
            raise SyncError('stale_preview', 'Refresh the discovery preview')
        return selected, inspected

    if plan:
        now = now or datetime.now(timezone.utc)
        _, inspected = prepare()
        return {**inspected, 'status': 'plan_only'}

    scope.require()
    with operational_lock(scope.runtime, owner=lock_owner) as owner:
        now = now or datetime.now(timezone.utc)
        all_accounts = _accounts(scope)
        if incremental:
            accounts, inspected = prepare()
            # Commit each authorized scope before the first provider call.
            # Never advance a discovery checkpoint until the engine completes it.
            for source, entry in zip(accounts, inspected['accounts'], strict=True):
                if entry['initializing'] or entry['extended']:
                    path = safe_path(scope.runtime / f'delta-{source}.json')
                    state = read_state(path, source)
                    state['discovery_floor'] = entry['floor']
                    atomic_json(path, state)
        elif annual_targets is not None:
            connected_now = connected_accounts(scope)
            accounts = [account] if account in connected_now else connected_now if account is None else []
            if not accounts or accounts != annual_targets:
                raise SyncError('stale_preview', 'Refresh the annual preview')
        else:
            accounts = _accounts(scope, account)
        coverage = []
        with track_run(scope.runtime, workflow, run_scope, coverage=coverage) as (stages, _):
            stages['steps'] = {}
            summary = {'user': scope.user, 'account_count': len(accounts), 'stages': stages['steps']}

            def persist():
                stamp_running_progress(scope.runtime, workflow, run_scope, stages, coverage)
                if on_result:
                    name = next(reversed(stages['steps']))
                    on_result(name, stages['steps'][name])

            def step(name, operation, *, reference=None, pending_keys=()):
                if on_step is not None:
                    on_step(name)
                stages['steps'][name] = {'status': 'running'}
                persist()
                try:
                    result = operation()
                except BaseException as exc:
                    retry = isinstance(exc, Exception) and (
                        provider_retryable(exc) or getattr(exc, 'code', None) == 'gmail_discovery_interrupted')
                    if name.startswith('account_') and auth_code(exc):
                        # One mailbox cannot confer permission to read another.
                        # Do not fetch its remaining queues or suppress partial status.
                        stages['partial'] = True
                        stages['steps'][name] = {'status':'failed', 'reason':auth_code(exc)}
                        persist()
                        return
                    if retry:
                        stages['partial'] = True
                    status = ('interrupted' if not isinstance(exc, Exception) else
                              'retryable' if retry else 'failed')
                    stages['steps'][name] = {'status': status, 'reason': _controlled_error(exc)}
                    persist()
                    if retry:
                        return
                    if not isinstance(exc, Exception):
                        raise
                    summary['status'] = 'failed'
                    summary['reason'] = _controlled_error(exc)
                    raise ProductFailure(summary) from exc
                years_changed = sorted(int(k[-4:]) for k in result if re.fullmatch(r'changed_year_[0-9]{4}', k))
                if years_changed:
                    result = {k:v for k,v in result.items() if not k.startswith('changed_year_')}
                    result['changed_years'] = years_changed
                if reference and reference not in coverage:
                    coverage.append(reference)
                count = sum(result.get(key, 0) for key in pending_keys)
                stages['pending'] = stages.get('pending', 0) + count
                partial = bool(result.get('combined_pending') or result.get('retryable_messages'))
                if partial:
                    stages['partial'] = True
                stages['steps'][name] = {'status': 'partial' if partial else
                                         'success_with_pending' if count else 'success', **result}
                persist()

            for index, source in enumerate(accounts, 1):
                prefix = f'account_{index}'
                if incremental:
                    entry = inspected['accounts'][index - 1]
                    floor = entry['floor']
                    def primary():
                        result = run_delta(provider=provider_factory(scope.accounts / source, query='has:attachment'),
                                           receipts_dir=scope.receipts, reports_dir=scope.reports,
                                           accounts_dir=scope.accounts, manifest_path=scope.manifest,
                                           account=source, root=scope.runtime, public_registry=scope.registry,
                                           identity_scope=scope.identity_scope(source), user=scope.user, now=now,
                                           initial_floor=floor, lock_owner=owner)
                        return {**result, 'checkpoint_before': entry['primary']['checkpoint']}
                    arrival_years = entry['potential_arrival_years']
                    potential_floor = datetime.fromisoformat(floor)
                else:
                    def primary():
                        return run_annual_full(scope, source, year, provider_factory, now=now, lock_owner=owner)
                    arrival_years, potential_floor = [year], None
                step(f'{prefix}_primary', primary, reference=f'delta-{source}.json',
                     pending_keys=('pending_date', 'pending_document', 'pending_year', 'attachment_pending',
                                   'pending_messages', 'pending_review', 'legacy_publication_pending'))
                if stages['steps'][f'{prefix}_primary'].get('reason') in ('authentication_required','mailbox_mismatch'):
                    continue
                for arrival in arrival_years:
                    def potential():
                        metrics = {'messages_checked': 0}
                        added = run_discovery(scope.accounts, scope.reports, source, arrival,
                                              delta=incremental, scoped=True, runtime=scope.runtime,
                                              now=now, lock_owner=owner, initial_floor=potential_floor, metrics=metrics)
                        path = safe_path(scope.runtime / f'potential-{source}-{arrival}.json')
                        state = json.loads(path.read_bytes())
                        return {**metrics, 'added': added, 'checkpoint': state['checkpoint'], 'pending': len(state['pending'])}
                    step(f'{prefix}_potential_{arrival}', potential, pending_keys=('pending','open_candidates'),
                         reference=f'potential-{source}-{arrival}.json')
                    if stages['steps'][f'{prefix}_potential_{arrival}'].get('reason') in ('authentication_required','mailbox_mismatch'):
                        break
            step('manual', lambda: run_manual(scope, None if incremental else year,
                                              all_affected=incremental, lock_owner=owner),
                 pending_keys=('manual_review',))
            years = _known_years(scope, all_accounts) if incremental else [year]
            summary['financial_years'] = years
            for tax_year in years:
                def combined():
                    path = annual_report(scope.reports, 'combined', tax_year)
                    before = digest(path.read_bytes()) if path.is_file() else None
                    intent_path = safe_path(scope.runtime / f'combined-{tax_year}-intent.json')
                    intended = json.loads(intent_path.read_bytes())['report'] if intent_path.is_file() else {}
                    recorded = read_run_state(scope.runtime)['reports'].get(path.relative_to(scope.reports).as_posix(), {})
                    recovering = (before is not None and intended.get('workbook_sha256') == before
                                  and any(recorded.get(key) != intended.get(key)
                                          for key in ('workbook_sha256', 'consumed_sources')))
                    result = run_combined(scope, tax_year, lock_owner=owner)
                    after = digest(path.read_bytes()) if path.is_file() else None
                    return {**result, 'publication_recovered': bool(recovering),
                            'reports_checked': int('combined_donations' in result),
                            'reports_updated': int(after != before),
                            'unchanged_reports': int('combined_donations' in result and after is not None and after == before)}
                step(f'combined_{tax_year}', combined, pending_keys=('combined_pending','combined_review'))
            steps = stages['steps']
            changed_years = {int(name[-4:]) for name, info in steps.items()
                             if name.startswith('combined_') and info.get('reports_updated')}
            for info in steps.values():
                changed_years.update(info.get('changed_years', []))
            summary['affected_years'] = sorted(changed_years)
            summary['unchanged_reports'] = sum(info.get('unchanged_reports', 0) for info in steps.values())
            summary['status'] = ('partial' if stages.get('partial') else
                                 'success_with_pending' if stages.get('pending') else 'success')
            return summary


class ProductFailure(Exception):
    def __init__(self, summary):
        super().__init__(summary['reason'])
        self.summary = summary


def run_scheduled_product(user, private_root, public_registry_root):
    """Capture the ordinary ProductDelta CLI in the selected user's runtime."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    from uuid import uuid4

    from src.private_runtime import operational_root
    from src.user_scope import UserScope

    scope = UserScope.open(user)
    scope.require()
    from src.installation import APP
    roots = tuple(Path(root) for root in (private_root, public_registry_root))
    if roots != (scope.runtime.parents[1], scope.registry.parent):
        raise ValueError('Scheduled paths differ from this installation')
    if not all(root.is_absolute() and not root.drive.startswith(('\\\\?\\', '\\\\.\\')) for root in roots):
        raise ValueError('Scheduled runtime and registry paths must be absolute')
    private_root = operational_root(private_root)
    public_registry_root = operational_root(public_registry_root)
    logs = safe_path(private_root / 'users' / scope.user / 'logs')
    logs.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid4().hex
    env = {**os.environ, 'DONATION_RECEIPTS_PRIVATE_ROOT': str(private_root),
           'DONATION_RECEIPTS_REGISTRY_ROOT': str(public_registry_root)}
    env.pop('DONATION_RECEIPTS_PREVIOUS_ROOT',None)
    def private_log(suffix):
        path = logs / f'product-delta-{stamp}.{suffix}.log'
        return open(path, 'xb', opener=lambda name, flags: os.open(name, flags, 0o600))

    with private_log('stdout') as stdout, private_log('stderr') as stderr:
        command = [sys.executable, '-u', '-B', '-m', 'src.main', '--mode', 'product-delta', '--user', scope.user]
        return subprocess.run(command, cwd=APP, env=env, stdout=stdout, stderr=stderr).returncode


if __name__ == '__main__':
    from base64 import b64decode
    import sys

    if len(sys.argv) != 4:
        sys.exit('Expected the selected user, private runtime root and registry root.')
    try:
        private_root, public_registry_root = (b64decode(root, validate=True).decode('utf-8') for root in sys.argv[2:])
        result = run_scheduled_product(sys.argv[1], private_root, public_registry_root)
    except (ValueError, OSError) as exc:
        sys.exit(f'Scheduled ProductDelta setup failed ({type(exc).__name__})')
    sys.exit(result)
