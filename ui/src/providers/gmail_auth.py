"""Only the explicit account action can start browser authorization."""
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from src.private_runtime import atomic_bytes, safe_path
from src.sync_state import SyncError

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


def auth_code(exc):
    if isinstance(exc, RefreshError) and exc.retryable:
        return None
    if getattr(exc, 'code', None) in ('authentication_required', 'mailbox_mismatch'):
        return exc.code
    if isinstance(exc, RefreshError) or getattr(getattr(exc, 'resp', None), 'status', None) == 401:
        return 'authentication_required'


def verified_service(account_dir: Path, *, interactive=False, check_search=False, progress=None):
    from src.providers.gmail_provider import verify_mailbox
    token = safe_path(account_dir / 'token.json')
    dirty = False
    if interactive:
        if progress:
            progress("1/4 • אישור הרשאת קריאה בחלון Google")
        flow = InstalledAppFlow.from_client_secrets_file(
            str(safe_path(account_dir / 'credentials.json')), SCOPES)
        creds = flow.run_local_server(port=0, timeout_seconds=180,
                                      authorization_prompt_message='', prompt='select_account consent')
        dirty = True
    else:
        try:
            creds = Credentials.from_authorized_user_file(str(token), SCOPES)
            if not creds.valid:
                if not creds.refresh_token:
                    raise RefreshError('No refresh grant')
                creds.refresh(Request())
                dirty = True
        except RefreshError as exc:
            if exc.retryable:
                from google.auth.exceptions import TransportError
                raise TransportError('Temporary OAuth failure') from None
            raise SyncError('authentication_required', 'Reconnect Gmail') from None
        except (FileNotFoundError, ValueError, TypeError, KeyError, AttributeError):
            raise SyncError('authentication_required', 'Reconnect Gmail') from None
    if not creds.valid or not creds.refresh_token:
        raise SyncError('authentication_required', 'Reconnect Gmail')
    try:
        if progress:
            progress("2/4 • התאמת כתובת התיבה לפרופיל Gmail")
        service = build('gmail', 'v1', credentials=creds)
        verify_mailbox(service, account_dir)
        if check_search:
            if progress:
                progress("3/4 • בדיקת חיפוש דרך Gmail API")
            service.users().messages().list(userId='me', q='newer_than:1d has:attachment filename:pdf',
                                            fields='resultSizeEstimate', maxResults=1).execute()
    except Exception as exc:
        if auth_code(exc) == 'authentication_required':
            raise SyncError('authentication_required', 'Reconnect Gmail') from None
        raise
    if dirty:
        if progress:
            progress("4/4 • שמירת אסימון הגישה בתיקייה הפרטית")
        atomic_bytes(token, creds.to_json().encode('utf-8'))
    return service
