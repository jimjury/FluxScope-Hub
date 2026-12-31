"""Exercise the source-index publisher with isolated fake remote commands."""
import json,os,shutil,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FAKE='''#!/usr/bin/env python3
import os,sys,json
from pathlib import Path
a=sys.argv[1:];name=Path(sys.argv[0]).name
with open(os.environ['CALLS'],'a') as f:f.write(json.dumps([name,*a])+'\\n')
if name=='gh':print(os.environ['MAIN_SHA']);sys.exit(0)
if a[0]=='fetch':sys.exit(0)
if a[:2]==['rev-parse','FETCH_HEAD']:print('parent');sys.exit(0)
if a[0]=='show':print(os.environ['CONCURRENT'] if a[1].startswith('FETCH_HEAD:') else os.environ['PREVIOUS']);sys.exit(0)
if a[0] in ('hash-object','mktree','commit-tree'):sys.stdin.read();print('object');sys.exit(0)
if a[0]=='push':sys.exit(int(os.environ.get('PUSH_FAIL','0')))
sys.exit(99)
'''
@unittest.skipIf(os.name=='nt' or not shutil.which('bash'),'Linux shell release gate')
class SourcePublication(unittest.TestCase):
 def run_case(self,previous='a'*40,main='b'*40,ref='refs/heads/main',fail=False,concurrent='b'*40):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   for name in ('git','gh'):(p/name).write_text(FAKE);(p/name).chmod(0o755)
   env=dict(os.environ,PATH=str(p)+os.pathsep+os.environ['PATH'],GITHUB_REF=ref,GITHUB_SHA='b'*40,GITHUB_REPOSITORY='fixture/repo',MAIN_SHA=main,PREVIOUS=previous,PUSH_FAIL='1' if fail else '0',CONCURRENT=concurrent,CALLS=str(p/'calls'))
   r=subprocess.run(['bash',str(ROOT/'tools/publish_source_index.sh')],env=env,text=True,capture_output=True,timeout=15)
   calls=[json.loads(x) for x in (p/'calls').read_text().splitlines()] if (p/'calls').exists() else []
   return r,calls
 def test_publish_only_source_ref_and_idempotent(self):
  r,c=self.run_case();self.assertEqual(r.returncode,0,r.stderr);self.assertEqual([x for x in c if x[1]=='push'],[['git','push','origin','object:refs/heads/source-stable']])
  r,c=self.run_case(previous='b'*40);self.assertEqual(r.returncode,0);self.assertFalse(any(x[1]=='push' for x in c))
 def test_reject_stale_main_nonmain_and_invalid_previous(self):
  for args in ({'main':'c'*40},{'ref':'refs/heads/candidate'},{'previous':'invalid'}):
   r,c=self.run_case(**args);self.assertNotEqual(r.returncode,0);self.assertFalse(any(x[1]=='push' for x in c))
 def test_only_identical_concurrent_publication_is_accepted(self):
  r,_=self.run_case(fail=True);self.assertEqual(r.returncode,0,r.stderr)
  r,_=self.run_case(fail=True,concurrent='c'*40);self.assertNotEqual(r.returncode,0)
class SourceWorkflowContract(unittest.TestCase):
 @unittest.skipUnless(shutil.which('bash'),'Bash is required for the actual workflow shell line')
 def test_version_file_normalized_before_source_publication_gate(self):
  workflow=(ROOT/'.github/workflows/source-only-release.yml').read_text()
  line=next(x.strip() for x in workflow.splitlines() if x.strip().startswith('current=$('))
  command=line+'\npython tools/version_policy.py esp32 1.2.31 "$current"\nprintf %s "$current"'
  fixtures=(b'1.2.32\n',b'1.2.32\r\n',b'\xef\xbb\xbf1.2.32\r\n',b' 1.2.32 \r\n\r\n')
  for data in fixtures:
   with self.subTest(data=data),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);(root/'firmware').mkdir();(root/'tools').mkdir()
    (root/'firmware/VERSION').write_bytes(data)
    shutil.copyfile(ROOT/'tools/version_policy.py',root/'tools/version_policy.py')
    result=subprocess.run(['bash','-eu','-c',command],cwd=root,text=True,capture_output=True,timeout=15)
    self.assertEqual(result.returncode,0,result.stderr)
    self.assertTrue(result.stdout.endswith('1.2.32'),repr(result.stdout))
  self.assertIn('test "$version" = "$current"',workflow)
  self.assertNotIn('$(cat firmware/VERSION)',workflow)
 def test_called_after_released_byte_validation(self):
  for file,marker in [('publish_esp32.sh','cmp "dist/$asset"')]:
   s=(ROOT/'tools'/file).read_text();self.assertGreater(s.index('bash tools/publish_source_index.sh'),s.index(marker))
  self.assertNotIn('bash tools/publish_source_index.sh',(ROOT/'tools/publish_desktop.sh').read_text())
  workflow=(ROOT/'.github/workflows/source-only-release.yml').read_text()
  self.assertIn('needs: validation',workflow)
  self.assertIn('uses: ./.github/workflows/source-validation.yml',workflow)
  validation=(ROOT/'.github/workflows/source-validation.yml').read_text()
  self.assertIn('contents: read',validation)
  for gate in ('regression:','storage:','desktop-validation:'):self.assertIn(gate,validation)
  self.assertIn('uses: ./.github/workflows/hub3-tests.yml',validation)
  self.assertIn('uses: ./.github/workflows/desktop-validation.yml',validation)
  self.assertNotIn('contents: write',validation)
  self.assertNotIn('publish_source_index.sh',validation)
  self.assertLess(workflow.index('python tools/version_policy.py'),workflow.index('deferred_to_signed_firmware'))
if __name__=='__main__':unittest.main()
