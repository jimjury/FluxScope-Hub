"""Actual control-file concurrency plus bounded error/atomic-write contracts."""
import errno
import json
import os
import stat
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app import storage


class StorageIO(unittest.TestCase):
    def test_unicode_bom_missing_and_invalid_json_are_distinct(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'control.json'
            with patch.object(storage.time,'sleep') as sleep:
                self.assertEqual(storage.read_json(target,{'missing':True}),{'missing':True})
                sleep.assert_not_called()
            target.write_text('\ufeff'+json.dumps({'label':'暂停','stop':False}),encoding='utf-8')
            self.assertEqual(storage.read_json(target),{'label':'暂停','stop':False})
            target.write_text('{broken',encoding='utf-8')
            with self.assertRaises(json.JSONDecodeError):storage.read_json(target,{})

    def test_transient_read_permission_retains_real_control_values(self):
        values=[PermissionError(errno.EACCES,'sharing'),PermissionError(errno.EACCES,'sharing'),' {"stop": true, "paused": false}']
        with patch.object(storage,'_read_text',side_effect=values) as read,patch.object(storage.time,'sleep') as sleep:
            self.assertEqual(storage.read_json('control.json',{}),{'stop':True,'paused':False})
            self.assertEqual(read.call_count,3)
            self.assertEqual(sleep.call_count,2)

    def test_persistent_permission_and_other_io_failures_are_not_hidden(self):
        for error,expected in ((PermissionError(errno.EACCES,'persistent'),7),(OSError(errno.EIO,'disk failure'),1)):
            with patch.object(storage,'_read_text',side_effect=error) as read,patch.object(storage.time,'sleep') as sleep:
                with self.assertRaises(type(error)):storage.read_json('control.json',{'stop':False})
                self.assertEqual(read.call_count,expected)
                self.assertEqual(sleep.call_count,expected-1)

    def test_transient_replace_retries_complete_staged_bytes(self):
        original=storage._replace_file
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'control.json';storage.write_json(target,{'stop':False})
            calls=[]
            def replace(path,destination):
                calls.append((path,destination))
                if len(calls)<3:raise PermissionError(errno.EACCES,'sharing')
                return original(path,destination)
            with patch.object(storage,'_replace_file',replace),patch.object(storage.time,'sleep'):
                storage.write_json(target,{'stop':True,'label':'已停止'})
            self.assertEqual(storage.read_json(target),{'stop':True,'label':'已停止'})
            self.assertEqual(len(calls),3)
            self.assertEqual(len({str(p) for p,_ in calls}),1)
            self.assertEqual(list(Path(folder).glob('*.tmp')),[])

    def test_failed_replace_and_nan_preserve_old_file_and_clean_staging(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'control.json';storage.write_json(target,{'version':1})
            original=target.read_bytes()
            with patch.object(storage,'_replace_file',side_effect=PermissionError(errno.EACCES,'persistent')) as replace,patch.object(storage.time,'sleep'):
                with self.assertRaises(PermissionError):storage.write_json(target,{'version':2})
                self.assertEqual(replace.call_count,7)
            self.assertEqual(target.read_bytes(),original)
            self.assertEqual(list(Path(folder).glob('*.tmp')),[])
            with self.assertRaises(ValueError):storage.write_json(target,{'bad':float('nan')})
            self.assertEqual(target.read_bytes(),original)
            self.assertEqual(list(Path(folder).glob('*.tmp')),[])

    def test_live_reader_allows_replace_and_retains_complete_old_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'片段控制🚗.json'
            before={'stop':False,'label':'原控制文件','payload':list(range(64))}
            after={'stop':True,'label':'更新控制文件','payload':list(range(64,128))}
            storage.write_json(target,before)
            with storage._open_text(target) as reader:
                # Keep the actual OS handle open across replacement. There is
                # no sleep, mock, or reliance on a favorable thread schedule.
                first=reader.read(1)
                storage.write_json(target,after)
                self.assertEqual(json.loads(first+reader.read()),before)
                self.assertEqual(storage.read_json(target),after)

    @unittest.skipUnless(os.name=='nt','Windows API compatibility')
    def test_windows_unsupported_api_closes_source_before_atomic_fallback(self):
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

    @unittest.skipUnless(os.name=='nt','Windows read-only attribute contract')
    def test_windows_readonly_target_still_fails_without_overwrite(self):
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

    def test_actual_readers_and_two_atomic_writers_never_observe_torn_control(self):
        errors=[];counts={'reads':0,'a':0,'b':0};done=threading.Event()
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'control.json';storage.write_json(target,{'stamp':'initial','payload':['initial']*32})
            def reader():
                try:
                    while not done.is_set():
                        value=storage.read_json(target)
                        if not isinstance(value,dict) or value['payload']!=[value['stamp']]*32:
                            raise AssertionError('Missing or mixed control data')
                        counts['reads']+=1
                except BaseException as error:errors.append(error);done.set()
            def writer(name):
                try:
                    for i in range(150):
                        if done.is_set():break
                        stamp=name+str(i);storage.write_json(target,{'stamp':stamp,'payload':[stamp]*32});counts[name]+=1
                except BaseException as error:errors.append(error);done.set()
            threads=[threading.Thread(target=reader,daemon=True),*[threading.Thread(target=writer,args=(name,),daemon=True) for name in ('a','b')]]
            for thread in threads:thread.start()
            try:
                for thread in threads[1:]:thread.join(timeout=20)
                self.assertTrue(all(not thread.is_alive() for thread in threads[1:]),'writer timeout')
            finally:
                done.set()
                for thread in threads:thread.join(timeout=2)
            self.assertEqual(errors,[])
            self.assertEqual((counts['a'],counts['b']),(150,150))
            self.assertGreater(counts['reads'],0)
            self.assertEqual(list(Path(folder).glob('*.tmp')),[])


if __name__=='__main__':unittest.main()
