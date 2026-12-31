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

/** Uses the original staged workbench and synthetic hardware state on the runner. */
class OriginalWorkbenchTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()
    private fun findWeb(v: View): WebView? {
        if (v is WebView) return v
        if (v is ViewGroup) for(i in 0 until v.childCount) findWeb(v.getChildAt(i))?.let { return it }
        return null
    }
    private fun js(script: String): String {
        val latch=CountDownLatch(1);var value=""
        compose.activity.runOnUiThread {
            val view=findWeb(compose.activity.window.decorView)
            if(view==null) { latch.countDown();return@runOnUiThread }
            view.evaluateJavascript(script) { value=it;latch.countDown() }
        }
        assertTrue("JS result timeout",latch.await(10,TimeUnit.SECONDS));return value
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
            val boot=js("JSON.stringify({path:location.pathname,error:String(window.FluxWorkbenchBootError||''),loading:document.documentElement.classList.contains('workbench-loading')})")
            fail("Original staged workbench did not become ready: "+boot.take(1200))
        }
        assertEquals("1",js("document.querySelectorAll('#startBtn').length"))
        assertEquals("true",js("!!document.getElementById('mainChart')?.getContext('2d')"))
        assertEquals("true",js("document.documentElement.scrollWidth<=innerWidth+1"))
        compose.onNodeWithText("设备",useUnmergedTree=false).assertDoesNotExist()
        TestEvidence.screenshot("07-original-workbench")
        compose.activity.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
        compose.waitUntil(10000) { compose.onAllNodesWithText("打开观测台").fetchSemanticsNodes().isNotEmpty() }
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
    }
}
