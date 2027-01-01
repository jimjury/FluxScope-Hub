"""Verify only the exact main-source APKs staged in our unpublished Android release."""
from pathlib import Path
import os,json,re,subprocess,hashlib,sys
ROOT=Path(__file__).resolve().parents[2]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(folder):
 folder=Path(folder);m=json.loads((folder/'android-release-manifest.json').read_text())
 version=(ROOT/'android/VERSION').read_text().strip();assert re.fullmatch(r'\d+\.\d+\.\d+',version)
 code=int((ROOT/'android/VERSION_CODE').read_text().strip())
 assert m['component']=='android' and m['version']==version and m['version_code']==code
 assert m['application_id']=='com.fluxscope.android' and m['source_commit']==os.environ['GITHUB_SHA']
 assert m['tag']=='android-v'+version and m['tag']==os.environ['FLUXSCOPE_RELEASE_TAG']
 cert=(ROOT/'android/signing-certificate.sha256').read_text().strip()
 assert m['certificate_sha256']==cert
 sdk=Path(os.environ['ANDROID_HOME'])/'build-tools/37.0.0';results={}
 for role,name in [('application','FluxScope-Android-V'+version+'.apk'),('instrumentation','FluxScope-Android-instrumentation-V'+version+'.apk')]:
  p=folder/name;expected=m['files'][role];assert expected['name']==name and p.stat().st_size==expected['bytes'] and digest(p)==expected['sha256']
  signer=subprocess.check_output([str(sdk/'apksigner'),'verify','--verbose','--print-certs',str(p)],text=True)
  assert re.search(r'(?m)^Number of signers:\s*1\s*$',signer)
  assert {x.lower() for x in re.findall(r'certificate SHA-256 digest:\s*([0-9a-fA-F]{64})',signer)}=={cert}
  package=subprocess.check_output([str(sdk/'aapt2'),'dump','badging',str(p)],text=True)
  if role=='application':
   assert "name='com.fluxscope.android'" in package and "versionCode='"+str(code)+"'" in package and "versionName='"+version+"'" in package
   assert 'application-debuggable' not in package
  else:
   assert "name='com.fluxscope.android.test'" in package
  results[role]={'sha256':digest(p),'bytes':p.stat().st_size}
 (folder/'verified-inputs.json').write_text(json.dumps({'source_commit':m['source_commit'],'certificate_sha256':cert,'files':results},indent=2))
 return m
if __name__=='__main__':verify(sys.argv[1]);print('Main source, production package/version, non-debuggable flag, both APK signatures and bytes verified')
