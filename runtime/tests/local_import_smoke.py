"""Exercise native local imports in an isolated copy without editing the real catalog."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from playwright.sync_api import expect, sync_playwright
from browser_smoke import fixture

ROOT=Path(__file__).resolve().parents[1]

def main():
    folder=ROOT/'ad_hoc'/('local_import_'+time.strftime('%Y%m%d_%H%M%S'))
    folder.mkdir(parents=True)
    for name in ['app','models','web']:
        shutil.copytree(str(ROOT/name),str(folder/name),ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy2(str(ROOT/'main.py'),str(folder/'main.py'))
    (folder/'config').mkdir();(folder/'config/catalog.json').write_text(json.dumps(dict(models=[],weights=[],datasets=[])),encoding='utf-8')
    s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close()
    log=(folder/'server.log').open('w',encoding='utf-8')
    process=subprocess.Popen(['F:/Anaconda/envs/torch_env/python.exe','-u','-B','-c',f'from app.server import serve; serve({port},False)'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    url=f'http://127.0.0.1:{port}/'
    errors=[];result={'status':'FAIL'}
    try:
        for _ in range(60):
            try:urllib.request.urlopen(url,timeout=1);break
            except Exception:time.sleep(.2)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('CHROME_EXECUTABLE'),headless=True)
            page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(20000)
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url);expect(page.locator('#startBtn')).to_be_disabled()
            page.locator('#chooseLocalData').click()
            rows='time,speed,load,ambient,pressure,Temp,Energy\n0,20,1,25,2,24,0\n1,21,2,26,3,22,4\n2,22,3,27,4,26,6\n'
            page.locator('#importDataFile').set_input_files([dict(name='native.csv',mimeType='text/csv',buffer=rows.encode()),dict(name='native.json',mimeType='application/json',buffer=json.dumps([dict(time=i,speed=20+i,load=1+i,ambient=25+i,pressure=2+i,Temp=24,Energy=6) for i in range(3)]).encode())])
            page.locator('#importDataBtn').click()
            page.wait_for_function('!S.importing',timeout=30000)
            print(page.locator('#importDataResult').text_content(),flush=True)
            assert page.evaluate('S.catalog.datasets.length')==2
            page.locator('#chooseLocalModel').click()
            page.locator('#importWeightFile').set_input_files(dict(name='dual.flux.json',mimeType='application/json',buffer=json.dumps(fixture()).encode()))
            page.locator('#importModelBtn').click();expect(page.locator('#importModelResult')).to_contain_text('已登记',timeout=30000)
            page.locator('[data-tab=studio]').click();page.locator('#trustedModel').check()
            if page.locator('#startBtn').is_disabled():
                print(json.dumps(page.evaluate('({error:mappingError(),model:selectedModel(),weight:selectedWeight(),data:selectedData(),datasets:S.catalog.datasets,view:S.view,group:$("datasetGroup").value,targets:currentTargets(),inputs:namedInputs()})'),ensure_ascii=True),flush=True)
                page.screenshot(path=str(ROOT/'reports/LATEST_IMPORT_FAILURE.png'))
                raise AssertionError('Local imported model cannot start')
            page.locator('#speedRange').fill('6');page.locator('#speedRange').dispatch_event('input')
            page.locator('#startBtn').click();page.wait_for_function('S.summary?.processed===3&&!S.active',timeout=30000)
            output=page.evaluate('({metrics:S.summary.target_metrics,features:S.runModel.features,outputs:S.runtime.outputs})')
            assert len(output['features'])==4 and len(output['metrics'])==2,output
            page.locator('#targetFocus').select_option('Energy');expect(page.locator('#lcdUnit')).to_have_text('kWh')
            expect(page.locator('#lcdValue')).to_have_text('6')
            page.locator('#openOtherTargets').click()
            expect(page.locator('#otherTargetsDialog')).to_be_visible()
            expect(page.locator('#extraTargets canvas')).to_have_count(1)
            page.locator('#closeOtherTargets').click()
            # Reuse the registered four-input/two-output definition with a real .pt checkpoint.
            (folder/'reuse.flux.json').write_text(json.dumps(fixture()),encoding='utf-8')
            (folder/'make_reuse.py').write_text("from pathlib import Path\nimport torch\nfrom app.adapters import torch_load,state_dict\ntorch.save(state_dict(torch_load(Path('reuse.flux.json'))),'reuse.pt')\n",encoding='utf-8')
            clean_env=os.environ.copy();clean_env.pop('PYTHONPATH',None);clean_env.pop('PYTHONHOME',None)
            subprocess.run(['F:/Anaconda/envs/torch_env/python.exe','-B','make_reuse.py'],cwd=folder,env=clean_env,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
            page.locator('#chooseLocalModel').click();page.locator('#reuseImportDefinition').click()
            page.locator('#importWeightFile').set_input_files(str(folder/'reuse.pt'))
            page.locator('#importModelBtn').click();page.wait_for_function('!S.importing',timeout=30000)
            page.locator('[data-tab=studio]').click();page.locator('#trustedModel').check()
            page.locator('#startBtn').click();page.wait_for_function('S.summary?.processed===3&&!S.active',timeout=30000)
            assert page.evaluate('S.points.at(-1).outputs.Energy.prediction')==6
            wide=[]
            for width in [10,30]:
                features=['f'+str(i+1) for i in range(width)]
                body=','.join(['time']+features+['Temp','Energy'])+'\n'+'\n'.join(','.join(map(str,[row]+list(range(width))+[24,6])) for row in range(3))+'\n'
                page.locator('#chooseLocalData').click()
                page.locator('#importDataFile').set_input_files(dict(name='wide'+str(width)+'.csv',mimeType='text/csv',buffer=body.encode()))
                page.locator('#importDataBtn').click();page.wait_for_function('!S.importing',timeout=30000)
                page.locator('#chooseLocalModel').click()
                page.locator('#importWeightFile').set_input_files(dict(name='wide'+str(width)+'.flux.json',mimeType='application/json',buffer=json.dumps(fixture(features=features)).encode()))
                page.locator('#importModelBtn').click();page.wait_for_function('!S.importing',timeout=30000)
                page.locator('[data-tab=studio]').click()
                page.evaluate('''width=>{const m=S.catalog.models.find(m=>m.features.length===width);const d=S.catalog.datasets.find(d=>d.name==='wide'+width+'.csv');syncSelection('preferredModel',m.id);$('datasetGroup').value='custom';renderDatasets(d.id);}''',width)
                page.locator('#trustedModel').check();page.locator('#startBtn').click()
                page.wait_for_function('S.summary?.processed===3&&!S.active',timeout=30000)
                assert page.evaluate('S.points[0].features.length')==width
                for size in [{'width':1366,'height':768},{'width':1920,'height':1080}]:
                    page.set_viewport_size(size);page.wait_for_timeout(180)
                    geometry=page.evaluate('''()=>({bar:$('transport').getBoundingClientRect().top,heights:[...$('featureCharts').querySelectorAll('canvas')].map(c=>({bottom:c.getBoundingClientRect().bottom,height:c.clientHeight})),overflow:$('studioPage').scrollHeight-$('studioPage').clientHeight})''')
                    assert geometry['overflow']<=1,geometry
                    assert all(c['bottom']<=geometry['bar']+1 and c['height']>=32 for c in geometry['heights']),geometry
                page.locator('#signalNext').click();page.locator('#signalPrev').click()
                wide.append(width)
            # Manual model-definition form: inputs, Python adapter, units and two outputs.
            manual='time,a,b,c,d,Temp,Energy\n0,1,2,3,4,3,7\n1,2,3,4,5,5,9\n2,3,4,5,6,7,11\n'
            page.locator('#chooseLocalData').click();page.locator('#importDataFile').set_input_files(dict(name='manual.csv',mimeType='text/csv',buffer=manual.encode()))
            page.locator('#importDataBtn').click();page.wait_for_function('!S.importing',timeout=30000)
            page.locator('#chooseLocalModel').click();page.locator('#newImportDefinition').click()
            page.locator('#importModelName').fill('Manual two-output predictor')
            page.locator('#importAdapter').select_option('python');page.locator('#importFeatures').fill('a,b,c,d')
            page.locator('#importWarmup').fill('0')
            page.locator('#importWeightFile').set_input_files(dict(name='manual.pt',mimeType='application/octet-stream',buffer=b'isolated synthetic adapter fixture'))
            plugin="class Predictor:\n    def predict_one(self,x): return {'Temp':float(x[0]+x[1]),'Energy':float(x[2]+x[3])}\ndef create(context): return Predictor()\n"
            page.locator('#importPluginFile').set_input_files(dict(name='manual.py',mimeType='text/x-python',buffer=plugin.encode()))
            for key,unit,factor in [('Temp','°C','1'),('Energy','kWh','2')]:
                page.locator('#addOutput').click();row=page.locator('.output-row').last
                row.locator('[data-out=id]').fill(key);row.locator('[data-out=unit]').fill(unit);row.locator('[data-out=factor]').fill(factor)
            page.locator('#importModelBtn').click();page.wait_for_function('!S.importing',timeout=30000)
            page.locator('[data-tab=studio]').click();page.locator('#trustedModel').check()
            page.locator('#openAdvanced').click();page.locator('.target-binding[data-target=Energy] input').fill('2');page.locator('#closeAdvanced').click()
            page.locator('#startBtn').click();page.wait_for_function('S.summary?.processed===3&&!S.active',timeout=30000)
            manual_result=page.evaluate('S.summary.target_metrics')
            assert manual_result['Temp']['RMSE']==0 and manual_result['Energy']['RMSE']==0,manual_result
            browser.close()
            # Local imports persist in the application registry, not only in the UI.
            c=json.loads((folder/'config/catalog.json').read_text(encoding='utf-8'))
            assert len(c['datasets'])==5 and len(c['models'])==4 and len(c['weights'])==5
            assert not errors,errors
            result={'status':'PASS','batch_data_import':2,'flux_model_import':True,'reuse_pt_checkpoint':True,'manual_definition_two_outputs':manual_result,'four_inputs_two_outputs':output,'wide_input_counts':wide,'multiple_target_window':True,'registry_persistence':True,'page_errors':errors,'isolated_root':str(folder.relative_to(ROOT))}
    finally:
        process.terminate();process.wait(timeout=15);log.close()
        (ROOT/'reports/LATEST_LOCAL_IMPORT.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
