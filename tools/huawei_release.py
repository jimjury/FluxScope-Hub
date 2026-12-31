"""Huawei-only component publication. Never mutate Hub main/latest or Hub indexes."""
import argparse,hashlib,json,os,re,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FILES={'manager':{'FluxScope-Huawei-Manager.exe'},'flasher':{'FluxScope-ESP32-Flasher.exe'},'pc':{'FluxScope-PC.exe'},'esp32':{'FluxScope-Hub-rndis.bin','FluxScope-Hub-ncm.bin'},'source':{'FluxScope-Huawei-Source.zip'}}
PREFIX={'esp32':'fw',**{c:c for c in FILES if c!='esp32'}}
BASELINE='1.2.1'
def version(component):
    return (ROOT/('firmware/VERSION' if component=='esp32' else 'desktop/versions/'+component)).read_text().strip()
def selected(value):
    result=list(FILES) if value=='all' else value.split(',')
    if not result or len(set(result))!=len(result) or not set(result)<=set(FILES):raise ValueError('Invalid publication scope')
    return result
def next_patch(prior,current):
    pattern=r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'
    if not re.fullmatch(pattern,prior) or not re.fullmatch(pattern,current):raise ValueError('Invalid version')
    a=tuple(map(int,prior.split('.')));b=tuple(map(int,current.split('.')))
    if b!=(a[0],a[1],a[2]+1):raise ValueError('Huawei component must increment its own PATCH by one')
