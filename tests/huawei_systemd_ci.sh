#!/usr/bin/env bash
# This test is for a disposable Linux GitHub runner, NOT the user's existing server.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == "true" ]] || { echo "CI-only integration test"; exit 2; }
test "$(ps -p 1 -o comm=)" = systemd
st=/root/.fluxscope-huawei-staging
archive=/tmp/huawei-ci-source.zip
git archive --format=zip --prefix=FluxScope-Hub/ HEAD > "$archive"
src="$st/11111111111111111111111111111111.zip"
assets="$st/22222222222222222222222222222222.zip"
sudo install -d -m 700 "$st"
sudo install -m 600 "$archive" "$src"
hash=$(sha256sum "$archive" | cut -d' ' -f1)
a=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
b=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
cleanup(){ sudo systemctl stop fluxscope-huawei.service || true; sudo systemctl disable --now fluxscope-huawei-renew.timer || true; }
trap cleanup EXIT
sudo /usr/bin/python3 -B huawei/deploy.py install "$src" "$hash" "$a" 192.0.2.10
ctl=/opt/fluxscope-huawei/current/huawei/deploy.py
sudo /usr/bin/python3 -B "$ctl" status
sudo -u fluxscope-huawei test ! -r /var/lib/fluxscope-huawei/tls/ca.key
python - <<'PY'
import zipfile,json,hashlib
data=b'V,I,T,SOC\n3.9,0,25,0.99\n'
weight=b'synthetic artifact only: never execute'
c={'models':[{'id':'m','name':'fixture','architecture':'GRU','features':['V','I','T'],'adapter':'builtin','outputs':[{'id':'SOC'}]}],'weights':[{'id':'w','name':'fixture weight','model_id':'m','path':'library/weights/w.bin','sha256':hashlib.sha256(weight).hexdigest()}],'datasets':[{'id':'d','name':'fixture data','kind':'normalized','columns':['V','I','T','SOC'],'path':'library/datasets/d.csv','rows':1}]}
with zipfile.ZipFile('/tmp/huawei-ci-assets.zip','w') as z:
 z.writestr('SOC_View/config/catalog.json',json.dumps(c))
 z.writestr('SOC_View/library/weights/w.bin',weight)
 z.writestr('SOC_View/library/datasets/d.csv',data)
PY
sudo install -m 600 /tmp/huawei-ci-assets.zip "$assets"
sudo /usr/bin/python3 -B "$ctl" import "$assets" "$(sha256sum /tmp/huawei-ci-assets.zip | cut -d' ' -f1)"
sudo /usr/bin/python3 -B - <<'PY'
import sys
sys.path.insert(0,'/opt/fluxscope-huawei/current/huawei')
import deploy
assert deploy.health()['counts']=={'models':1,'weights':1,'datasets':1}
assert not deploy.health()['compute_enabled']
import base64,subprocess,pwd,json
controller=str(deploy.APP/'current/huawei/deploy.py')
def rpc(method,*args):
    payload=base64.b64encode(json.dumps(dict(method=method,args=args,kwargs={})).encode()).decode()
    return json.loads(subprocess.check_output(['/usr/bin/python3','-B',controller,'access',payload]))
snapshot,supported=rpc('read_snapshot');assert supported
assert (deploy.STATE/'runtime/access-control.sqlite3').stat().st_uid==pwd.getpwnam(deploy.USER).pw_uid
rpc('set_policy',{'resource':True,'compute':False},snapshot['policy_version'])
subprocess.run(['/usr/bin/python3','-B',controller,'restart'],check=True)
assert deploy.health()['counts']=={'models':1,'weights':1,'datasets':1}
snapshot,supported=rpc('read_snapshot');assert supported and snapshot['strict']['resource']
rpc('set_policy',{'resource':False,'compute':False},snapshot['policy_version'])
assert (deploy.APP/'current/VERSION').read_text().strip()==__import__('pathlib').Path('VERSION').read_text().strip()
assert deploy.config()['bind']=='127.0.0.1'
PY
sudo /usr/bin/python3 -B huawei/deploy.py install "$src" "$hash" "$b" 192.0.2.10
sudo /usr/bin/python3 -B - <<'PY'
import sys,json,base64,subprocess
from pathlib import Path
sys.path.insert(0,'/opt/fluxscope-huawei/current/huawei')
import deploy
controller=str(deploy.APP/'current/huawei/deploy.py')
def rpc(method,*args):
    payload=base64.b64encode(json.dumps(dict(method=method,args=args,kwargs={})).encode()).decode()
    return json.loads(subprocess.check_output(['/usr/bin/python3','-B',controller,'access',payload]))
snapshot=rpc('snapshot');rpc('set_policy',{'resource':True,'compute':False},snapshot['policy_version'])
assert rpc('compatibility')['required']
marker=deploy.APP/'releases'/('a'*40)/'huawei/compatibility.json';saved=marker.read_bytes();marker.unlink()
try:
    result=subprocess.run(['/usr/bin/python3','-B',controller,'rollback'],capture_output=True,text=True)
    assert result.returncode and '不支持当前客户端授权' in result.stderr,result
    assert (deploy.APP/'current').resolve().name=='b'*40
    assert deploy.health()['status']=='ok'
