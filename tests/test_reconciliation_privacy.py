from pathlib import Path
import subprocess

import pytest

from src.private_git_guard import audit, check_blob


@pytest.mark.parametrize('name', [
    'ui/InspectHeading.py', 'ui/src/historical_review.py',
    'ui/src/delta_reconcile.py', 'ui/src/sync_workbook.py', 'ui/ui.js',
    'ui/src/receipt_metadata_extractor.py', 'ui/web_ui.py', 'ui-tests/test_delta_reissue_product.py',
    'ui/src/published_edit.py', 'ui/src/combined_report.py', 'ui-tests/test_final_receipt_stabilization.py',
])
def test_source_review_is_path_and_content_bound(name):
    source = (Path(__file__).resolve().parents[1] / name).read_bytes()
    assert check_blob(name, source) is None
    assert check_blob('copy/' + name, source)
    assert check_blob(name, source + b'\n')
    for payload in (b'donor_' + b'name', b'refresh_' + b'token', b'client_' + b'secret'):
        assert check_blob(name, source + b'\n' + payload + b' = "synthetic"\n')
    assert check_blob(name, source + b'\nvalue = ' + b'1' * 9 + b'\n')


def test_removed_export_in_source_history(tmp_path):
    def git(*args):
        subprocess.run(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=test@example.invalid',
                        *args], cwd=tmp_path, check=True, capture_output=True)
    git('init', '-q')
    path = tmp_path / 'ui/src/delta_reconcile.py'
    path.parent.mkdir(parents=True)
    path.write_bytes(b'reco' + b'rds = [{"donor_' + b'name": "synthetic"}]\n')
    git('add', '.')
    assert audit(tmp_path)['status'] == 'blocked'
    git('commit', '-qm', 'Synthetic export')
    path.write_bytes(b'pass\n')
    git('add', '.')
    assert audit(tmp_path)['status'] == 'passed'
    assert audit(tmp_path, history=True)['status'] == 'blocked'
    assert check_blob('docs/sample.pdf', b'%PDF-synthetic')
    assert check_blob('docs/export.csv', b'header\nsynthetic')
