package com.fluxscope.android

import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.After
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Actual DocumentsUI save/cancel and actual Blob bridge; no picker stubs or storage permission. */
class SystemFileExportTest {
    @get:Rule val compose=createAndroidComposeRule<MainActivity>()
    @After fun captureFinalState() { TestEvidence.screenshot("15-file-export-state") }
    private fun findWeb(v:View):WebView? {
        if(v is WebView)return v
        if(v is ViewGroup)for(i in 0 until v.childCount)findWeb(v.getChildAt(i))?.let{return it}
        return null
    }
    private fun js(script:String):String {
        compose.waitForIdle()
        val done=CountDownLatch(1);var result=""
        compose.activity.runOnUiThread { val web=findWeb(compose.activity.window.decorView)
            if(web==null)done.countDown() else web.evaluateJavascript(script){result=it;done.countDown()} }
        assertTrue(done.await(10,TimeUnit.SECONDS));return result
    }
    private fun waitJs(expression:String) {
        val until=System.nanoTime()+TimeUnit.SECONDS.toNanos(30)
        while(System.nanoTime()<until) {if(js(expression)=="true")return;Thread.sleep(100)}
        fail("Export fixture not ready: $expression")
    }
    @Test fun blobKeepsOriginalNameAndBytesThroughSystemSaveAndCancel() {
        val connection=URL("http://10.0.2.2:18943/__fixture/export/meta").openConnection() as HttpURLConnection
        connection.connectTimeout=5000;connection.readTimeout=5000
        val expected=try {connection.inputStream.use{JSONObject(it.bufferedReader().readText())}}finally{connection.disconnect()}
        compose.onNodeWithText("设备地址").performTextInput("10.0.2.2:18943")
        compose.onAllNodesWithText("连接").onFirst().performClick()
        compose.waitUntil(20000){compose.onAllNodesWithText("设备密码").fetchSemanticsNodes().isNotEmpty()}
        compose.onNodeWithText("设备密码").performTextInput("synthetic-only-password");compose.onNodeWithText("设备密码").performImeAction()
        compose.waitUntil(20000){compose.onAllNodesWithText("设备登录有效").fetchSemanticsNodes().isNotEmpty()}
        compose.runOnIdle { ViewModelProvider(compose.activity)[AppModel::class.java].enterDevice("/__fixture/export") }
        waitJs("!!document.getElementById('export')")
        val device=UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        fun exportAndFindName(label:String="Export synthetic CSV") = run {
            val action=device.wait(Until.findObject(By.text(label)),5000) ?: error("Visible export action missing")
            action.click()
            val editor=device.wait(Until.findObject(By.clazz("android.widget.EditText")),15000)
                ?: error("Actual Android DocumentsUI was not opened")
            assertEquals("Original Blob filename changed",expected.getString("name"),editor.text)
            editor
        }
        exportAndFindName();TestEvidence.screenshot("13-system-file-cancel");device.pressBack()
        if(!device.wait(Until.gone(By.clazz("android.widget.EditText")),1500))device.pressBack()
        compose.waitUntil(15000){compose.onAllNodesWithText("已取消保存",substring=true).fetchSemanticsNodes().isNotEmpty()}
        assertEquals("\"preserved\"",js("localStorage.getItem('native-export-record')"))
        val filename="fluxscope-synthetic-"+UUID.randomUUID().toString().replace("-","")+".csv"
        exportAndFindName("Export detached CSV").text=filename
        val save=device.wait(Until.findObject(By.text(java.util.regex.Pattern.compile("(?i)save"))),5000) ?: error("System Save action missing")
        save.click()
        compose.waitUntil(20000){compose.onAllNodesWithText("已保存 ",substring=true).fetchSemanticsNodes().isNotEmpty()}
        val hash=device.executeShellCommand("sha256sum /sdcard/Download/$filename").trim().substringBefore(' ')
        assertEquals("Actual saved document bytes differ from independent Python fixture",expected.getString("sha256"),hash)
        val count=device.executeShellCommand("stat -c %s /sdcard/Download/$filename").trim().toLong()
        assertEquals(expected.getLong("bytes"),count)
        assertEquals("\"preserved\"",js("localStorage.getItem('native-export-record')"))
        TestEvidence.screenshot("14-system-file-saved")
        val importAction=device.wait(Until.findObject(By.text("Import saved synthetic CSV")),5000) ?: error("Visible import action missing")
        importAction.click()
        val saved=device.wait(Until.findObject(By.text(filename)),15000) ?: error("Saved CSV missing from actual system OpenDocument picker")
        saved.click()
        assertTrue("Actual system picker did not return the selected CSV",device.wait(Until.gone(By.pkg("com.google.android.documentsui")),10000))
        waitJs("!!window.nativeImported")
        assertEquals("true",js("window.nativeImported.same===true"))
        assertEquals(expected.getLong("bytes").toString(),js("window.nativeImported.bytes"))
        assertEquals(org.json.JSONObject.quote(filename),js("window.nativeImported.name"))
        TestEvidence.screenshot("16-system-file-imported")
    }
}
