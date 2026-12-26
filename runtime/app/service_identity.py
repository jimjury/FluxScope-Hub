"""Immutable startup identity. Never infer loaded code from a mutable version file."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import uuid

ROLES = {
    'resource': ('tools/*.py', 'cloud/catalog_store.py', 'web/portal/*', 'runtime/web/*',
                 'runtime/app/service_identity.py','runtime/app/diagnostics.py'),
    'inference': ('runtime/main.py', 'runtime/app/*.py', 'runtime/models/*.py', 'runtime/web/*',
                  'tools/service_identity.py', 'tools/diagnostics.py'),
}


def fingerprint(root, role):
    root = Path(root)
    files = {}
    for pattern in ROLES[role]:
        if role=='inference' and not (root/'runtime/app').is_dir() and (root/'app/server.py').is_file():
            if not pattern.startswith('runtime/'):continue
            pattern=pattern[len('runtime/'):]
        for path in sorted(root.glob(pattern)):
            if path.is_file() and not path.is_symlink() and path.suffix in ('.py', '.js', '.html', '.css', '.svg'):
                if path.stat().st_size > 4 * 1024**2:
                    raise ValueError('SOURCE_FILE_SIZE')
                files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def revision(root):
    path = Path(root) / 'private/installed-commit.txt'
    try:
        value = path.read_text(encoding='ascii').strip()
        if re.fullmatch('[a-f0-9]{40}', value):
            return value
    except (OSError, UnicodeError):
        pass
    try:
        value = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'],
                                        stderr=subprocess.DEVNULL, timeout=2,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).decode().strip()
        if re.fullmatch('[a-f0-9]{40}', value):
            return value
    except (OSError, subprocess.SubprocessError):
        pass
    return 'unknown'


def project_id(root):
    # Directory identity is private; expose only a one-way identifier, never its path.
    return hashlib.sha256(os.path.normcase(str(Path(root).resolve())).encode()).hexdigest()[:32]


def capture(root, role):
    return {'schema': 1, 'component': role, 'revision': revision(root),
            'source_sha256': fingerprint(root, role), 'project': project_id(root),
            'instance': uuid.uuid4().hex, 'started': time.time()}


def compare(root, role, response):
    if response.get('status') != 200:
        return 'UNREACHABLE'
    body = response.get('body', {})
    if not isinstance(body, dict):
        return 'INVALID_HEALTH'
    identity = body.get('identity')
    if not isinstance(identity, dict) or identity.get('schema') != 1:
        expected = 'FluxScope resource gateway' if role == 'resource' else 'FluxScope inference'
        return 'LEGACY_UNVERIFIED' if body.get('service') == expected else 'WRONG_SERVICE'
    if identity.get('component') != role or identity.get('project') != project_id(root):
        return 'WRONG_PROJECT'
    if not re.fullmatch('[a-f0-9]{32}', str(identity.get('instance', ''))) or not re.fullmatch('[a-f0-9]{64}', str(identity.get('source_sha256', ''))):
        return 'INVALID_HEALTH'
    if identity['source_sha256'] != fingerprint(root, role):
        return 'RESTART_REQUIRED'
    return 'CURRENT'


def source_integrity(root):
    """Check the receipt written by the updater, independently of its SHA marker."""
    root = Path(root)
    try:
        path = root / 'private/source-receipt.json'
        if path.stat().st_size > 2 * 1024**2:
            return 'INVALID_RECEIPT'
        receipt = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(receipt,dict) or receipt.get('schema')!=1 or not isinstance(receipt.get('files'),dict) or not 0<len(receipt['files'])<=20000:
            return 'INVALID_RECEIPT'
        if receipt['revision'] != revision(root):
            return 'INVALID_RECEIPT'
        for rel, digest in receipt['files'].items():
            path = root / rel
            if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
                return 'INVALID_RECEIPT'
            if not re.fullmatch('[a-f0-9]{64}', digest):
                return 'INVALID_RECEIPT'
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                return 'MODIFIED'
        return 'VERIFIED'
    except FileNotFoundError:
        return 'NO_RECEIPT'
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return 'INVALID_RECEIPT'
