package com.fluxscope.android

import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.test.platform.app.InstrumentationRegistry
import com.fluxscope.android.core.*
import com.fluxscope.android.workspace.ProfileSessions
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import androidx.test.core.app.ActivityScenario
import android.widget.FrameLayout

/** Executes real system WebView JS and persistence APIs; never substitutes desktop Chromium. */
class WebViewCapabilitiesTest {
    @Test fun nativeDeviceCookieIsAcceptedBeforeWorkbenchCreation() {
        val i=InstrumentationRegistry.getInstrumentation();val completed=CountDownLatch(1)
        val id=UUID.randomUUID().toString().replace("-","").take(12).uppercase();val origin=Origin.parse("http://192.168.4.1")
        var accepted=false;var actual=""
        i.runOnMainSync {
            ProfileSessions.attachCookie(VerifiedDevice(id,"Synthetic cookie fixture","1.2.43","hub_session=synthetic-cookie-test",origin), {
                accepted=true;actual=ProfileSessions.cookie(id,origin);completed.countDown()
            }, { completed.countDown() })
        }
        assertTrue("Cookie callback timeout",completed.await(10,TimeUnit.SECONDS))
        assertTrue("Profile cookie was rejected",accepted);assertTrue("Cookie was not readable in its own profile",actual.contains("hub_session=synthetic-cookie-test"))
    }
    @Test fun workerWasmCanvasIndexedDbAndSameOriginProfileIsolation() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val scenario = ActivityScenario.launch(MainActivity::class.java)
        try {
        val missing = mutableListOf<String>()
        instrumentation.runOnMainSync { missing.addAll(ProfileSessions.missingCapabilities()) }
        assertEquals("Runtime WebView cannot meet this preview's required isolation", emptyList<String>(), missing)
        val prefix = "instrumented-" + UUID.randomUUID()
        fun runProfile(id: String, seed: Boolean): JSONObject {
            val done = CountDownLatch(1);var result = "";var view: WebView? = null
            scenario.onActivity { activity ->
                val v = WebView(activity);view = v
                ProfileSessions.apply(v, WorkspaceSpec(Origin.parse("http://192.168.4.1"), id, "device", "Instrumentation", "/"))
                v.settings.javaScriptEnabled = true;v.settings.domStorageEnabled = true
                activity.setContentView(v)
                v.webViewClient = object : WebViewClient() {
                    override fun onPageFinished(web: WebView, url: String) {
                        val script = """(async()=>{try{
                            const before=localStorage.getItem('isolation');
                            if($seed)localStorage.setItem('isolation','saved');
                            const worker=await new Promise((ok,fail)=>{const timer=setTimeout(()=>fail(Error('worker timeout')),7000);const u=URL.createObjectURL(new Blob(['onmessage=e=>postMessage(e.data+1)'],{type:'text/javascript'}));const w=new Worker(u);w.onmessage=e=>{clearTimeout(timer);w.terminate();URL.revokeObjectURL(u);ok(e.data)};w.onerror=fail;w.postMessage(41)});
                            const wasm=(await WebAssembly.instantiate(new Uint8Array([0,97,115,109,1,0,0,0]))).instance instanceof WebAssembly.Instance;
                            const canvas=document.createElement('canvas');canvas.width=2;canvas.height=2;const ctx=canvas.getContext('2d');ctx.fillStyle='#ff0000';ctx.fillRect(0,0,2,2);
                            const db=await new Promise((ok,fail)=>{const r=indexedDB.open('native-capability',1);r.onupgradeneeded=()=>r.result.createObjectStore('values');r.onsuccess=()=>ok(r.result);r.onerror=()=>fail(r.error)});
                            const previous=await new Promise((ok,fail)=>{const r=db.transaction('values').objectStore('values').get('x');r.onsuccess=()=>ok(r.result||null);r.onerror=()=>fail(r.error)});
                            if($seed)await new Promise((ok,fail)=>{const tx=db.transaction('values','readwrite');tx.objectStore('values').put('saved','x');tx.oncomplete=ok;tx.onerror=fail});db.close();
                            window.testResult={before,previous,worker,wasm,canvas:ctx.getImageData(0,0,1,1).data[0]===255};
                        }catch(e){window.testResult={error:String(e)}}})();""".trimIndent()
                        web.evaluateJavascript(script, null)
                        fun poll(attempt: Int) { web.evaluateJavascript("JSON.stringify(window.testResult||null)") { raw ->
                            if(raw!="null" && raw!="\"null\"") { result=raw;done.countDown() }
                            else if(attempt<200) web.postDelayed({poll(attempt+1)},100)
                            else done.countDown()
                        } }
                        poll(0)
                    }
                }
                v.loadDataWithBaseURL("http://192.168.4.1/", "<html><body>Instrumentation capability fixture</body></html>", "text/html", "UTF-8", null)
            }
            try { assertTrue("WebView script did not finish", done.await(30, TimeUnit.SECONDS));assertTrue(result.isNotBlank())
                return JSONObject(org.json.JSONTokener(result).nextValue() as String)
            } finally { scenario.onActivity { activity -> activity.setContentView(FrameLayout(activity));view?.destroy() } }
        }
        val a = runProfile(prefix+"A",true);assertFalse(a.toString(),a.has("error"));assertEquals(42,a.getInt("worker"));assertTrue(a.getBoolean("wasm"));assertTrue(a.getBoolean("canvas"))
        val b = runProfile(prefix+"B",false);assertFalse(b.toString(),b.has("error"));assertTrue(b.isNull("before"));assertTrue(b.isNull("previous"))
        val reopened = runProfile(prefix+"A",false);assertEquals("saved",reopened.getString("before"));assertEquals("saved",reopened.getString("previous"))
        } finally { scenario.close() }
    }
}
