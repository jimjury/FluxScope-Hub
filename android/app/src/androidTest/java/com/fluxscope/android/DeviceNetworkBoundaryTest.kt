package com.fluxscope.android

import android.widget.FrameLayout
import androidx.test.core.app.ActivityScenario
import androidx.test.platform.app.InstrumentationRegistry
import com.fluxscope.android.core.*
import com.fluxscope.android.data.FluxApi
import com.fluxscope.android.workspace.ProfileSessions
import com.fluxscope.android.workspace.WorkspaceView
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.json.JSONTokener
import org.junit.Assert.*
import org.junit.Test
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** A real Android WebView attempts forbidden requests; a second listener must see none. */
class DeviceNetworkBoundaryTest {
    @Test fun selectedDeviceBlocksCrossOriginAndRedirectedPageAndWorkerRequests() = runBlocking {
        val origin=Origin.parse("http://10.0.2.2:18943")
        val api=FluxApi();val device=api.login(api.probe(origin),"synthetic-only-password","010203F00D01")
        fun outsideCount(): Int {
            val connection=URL(origin.url("/__fixture/boundary/count")).openConnection() as HttpURLConnection
            connection.connectTimeout=5000;connection.readTimeout=5000
            return try { connection.inputStream.use { JSONObject(it.bufferedReader().readText()).getInt("requests") } } finally { connection.disconnect() }
        }
        val before=outsideCount();val cookieDone=CountDownLatch(1);var attached=false
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            ProfileSessions.attachCookie(device,{attached=true;cookieDone.countDown()},{cookieDone.countDown()})
        }
        assertTrue(cookieDone.await(10,TimeUnit.SECONDS));assertTrue(attached)
        val scenario=ActivityScenario.launch(MainActivity::class.java);var view:WorkspaceView?=null
        try {
            scenario.onActivity { activity ->
                val workspace=WorkspaceView(activity,WorkspaceSpec(origin,device.id,"device","Network boundary fixture","/__fixture/boundary"),null,
                    {},{fail("Renderer died")},{fail("Unexpected external navigation")},{callback,_,_->callback.onReceiveValue(null)},{fail("Unexpected file export")})
                view=workspace;activity.setContentView(workspace)
            }
            var observed: JSONObject?=null
            val deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(30)
            while(System.nanoTime()<deadline) {
                val result=CountDownLatch(1);var raw="null"
                scenario.onActivity { view!!.evaluateJavascript("JSON.stringify(window.boundary||null)") {raw=it;result.countDown()} }
                assertTrue(result.await(5,TimeUnit.SECONDS))
                observed=runCatching {JSONObject(JSONTokener(raw).nextValue() as String)}.getOrNull()
                if(observed?.optBoolean("done")==true && observed.optBoolean("worker") && observed.optInt("violations")>=4) break
                Thread.sleep(100)
            }
            assertNotNull("Device boundary document did not load",observed)
            assertTrue(observed.toString(),observed!!.getBoolean("done"))
            assertTrue("Original same-origin Worker must still work",observed.getBoolean("worker"))
            assertTrue("Same-origin Blob exports must remain readable",observed.getBoolean("blob"))
            assertTrue("Browser CSP was not enforced",observed.getInt("violations")>=4)
            // Bounded quiet interval after the Worker acknowledged all of its probes.
            Thread.sleep(1000)
            assertEquals("Forbidden listener received network traffic",before,outsideCount())
        } finally {
            scenario.onActivity { activity -> view?.dispose();activity.setContentView(FrameLayout(activity)) };scenario.close()
        }
    }
}
