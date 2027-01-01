from pathlib import Path
import json,os,sys,xml.etree.ElementTree as ET,hashlib
root=Path(__file__).resolve().parents[2];folder=Path(sys.argv[1]);reports=root/'reports/android-app-release'
result=ET.parse(reports/'test-output/release-results.xml').getroot()
assert int(result.attrib['tests'])==7 and all(int(result.attrib.get(k,0))==0 for k in ['failures','errors','skipped'])
assert result.attrib['application_id']=='com.fluxscope.android' and result.attrib['debuggable']=='false'
assert result.attrib['source_commit']==os.environ['GITHUB_SHA'] and result.attrib['version']==(root/'android/VERSION').read_text().strip()
assert len(list((reports/'test-output/screenshots').glob('*.png')))==16
suites=[ET.parse(p).getroot() for p in (root/'android/app/build/test-results/testReleaseUnitTest').glob('TEST-*.xml')]
assert sum(int(s.attrib['tests']) for s in suites)==38
assert all(int(s.attrib['failures'])+int(s.attrib['errors'])+int(s.attrib.get('skipped',0))==0 for s in suites)
lint=json.loads((root/'android/app/build/reports/lint-results-release.sarif').read_text())
assert not [r for run in lint['runs'] for r in run.get('results',[]) if r.get('level')=='error']
m=json.loads((folder/'android-release-manifest.json').read_text());assert m['source_commit']==os.environ['GITHUB_SHA']
m['validation']={'unit_tests':38,'android_instrumented_tests':7,'failures':0,'lint_errors':0,'release_apk_tested':True,'run_url':'https://github.com/'+os.environ['GITHUB_REPOSITORY']+'/actions/runs/'+os.environ['GITHUB_RUN_ID'],'physical_device_validated':False}
# The production-signed instrumentation APK must never be a public release asset.
m['files'].pop('instrumentation')
manifest=folder/'android-release-manifest.json';manifest.write_text(json.dumps(m,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
names=[m['files']['application']['name'],'android-release-manifest.json','RELEASE_NOTES_CN.md']
(folder/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256((folder/n).read_bytes()).hexdigest()+'  '+n+'\n' for n in names))
(reports/'validation.json').write_text(json.dumps(m,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('Exact production-signed release: 38 unit tests, 7 Android tests, lint and 16 screenshots PASS')