def manifest(component,dist,commit):
    if component not in FILES or not re.fullmatch('[a-f0-9]{40}',commit):raise ValueError('Invalid component/commit')
    files={}
    for name in sorted(FILES[component]):
        data=(Path(dist)/name).read_bytes()
        if not 0<len(data)<=100*1024**2:raise ValueError('Missing or oversize asset')
        if name.endswith('.exe') and data[:2]!=b'MZ':raise ValueError('Invalid Windows executable')
        files[name]={'size':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    v=version(component)
    return {'schema':1,'component':component,'channel':'huawei','version':v,'commit':commit,'tag':'huawei-'+PREFIX[component]+'-'+v,'files':files}
def gh(args,payload=None,missing=False):
    command=['gh',*args]
    if payload is not None:command+=['--input','-']
    result=subprocess.run(command,input=None if payload is None else json.dumps(payload),capture_output=True,text=True,timeout=180)
    if result.returncode:
        if missing and ('HTTP 404' in result.stderr or 'Not Found (404)' in result.stderr):return None
        raise RuntimeError('GitHub publication failed: '+result.stderr[-1500:])
    return result.stdout
def api(path,payload=None,method=None,missing=False):
    args=['api',path]
    if method:args+=['--method',method]
    raw=gh(args,payload,missing=missing)
    return None if raw is None else json.loads(raw)
def stable(component):
    return 'huawei-'+('esp32-ota-stable' if component=='esp32' else component+'-stable')
def current_head(repo,branch):
    obj=api('repos/'+repo+'/git/ref/heads/'+branch,missing=True)
    return None if obj is None else obj['object']['sha']
def assert_current(repo,commit):
    if current_head(repo,'huawei-cloud')!=commit:raise ValueError('Stale Huawei build')
def snapshot(repo):
    latest=api('repos/'+repo+'/releases/latest')
    refs={b:current_head(repo,b) for b in ('main','manager-stable','flasher-stable','pc-stable','esp32-ota-stable')}
    return {'refs':refs,'latest':{k:latest[k] for k in ('id','tag_name')},'assets':[(a['id'],a['name'],a.get('digest')) for a in latest['assets']]}
def verify_release(repo,tag,expected):
    with tempfile.TemporaryDirectory() as work:
        gh(['release','download',tag,'--repo',repo,'--dir',work])
        paths={p.name:p for p in Path(work).iterdir()}
        if set(paths)!=set(expected):raise ValueError('Published asset inventory mismatch')
        for name,path in expected.items():
            if paths[name].read_bytes()!=Path(path).read_bytes():raise ValueError('Published bytes mismatch: '+name)
def release(repo,tag,commit,assets,title):
    existing=api('repos/'+repo+'/releases/tags/'+tag,missing=True)
    ref=current_head(repo,'huawei-cloud')
    if ref!=commit:raise ValueError('Stale Huawei publication')
    tagref=api('repos/'+repo+'/git/ref/tags/'+tag,missing=True)
    if tagref is None:api('repos/'+repo+'/git/refs',{'ref':'refs/tags/'+tag,'sha':commit},'POST')
    elif tagref['object']['sha']!=commit:raise ValueError('Immutable tag belongs to another commit')
    if existing is None:
        gh(['release','create',tag,*map(str,assets.values()),'--repo',repo,'--verify-tag','--title',title,'--notes','CI-verified Huawei component. Real ECS, USB, power-loss and client-machine acceptance remain separate.','--latest=false'])
    verify_release(repo,tag,assets)
def point(repo,component,tag,ota=False):
    branch=stable(component);parent=current_head(repo,branch)
    pointer='firmware-release.txt' if component=='esp32' else 'release.txt'
    tree=[{'path':pointer,'mode':'100644','type':'blob','content':tag}]
    # An unsigned USB release remains discoverable by the flasher, but the device
    # receives a signed OTA manifest only when the publication actually has one.
    obj=api('repos/'+repo+'/git/trees',{'tree':tree},'POST')
    commit=api('repos/'+repo+'/git/commits',{'message':'Huawei '+component+' '+tag,'tree':obj['sha'],'parents':[parent] if parent else []},'POST')
    if parent:api('repos/'+repo+'/git/refs/heads/'+branch,{'sha':commit['sha'],'force':False},'PATCH')
    else:api('repos/'+repo+'/git/refs',{'ref':'refs/heads/'+branch,'sha':commit['sha']},'POST')
def prior_version(repo,component):
    branch=stable(component);head=current_head(repo,branch)
    if head is None:return BASELINE
    pointer='firmware-release.txt' if component=='esp32' else 'release.txt'
    content=gh(['api','repos/'+repo+'/contents/'+pointer+'?ref='+branch,'-H','Accept: application/vnd.github.raw+json']).strip()
    prefix='huawei-'+PREFIX[component]+'-'
    if not content.startswith(prefix):raise ValueError('Wrong Huawei component index')
    return content[len(prefix):]

def pending_components(components,repo):
    pending=[]
    for component in components:
        prior=prior_version(repo,component);current=version(component)
        if current!=prior:next_patch(prior,current);pending.append(component)
    return pending
def prepare_usb(dist,commit):
    from firmware_release import verify_images
    files=verify_images(dist,version('esp32'),commit,None)
    m=manifest('esp32',dist,commit)
    if m['files']!=files:raise ValueError('USB inventory mismatch')
    (dist/'firmware-usb-manifest.json').write_text(json.dumps(m,indent=2)+'\n')
def publish(components,dist,repo,commit):
    if os.environ.get('GITHUB_REF')!='refs/heads/huawei-cloud':raise ValueError('Only huawei-cloud may publish')
    assert_current(repo,commit);before=snapshot(repo)
    # Enforce version continuity for every target before publishing any assets.
    for c in components:
        previous=prior_version(repo,c)
        if previous!=version(c):next_patch(previous,version(c))
        else:
            tag='huawei-'+PREFIX[c]+'-'+version(c)
            if api('repos/'+repo+'/releases/tags/'+tag,missing=True) is None:raise ValueError('Version already reserved')
    prepared=[]
    for c in components:
        m=manifest(c,dist,commit);folder=dist/('huawei-'+c);folder.mkdir(exist_ok=True)
        name='firmware-usb-manifest.json' if c=='esp32' else 'component-manifest.json'
        meta=folder/name;meta.write_text(json.dumps(m,indent=2)+'\n')
        assets={n:dist/n for n in FILES[c]};assets[name]=meta
        if c=='esp32' and (dist/'ota-enabled.txt').read_text().strip()=='true':
            for n in ('ota-manifest.json','ota-manifest.sig','FluxScope-Hub-rndis-ota.bin','FluxScope-Hub-ncm-ota.bin','FluxScope-Hub-web.bin'):assets[n]=dist/n
        release(repo,m['tag'],commit,assets,'FluxScope Huawei '+c+' V'+m['version'])
        prepared.append((c,m))
    # Migration bridge: old Huawei EXEs discover the complete V1.2.2 release once.
    # Future single-component publications leave this legacy entry untouched.
    if set(components)==set(FILES) and all(version(c)=='1.2.2' for c in FILES):
        names=set().union(*(FILES[c] for c in FILES if c!='pc'))
        tag='huawei-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']
        meta={'schema':1,'tag':tag,'version':'1.2.2','commit':commit}
        full={**meta,'files':{n:{'size':(dist/n).stat().st_size,'sha256':hashlib.sha256((dist/n).read_bytes()).hexdigest()} for n in names}}
        pc={**meta,'files':manifest('pc',dist,commit)['files']}
        (dist/'manifest.json').write_text(json.dumps(full,indent=2))
        (dist/'pc-manifest.json').write_text(json.dumps(pc,indent=2))
        assets={n:dist/n for n in names|{'FluxScope-PC.exe','manifest.json','pc-manifest.json'}}
        source_tag=api('repos/'+repo+'/git/ref/tags/huawei-v1.2.2',missing=True)
        if source_tag is None:api('repos/'+repo+'/git/refs',{'ref':'refs/tags/huawei-v1.2.2','sha':commit},'POST')
        elif source_tag['object']['sha']!=commit:raise ValueError('Migration version already published')
        release(repo,tag,commit,assets,'FluxScope Huawei V1.2.2')
        gh(['release','upload','huawei-stable',str(dist/'manifest.json'),str(dist/'pc-manifest.json'),'--clobber','--repo',repo])
    if snapshot(repo)!=before:raise ValueError('Hub main/latest/indexes changed during Huawei publication')
    assert_current(repo,commit)
    for c,m in prepared:point(repo,c,m['tag'])
    if snapshot(repo)!=before:raise ValueError('Hub isolation verification failed')
    print('PASS: Huawei immutable assets downloaded and byte-verified; only selected Huawei indexes changed')
def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['plan','pending','usb','publish']);p.add_argument('--components',default='all');p.add_argument('--dist',type=Path,default=Path('dist'));a=p.parse_args()
    cs=selected(a.components);commit=os.environ.get('GITHUB_SHA','')
    if a.mode=='plan':
        output={'desktops':json.dumps([c for c in cs if c in ('manager','flasher','pc')]),'firmware':str('esp32' in cs).lower(),'source':str('source' in cs).lower(),'components':','.join(cs)}
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:
            for k,v in output.items():f.write(k+'='+v+'\n')
    elif a.mode=='pending':print(','.join(pending_components(cs,os.environ['GITHUB_REPOSITORY'])))
    elif a.mode=='usb':prepare_usb(a.dist,commit)
    else:publish(cs,a.dist,os.environ['GITHUB_REPOSITORY'],commit)
if __name__=='__main__':main()