finally:marker.write_bytes(saved);marker.chmod(0o644)
# A compatible previous release retains and enforces the same strict policy.
subprocess.run(['/usr/bin/python3','-B',controller,'rollback'],check=True)
assert rpc('snapshot')['strict']['resource'] and deploy.health()['status']=='ok'
snapshot=rpc('snapshot');rpc('set_policy',{'resource':False,'compute':False},snapshot['policy_version'])
# With no managed clients or strict rules, the legacy authenticated-summary
# contract remains usable; it is never presented as a current source identity.
legacy=deploy.APP/'releases'/('b'*40)/'huawei/compatibility.json';saved=legacy.read_bytes();legacy.unlink()
try:
    subprocess.run(['/usr/bin/python3','-B',controller,'rollback'],check=True)
    assert (deploy.APP/'current').resolve().name=='b'*40
    result=deploy.health(legacy_rollback=True)
    assert result['identity_status']=='LEGACY_UNVERIFIED' and result['counts']['datasets']==1
finally:legacy.write_bytes(saved);legacy.chmod(0o644)
subprocess.run(['/usr/bin/python3','-B',controller,'rollback'],check=True)
PY
sudo /usr/bin/python3 -B "$ctl" status | python -c "import sys,json; r=json.load(sys.stdin); assert r['active'] and r['commit']=='a'*40 and not r['public']"
sudo /usr/bin/python3 -B "$ctl" stop
sudo /usr/bin/python3 -B "$ctl" start
sudo /usr/bin/python3 -B - <<'PY'
import sys
sys.path.insert(0,'/opt/fluxscope-huawei/current/huawei')
import deploy
assert deploy.health()['counts']=={'models':1,'weights':1,'datasets':1}
PY
# Exercise actual root-controlled mirror import and read-only TLS serving with a
# generated test signing key. Only this disposable CI process overrides trust.
sudo /usr/bin/python3 -B - <<'PY'
import sys,tempfile,zipfile,json,subprocess,urllib.request,urllib.error,ssl,hashlib,os,stat
from pathlib import Path
sys.path[:0]=['/opt/fluxscope-huawei/current/huawei','/opt/fluxscope-huawei/current/tools']
import deploy,ota_package as ota,ota_mirror as mirror
with tempfile.TemporaryDirectory() as work:
    work=Path(work);stage=work/'stage';stage.mkdir();web=work/'web'
    for name in ota.REQUIRED:
        path=web/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(name.encode())
    ota.build_bundle(web,stage/ota.ASSETS['web'])
    for profile in ('rndis','ncm'):(stage/ota.ASSETS[profile]).write_bytes(b'\xe9'+profile.encode())
    key=work/'key.pem';pub=work/'public.pem'
    subprocess.run(['openssl','ecparam','-name','prime256v1','-genkey','-noout','-out',str(key)],check=True)
    subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)],check=True)
    tag='huawei-fw-1.2.2'
    (stage/'ota-manifest.json').write_text(json.dumps(ota.manifest(stage,'1.2.2','a'*40,tag)))
    ota.sign(stage,key)
    package=deploy.STAGE/('3'*32+'.zip')
    def archive():
        with zipfile.ZipFile(package,'w') as z:
            z.writestr('firmware-release.txt',tag)
            for name in mirror.FILES:z.write(stage/name,name)
    archive()
    original=mirror.sync
    mirror.sync=lambda root,reader,channel:original(root,reader,pub.read_bytes(),channel=channel)
    deploy.import_ota(str(package),hashlib.sha256(package.read_bytes()).hexdigest())
    pointer=deploy.STATE/'ota-mirror/firmware-release.txt';old=pointer.read_bytes()
    # The running resource gateway must see the new mirror without restart.
    ctx=ssl.create_default_context(cafile=str(deploy.STATE/'tls/ca.pem'))
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
    def get(path):return op.open('https://127.0.0.1:8766'+path,timeout=10)
    # Test certificate is for the registered public IP; connect to loopback while
    # still validating that hostname using the same raw TLS method as deploy.health.
    import socket,http.client
    def local(path):
        with socket.create_connection(('127.0.0.1',8766),timeout=10) as raw:
            with ctx.wrap_socket(raw,server_hostname='192.0.2.10') as tls:
                tls.sendall(('GET '+path+' HTTP/1.1\r\nHost: 192.0.2.10\r\nConnection: close\r\n\r\n').encode())
                response=http.client.HTTPResponse(tls);response.begin()
                return response.status,response.read()
    assert local('/api/ota/firmware-release.txt')==(200,tag.encode())
    for name in mirror.FILES:assert local('/api/ota/'+tag+'/'+name)==(200,(stage/name).read_bytes())
    assert local('/api/resources')[0]==401
    assert local('/api/ota/'+tag+'/private.pem')[0]==404
    assert pointer.stat().st_uid==0 and stat.S_IMODE(pointer.stat().st_mode)==0o640
    (stage/'ota-manifest.sig').write_bytes(b'bad-signature')
    archive()
    try:deploy.import_ota(str(package),hashlib.sha256(package.read_bytes()).hexdigest());raise AssertionError('bad signature accepted')
    except ValueError:pass
    assert pointer.read_bytes()==old
    package.unlink()
PY
echo 'PASS: isolated systemd install/update/rollback, read-only TLS mirror, signature failure retains cache, resource auth preserved'

