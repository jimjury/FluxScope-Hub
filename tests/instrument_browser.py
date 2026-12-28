"""Visible native workbench -> actual read-only TCP peer -> original raw result.

The TCP peer is an explicit synthetic instrument; no physical instrument claim.
"""
import json,os,shutil,socket,struct,sys,threading,time
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'runtime')]
from test_project_api import ProjectAPI,S
from app.instrument_capture import Manager

def main():
    fixture=ProjectAPI('test_sdk_real_http_registers_frozen_runs_and_rejects_id_reuse');fixture.setUp()
    for folder in ('web','browser'):shutil.copytree(ROOT/'runtime'/folder,fixture.root/folder)
    peer=socket.socket();peer.bind(('127.0.0.1',0));peer.listen();peer.settimeout(.2);done=threading.Event();seen=[]
    def exact(sock,n):
        out=b''
        while len(out)<n:
            part=sock.recv(n-len(out))
            if not part:raise EOFError()
            out+=part
        return out
    def serve():
        while not done.is_set():
            try:client,_=peer.accept()
            except socket.timeout:continue
            except OSError:return
            with client:
                client.settimeout(2)
                try:
                    while not done.is_set():
                        tx,protocol,length=struct.unpack('>HHH',exact(client,6));unit,function,address,count=struct.unpack('>BBHH',exact(client,length))
                        assert (protocol,unit,function,address,count)==(0,7,4,16,1)
                        seen.append(function);payload=bytes([unit,function,2])+struct.pack('>h',-2)
                        client.sendall(struct.pack('>HHH',tx,0,len(payload))+payload)
                except (OSError,EOFError):pass
    threading.Thread(target=serve,daemon=True).start();manager=Manager(allow_loopback=True);errors=[]
    profile={'format':'fluxscope.instrument.v1','name':'原始仪器 · 只读流量','source_id':'instrument-flow-01','revision':3,'protocol':'modbus-tcp','unit_id':7,'poll_seconds':.1,'fields':[{'name':'force','unit':'N','address':16,'type':'i16','function':4,'byte_order':'big','word_order':'big','calibration':{'scale':2,'offset':1,'version':'cert-03'}}]}
    try:
        with patch.object(S.instrument_capture,'manager',manager),sync_playwright() as pw:
            browser=getattr(pw,os.environ.get('FLUX_TEST_ENGINE','chromium')).launch();page=browser.new_page(viewport={'width':1440,'height':900});page.on('pageerror',lambda e:errors.append(str(e)))
            try:
                page.goto(fixture.origin);page.wait_for_function('window.FluxInstrumentUI&&document.getElementById("instrumentApply")')
                page.locator('#experimentToolsOpen').click();page.locator('#toolTab-live').click();page.locator('#instrumentTemplates>summary').click()
                page.fill('#instrumentProfile',json.dumps(profile,ensure_ascii=False));page.locator('#instrumentApply').click();expect(page.locator('#liveRawOnly')).to_be_checked();expect(page.locator('#liveSource')).to_have_value('instrument');expect(page.locator('#instrumentApply')).to_be_enabled()
                # DOM event.currentTarget is null after await, even for a sync action.
                # Exercise success twice and a rejected action, then explicit recovery.
                page.locator('#instrumentApply').click();expect(page.locator('#instrumentApply')).to_be_enabled()
                page.fill('#instrumentProfile','null');page.locator('#instrumentApply').click();expect(page.locator('#instrumentMessage')).to_contain_text('请填写模板名称');expect(page.locator('#instrumentApply')).to_be_enabled()
                page.fill('#instrumentProfile',json.dumps(profile,ensure_ascii=False));page.locator('#instrumentApply').click();expect(page.locator('#instrumentApply')).to_be_enabled()
                expect(page.locator('#instrumentTLS')).to_be_hidden();expect(page.locator('#instrumentUser')).to_be_hidden();expect(page.locator('#instrumentPassword')).to_be_hidden()
                page.fill('#instrumentHost','127.0.0.1');page.fill('#instrumentPort',str(peer.getsockname()[1]));page.fill('#instrumentSeconds','30');page.locator('#liveStart').click()
                page.wait_for_function('S.points.length>=3');page.locator('#liveStop').click();page.wait_for_function('!S.active&&S.liveRecord?.points?.length>=3')
                saved=page.evaluate('S.liveRecord');assert saved['points'][0]['features']==[-2]
                assert saved['points'][0]['calibrated_values']['force']==-3
                assert saved['points'][0]['profile_revision']==3 and saved['points'][0]['calibration_versions']['force']=='cert-03'
                assert saved['points'][0].get('sample_time') is None and saved['points'][0]['receive_clock']=='service.monotonic'
                assert saved['points'][0]['prediction'] is None and seen and set(seen)=={4}
                assert saved['manifest']['instrument']['name']==profile['name']
                assert not errors,errors
            except Exception:
                print('Instrument failure:',page.evaluate('({message:document.getElementById("instrumentMessage")?.textContent,toasts:document.getElementById("toast")?.textContent,active:S.active,points:S.points.length})'),manager.status(),errors)
                raise
            finally:browser.close()
    finally:done.set();peer.close();manager.shutdown();fixture.doCleanups()
    print('PASS native browser configurable read-only instrument: real TCP, raw/calibrated values, units/revisions, original result save; synthetic peer')

if __name__=='__main__':main()
