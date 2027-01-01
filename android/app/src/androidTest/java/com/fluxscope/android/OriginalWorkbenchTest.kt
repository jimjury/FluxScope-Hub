package com.fluxscope.android

import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import android.graphics.Bitmap
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import androidx.lifecycle.ViewModelProvider
import org.json.JSONObject
import org.json.JSONTokener

/** Uses the original staged workbench and synthetic hardware state on the runner. */
class OriginalWorkbenchTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()
    private fun findWeb(v: View): WebView? {
        if (v is WebView) return v
        if (v is ViewGroup) for(i in 0 until v.childCount) findWeb(v.getChildAt(i))?.let { return it }
        return null
    }
    private fun js(script: String): String {
        compose.waitForIdle() // Drive Compose's test clock before looking for the asynchronous workspace.
        val latch=CountDownLatch(1);var value=""
        compose.activity.runOnUiThread {
            val view=findWeb(compose.activity.window.decorView)
            if(view==null) { latch.countDown();return@runOnUiThread }
            view.evaluateJavascript(script) { value=it;latch.countDown() }
        }
        assertTrue("JS result timeout",latch.await(10,TimeUnit.SECONDS));return value
    }
    private fun awaitJs(expression:String,label:String,seconds:Long=40) {
        val deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(seconds)
        while(System.nanoTime()<deadline) {
            if(js(expression)=="true")return
            val failure=js("window.nativeFixtureError||''")
            if(failure.isNotEmpty() && failure!="\"\"" && failure!="null")fail("$label: "+failure.take(1200))
            android.os.SystemClock.sleep(150)
        }
        TestEvidence.screenshot("failure-scientific-workbench")
        fail("$label: "+js("JSON.stringify({model:document.getElementById('importModelResult')?.textContent,data:document.getElementById('importDataResult')?.textContent,importing:typeof S!=='undefined'?S.importing:null,queue:document.getElementById('dataFileStatus')?.textContent,diagnostics:window.__fluxDiagnostics})").take(1600))
    }
    private fun runPublicScientificFixture():String {
        // Inject synthetic File objects at the original input change boundary.
        // This proves the original import/worker pipeline, not Android SAF selection.
        js("""(async()=>{const f=await(await fetch('/__fixture/science')).json();window.nativeScienceFixture=f;
          document.getElementById('chooseLocalModel').click();const transfer=new DataTransfer();transfer.items.add(new File([JSON.stringify(f.model)],'public-app-cnn.flux.json',{type:'application/json'}));
          const input=document.getElementById('importWeightFile');input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));
          document.getElementById('importModelName').value='公开合成 CNN · Android';document.getElementById('importModelBtn').click();
        })().catch(e=>window.nativeFixtureError=String(e));true""")
        awaitJs("document.getElementById('importModelResult')?.textContent.includes('已登记')===true","Original model import")
        awaitJs("!S.importing&&!document.getElementById('importModelBtn').disabled","Original model catalogue and selection finish")
        js("""document.querySelector('.nav[data-tab="studio"]').click();const task=document.getElementById('taskProfile');task.value='soh';task.dispatchEvent(new Event('change',{bubbles:true}));true""")
        awaitJs("!!window.sohProfile?.state.workspaceReady","Original SOH workspace")
        awaitJs("!S.importing&&!document.getElementById('chooseLocalData').disabled&&!document.getElementById('importDataBtn').disabled","Original data import controls enabled")
        js("""(async()=>{const f=await(await fetch('/__fixture/science')).json();document.getElementById('chooseLocalData').click();const transfer=new DataTransfer();transfer.items.add(new File([JSON.stringify(f.data)],'public-app-soh.json',{type:'application/json'}));const input=document.getElementById('importDataFile');input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));document.getElementById('importDataName').value='公开合成 SOH · Android';document.getElementById('importDataBtn').click()})().catch(e=>window.nativeFixtureError=String(e));true""")
        awaitJs("document.getElementById('importDataResult')?.textContent.includes('已登记')===true","Original data import")
        awaitJs("!S.importing&&!document.getElementById('importDataBtn').disabled","Original data catalogue and selection finish")
        js("""document.querySelector('.nav[data-tab="studio"]').click();true""")
        awaitJs("!!window.sohProfile?.state.canRun","Original selection readiness")
        js("""(()=>{try{const scope=document.getElementById('sohMode');scope.value='multi';scope.dispatchEvent(new Event('change',{bubbles:true}))}catch(e){window.nativeFixtureError=String(e)}})();true""")
        awaitJs("!!document.querySelector('#sohSubset input[value=\"2\"]')","Original multi-segment controls")
        js("""(()=>{try{const excluded=document.querySelector('#sohSubset input[value="2"]');excluded.checked=false;excluded.dispatchEvent(new Event('change',{bubbles:true}))}catch(e){window.nativeFixtureError=String(e)}})();true""")
        awaitJs("!!window.sohProfile?.state.canRun&&!document.getElementById('startBtn').disabled&&document.querySelectorAll('#sohSubset input:checked').length===2","Original selected groups ready")
        js("""(()=>{try{const speed=document.getElementById('mobileSpeed');speed.value='3';speed.dispatchEvent(new Event('change',{bubbles:true}));document.getElementById('startBtn').click()}catch(e){window.nativeFixtureError=String(e)}})();true""")
        awaitJs("!window.sohProfile?.state.active&&window.sohProfile?.state.received?.length===18","Real original CNN worker predictions",45)
        js("""(async()=>{const r=await api('/api/run?id='+S.run);window.nativeFixtureRunId=S.run;window.nativeFixtureVerified=r.points.length===18&&r.request.group_selection.length===2&&r.request.group_selection.includes('1')&&r.request.group_selection.includes('3')&&r.points.every(p=>Math.abs(p.prediction-80)<0.0001)})().catch(e=>window.nativeFixtureError=String(e));true""")
        awaitJs("window.nativeFixtureVerified===true","Independent expected 18 predictions of 80 in groups 1/3")
        awaitJs("!S.active&&document.getElementById('transportTitle')?.textContent==='推理完成'&&document.getElementById('progressBar')?.value===100","Original completed trajectory and progress presentation")
        js("requestAnimationFrame(()=>requestAnimationFrame(()=>window.nativeTrajectoryDrawn=true));true")
        awaitJs("window.nativeTrajectoryDrawn===true","Original trajectory rendering frames")
        TestEvidence.screenshot("10-real-synthetic-cnn-trajectory")
        return JSONTokener(js("window.nativeFixtureRunId")).nextValue() as String
    }
    private fun backToNativeDevice() {
        repeat(8) {
            if(compose.onAllNodesWithText("打开观测台").fetchSemanticsNodes().isNotEmpty())return
            compose.activity.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
            try { compose.waitUntil(1500) { compose.onAllNodesWithText("打开观测台").fetchSemanticsNodes().isNotEmpty() };return }
            catch(_: androidx.compose.ui.test.ComposeTimeoutException) { }
        }
        fail("Original page history did not return to native device controls")
    }
    @Test fun nativeLoginLoadsOriginalWorkbenchWithoutDuplicateNavigation() {
        compose.onNodeWithText("设备地址").performTextInput("10.0.2.2:18943")
        compose.onNodeWithText("连接").performClick()
        compose.waitUntil(20000) { compose.onAllNodesWithText("设备密码").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("设备密码").performTextInput("synthetic-only-password")
        compose.onNodeWithText("设备密码").performImeAction()
        try { compose.waitUntil(20000) { compose.onAllNodesWithText("设备登录有效").fetchSemanticsNodes().isNotEmpty() } }
        catch(_: androidx.compose.ui.test.ComposeTimeoutException) {
            TestEvidence.screenshot("failure-native-login")
            val state=compose.runOnIdle { ViewModelProvider(compose.activity)[AppModel::class.java].connection }
            fail("Native login state ${state.phase}: ${state.message}")
        }
        assertTrue(compose.onAllNodesWithText("模拟 ESP32 · 云端验收夹具").fetchSemanticsNodes().isNotEmpty())
        compose.onNodeWithText("打开观测台").performScrollTo().assertIsDisplayed().performClick()
        val deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(45)
        var ready=false
        while(System.nanoTime()<deadline) {
            if(js("!!window.FluxWorkbenchReady&&!document.documentElement.classList.contains('workbench-loading')")=="true") { ready=true;break }
            android.os.SystemClock.sleep(150)
        }
        if(!ready) {
            TestEvidence.screenshot("failure-original-workbench")
            val boot=js("JSON.stringify({path:location.pathname,error:String(window.FluxWorkbenchBootError||''),loading:document.documentElement.classList.contains('workbench-loading'),diagnostics:window.__fluxDiagnostics})")
            val state=compose.runOnIdle { val m=ViewModelProvider(compose.activity)[AppModel::class.java];"workspace=${m.workspace?.route}, connection=${m.connection.phase}, notice=${m.notice}" }
            fail("Original staged workbench did not become ready: "+state+" "+boot.take(1200))
        }
        assertEquals("1",js("document.querySelectorAll('#startBtn').length"))
        assertEquals("true",js("!!document.getElementById('mainChart')?.getContext('2d')"))
        assertEquals("true",js("document.documentElement.scrollWidth<=innerWidth+1"))
        compose.onNodeWithText("设备",useUnmergedTree=false).assertDoesNotExist()
        TestEvidence.screenshot("07-original-workbench")
        val scientificRun=runPublicScientificFixture()
        backToNativeDevice()
        val control=java.net.URL("http://10.0.2.2:18943/__fixture/session/expire").openConnection() as java.net.HttpURLConnection
        try { control.requestMethod="POST";control.setRequestProperty("X-FluxScope-Fixture-Control","synthetic-test");control.connectTimeout=3000;control.readTimeout=3000;assertEquals(200,control.responseCode) } finally { control.disconnect() }
        compose.onNodeWithText("打开观测台").performScrollTo().assertIsDisplayed().performClick()
        compose.waitUntil(20000) { compose.onAllNodesWithText("设备登录已失效，请重新登录").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("设备密码").assertExists()
        TestEvidence.screenshot("08-expired-device-session")
        compose.onNodeWithText("设备密码").performTextInput("synthetic-only-password")
        compose.onNodeWithText("登录").performScrollTo().assertIsDisplayed().performClick()
        compose.waitUntil(20000) { compose.onAllNodesWithText("设备登录有效").fetchSemanticsNodes().isNotEmpty() }
        TestEvidence.screenshot("09-device-relogin")
        if(android.os.Build.VERSION.SDK_INT>=29) {
            compose.onNodeWithText("打开观测台").performScrollTo().assertIsDisplayed().performClick()
            awaitJs("!!window.FluxWorkbenchReady&&!document.documentElement.classList.contains('workbench-loading')","Renderer test workbench readiness",45)
            var terminated=false
            compose.activity.runOnUiThread { terminated=findWeb(compose.activity.window.decorView)?.webViewRenderProcess?.terminate()==true }
            compose.waitForIdle();assertTrue("System did not terminate the owned renderer",terminated)
            compose.waitUntil(10000) { compose.onAllNodesWithText("工作区已中断").fetchSemanticsNodes().isNotEmpty() }
            TestEvidence.screenshot("11-renderer-interruption")
            compose.onNodeWithText("重新打开工作区").performClick()
            awaitJs("!!window.FluxWorkbenchReady&&!document.documentElement.classList.contains('workbench-loading')","Explicit renderer recovery",45)
            js("""(async()=>{const r=await api('/api/run?id='+${JSONObject.quote(scientificRun)});window.nativeRecoveredFixture=r.points.length===18&&r.points.every(p=>Math.abs(p.prediction-80)<0.0001)})().catch(e=>window.nativeFixtureError=String(e));true""")
            awaitJs("window.nativeRecoveredFixture===true","Saved original prediction record survives renderer replacement")
            TestEvidence.screenshot("12-renderer-recovery")
        }
    }
}
