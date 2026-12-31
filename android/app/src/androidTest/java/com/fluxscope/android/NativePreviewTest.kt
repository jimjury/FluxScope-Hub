package com.fluxscope.android

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import org.junit.Rule
import org.junit.Test
import androidx.test.platform.app.InstrumentationRegistry
import android.graphics.Bitmap
import java.io.File

/** Real installed APK tests. These do not assert that a physical ESP32 is connected. */
class NativePreviewTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()
    private fun screenshot(name: String) {
        compose.waitForIdle()
        val i = InstrumentationRegistry.getInstrumentation()
        val directory = File(i.targetContext.getExternalFilesDir(null), "test-evidence").apply { mkdirs() }
        val bitmap = checkNotNull(i.uiAutomation.takeScreenshot())
        File(directory, "$name.png").outputStream().use { check(bitmap.compress(Bitmap.CompressFormat.PNG, 100, it)) };bitmap.recycle()
    }
    @Test fun fourNativeDestinationsAndCancelledServerDraft() {
        compose.onNodeWithText("连接设备").assertIsDisplayed()
        screenshot("01-devices")
        compose.onNodeWithText("观测").performClick()
        compose.onNodeWithText("设备观测台").assertIsDisplayed()
        screenshot("02-observation")
        compose.onNodeWithText("档案").performClick()
        compose.onNodeWithText("本机运行档案").assertIsDisplayed()
        screenshot("03-archives")
        compose.onNodeWithText("设置").performClick()
        screenshot("04-settings")
        compose.onNodeWithText("添加服务器").performClick()
        compose.onNodeWithText("HTTPS 地址").assertIsDisplayed()
        screenshot("05-server-dialog")
        compose.onNodeWithText("取消").performClick()
        compose.onNodeWithText("HTTPS 地址").assertDoesNotExist()
        compose.onNodeWithText("设备").performClick()
        compose.onNodeWithText("连接设备").assertIsDisplayed()
        compose.onNodeWithText("设备地址").performTextInput("https://public.example")
        compose.onNodeWithText("连接", useUnmergedTree = false).performClick()
        compose.onNodeWithText("设备地址应为局域网 IPv4 或 FluxScope 域名").assertIsDisplayed()
        screenshot("06-invalid-device-address")
    }
}
