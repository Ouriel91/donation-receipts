"""Daily Windows task, bound to the current installation and household."""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from src import installation
from src.private_runtime import atomic_json, file_lock, operational_lock, safe_path
from src.product import _accounts, connected_accounts, run_product, ProductFailure
from src.providers.gmail_provider import GmailProvider
from src.sync_state import SyncError
from src.user_scope import UserScope


def binding(scope):
    paths = [installation.PROFILE, installation.APP, scope.project, scope.runtime, scope.registry]
    return hashlib.sha256(json.dumps([os.path.normcase(str(p.resolve())) for p in paths]).encode()).hexdigest()


def task(scope, action='status', at='09:00'):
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
    record = safe_path(scope.runtime/'automatic-delta.json')
    if record.is_file():
        try:
            previous = json.loads(record.read_bytes())
            if status.get('last') and datetime.fromisoformat(previous['start']).astimezone().replace(tzinfo=None) >= datetime.strptime(status['last'], '%d/%m/%Y %H:%M'):
                # Only expose controlled fields, never raw diagnostics, inputs or provider errors.
                run = dict(start=previous['start'],status=previous['status'],
                           problems=previous.get('problems',{}), stages=previous.get('stages',[]))
                if run['status']=='running' and not status['running']:
                    run['status']='interrupted'
                status['run'] = run
        except (OSError, KeyError, TypeError, ValueError, OverflowError):
            pass  # Status history never authorizes or prevents a run.
    # Enrich a matching run only. Corrupt history cannot block task controls.
    run = status.get('run')
    if run and (status['running'] or not run['stages']):
        from src.sync_state import read_run_state
        try:
            entry = read_run_state(scope.runtime)['runs'].get('["product_delta",[]]', {})
            if previous.get('productRun') and previous['productRun'] == entry.get('run_id'):
                steps = entry['stages']['steps']
                if not run['stages']:
                    run['stages'] = [dict(name=k) for k in steps if re.fullmatch(
                        r'account_[0-9]+_(primary|potential_[0-9]{4})|manual|combined_[0-9]{4}', k)]
                for stage in run['stages']:
                    outcome = steps.get(stage['name'],{}).get('status')
                    if outcome in ('success','success_with_pending','failed','partial','retryable','running'):
                        stage['status'] = outcome
        except (AttributeError, SyncError, OSError, KeyError, TypeError, ValueError, OverflowError):
            pass
    return status


def execute(scope):
    record = safe_path(scope.runtime/'automatic-delta.json')
    result = dict(start=datetime.now().astimezone().isoformat(timespec='seconds'),
                  status='running', problems={})
    atomic_json(record, result)
    acquired = False
    try:
        with operational_lock(scope.runtime) as owner:
            acquired = True
            selected = connected_accounts(scope)
            for account in _accounts(scope):
                if account not in selected:
                    result['problems'][account] = 'authentication_required'
            if not selected:
                result['status'] = 'authentication_required'
                return 1
            plan = run_product(scope, GmailProvider, plan=True)
            if any(entry['initializing'] or entry['extended'] for entry in plan['accounts']):
                result['status'] = 'preview_required'
                return 1
            try:
                result['stages'] = []
                def progress(name):
                    if 'productRun' not in result:
                        from src.sync_state import read_run_state
                        result['productRun'] = read_run_state(scope.runtime)['runs']['["product_delta",[]]']['run_id']
                    result['stages'].append(dict(name=name, started=datetime.now().astimezone().isoformat(timespec='seconds')))
                    atomic_json(record, result)
                summary = run_product(scope, GmailProvider, lock_owner=owner, on_step=progress)
            except ProductFailure as exc:
                summary = exc.summary
            for name, step in summary['stages'].items():
                for stage in result['stages']:
                    if stage['name'] == name:
                        stage['status'] = step['status']
                slot = re.match(r'account_(\d+)_', name)
                if slot and step.get('reason') in ('authentication_required', 'mailbox_mismatch'):
                    result['problems'][selected[int(slot[1])-1]] = step['reason']
            result['status'] = summary['status']
            if result['problems'] and result['status'] != 'failed':
                result['status'] = 'partial'
            return int(result['status'] not in ('success','success_with_pending'))
    except BlockingIOError:
        if acquired:
            result.update(status='failed', reason='operation_interrupted')
            return 1
        result['status'] = 'busy'
        return 2
    except Exception as exc:
        result['reason'] = exc.code if isinstance(exc, SyncError) else type(exc).__name__
        result['status'] = 'failed'
        return 1
    finally:
        result['finished'] = datetime.now().astimezone().isoformat(timespec='seconds')
        atomic_json(record, result)


def main(expected):
    for suffix in ('PRIVATE_ROOT','REGISTRY_ROOT','PREVIOUS_ROOT'):
        os.environ.pop('DONATION_RECEIPTS_'+suffix, None)
    scope = UserScope.open('local')
    scope.require()
    if expected != binding(scope):
        return 3
    with file_lock(scope.runtime/'.automatic.lock'):
        record = safe_path(scope.runtime/'automatic-delta.json')
        for attempt in range(31):
            try:
                status = task(scope)
            except (SyncError, OSError, ValueError, subprocess.TimeoutExpired):
                reason = 'scheduler_unavailable'
            else:
                if status['enabled'] and not status['conflict']:
                    code = execute(scope)
                    if code != 2 or attempt == 30:
                        return code
                    time.sleep(30)
                    continue
                reason = 'conflict' if status['conflict'] else 'disabled'
            atomic_json(record, dict(start=datetime.now().astimezone().isoformat(timespec='seconds'),
                                     status='failed', reason=reason, problems={}))
            return 3


if __name__ == '__main__':
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w')
    sys.exit(main(sys.argv[1]))
