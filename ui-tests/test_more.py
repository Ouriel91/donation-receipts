from test_findings import context
from unittest.mock import patch
import pytest,openpyxl,json,shutil
from pathlib import Path
import web_ui
from src import automation,reporting

def test_package(context):
    scope,view,req=context
    from test_review_phase3 import evidence
    proof=json.loads(evidence()['proofText'])
    proof['approval_periods']=[['2025-01-01','2026-12-31']]
    web_ui.OrganizationCache(scope.registry).store_tax_evidence(proof)
    row=view['rows'][0]
    row['number']=proof['registration_number']
    row.update(day='01/01/2026',org='דוגמה',status='ok',source='manual',proof=[proof])
    pdf=scope.project/'example.pdf'
    pdf.write_bytes(b'%PDF-1.4\n%%EOF')
    with patch.object(web_ui,'scope',scope),patch.object(web_ui,'snapshot',return_value=view),patch.object(web_ui,'receipt_source',return_value=(pdf,web_ui.digest(pdf.read_bytes()))),patch.object(web_ui,'check_publication') as check:
        for y in (2025,2026,2026):
            row.update(iso=f'{y}-01-01',day=f'01/01/{y}')
            web_ui.make_package(dict(year=y,revision='rev',selection=['id']))
        assert check.call_count==3
        assert len(list(scope.exports.glob('2026/*')))==2
        destination=scope.project/'עברית עם רווחים'
        shutil.copytree(scope.exports,destination)
        books=list(destination.rglob('*.xlsx'))
        assert len(books)==3
        for p in books:
            book=openpyxl.load_workbook(p)
            target=Path(book.active['I2'].hyperlink.target)
            assert not target.is_absolute()
            assert (p.parent/target).read_bytes()==pdf.read_bytes()
            assert any('\u0590'<=c<='\u05ff' for c in (p.parent/'README.txt').read_text('utf8'))
            book.close()
        assert {p.suffix for p in destination.rglob('*') if p.is_file()}=={'.txt','.pdf','.xlsx'}

def test_history_and_status(context):
    scope,view,req=context
    with patch.object(web_ui,'scope',scope),patch.object(web_ui,'snapshot',return_value=view),patch.object(web_ui,'ticket','preview'):
        web_ui.dispatch('finding',dict(req,year=2026))
        assert web_ui.ticket=='preview'
        with pytest.raises(web_ui.Notice):
            web_ui.dispatch('finding',dict(req,year=2026))
        assert len(reporting.load(scope,2026)['id'])==1
        with patch.object(automation,'task',side_effect=ValueError):
            with pytest.raises(web_ui.Notice):web_ui.dispatch('schedule',{})
    with patch.object(automation.installation,'require_root',return_value=scope.project),patch.object(automation,'connected_accounts',side_effect=ValueError),patch.object(automation.subprocess,'run') as run:
        run.return_value.returncode=0
        run.return_value.stdout=b'{"exists":true,"running":false,"enabled":false}'
        status=automation.task(scope,'disable')
        assert not status['enabled'] and status['accountError']
