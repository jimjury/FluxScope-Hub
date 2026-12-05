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
assert (deploy.APP/'current/VERSION').read_text().strip()==__import__('pathlib').Path('VERSION').read_text().strip()
assert deploy.config()['bind']=='127.0.0.1'
PY
sudo /usr/bin/python3 -B huawei/deploy.py install "$src" "$hash" "$b" 192.0.2.10
sudo /usr/bin/python3 -B "$ctl" rollback
sudo /usr/bin/python3 -B "$ctl" status | python -c "import sys,json; r=json.load(sys.stdin); assert r['active'] and r['commit']=='a'*40 and not r['public']"
sudo /usr/bin/python3 -B "$ctl" stop
sudo /usr/bin/python3 -B "$ctl" start
sudo /usr/bin/python3 -B - <<'PY'
import sys
sys.path.insert(0,'/opt/fluxscope-huawei/current/huawei')
import deploy
assert deploy.health()['counts']=={'models':1,'weights':1,'datasets':1}
PY
echo 'PASS: isolated Linux systemd installation, authenticated TLS, import, upgrade, rollback and start/stop'
