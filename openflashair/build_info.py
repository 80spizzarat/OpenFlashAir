"""Allowlisted diagnostic fields; never inspect settings values or connection data."""
import json
from pathlib import Path
import re

VERSION = '0.2.0-ssc.2'
REPOSITORY = 'https://github.com/80spizzarat/OpenFlashAir'

def embedded_metadata(path=None):
    source = Path(path) if path else Path(__file__).with_name('build-metadata.json')
    try:
        data = json.loads(source.read_text(encoding='utf-8-sig'))
        commit, date = data['commit'], data['built_utc']
        if not isinstance(commit, str) or not re.fullmatch(r'[0-9a-f]{40}', commit): raise ValueError()
        if not isinstance(date, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', date): raise ValueError()
        return commit, date
    except (OSError, ValueError, TypeError, KeyError):
        return 'Unavailable (unpackaged source)', 'Unavailable (unpackaged source)'

def diagnostic_text(installation, settings, history, *, metadata=None):
    commit, date = metadata or embedded_metadata()
    fields = (
        ('Application', 'OpenFlashAir'), ('Version', VERSION), ('Built (UTC)', date),
        ('Source commit', commit), ('Repository', REPOSITORY), ('Installation', installation),
        ('Configuration', settings), ('Transfer history', history),
    )
    return '\n'.join(f'{key}: {value}' for key, value in fields)
