import json
import os
from pathlib import Path
from playwright.sync_api import expect,sync_playwright

ROOT=Path(__file__).resolve().parents[1]
def main():
 result={'status':'FAIL','checks':[]};errors=[]
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=os.getenv('CHROME_EXECUTABLE'),headless=True)
  page=browser.new_page(viewport={'width':1440,'height':900})
  page.on('pageerror',lambda e:errors.append(str(e)))
  try:
   page.goto(os.getenv('FLUX_LOCAL_URL','http://127.0.0.1:8897/'))
   page.wait_for_function('S.catalog.weights.length===756')
   page.locator('[data-tab=assets]').click()
   expect(page.locator('#importExistingModel')).to_have_value('')
   expect(page.locator('#newModelDetails')).to_be_visible()
   for field in ['#importAdapter','#importArchitecture','#importFeatures','#importOutputName','#importOutputFactor','#importOutputUnit','#importWarmup','#addOutput','#importSheet','#arrayKey','#arrayColumns']:
    expect(page.locator(field)).to_be_visible()
   page.locator('#importFeatures').fill('speed,load,ambient,pressure')
   page.locator('#importOutputName').fill('温度');page.locator('#importOutputUnit').fill('°C')
   page.locator('#addOutput').click();page.locator('[data-out=id]').fill('Temp')
   page.locator('[data-out=label]').fill('排气温度');page.locator('[data-out=unit]').fill('°C')
   page.locator('#addOutput').click();page.locator('[data-out=id]').nth(1).fill('Energy')
   page.locator('[data-out=unit]').nth(1).fill('kWh')
   assert page.locator('.output-row').count()==2
   first=page.evaluate('S.catalog.models[0].id')
   page.locator('#importExistingModel').select_option(first)
   page.locator('#importExistingModel').select_option('')
   expect(page.locator('#importFeatures')).to_have_value('speed,load,ambient,pressure')
   page.locator('#reuseImportDefinition').click()
   expect(page.locator('#newModelDetails')).to_be_hidden()
   assert page.locator('#importExistingModel').input_value()
   page.locator('#newImportDefinition').click()
   expect(page.locator('#importFeatures')).to_have_value('speed,load,ambient,pressure')
   expect(page.locator('#importOutputUnit')).to_have_value('°C')
   assert page.locator('.output-row').count()==2
   page.locator('#importAdapter').select_option('python')
   expect(page.locator('#importPluginFile')).to_be_visible()
   expect(page.locator('#customArchitecture')).to_be_visible()
   page.locator('#importAdapter').select_option('onnx')
   expect(page.locator('#importPluginFile')).to_be_hidden()
   page.locator('#importAdapter').select_option('builtin')
   expect(page.locator('#importArchitecture')).to_be_visible()
   result['checks'].append({'all_original_settings_accessible':True,'two_outputs_preserved_across_modes':True,'new_model_draft_preserved':True,'adapter_fields':True})
   for size in [{'width':1920,'height':1080},{'width':1440,'height':900},{'width':1366,'height':768},{'width':1100,'height':800}]:
    page.set_viewport_size(size);page.wait_for_timeout(160)
    boxes=page.evaluate('''()=>{const r=s=>{const x=document.querySelector(s).getBoundingClientRect();return {top:x.top,bottom:x.bottom,width:x.width,height:x.height};};return {data:r('#importDataCard .dropzone'),model:r('#importModelCard .dropzone'),select:r('#importExistingModel'),button:r('#importModelBtn')};}''')
    assert abs(boxes['data']['top']-boxes['model']['top'])<2,boxes
    assert abs(boxes['data']['height']-boxes['model']['height'])<2,boxes
    assert boxes['button']['top']>=boxes['select']['bottom']+15,boxes
   page.set_viewport_size({'width':1440,'height':900});page.locator('#assetsPage').evaluate('e=>e.scrollTop=0')
   page.screenshot(path=str(ROOT/'reports/IMPORT_SETTINGS_RESTORED.png'))
   page.locator('#reuseImportDefinition').click()
   geometry=page.evaluate('''()=>({select:document.getElementById('importExistingModel').getBoundingClientRect().bottom,button:document.getElementById('importModelBtn').getBoundingClientRect().top})''')
   assert geometry['button']-geometry['select']>=15,geometry
   page.screenshot(path=str(ROOT/'reports/IMPORT_REUSE_ALIGNED.png'))
   result['checks'].append({'file_pickers_aligned_in_four_widths':True,'reuse_select_button_gap':geometry['button']-geometry['select']})
   page.set_viewport_size({'width':390,'height':844});page.wait_for_function('document.documentElement.scrollWidth<=innerWidth+1')
   assert not errors,errors
   result['status']='PASS'
  finally:
   if result['status']!='PASS':page.screenshot(path=str(ROOT/'reports/IMPORT_SETTINGS_FAILURE.png'),full_page=True)
   result['page_errors']=errors;(ROOT/'reports/IMPORT_SETTINGS_RESTORE.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
 print(json.dumps(result))
if __name__=='__main__':main()
