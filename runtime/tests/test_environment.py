import os
import unittest
from unittest.mock import patch
from app.server import child_env

class EnvironmentIsolation(unittest.TestCase):
    def test_selected_interpreter_does_not_inherit_other_python_packages(self):
        with patch.dict(os.environ,{'PYTHONPATH':'other-runtime-packages','PYTHONHOME':'other-python-home','FLUX_TEST_KEEP':'yes'}):
            env=child_env()
        self.assertNotIn('PYTHONPATH',env)
        self.assertNotIn('PYTHONHOME',env)
        self.assertEqual(env['FLUX_TEST_KEEP'],'yes')
        self.assertEqual(env['PYTHONIOENCODING'],'utf-8')

if __name__=='__main__':unittest.main()
