"""Isolated existing gateway + real Registry, empty/synthetic assets, NO inference.
Communicates test controls by stdin, never exposes an administration HTTP route.
"""
import sys, json, tempfile, threading
from pathlib import Path
source=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(source/'tools'))
import share_vm
from access_registry import Registry

with tempfile.TemporaryDirectory(prefix='mini-contract-',dir=Path(__file__).parents[1]/'artifacts') as folder:
    sandbox=Path(folder);share_vm.ROOT=sandbox
    registry=Registry(sandbox/'access.sqlite');registry.strict('resource',True);registry.strict('compute',True)
    catalog={'models':[{'id':'m-1','name':'通用多目标模型 · 合成测试','files':{}}],'weights':[],'datasets':[]}
    server=share_vm.ReadServer(('127.0.0.1',0),'synthetic-legacy-not-used',(catalog,{}),sandbox/'metrics.json',ota_root=sandbox/'no-ota',access=registry)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    print(json.dumps({'port':server.server_port,'invitation':registry.invite()['invitation']}),flush=True)
    try:
        for line in sys.stdin:
            command=json.loads(line)
            if command['action']=='stop':break
            with registry.db() as db:
                client=db.execute('SELECT id,version FROM clients ORDER BY created DESC LIMIT 1').fetchone()
            if command['action']=='approve':registry.approve(client['id'],{'resource':None},client['version'])
            elif command['action']=='block':registry.change(client['id'],'block',client['version'],reason='synthetic test')
            print(json.dumps({'ok':True}),flush=True)
    finally:server.shutdown();server.server_close()
