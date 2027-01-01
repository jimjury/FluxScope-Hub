from pathlib import Path
import json,subprocess,xml.etree.ElementTree as ET,zipfile,hashlib
import argparse,os
parser=argparse.ArgumentParser(description="Infer exact instrumentation API keeps from compiled Release classfiles. Run release JVM/lint and assembleReleaseAndroidTest first.")
parser.add_argument('--output-dir',type=Path,required=True)
parser.add_argument('--sdk',type=Path,default=Path(os.environ.get('ANDROID_HOME','')))
parser.add_argument('--java-home',type=Path,default=Path(os.environ.get('JAVA_HOME','')))
args=parser.parse_args()
root=args.output_dir.resolve();root.mkdir(parents=True,exist_ok=True)
repo=Path(__file__).resolve().parents[2];build=repo/'android/app/build'
c={'java_home':str(args.java_home),'sdk_root':str(args.sdk)}
def libraries(path):
 graph=ET.parse(path.with_name('release-artifact-dependencies.xml')).getroot().find('package')
 if graph is None: graph=ET.parse(path.with_name('release-artifact-dependencies.xml')).getroot().find('runtime')
 assert graph is not None, 'No runtime dependency graph'
 names={e.get('name') for e in graph.iter('dependency')}
 result={}
 for e in ET.parse(path).getroot():
  if e.get('jars') and e.get('name') in names:result[e.get('resolved',e.get('name'))]=[Path(x) for x in e.get('jars').split(';')]
 return result
app=libraries(build/'intermediates/lint_report_lint_model/release/generateReleaseLintReportModel/release-artifact-libraries.xml')
test=libraries(build/'intermediates/android_test_lint_model/release/generateReleaseAndroidTestLintModel/release-artifact-libraries.xml')
def pack(output,jars,dirs,excluded=set()):
 entries={}
 for p in jars:
  assert p.is_file(),p
  with zipfile.ZipFile(p) as z:
   for n in z.namelist():
    if n.endswith('.class') and n not in excluded:entries.setdefault(n,z.read(n))
 for folder in dirs:
  assert folder.is_dir(),folder
  for p in folder.rglob('*.class'):
   n=p.relative_to(folder).as_posix()
   if n not in excluded:entries[n]=p.read_bytes()
 with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
  for n,data in sorted(entries.items()):z.writestr(n,data)
 return set(entries)
app_dirs=[build/'intermediates/built_in_kotlinc/release/compileReleaseKotlin/classes',build/'intermediates/javac/release/compileReleaseJavaWithJavac/classes']
test_dirs=[build/'intermediates/built_in_kotlinc/releaseAndroidTest/compileReleaseAndroidTestKotlin/classes']
app_jars=[p for items in app.values() for p in items]+[p for p in build.rglob('R.jar') if 'release' in p.parts]
test_jars=[p for k,items in test.items() if k not in app for p in items]+[p for p in build.rglob('R.jar') if 'releaseAndroidTest' in p.parts]
target=root/'trace-app-classes.jar';source=root/'trace-test-classes.jar'
target_classes=pack(target,app_jars,app_dirs);source_classes=pack(source,test_jars,test_dirs,target_classes)
print('Classfile inputs: target',len(target_classes),'test',len(source_classes),flush=True)
output=root/'inferred-test-abi.pro';jar=Path(c['sdk_root'])/'build-tools/37.0.0/lib/d8.jar'
args=[str(Path(c['java_home'])/('bin/java.exe' if os.name=='nt' else 'bin/java')),'-Xmx3g','-cp',str(jar),'com.android.tools.r8.tracereferences.TraceReferences','--keep-rules','--lib',str(Path(c['sdk_root'])/'platforms/android-37.2/android.jar'),'--source',str(source),'--target',str(target),'--output',str(output),'--map-diagnostics:MissingDefinitionsDiagnostic','error','warning']
p=subprocess.run(args,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
(root/'trace-reference-diagnostics.txt').write_text(p.stdout+'\n'+p.stderr,encoding='utf-8')
assert p.returncode==0,p.stderr[-3000:]
s=output.read_text().replace('-keep ', '-keep,allowaccessmodification ');assert s.count('-keep')>0
output.write_text(s,encoding='utf-8')
print('Inferred keep classes',s.count('-keep'),'bytes',len(s),'lines',len(s.splitlines()));print(s[:1600]);print('Diagnostics lines',len(p.stderr.splitlines()))
(root/'trace-input-provenance.json').write_text(json.dumps({'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'target_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'app_libraries':sorted(app),'test_libraries':sorted(set(test)-set(app)),'rules_sha256':hashlib.sha256(output.read_bytes()).hexdigest()},indent=2))
