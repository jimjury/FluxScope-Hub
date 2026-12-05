import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from version_policy import validate

class VersionPolicyTests(unittest.TestCase):
    def test_patch_all_components(self):
        for component in ('esp32','full','manager','flasher','pc','service'):
            validate(component,'1.2.2','1.2.3')
            validate(component,'1.2.9','1.2.10')
            for v in ('1.3.0','2.0.0','1.2.2','1.2.4','1.2.1','01.2.3'):
                with self.assertRaises(ValueError):validate(component,'1.2.2',v)
    def test_scoped_correction(self):
        validate('esp32','1.3.0','1.2.3')
        validate('esp32','1.2.3','1.2.4')
        for component in ('full','manager','flasher','pc','service'):
            with self.assertRaises(ValueError):validate(component,'1.3.0','1.2.3')
        with self.assertRaises(ValueError):validate('esp32','1.3.1','1.2.3')
if __name__=='__main__': unittest.main()
