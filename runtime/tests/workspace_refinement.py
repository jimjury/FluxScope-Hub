import json
import os
from pathlib import Path
from playwright.sync_api import expect,sync_playwright

ROOT=Path(__file__).resolve().parents[1]
URL=os.getenv('FLUX_LOCAL_URL','http://127.0.0.1:8896/')

def main():
 report={'status':'FAIL','checks':[]};errors=[]
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.getenv('CHROME_EXECUTABLE'),headless=True)
  page=browser.new_page(viewport={'width':1366,'height':768},accept_downloads=True);page.set_default_timeout(20000)
  page.on('pageerror',lambda e:errors.append(str(e)))
  try:
   page.goto(URL);page.wait_for_function('S.catalog.weights.length===756&&typeof initWorkspaceLayout==="function"')
   expect(page.locator('#startBtn')).to_be_enabled()
   page.evaluate('''()=>{syncSelection('collection','Panasonic · Bottleneck-level');$('datasetGroup').value='first';renderDatasets('first/-10/UDDS/normalized');}''')
   page.locator('#openAdvanced').click();page.locator('#maxPoints').fill('');page.locator('#closeAdvanced').click()
   page.locator('#speedRange').fill('6');page.locator('#speedRange').dispatch_event('input')
   page.locator('#startBtn').click();page.wait_for_function('S.summary?.status==="completed"&&!S.active',timeout=90000)
   expect(page.locator('#chartWindow')).to_have_value('all')
   page.wait_for_function('$("mainChart")._chart?.points.length===S.points.length')
   first=page.evaluate('({rows:S.points.length,first:$("mainChart")._chart.points[0].row,last:$("mainChart")._chart.points.at(-1).row,summary:S.summary})')
   assert first['rows']>600 and first['first']==0 and first['last']==first['rows']-1
   assert page.locator('.metric-unit').all_text_contents()==['%','%']
   expect(page.locator('.metric-card').nth(0)).to_contain_text('(RMSE)')
   expect(page.locator('.metric-card').nth(1)).to_contain_text('(MAE)')
   sizes=[{'width':1366,'height':768},{'width':1536,'height':700},{'width':1920,'height':1080},{'width':1280,'height':640}]
   geometry=[]
   for size in sizes:
    page.set_viewport_size(size);page.wait_for_timeout(150)
    data=page.evaluate('''()=>{const r=e=>{const b=e.getBoundingClientRect();return {top:b.top,bottom:b.bottom,height:b.height,width:b.width};};return {main:r($('mainChart')),inputs:[...$('featureCharts').querySelectorAll('canvas')].map(r),bar:r($('transport')),scroll:$('studioPage').scrollHeight,client:$('studioPage').clientHeight};}''')
    assert data['main']['height']>=120,data
    assert all(c['bottom']<=data['bar']['top']+1 and c['height']>=40 for c in data['inputs']),data
    assert data['scroll']<=data['client']+1,data
    geometry.append(dict(viewport=size,geometry=data))
   page.set_viewport_size({'width':1366,'height':768});page.screenshot(path=str(ROOT/'reports/REFINED_PREDICTION.png'))
   report['checks'].append({'full_real_inference':first['rows'],'whole_curve_first_row':0,'geometry':geometry})
   page.locator('[data-tab=assets]').click()
   expect(page.locator('#newModelDetails')).to_be_visible()
   expect(page.locator('#importSheet')).to_be_visible()
   boxes=[page.locator(x).bounding_box() for x in ['#importDataCard','#importModelCard']]
   assert abs(boxes[0]['height']-boxes[1]['height'])<2,boxes
   expect(page.locator('#libraryStats')).to_contain_text('756')
   page.locator('#libraryQuery').fill('-10 UDDS')
   assert page.locator('[data-use-weight]').count()>0
   page.locator('#libraryQuery').fill('UDDS')
   assert page.locator('[data-use-weight]').count()>0
   page.screenshot(path=str(ROOT/'reports/REFINED_IMPORTS.png'))
   page.locator('[data-use-weight]').first.click();expect(page.locator('#studioPage')).to_be_visible()
   report['checks'].append({'balanced_import_cards':True,'local_model_condition_entries':True})
   page.locator('#inputKind').select_option('raw');page.wait_for_function('S.raw?.data?.columns.length>0')
   before=page.locator('#rawCharts canvas').count();column=page.evaluate('S.raw.visible[0].name')
   page.get_by_role('button',name='隐藏 '+column,exact=True).click()
   assert page.locator('#rawCharts canvas').count()==before-1
   page.locator('#chooseRawColumns').click();expect(page.locator('#rawColumnsDialog')).to_be_visible()
   assert page.locator('#rawColumnChecks input:checked').count()==before-1
   page.locator('#rawSelectNone').click();assert page.locator('#rawCharts canvas').count()==0
   page.locator('#rawSelectAll').click();assert page.locator('#rawCharts canvas').count()==before
   page.locator('#closeRawColumns').click();page.screenshot(path=str(ROOT/'reports/REFINED_RAW.png'))
   report['checks'].append({'raw_close_restore_select_all_none':True})
   page.locator('#inputKind').select_option('normalized')
   page.evaluate('''()=>{$('datasetGroup').value='lg';renderDatasets('lg/-20/UDDS/normalized');}''')
   page.locator('#openAdvanced').click();page.locator('#maxPoints').fill('');page.locator('#closeAdvanced').click()
   page.locator('#startBtn').click();page.wait_for_function('S.summary?.status==="completed"&&!S.active',timeout=90000)
   expect(page.locator('#chartWindow')).to_have_value('all')
   page.wait_for_function('$("mainChart")._chart?.points.length===S.points.length')
   report['checks'].append({'lg_full_real_inference':page.evaluate('S.points.length')})
   assert not errors,errors
   report['status']='PASS'
  except Exception:
   page.screenshot(path=str(ROOT/'reports/REFINEMENT_FAILURE.png'),full_page=True);raise
  finally:
   report['page_errors']=errors;(ROOT/'reports/WORKSPACE_REFINEMENT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
 print(json.dumps({'status':'PASS','checks':len(report['checks'])}))

if __name__=='__main__':main()
