"""The test-side URL contract must reject wrong jobs without depending on query order/hash."""
import unittest
from urllib.parse import urlsplit
from browser_navigation import saved_run_matches

class SavedRunNavigation(unittest.TestCase):
    def test_task_identity_and_query_order(self):
        origin=urlsplit('https://fixture.test/compute.html');run='RUN_remote_original'
        cases=[
            ('https://fixture.test/fluxscope/?run='+run, 'soc',True),
            ('https://fixture.test/fluxscope/?run='+run+'#tab=studio','soc',True),
            ('https://fixture.test/fluxscope/?profile=soh&run='+run+'#tab=studio','soh',True),
            ('https://fixture.test/fluxscope/?run='+run+'&profile=soh','soh',True),
            ('https://fixture.test/fluxscope/?run='+run+'&profile=soh','soc',False),
            ('https://fixture.test/fluxscope/?run=other','soc',False),
            ('https://fixture.test/fluxscope/?run='+run+'_sample_20','soc',False),
            ('https://other.test/fluxscope/?run='+run,'soc',False),
            ('http://fixture.test/fluxscope/?run='+run,'soc',False),
            ('https://fixture.test/health?run='+run,'soc',False),
            ('https://fixture.test/fluxscope/?run='+run+'&run=other','soc',False),
            ('https://fixture.test/fluxscope/?run='+run+'&run=','soc',False),
            ('https://fixture.test/fluxscope/?run=','soc',False),
            ('https://fixture.test/fluxscope/?run='+run+'&profile=','soc',False),
            ('https://fixture.test/fluxscope/?run='+run+'&profile=soc&profile=soh','soc',False),
        ]
        for url,profile,expected in cases:
            with self.subTest(url=url,profile=profile):self.assertEqual(saved_run_matches(url,origin,expected_run=run,profile=profile),expected)

if __name__=='__main__':unittest.main()
