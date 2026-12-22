"""One local household per installation path and Windows profile."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess

from src.private_runtime import safe_path, new_bytes, file_lock

APP = Path(__file__).resolve().parents[1]
ID = hashlib.sha256(os.path.normcase(str(APP)).encode()).hexdigest()[:24]
PROFILE = Path.home().resolve()
LOCAL = Path(os.environ['LOCALAPPDATA'])
SETTINGS = LOCAL/'DonationReceiptsUI'/ID
CONFIG = SETTINGS/'location.json'
DEFAULT = LOCAL/('DonationReceiptsData-'+ID[:8])


class LocationError(ValueError):
    pass


def validate(path):
    if not path.is_absolute() or len(path.drive)!=2 or '..' in path.parts:
        raise LocationError('בחרו נתיב מלא בכונן מקומי')
    if any(os.path.isreserved(part) for part in path.parts[1:]):
        raise LocationError('שם התיקייה אינו מתאים ל־Windows')
    path = safe_path(path).resolve()
    if any((parent/'.installation').exists() or (parent/'accounts/local/.user').exists()
           for parent in path.parents):
        raise LocationError('בחרו תיקייה שאינה בתוך התקנה אחרת')
    if (not path.is_relative_to(PROFILE) or path == PROFILE or path.is_relative_to(APP)
            or APP.is_relative_to(path) or path.is_relative_to(SETTINGS.parent)
            or any(part.casefold().startswith(('onedrive','dropbox','google drive','icloud'))
                   or part.endswith((' ','.')) or ':' in part or os.path.isreserved(part)
                   for part in path.parts[1:])):
        raise LocationError('בחרו תיקייה פרטית בפרופיל המשתמש מחוץ לתיקיית היישום ולתיקיות סנכרון')
    if ctypes.windll.kernel32.GetDriveTypeW(path.anchor)!=3:
        raise LocationError('בחרו כונן מקומי קבוע')
    for item in (*reversed(path.parents),path):
        if item.exists() and item.stat().st_file_attributes & 0x400:
            raise LocationError('אין לבחור קישור לתיקייה')
    return path


def legacy_risk():
    return (ctypes.windll.kernel32.GetDriveTypeW(APP.anchor)!=3
            or any(part.casefold().startswith(('onedrive','dropbox','google drive','icloud'))
                   for part in APP.parts)
            or any(item.stat().st_file_attributes & 0x400 for item in (APP,*APP.parents)))


def legacy():
    marker = safe_path(APP/'accounts'/'local'/'.user')
    if marker.is_file():
        if not APP.is_relative_to(PROFILE):
            raise LocationError('התקנה קיימת נמצאת מחוץ לפרופיל האישי. פתחו אותה בחשבון Windows המקורי')
        return APP
    if any((APP/n).exists() for n in ('accounts','receipts','reports','submissions','runtime/users')):
        raise LocationError('נמצאו נתונים קיימים ללא הגדרת משתמש. בדקו את הגיבוי לפני המשך')
    return None


def resolve():
    pending = safe_path(SETTINGS/'pending.json')
    if not safe_path(CONFIG).exists() and pending.is_file():
        cfg = json.loads(pending.read_bytes())
        root = validate(Path(cfg['root']))
        marker = safe_path(root/'.installation')
        if marker.is_file() and marker.read_text('ascii') == ID+cfg['binding']:
            new_bytes(CONFIG,pending.read_bytes())
    if not safe_path(CONFIG).exists():
        return legacy()
    cfg = json.loads(CONFIG.read_bytes())
    root = validate(Path(cfg['root']))
    if (safe_path(root/'.installation').read_text('ascii') != ID+cfg['binding']
            or not safe_path(root/'accounts/local/.user').is_file()):
        raise LocationError('לא ניתן לאמת את תיקיית הנתונים. החזירו את התיקייה המקורית')
    return root


def require_root():
    root = resolve()
    if root is None:
        raise LocationError('הפעילו תחילה את start.cmd ובחרו תיקיית נתונים')
    return root


def configure(value):
    from src.user_scope import UserScope
    safe_path(SETTINGS).mkdir(parents=True,exist_ok=True)
    with file_lock(SETTINGS/'setup.lock'):
        if resolve() is not None:
            raise LocationError('תיקיית הנתונים כבר הוגדרה. לא בוצע שינוי')
        root = validate(Path(value.strip()))
        if len(str(root)) > 110:
            raise LocationError('בחרו נתיב קצר יותר כדי להשאיר מקום לשמות הקבלות')
        if not root.parent.is_dir() or root.exists():
            raise LocationError('בחרו שם חדש בתוך תיקייה קיימת. אין לבחור תיקייה שכבר קיימת')
        target = root
        root = target.with_name('.setup-'+secrets.token_hex(8))
        root.mkdir()
        # Apply a private DACL before creating any personal files.
        system = Path(os.environ['SystemRoot'])/'System32'
        sid = subprocess.check_output([system/'whoami.exe','/user','/fo','csv','/nh'],
                                      creationflags=subprocess.CREATE_NO_WINDOW).split(b',')[-1].strip().strip(b'"').decode('ascii')
        subprocess.run([system/'icacls.exe',root,'/inheritance:r','/grant:r',f'*{sid}:(OI)(CI)F'],
                       check=True,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        binding = secrets.token_hex(24)
        new_bytes(root/'.installation',(ID+binding).encode('ascii'))
        for sub in ('receipts/local','reports/local','runtime/users/local','registry','exports'):
            safe_path(root/sub).mkdir(parents=True)
        new_bytes(root/'registry/organizations.json',b'{"version":1,"organizations":{}}')
        UserScope.open('local',root).create()
        from src.private_runtime import atomic_json
        pending = safe_path(SETTINGS/'pending.json')
        atomic_json(pending,dict(root=str(target),binding=binding))
        # Windows rename refuses existing targets. Never adopt a pre-existing directory.
        root.rename(target)
        new_bytes(CONFIG,pending.read_bytes())
        return require_root()


def create_shortcut():
    # Save to a unique staging path. File.Move refuses to replace any destination.
    script = r'''
    $ErrorActionPreference = 'Stop'
    $desktop = [Environment]::GetFolderPath('DesktopDirectory')
    $target = Join-Path $desktop ("Donation Receipts - " + $env:DR_INSTALL_ID + ".lnk")
    $staged = Join-Path $desktop ([guid]::NewGuid().ToString() + ".lnk")
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($staged)
    $link.TargetPath = Join-Path $env:DR_INSTALL_DIR 'start.cmd'
    $link.WorkingDirectory = $env:DR_INSTALL_DIR
    try {
        $link.Save()
        [IO.File]::Move($staged, $target)
    } finally {
        [IO.File]::Delete($staged)
    }
    '''
    powershell = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-Command', script],
                   env=dict(os.environ, DR_INSTALL_DIR=str(APP), DR_INSTALL_ID=ID[:12]),
                   capture_output=True, check=True)


if __name__ == '__main__':
    try:
        create_shortcut()
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit(1)
