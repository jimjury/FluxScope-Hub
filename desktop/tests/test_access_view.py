import sys
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'desktop'),str(ROOT/'tools')]
from access_view import expiry_value,credential_state


class AccessViewTests(unittest.TestCase):
    def test_duration_permanent_and_custom(self):
        self.assertIsNone(expiry_value('������Ч',now=100))
        self.assertEqual(expiry_value('30��',now=100),100+30*86400)
        self.assertEqual(expiry_value('�Զ���','2','��',now=100),100+14*86400)
        for n in ('0','-1','1.5','nan','100000'):
            with self.assertRaises(ValueError):expiry_value('�Զ���',n,now=100)
    def test_explicit_time_and_scope_status(self):
        with self.assertRaises(ValueError):expiry_value('ָ��ʱ��',absolute='bad')
        k={'revoked':0,'expires':None,'paused':0,'disconnected':0}
        self.assertEqual(credential_state(k),'��Ч');k['paused']=1;self.assertEqual(credential_state(k),'����ͣ')
        k['expires']=10;self.assertEqual(credential_state(k,now=20),'�ѵ���');k['revoked']=1;self.assertEqual(credential_state(k),'�ѳ���')
