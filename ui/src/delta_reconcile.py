"""Offline, explicitly approved repair of managed Delta publications."""
import argparse
from contextlib import ExitStack
import json
from uuid import uuid4

from src.account_config import load_account_config
from src.annual_excel_summary import write_summary
from src.combined_report import run_combined
from src.delta_sync import managed_rows, _publication_catalog, read_state
from src.organization_cache import OrganizationCache
from src.private_runtime import atomic_json, new_bytes, operational_lock, safe_path
from src.report_layout import apply_full_report
from src.review_publication import pending
from src.sync_state import digest, donation_date
from src.sync_workbook import (INDEX, filter_verified_pdf_rows, load, metadata, replace_verified,
                               refresh_published_rows, stamp_published_locations, write_index, write_sources, write_totals)
from src.user_scope import UserScope, annual_report, identifier


def _snapshot(scope, paths, token):
    """Create and verify a private, append-only recovery set before any writes."""
    folder = safe_path(scope.runtime / 'report-backups' / 'delta' / uuid4().hex)
    files = {}
    for path in paths:
        path = safe_path(path)
        relative = path.relative_to(scope.project)
        files[relative.as_posix()] = None
        if path.exists():
            raw = path.read_bytes()
            target = folder / relative
            new_bytes(target, raw)
            if target.read_bytes() != raw:
                raise ValueError('Recovery copy verification failed')
            files[relative.as_posix()] = digest(raw)
    new_bytes(folder / 'snapshot.json', json.dumps({'approval': token, 'files': files}).encode())
    return folder.name


def reconcile(scope, account, year, approve=None):
    account = identifier(account)
    scope.require_account(account)
    if not 1900 <= year <= 9998:
        raise ValueError('Invalid year')
    path = annual_report(scope.reports, account, year)
    with operational_lock(scope.runtime) as owner, ExitStack() as stack:
        marker = safe_path(scope.runtime / 'delta-repair-pending.json')
        combined = annual_report(scope.reports, 'combined', year)
        legacy = safe_path(combined.with_name(f'donation_summary_{year}.xlsx'))
        if pending(scope) or any(book.with_name('~$' + name).exists()
                                 for book in (path, combined, legacy) for name in (book.name, book.name[2:])):
            raise ValueError('Complete pending review and close Excel first')
        if not path.is_file():
            raise ValueError('Account workbook missing')
        before = path.read_bytes()
        wb = load(path)
        stack.callback(wb.close)
        if path.read_bytes() != before:
            raise ValueError('Workbook changed while opening')
        if INDEX not in wb or wb[INDEX]['D1'].value != 'Full report layout v1':
            raise ValueError('Expected a managed product workbook')
        catalog_path, state = _publication_catalog(scope.runtime, account)
        queue_path = safe_path(scope.runtime / f'delta-{account}.json')
        queue = read_state(queue_path, account)
        entries, rows = managed_rows(wb)
        previous = {key: (ws.title, row) for key, (ws, row) in rows.items()}
        dependencies = [combined, legacy, scope.registry, scope.accounts / account / 'config.json']
        inputs = [digest(before), state, queue, account, year,
                  [digest(file.read_bytes()) if file.exists() else None for file in map(safe_path, dependencies)]]
        fingerprint = digest(json.dumps(inputs, sort_keys=True).encode())
        removed = filter_verified_pdf_rows(wb, entries, rows, state, scope.receipts / account, year=year)
        if not removed:
            if approve:
                raise ValueError('Preview changed')
            return {'removed': 0}
        changes = []
        retained = set()
        for key, entry in entries.items():
            for old in entry.get('historical_publication_ids', []):
                if old in previous and old not in rows:
                    changes.append((previous[old], previous[key]))
                    retained.add(key)
        if len(changes) != removed:
            raise ValueError('Unresolved archive ownership')
        for key in retained:
            date = donation_date(metadata(*rows[key]))
            if date is None or date.year != year:
                raise ValueError('Donation year mismatch')
            for sha in entries[key]['documents']:
                item = queue['documents'].get(sha)
                if item:
                    if item.get('review_decision') or not item['stage'].startswith('published'):
                        raise ValueError('Resolve pending decisions first')
                    item['logical_id'] = key
        token = digest(json.dumps([fingerprint, changes, entries], sort_keys=True).encode())
        if approve is None:
            return {'removed': removed, 'archive_to_survivor': changes, 'approval': token}
        if approve != token:
            raise ValueError('Preview changed')
        write_sources(wb, entries, rows, state, scope.receipts, account)
        write_totals(wb, rows, True, preserve_formulas=True)
        config = load_account_config(scope.accounts, account)
        apply_full_report(wb, rows, entries, state, scope.receipts, account, scope.runtime,
                          workbook_path=path, selected_ids=retained, scoped=True,
                          config=config, registry=OrganizationCache(scope.registry))
        refresh_published_rows(entries, {key: rows[key] for key in retained}, state, config, year)
        write_index(wb, entries)
        stamp_published_locations(wb, entries, rows)
        write_summary(wb, year, rows)
        backup = _snapshot(scope, [path, catalog_path, queue_path, combined, legacy,
                                   scope.runtime / 'product-run-state.json',
                                   scope.runtime / f'combined-{year}-intent.json'], token)
        new_bytes(marker, json.dumps({'snapshot': backup}).encode())
        replace_verified(path, before, wb, backup_dir=scope.runtime / 'report-backups' / account / str(year))
        atomic_json(catalog_path, state)
        if queue_path.exists():
            atomic_json(queue_path, queue)
        result = run_combined(scope, year, lock_owner=owner)
        if result.get('combined_pending'):
            raise ValueError('COMBINED pending. Restore the matched snapshot')
        marker.unlink()
        return {'removed': removed, 'combined': result, 'snapshot': backup}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('account')
    parser.add_argument('year', type=int)
    parser.add_argument('--approve')
    args = parser.parse_args()
    print(json.dumps(reconcile(UserScope.open('local'), args.account, args.year, args.approve),
                     ensure_ascii=False))
