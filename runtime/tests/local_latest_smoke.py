"""End-to-end checks against the user's local catalog and real trained models."""
import csv
import io
import json
import os
from pathlib import Path
import time
import zipfile
from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]
URL=os.getenv('FLUX_LOCAL_URL','http://127.0.0.1:8895/')
checks=[]

def record(name,**detail):
    checks.append(dict(check=name,status='PASS',**detail));print(name,flush=True)

def main():
    initial=json.loads((ROOT/'config/catalog.json').read_text(encoding='utf-8'))
    imported={'models':set(),'weights':set(),'datasets':set()}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROME_EXECUTABLE'),headless=True)
        page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        page.set_default_timeout(15000);errors=[];success=False
        page.on('pageerror',lambda e:errors.append(str(e)))
        try:
            page.goto(URL);page.wait_for_function('S.catalog.weights.length===756')
            expect(page.locator('#startBtn')).to_be_enabled()
            expect(page.locator('#readoutTitle')).to_have_text('当前预测')
            assert 'SOC' in page.locator('#readoutTitle').get_attribute('title')
            counts=page.evaluate('({models:S.catalog.models.length,weights:S.catalog.weights.length,datasets:S.catalog.datasets.length})')
            record('preinstalled_catalog_ready',**counts)
            matches=page.evaluate('''()=>{
              let count=0;const errors=[],unavailable=[];
              for(const d of S.catalog.datasets.filter(x=>x.kind==='normalized')){
                $('datasetGroup').value=d.dataset;renderDatasets(d.id);
                const compatible=S.catalog.weights.some(w=>w.dataset===d.dataset&&w.temperature===d.temperature&&w.condition===d.condition);
                const w=selectedWeight();if(!compatible){if(!$('startBtn').disabled)errors.push(d.id);unavailable.push(d.id);}
                else if(!w||w.dataset!==d.dataset||w.temperature!==d.temperature||w.condition!==d.condition)errors.push(d.id);count++;
              }
              return {count,errors,unavailable};
            }''')
            assert not matches['errors'],matches
            record('all_processed_data_auto_matching',count=matches['count'],unavailable_safely_disabled=matches['unavailable'])
            # The view selector changes data role, while weights stay unused in raw view.
            page.locator('#inputKind').select_option('raw')
            expect(page.locator('#rawPage')).to_be_visible()
            page.wait_for_function('S.raw?.data?.shown>0')
            expect(page.locator('#transport')).to_be_hidden()
            if page.locator('#rawSearch').is_visible():
                page.locator('#rawSearch').fill('Voltage')
                expect(page.locator('#rawCharts canvas')).to_have_count(1)
            page.get_by_role('button',name='放大 Voltage_V',exact=True).click()
            expect(page.locator('#signalDialog')).to_be_visible()
            page.locator('#detailZoomIn').click();page.locator('#detailZoomReset').click()
            with page.expect_download() as image:page.locator('#saveSignalPlot').click()
            assert image.value.path().read_bytes().startswith(b'\x89PNG')
            page.locator('#closeSignalDialog').click()
            page.screenshot(path=str(ROOT/'reports/LATEST_LOCAL_RAW.png'))
            record('real_raw_preview_search_zoom_export',shown=page.evaluate('S.raw.data.shown'))
            page.locator('#inputKind').select_option('normalized')
            page.locator('#openAdvanced').click()
            page.locator('#scanEnvs').click()
            page.locator('#pythonPath').fill('F:\\Anaconda\\envs\\torch_env\\python.exe')
            page.locator('#probeBtn').click()
            expect(page.locator('#probeResult')).to_contain_text('torch',timeout=30000)
            page.locator('#maxPoints').fill('64')
            page.locator('#closeAdvanced').click()
            page.locator('#speedRange').fill('6');page.locator('#speedRange').dispatch_event('input')
            record('environment_scan_manual_path_probe')
            for model in initial['models']:
                page.evaluate('(mid)=>syncSelection("preferredModel",mid)',model['id'])
                page.locator('#openAdvanced').click();page.locator('#maxPoints').fill('64');page.locator('#closeAdvanced').click()
                page.locator('#startBtn').click()
                page.wait_for_function('S.summary?.processed===64&&!S.active',timeout=60000)
                result=page.evaluate('({id:S.run,model:S.runModel.id,metrics:S.summary.target_metrics,points:S.points.length,inputs:S.points[0].features.length,output:S.runtime.outputs})')
                assert result['inputs']==len(model['features']) and result['points']==64,result
                assert result['metrics']['SOC']['scored']>0,result
                record('real_model_inference',model=model['id'],points=64,inputs=result['inputs'])
            # Restore the normal three-feature GRU and test lifecycle controls.
            page.evaluate('syncSelection("preferredModel","GRU_Voltage_V_Current_A_T")')
            page.locator('#openAdvanced').click();page.locator('#maxPoints').fill('80');page.locator('#closeAdvanced').click()
            page.locator('#speedRange').fill('2');page.locator('#speedRange').dispatch_event('input')
            page.locator('#startBtn').click();page.wait_for_function('S.active&&S.points.length>=2',timeout=30000)
            page.locator('#pauseBtn').click();page.wait_for_function('S.paused')
            page.wait_for_timeout(350);n=page.evaluate('S.points.length');page.wait_for_timeout(500)
            assert page.evaluate('S.points.length')==n
            expect(page.locator('#modelSelect')).to_be_disabled()
            page.locator('#stopBtn').click();expect(page.locator('#endRunDialog')).to_be_visible()
            page.locator('#endRunDialog button[value=cancel]').click();assert page.evaluate('S.paused')
            page.locator('#pauseBtn').click();page.locator('#speedRange').fill('6');page.locator('#speedRange').dispatch_event('input')
            page.wait_for_function('S.summary?.processed===80&&!S.active',timeout=30000)
            record('pause_resume_speed_and_cancel_end')
            # Missing optional truth never removes predictions.
            page.locator('#openAdvanced').click();page.locator('.truth-column').select_option('');page.locator('#maxPoints').fill('32');page.locator('#closeAdvanced').click()
            page.locator('#startBtn').click();page.wait_for_function('S.summary?.processed===32&&!S.active',timeout=30000)
            assert page.evaluate('S.summary.scored===0&&S.summary.RMSE===null&&S.points.every(p=>p.outputs.SOC.is_scored===false)')
            page.locator('#openResults').click()
            for selector in ['#downloadCsv','#downloadSummary','#downloadReport']:
                with page.expect_download() as download:page.locator(selector).click()
                assert download.value.path().stat().st_size>0
            page.locator('#closeResults').click();record('unlabelled_all_points_and_three_exports')
            # Main-plot tools, floating readout, keyboard sample inspection, display conversion.
            page.locator('#mainChart').press('ArrowLeft');expect(page.locator('#targetInspect')).to_be_visible()
            page.locator('#floatChartTip').click();expect(page.locator('#chartTip')).to_be_visible()
            page.locator('#dockChartTip').click();page.locator('#clearTargetCursor').click()
            page.locator('#chartZoomIn').click();page.locator('#chartZoomReset').click()
            if page.locator('#plotMore').is_visible():page.locator('#plotMore').click()
            page.locator('#chartWindow').select_option('all');page.locator('#refreshChart').click()
            with page.expect_download() as image:page.locator('#saveChart').click()
            assert image.value.path().read_bytes().startswith(b'\x89PNG')
            page.keyboard.press('Escape')
            page.locator('#targetDisplay').select_option('raw');page.locator('#targetDisplay').select_option('declared')
            page.locator('#themeToggle').click();page.locator('#themeToggle').click()
            page.screenshot(path=str(ROOT/'reports/LATEST_LOCAL_PREDICTION.png'))
            record('main_chart_tools_display_and_theme')
            run=page.evaluate('S.run')
            page.locator('#openAdvanced').click();page.locator('#maxPoints').fill('100');page.locator('#closeAdvanced').click()
            page.locator('#speedRange').fill('2');page.locator('#speedRange').dispatch_event('input')
            page.locator('#startBtn').click();page.wait_for_function('S.active&&S.points.length>=2',timeout=30000)
            page.locator('#stopBtn').click();page.locator('#endRunDialog button[value=end]').click()
            page.wait_for_function('!S.active&&S.summary?.status==="stopped"',timeout=30000)
            assert page.evaluate('S.summary.processed<100')
            record('confirm_end_preserves_partial_result')
            page.locator('[data-tab=history]').click();page.locator('#refreshHistory').click()
            page.locator('[data-load-run="'+run+'"]').click();page.wait_for_function('S.points.length===32')
            page.locator('[data-tab=history]').click();page.once('dialog',lambda d:d.accept())
            page.locator('[data-delete-run="'+run+'"]').click()
            expect(page.locator('[data-delete-run="'+run+'"]')).to_have_count(0)
            record('history_replay_refresh_and_recoverable_delete')
            page.locator('[data-tab=guide]').click();expect(page.locator('#guidePage')).to_be_visible()
            page.locator('[data-tab=studio]').click()
            for size in [{'width':1366,'height':768},{'width':1920,'height':1080},{'width':390,'height':844}]:
                page.set_viewport_size(size);page.wait_for_function('document.documentElement.scrollWidth<=innerWidth+1')
            record('responsive_layout')
            page.set_viewport_size({'width':1440,'height':900})
            with page.expect_download(timeout=120000) as package:
                page.locator('#exportPackage').click()
            with zipfile.ZipFile(package.value.path()) as archive:
                assert archive.testzip() is None
                names=archive.namelist()
                assert 'FluxScope/app/contract.py' in names and 'FluxScope/tools/export_browser_model.py' in names
                assert 'FluxScope/site/parquet-worker.js' in names
                assert not any('/node_modules/' in n or '/ad_hoc/' in n or '/runs/' in n or '/Archive/' in n for n in names)
            record('share_button_package_download_and_integrity',files=len(names))
            assert not errors,errors
            success=True
        except Exception:
            page.screenshot(path=str(ROOT/'reports/LATEST_LOCAL_FAILURE.png'),full_page=True)
            raise
        finally:
            browser.close()
            report={'status':'PASS' if success and not errors else 'FAIL','checks':checks,'page_errors':errors}
            (ROOT/'reports/LATEST_LOCAL_SMOKE.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
