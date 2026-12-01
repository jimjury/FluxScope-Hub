from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys
import unittest
from unittest.mock import patch
from app.validation import execute_case, isolated_env, test_cases


class SafeValidation(unittest.TestCase):
    def test_environment_has_no_cross_interpreter_paths(self):
        with patch.dict(os.environ,{'PYTHONPATH':'other-runtime','PYTHONHOME':'other-prefix'}):
            env=isolated_env()
        self.assertNotIn('PYTHONPATH',env);self.assertNotIn('PYTHONHOME',env)
        self.assertEqual(env['OMP_NUM_THREADS'],'1')

    def test_discovery_parses_source_without_importing_native_modules(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'test_fixture.py'
            p.write_text("raise RuntimeError('must not import during discovery')\nclass Checks:\n    def test_one(self): pass\n",encoding='utf-8')
            self.assertEqual(test_cases(tmp),['test_fixture.Checks.test_one'])

    def test_child_success_is_isolated(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();(root/'tests').mkdir();(root/'logs').mkdir()
            (root/'tests/test_fixture.py').write_text("import os,unittest\nclass Checks(unittest.TestCase):\n    def test_ok(self):\n        self.assertNotIn('PYTHONPATH',os.environ)\n        self.assertNotIn('PYTHONHOME',os.environ)\n",encoding='utf-8')
            with patch.dict(os.environ,{'PYTHONPATH':'different_runtime','PYTHONHOME':'invalid_parent_prefix'}):
                result=execute_case(sys.executable,'test_fixture.Checks.test_ok',root/'logs',10,root)
            self.assertEqual(result['status'],'PASS',result)

    def test_expected_failure_and_timeout_are_not_retried(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();(root/'tests').mkdir();(root/'logs').mkdir()
            (root/'tests/test_fixture.py').write_text("import time,unittest\nclass Checks(unittest.TestCase):\n    def test_fail(self): self.fail('fixture failure')\n    def test_slow(self): time.sleep(10)\n",encoding='utf-8')
            failure=execute_case(sys.executable,'test_fixture.Checks.test_fail',root/'logs',10,root)
            self.assertEqual(failure['status'],'FAIL',failure)
            timeout=execute_case(sys.executable,'test_fixture.Checks.test_slow',root/'logs',.2,root)
            self.assertEqual(timeout['status'],'TIMEOUT',timeout)
            self.assertLess(timeout['seconds'],5)

if __name__=='__main__':unittest.main()
