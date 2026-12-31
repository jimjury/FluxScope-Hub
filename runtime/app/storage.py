import hashlib
import json
import shutil
import os
import errno
import stat
import time
import uuid
from datetime import datetime
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get('FLUXSCOPE_DATA_ROOT',str(CODE_ROOT))).resolve()
VERSION = '1.2.2'

if os.name == 'nt':
    import ctypes
    from ctypes import wintypes
    import msvcrt
    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _create_file = _kernel32.CreateFileW
    _create_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                            wintypes.HANDLE]
    _create_file.restype = wintypes.HANDLE
    _close_handle = _kernel32.CloseHandle
    _close_handle.argtypes = [wintypes.HANDLE]
    _close_handle.restype = wintypes.BOOL
    _set_file_info = _kernel32.SetFileInformationByHandle
    _set_file_info.argtypes = [wintypes.HANDLE, ctypes.c_int,
                              wintypes.LPVOID, wintypes.DWORD]
    _set_file_info.restype = wintypes.BOOL
    class _RenameInfo(ctypes.Structure):
        _fields_ = [('Flags', wintypes.DWORD), ('RootDirectory', wintypes.HANDLE),
                    ('FileNameLength', wintypes.DWORD), ('FileName', wintypes.WCHAR * 1)]


def _open_text(path):
    if '\0' in str(path):
        raise ValueError('embedded null character')
    if os.name != 'nt':
        return path.open('r', encoding='utf-8-sig')
    # Read-only access, with READ | WRITE | DELETE sharing. An atomic replacement
    # can then finish while this handle keeps reading the complete old file.
    handle = _create_file(str(path), 0x80000000, 0x7, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        _close_handle(handle)
        raise
    try:
        return os.fdopen(descriptor, 'r', encoding='utf-8-sig')
    except BaseException:
        os.close(descriptor)
        raise


def _read_text(path):
    with _open_text(path) as stream:
        return stream.read()


def _replace_file(source, target):
    if '\0' in str(source) or '\0' in str(target):
        raise ValueError('embedded null character')
    if os.name != 'nt':
        return source.replace(target)
    # Keep os.replace's read-only-target protection when using POSIX semantics.
    try:
        readonly = target.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
    except FileNotFoundError:
        readonly = False
    if readonly:
        raise PermissionError(errno.EACCES, 'Read-only JSON target', str(target))
    # MoveFileEx (used by os.replace) cannot replace an open destination, even
    # with SHARE_DELETE. Win10+ POSIX rename keeps old read handles valid.
    name = str(target.absolute()).encode('utf-16-le')
    offset = _RenameInfo.FileName.offset
    # The Win32 path conversion also needs an explicit UTF-16 NUL beyond the
    # declared name bytes; do not rely on adjacent allocator memory being zero.
    buffer = ctypes.create_string_buffer(max(ctypes.sizeof(_RenameInfo), offset + len(name) + 2))
    info = _RenameInfo.from_buffer(buffer)
    info.Flags = 0x3  # REPLACE_IF_EXISTS | POSIX_SEMANTICS
    info.FileNameLength = len(name)
    ctypes.memmove(ctypes.addressof(buffer) + offset, name, len(name))
    handle = _create_file(str(source), 0x10000, 0x7, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    unsupported = False
    try:
        if not _set_file_info(handle, 22, buffer, len(buffer)):  # FileRenameInfoEx
            error = ctypes.get_last_error()
            # Other filesystems / older Windows may not support this API.
            # Preserve the original atomic-replace behavior, never overwrite.
            unsupported = error in (1, 50, 87)
            if not unsupported:
                raise ctypes.WinError(error)
    finally:
        _close_handle(handle)
    if unsupported:
        return source.replace(target)


def uid():
    return datetime.now().strftime('%Y%m%d_%H%M%S_%f')


def _retry_permission(operation):
    # Windows may briefly deny opens/replaces while another process closes a
    # shared file. Bound the wait; persistent denial and bad JSON remain errors.
    for delay in (.005, .01, .02, .04, .08, .1):
        try:
            return operation()
        except PermissionError:
            time.sleep(delay)
    return operation()


def read_json(path, default=None):
    p = Path(path)
    try:
        text = _retry_permission(lambda: _read_text(p))
    except FileNotFoundError:
        return default
    return json.loads(text)


def write_json(path, value):
    p = Path(path)
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_name('.' + p.name + '.' + uuid.uuid4().hex + '.tmp')
    created = False
    try:
        # Exclusive creation retains normal open()/umask permissions and cannot
        # overwrite another writer's staging file.
        with temp.open('x', encoding='utf-8') as stream:
            created = True
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        _retry_permission(lambda: _replace_file(temp, p))
    finally:
        if created:
            try:
                _retry_permission(lambda: temp.unlink(missing_ok=True))
            except OSError:
                # Cleanup must not replace the original write/replace failure.
                pass


def local(relative):
    p = (ROOT / relative).resolve()
    if p != ROOT and ROOT not in p.parents:
        raise ValueError('Path must remain inside FluxScope')
    return p


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def archive(path, reason='replace'):
    p = Path(path)
    if p.exists():
        dest = ROOT / 'Archive' / (uid() + '_' + reason) / p.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(p), str(dest))
        return str(dest.relative_to(ROOT))


def snapshot(dest):
    """Freeze executable code, configuration and docs for every run."""
    dest = Path(dest)
    manifest = {}
    for folder in ['app', 'models', 'web', 'config', 'AGENT']:
        base=ROOT if folder=='config' else CODE_ROOT
        for p in (base / folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:
                rel = p.relative_to(base)
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(p), str(target))
                manifest[str(rel).replace('\\', '/')] = sha(p)
    shutil.copy2(str(CODE_ROOT / 'main.py'), str(dest / 'main.py'))
    manifest['main.py'] = sha(CODE_ROOT / 'main.py')
    write_json(dest / 'SHA256.json', manifest)


def catalog():
    return read_json(ROOT / 'config/catalog.json', {'models': [], 'weights': [], 'datasets': []})
