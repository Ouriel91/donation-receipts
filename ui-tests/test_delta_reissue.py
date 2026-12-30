import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ui'))

import openpyxl
from tests import test_sync
from tests.test_sync import env, document, mail, report, rows, total
from tests.test_delta_sync import run


def test_delta_reissue(env, monkeypatch):
    original = document()
    revised = document(variant='reissued')
    plain = test_sync.synthetic_text
    monkeypatch.setattr(test_sync, 'synthetic_text', lambda raw: plain(raw) + (
        'אישור דיווח: 456789\n' if raw == revised else ''))
    for ident, raw in [('first', original), ('second', revised), ('second', revised)]:
        mail(env[2], raw, msg=ident)
        run(env, monkeypatch)
        wb = openpyxl.load_workbook(report(env[0]))
        try:
            assert len(rows(wb)) == 1
            assert total(wb) == 100
            sheet, row = rows(wb)[0]
            if raw == revised:
                assert '456789' in [str(cell.value) for cell in sheet[row]]
                assert {original, revised} <= {p.read_bytes() for p in (env[0]/'receipts').rglob('*.pdf')}
        finally:
            wb.close()
