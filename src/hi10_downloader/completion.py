"""Shared local completion evidence for the web service and CLI."""
import json
from pathlib import PurePosixPath
from functools import lru_cache
from contextlib import closing
import sqlite3

from .content_identity import content_id
from .inventory import fingerprint, open_relative

HELD = {'needs_verification', 'ambiguous', 'incomplete', 'unreadable'}
SATISFIED = {'recorded_complete', 'verified_complete', 'owner_accepted'}


@lru_cache(maxsize=4096)
def _association(path, identity, operation):
    # Applied generations are immutable. New operations get new IDs and cache keys.
    with closing(sqlite3.connect(path)) as db:
        saved = db.execute('SELECT data FROM associations WHERE content=? AND operation=?', (identity, operation)).fetchone()
    return json.loads(saved[0]) if saved else None


def lookup(inventory, project, item, default_quality=0, aliases=None, operation=None, root_checked=False):
    identity = content_id(project['id'], item, aliases if aliases is not None else inventory.setting('aliases:' + project['id'], {}))
    operation = operation if operation is not None else inventory.setting('active_operation', '')
    if not operation:
        return None
    saved = _association(str(inventory.path.absolute()), identity, operation)
    if not saved:
        return None
    row = dict(saved)
    if row['outcome'] in SATISFIED and (row.get('identity_approval_required') or row['outcome'] == 'owner_accepted') and not row.get('approval'):
        return dict(row, outcome='needs_verification', reason='Required owner approval is missing')
    if not row.get('path'):
        return row if row['outcome'] in HELD else None
    from .parsing import resolution
    actual_quality = resolution(PurePosixPath(row['path']).name)
    target = item.get('resolution', 0)
    explicit = bool(item.get('selection_quality_explicit') or project.get('choices', {}).get(identity) or project.get('choices', {}).get(item.get('key')) or project.get('section_qualities', {}).get(item.get('section_id')) or project.get('preferred', default_quality))
    if target and (actual_quality != target if explicit else actual_quality < target):
        return None  # An existing lower quality copy does not satisfy a newly discovered upgrade.
    try:
        if not root_checked:
            inventory.confirm_root()
        with open_relative(inventory.root, row['path']) as (_, info):
            if fingerprint(info) != row['fingerprint']:
                raise ValueError('Associated local file changed.')
    except (ValueError, OSError):
        return {'outcome': 'unreadable', 'reason': 'Associated local file changed or is unavailable'}
    return row
