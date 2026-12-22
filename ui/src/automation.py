"""Daily Windows task, bound to the current installation and household."""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from src import installation, registry_sync
from src.private_runtime import atomic_json, file_lock, operational_lock, safe_path
from src.product import _accounts, connected_accounts, run_product, ProductFailure
from src.providers.gmail_provider import GmailProvider
from src.sync_state import SyncError
from src.user_scope import UserScope


def binding(scope):
    paths = [installation.PROFILE, installation.APP, scope.project, scope.runtime, scope.registry]
    return hashlib.sha256(json.dumps([os.path.normcase(str(p.resolve())) for p in paths]).encode()).hexdigest()


def task(scope, action='status', at='09:00', *, worker=False):
    if action not in ('status', 'enable', 'disable') or not isinstance(at, str) or not re.fullmatch(
            r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', at):
        raise ValueError('Invalid schedule')
    if scope.project != installation.require_root() or scope.user != 'local':
        raise SyncError('schedule_binding', 'Workspace changed')
    system = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    script = safe_path(installation.APP/'daily.ps1').read_text(encoding='utf8')
    env = dict(os.environ, DR_ACTION=action, DR_AT=at, DR_BIND=binding(scope),
               DR_PYTHON=str(installation.APP/'.venv/Scripts/pythonw.exe'),
               DR_APP=str(installation.APP), DR_NAME='DonationReceipts-UI-'+binding(scope)[:24])
    result = subprocess.run([system, '-NoProfile', '-NonInteractive', '-Command', script],
                            capture_output=True, env=env, timeout=35, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise SyncError('schedule_error', 'Windows task unavailable')
    status = json.loads(result.stdout)
    if worker:
        return status
    status.update(taskName=env['DR_NAME'] if status['exists'] else None,
                  executable=env['DR_PYTHON'] if status['exists'] else None,
                  app=str(installation.APP), workspace=str(scope.project), runtime=str(scope.runtime),
                  registry=str(scope.registry.parent), receipts=str(scope.receipts),
                  reports=str(scope.reports), exports=str(scope.exports),
                  accounts=[])
    try:
        status['accounts'] = connected_accounts(scope)
    except (SyncError, OSError, ValueError, TypeError, KeyError, AttributeError):
        status['accountError'] = True
    decorate(scope, status, datetime.now(), editing=action != 'status')
    return status


def stamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def history(scope):
    path = safe_path(scope.runtime/'automatic-delta.json')
    if not path.is_file():
        return {}
    previous = json.loads(path.read_bytes())
    if not isinstance(previous, dict) or previous.get('status') not in OUTCOMES:
        raise ValueError('Invalid run record')
    datetime.fromisoformat(previous['start'])
    if previous.get('binding', binding(scope)) != binding(scope):
        raise ValueError('Different installation')
    return previous


def due(status, previous, now):
    """Latest local wall-clock slot only. Delta bridges all earlier gaps."""
    hour, minute = map(int, status['time'].split(':'))
    today = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    slot = today if now >= today else today - timedelta(days=1)
    if status.get('boundary') and slot.date().isoformat() < status['boundary']:
        return None
    if previous:
        last = datetime.fromisoformat(previous['start']).astimezone().replace(tzinfo=None)
        if last >= slot:
            recoverable = previous.get('status') == 'running' or previous.get('retry') is True
            if not recoverable or previous.get('attempt', 1) >= 2:
                return None
            return slot.isoformat(), 2
    return slot.isoformat(), 1


OUTCOMES = {'success','success_with_pending','partial','failed','running','retryable',
            'interrupted','preview_required','authentication_required','busy','not_due','unavailable'}
METRICS = {'messages_checked','new_messages','published','receipts_corrected',
           'receipts_reused','merged_copies','manual_duplicates','manual_ingested','manual_review',
           'added','pending','open_candidates','pending_messages','pending_review','pending_date',
           'pending_document','pending_year','combined_review','combined_pending','combined_donations',
           'combined_copies','reports_checked','reports_updated','unchanged_reports','seconds'}


def stage_info(name, info, targets):
    item = dict(name=name, status=info['status'] if info.get('status') in OUTCOMES else 'failed')
    slot = re.fullmatch(r'account_([1-9][0-9]*)_(primary|potential_[0-9]{4})', name)
    if slot and int(slot[1]) <= len(targets):
        item['account'] = targets[int(slot[1])-1]
    item.update({k:v for k,v in info.items() if k in METRICS and type(v) is int and v >= 0})
    if info.get('reason') in ('authentication_required','mailbox_mismatch','gmail_discovery_interrupted'):
        item['reason'] = info['reason']
    if info.get('changed_years'):
        item['changed_years'] = [y for y in info['changed_years'] if type(y) is int and 1900 <= y <= 9998]
    if name.startswith('combined_') and item.get('reports_updated'):
        item['changed_years'] = [int(name[-4:])]
    return item


def public_run(previous, accounts):
    start = datetime.fromisoformat(previous['start'])
    run = dict(start=start.isoformat(), status=previous['status'] if previous['status'] in OUTCOMES else 'failed',
               problems={k:v for k,v in previous.get('problems',{}).items()
                         if k in accounts and v in ('authentication_required','mailbox_mismatch','preview_required')}, stages=[])
    if previous.get('slot'):
        run['slot'] = datetime.fromisoformat(previous['slot']).isoformat()
    if previous.get('finished'):
        run['seconds'] = max(0, int((datetime.fromisoformat(previous['finished'])-start).total_seconds()))
    for entry in previous.get('stages', []):
        name = entry['name']
        if not re.fullmatch(r'account_[1-9][0-9]*_(primary|potential_[0-9]{4})|manual|registry|combined_[0-9]{4}', name):
            continue
        item = stage_info(name, entry, [])
        if entry.get('account') in accounts:
            item['account'] = entry['account']
        if entry.get('started'):
            item['started'] = datetime.fromisoformat(entry['started']).isoformat()
        run['stages'].append(item)
    return run


def active(scope):
    """A stale running record alone must never disable UI writes."""
    path = safe_path(scope.runtime/'.automatic.lock')
    if path.exists():
        try:
            with file_lock(path):
                pass
        except BlockingIOError:
            return True
    return False


def decorate(scope, status, now, *, editing=False):
    try:
        previous = history(scope)
        status['lastCheck'] = status.get('last')
        status['checking'] = status['running']
        status['running'] = False
        status['last'] = None
        if previous:
            run = public_run(previous, _accounts(scope))
            if run['status'] == 'running':
                # Schedule edits already own the automatic lock, so no worker can be active.
                status['running'] = not editing and active(scope)
                if not status['running']:
                    run['status'] = 'interrupted'
            status['run'] = run
            status['last'] = datetime.fromisoformat(run['start']).astimezone().strftime('%d/%m/%Y %H:%M')
        if status['enabled']:
            request = due(status, previous, now)
            status['missed'] = bool(request and request[1] == 1)
            status['recovering'] = bool(request and request[1] == 2 and not status['running'])
            today = datetime.combine(now.date(), datetime.strptime(status['time'], '%H:%M').time())
            status['next'] = (today if today > now else today+timedelta(days=1)).strftime('%d/%m/%Y %H:%M')
    except (AttributeError, SyncError, OSError, KeyError, TypeError, ValueError, OverflowError):
        status['historyError'] = True


def execute(scope, *, slot=None, attempt=1, owner=None):
    record = safe_path(scope.runtime/'automatic-delta.json')
    result = dict(start=stamp(), binding=binding(scope), slot=slot, attempt=attempt,
                  status='running', problems={}, stages=[])
    acquired = False
    try:
        with operational_lock(scope.runtime, owner=owner) as owner:
            acquired = True
            registry = dict(name='registry', started=stamp(), status='running')
            result['stages'].append(registry)
            atomic_json(record, result)
            update = registry_sync.refresh(scope.registry.parent)
            registry['status'] = update['status']
            result['registry'] = {k: update[k] for k in ('status','reason','mode','verified') if k in update}
            atomic_json(record, result)
            selected = connected_accounts(scope)
            for account in _accounts(scope):
                if account not in selected:
                    result['problems'][account] = 'authentication_required'
            if not selected:
                result['status'] = 'authentication_required'
                return 1
            plan = run_product(scope, GmailProvider, plan=True)
            for account, entry in zip(selected, plan['accounts'], strict=True):
                if entry['initializing'] or entry['extended']:
                    result['problems'][account] = 'preview_required'
            selected = [account for account in selected if account not in result['problems']]
            if not selected:
                result['status'] = 'preview_required'
                return 1

            def progress(name, info):
                item = stage_info(name, info, selected)
                if info['status'] == 'running':
                    result['stages'].append(dict(started=stamp()))
                stage = result['stages'][-1]
                stage.update(item)
                if item.get('reason') in ('authentication_required','mailbox_mismatch'):
                    result['problems'][item['account']] = item['reason']
                atomic_json(record, result)

            try:
                summary = run_product(scope, GmailProvider, lock_owner=owner, on_result=progress,
                                      scheduled_accounts=selected)
            except ProductFailure as exc:
                summary = exc.summary
            result['status'] = summary['status']
            primary = [v['status'] for v in result['stages'] if v['name'].endswith('_primary')]
            # Retry a transient outage once, never replay a completed mailbox for another.
            if primary and set(primary) == {'retryable'}:
                result['retry'] = True
            if update['status'] == 'unavailable' and result['status'] in ('success','success_with_pending'):
                result['status'] = 'partial'
            if result['problems'] and result['status'] != 'failed':
                result['status'] = 'partial'
            return int(result['status'] not in ('success','success_with_pending'))
    except BlockingIOError:
        if not acquired:
            return 2
        result.update(status='failed', reason='operation_interrupted')
        return 1
    except Exception:
        result['status'] = 'failed'
        return 1
    finally:
        if acquired:
            for stage in result['stages']:
                if stage['status'] == 'running':
                    stage['status'] = 'failed' if result['status'] == 'failed' else 'interrupted'
            result['finished'] = stamp()
            atomic_json(record, result)


def main(expected):
    for suffix in ('PRIVATE_ROOT','REGISTRY_ROOT','PREVIOUS_ROOT'):
        os.environ.pop('DONATION_RECEIPTS_'+suffix, None)
    scope = UserScope.open('local')
    scope.require()
    if expected != binding(scope):
        return 3
    try:
        with file_lock(scope.runtime/'.automatic.lock'):
            # Schedule edits take the same outer lock. Probes without work
            # never hold up unrelated writers while querying Windows.
            status = task(scope, worker=True)
            if not status['enabled'] or status['conflict']:
                return 3
            request = due(status, history(scope), datetime.now())
            if not request:
                return 0
            try:
                with operational_lock(scope.runtime) as owner:
                    return execute(scope, slot=request[0], attempt=request[1], owner=owner)
            except BlockingIOError:
                return 2
    except BlockingIOError:
        return 0
    except (SyncError, OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return 3


if __name__ == '__main__':
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w')
    sys.exit(main(sys.argv[1]))
