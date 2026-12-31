"""Build a synthetic installation and run the real local web server for profiling."""
import argparse
from datetime import date
from functools import wraps
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch


SIZES = dict(zip(range(2020, 2027), (38, 62, 81, 101, 120, 139, 155)))


def seed(root):
    from src.combined_report import run_combined
    from src.manual_receipts import run_manual
    from src.organization_cache import OrganizationCache
    from src.section46_live import LiveSection46
    from src.sync import publish
    from src.user_scope import UserScope
    import pymupdf
    import web_ui

    def offline_live(path, registry):
        def no_network(*args, **kwargs):
            raise AssertionError('Synthetic seed must stay offline')

        live = LiveSection46(path, registry, transport=no_network)
        live.allowed_requests = set()
        return live

    def write_pdf(path, year, i, receipt, match=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        identity_index = i if match is None else match
        lines = ('עמותה סינתטית', 'ע.ר. 580000001',
                 f"תרומה - מס' קבלה : {receipt}" if receipt else 'קבלה על תרומה',
                 'תאריך ' + date(year, (identity_index % 12) + 1, (identity_index % 27) + 1).strftime('%d/%m/%Y'),
                 f'סה"כ ₪{100 + identity_index}.00', f'מסמך סינתטי {i}')
        with pymupdf.open() as doc:
            page = doc.new_page()
            writer = pymupdf.TextWriter(page.rect)
            for j, line in enumerate(lines):
                writer.append((30, 50 + j * 25), line)
            writer.write_text(page)
            doc.subset_fonts()
            doc.save(path, deflate=True, garbage=4)

    scope = UserScope.open('local', root)
    scope.create()
    scope.runtime.mkdir(parents=True)
    for account in ('primary', 'spouse'):
        scope.configure(account, f'{account}@example.invalid')
    csv = root / 'synthetic-registry.csv'
    csv.write_text('מספר עמותה,שם עמותה בעברית\n580000001,עמותה סינתטית\n', encoding='utf-8-sig')
    OrganizationCache(scope.registry).import_registry(csv)
    web_ui.scope = scope
    with patch('src.sync.LiveSection46', offline_live):
        for year, count in SIZES.items():
            for i in range(count):
                account = ('primary' if i == count - 1 or i % 3 == 0 else
                           'manual' if i % 10 == 1 else 'spouse')
                folder = scope.receipts / account
                folder = folder / 'inbox' if account == 'manual' else folder / str(year) / '01_January'
                receipt = '' if year == 2026 and i == count - 1 else str(100000 + i)
                matching = 0 if year == 2026 and i == 3 else None
                if matching is not None:
                    receipt = '100000'
                write_pdf(folder / f'sample-{year}-{i}.pdf', year, i, receipt, matching)
            for account in ('primary', 'spouse'):
                # Keep a previously published pair for the focused comparison
                # journey, as in the existing production-reconciliation fixture.
                with patch('src.sync_workbook._verified_identity_pairs', lambda *a, **kw: {}):
                    publish(scope.receipts, scope.reports, scope.accounts, account, year, scope.runtime,
                            full_report=True, public_registry=scope.registry, user=scope.user,
                            identity_scope=scope.identity_scope(account))
            run_manual(scope, year)
            run_combined(scope, year)
            view = web_ui.snapshot(year)
            assert view['publicationTrusted'] and len(view['rows']) == count, (year, len(view['rows']))
            if year == 2026:
                assert sum(not row['receipt'] for row in view['rows']) == 1
                assert sum(row['duplicateReview'] for row in view['rows']) == 2
            print(f'{year} {count}', flush=True)
    (root / '.synthetic-browser-profile').write_text('receipt-ui-seven-years-v2', encoding='ascii')


def serve(root, profile):
    import web_ui
    from src import historical_review, installation

    def timed(name, fn):
        @wraps(fn)
        def call(*args, **kwargs):
            start = perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                print(json.dumps(dict(stage=name, ms=round((perf_counter() - start) * 1000, 2))),
                      file=sys.stderr, flush=True)
        return call

    # Supply the selected synthetic root and an ephemeral port. On Windows the
    # binding still uses LocalServer and SO_EXCLUSIVEADDRUSE.
    installation.resolve = lambda: root
    server_type = web_ui.LocalServer if os.name == 'nt' else ThreadingHTTPServer

    def available_port(address, handler):
        server = server_type((address[0], 0), handler)
        web_ui.PORT = server.server_port
        web_ui.HOST = f'127.0.0.1:{server.server_port}'
        web_ui.ORIGIN = f'http://{web_ui.HOST}'
        return server

    web_ui.LocalServer = available_port
    if profile:
        web_ui.snapshot = timed('snapshot', web_ui.snapshot)
        web_ui.check_publication = timed('check_publication', web_ui.check_publication)
        historical_review.installation = timed('historical_audit', historical_review.installation)
        web_ui._read = timed('read_source_publication', web_ui._read)
    sys.argv = [sys.argv[0], '--no-browser']
    web_ui.serve()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('seed', 'serve'))
    parser.add_argument('checkout', type=Path)
    parser.add_argument('data', type=Path)
    parser.add_argument('settings', type=Path)
    parser.add_argument('--profile', action='store_true')
    args = parser.parse_args()
    if args.mode == 'seed' and args.data.exists():
        parser.error('Seed requires a new directory')
    if args.mode == 'serve' and (args.data / '.synthetic-browser-profile').read_text('ascii') != 'receipt-ui-seven-years-v2':
        parser.error('Serve requires the generated synthetic installation')
    os.environ['LOCALAPPDATA'] = str(args.settings.resolve())
    for suffix in ('PRIVATE_ROOT', 'REGISTRY_ROOT', 'PREVIOUS_ROOT'):
        os.environ.pop('DONATION_RECEIPTS_' + suffix, None)
    sys.path.insert(0, str(args.checkout.resolve() / 'ui'))
    if args.mode == 'seed':
        seed(args.data.resolve())
    else:
        serve(args.data.resolve(), args.profile)
