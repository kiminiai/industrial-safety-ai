"""Explicit local evidence capture; never an external tracing payload or a score."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

MAX_BYTES = 8 * 1024 * 1024
MAX_FILES = 1000


def capture(result, request_id):
    """Return a public status only. Raw results stay in an explicit private folder.

    Off unless enabled AND a pre-existing, non-linked directory outside Git and
    known cloud-sync roots is selected. Never create a fallback directory.
    """
    if os.environ.get('SAFEMATE_SEARCH_EVIDENCE_ENABLED') != '1':
        return 'disabled'
    try:
        raw = os.environ.get('SAFEMATE_SEARCH_EVIDENCE_DIR', '')
        directory = Path(raw)
        if not raw or not directory.is_absolute() or not directory.is_dir():
            return 'unavailable'
        for parent in (directory, *directory.parents):
            if parent.is_symlink() or getattr(parent, 'is_junction', lambda: False)() or (parent / '.git').exists():
                return 'unavailable'
        directory = directory.resolve(strict=True)
        for name in ('OneDrive', 'OneDriveCommercial', 'OneDriveConsumer'):
            root = os.environ.get(name)
            if root and directory.is_relative_to(Path(root).resolve()):
                return 'unavailable'
        if len(list(directory.iterdir())) >= MAX_FILES:
            return 'unavailable'
        if not isinstance(request_id, str) or not request_id or len(request_id) > 200:
            return 'unavailable'
        response = json.dumps(result, ensure_ascii=False, sort_keys=True,
                              separators=(',', ':'), allow_nan=False).encode('utf-8')
        if len(response) > MAX_BYTES:
            return 'unavailable'
        packet = {
            'contract_version': 'private-search-evidence-v1',
            'captured_at': datetime.now(timezone.utc).isoformat(),
            'request_id': request_id,
            'response_sha256': hashlib.sha256(response).hexdigest(),
            'response': result,
            'participant_identity_verified': False,
            'quality_scored': False,
            'notice': 'Raw search response, not a reconstructed ranking or a human relevance label.',
        }
        data = json.dumps(packet, ensure_ascii=False, allow_nan=False).encode('utf-8')
        # Exclusive creation preserves earlier observations; random names disclose
        # neither query, account nor document identifiers. No retention deletion.
        destination = directory / (str(uuid4()) + '.json')
        with destination.open('xb') as target:
            target.write(data)
        return 'saved'
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        # No exception string, input, path or key enters logs/HTTP responses.
        return 'unavailable'
