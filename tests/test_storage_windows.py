"""Windows-only API contracts; common storage cases stay in isolated validation."""
from pathlib import Path
import os
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
from app import storage


@unittest.skipUnless(os.name=='nt','Windows API contracts run in the Windows job')
class WindowsStorageIO(unittest.TestCase):
    def test_unsupported_api_closes_source_before_atomic_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'control.json'
            storage.write_json(target,{'stop':False})
            def unsupported(*args):
                storage.ctypes.set_last_error(50)
                return 0
            with patch.object(storage,'_set_file_info',side_effect=unsupported) as api,patch.object(storage,'_close_handle',wraps=storage._close_handle) as close:
                storage.write_json(target,{'stop':True})
                self.assertEqual(api.call_count,1)
                self.assertEqual(close.call_count,1)
            self.assertEqual(storage.read_json(target),{'stop':True})
            self.assertEqual(list(Path(folder).glob('*.tmp')),[])

    def test_readonly_target_still_fails_without_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'control.json'
            storage.write_json(target,{'stop':False})
            before=target.read_text(encoding='utf-8')
            mode=target.stat().st_mode
            try:
                target.chmod(stat.S_IREAD)
                self.assertTrue(target.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY,'fixture did not become read-only')
                with patch.object(storage.time,'sleep'):
                    with self.assertRaises(PermissionError):storage.write_json(target,{'stop':True})
            finally:
                target.chmod(mode)
            self.assertEqual(target.read_text(encoding='utf-8'),before)
            self.assertEqual(list(Path(folder).glob('*.tmp')),[])


if __name__=='__main__':unittest.main()
