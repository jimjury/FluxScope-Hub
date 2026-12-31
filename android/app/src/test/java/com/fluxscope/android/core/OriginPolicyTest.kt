package com.fluxscope.android.core

import org.junit.Assert.*
import org.junit.Test

class OriginPolicyTest {
    private fun rejected(block: () -> Unit) { try { block();fail("Must reject") } catch (_: IllegalArgumentException) {} catch (_: IllegalStateException) {} }
    @Test fun exactOriginPreventsHostPrefixAndPortConfusion() {
        val d = Origin.parse("http://192.168.4.1/mobile.html")
        assertTrue(d.contains("http://192.168.4.1/api/mobile/state"));assertTrue(d.contains("http://192.168.4.1:80/"))
        assertFalse(d.contains("http://192.168.4.1.evil.test/"));assertFalse(d.contains("http://192.168.4.1:81/"));assertFalse(d.contains("https://192.168.4.1/"));assertFalse(d.contains("http://192.168.4.1@evil.test/"))
    }
    @Test fun rejectsCommandsCredentialsPublicHttpAndAmbiguousIp() {
        for (s in listOf("intent://scan", "file:///sdcard/private", "content://user/private", "javascript:alert(1)", "http://127.0.0.1", "http://8.8.8.8", "http://192.168.004.1", "http://192.168.4.1/?token=secret", "http://u:p@192.168.4.1", "http://192.168.4.1/api/device/ota/start")) rejected { Origin.parse(s) }
        rejected { Origin.parse("http://server.example", true) }
        assertEquals("https://server.example", Origin.parse("https://SERVER.example/", true).value)
    }
    @Test fun sameIpDifferentDevicesHaveDifferentProfilesAndChangedIpSameDeviceDoesNot() {
        assertNotEquals(identityProfile("device", "001122AABBCC"), identityProfile("device", "001122DDEEFF"))
        assertNotEquals(identityProfile("device", "001122AABBCC"), identityProfile("server", "001122AABBCC"))
        assertEquals(identityProfile("device", "001122AABBCC"), identityProfile("device", "001122AABBCC"))
    }
    @Test fun qrOnlySelectsTargetAndPreservesEscapedWifiValues() {
        val w = QrParser.parse("WIFI:T:WPA;S:FluxScope-AABBCC;P:test\\;pass;;") as ScannedTarget.Wifi
        assertEquals("test;pass", w.password);assertEquals("FluxScope-AABBCC", w.ssid)
        rejected { QrParser.parse("WIFI:T:WPA;S:Unrelated;P:longpassword;;") }
        rejected { QrParser.parse("WIFI:S:FluxScope-AABBCC;S:Other;;") }
        rejected { QrParser.parse("WIFI:T:WPA;S:FluxScope-AABBCC;P:无效密码无效密码;;") }
        assertTrue(QrParser.parse("http://192.168.4.1/mobile.html") is ScannedTarget.Address)
        assertTrue(QrParser.parse("https://server.example/") is ScannedTarget.Server)
        rejected { QrParser.parse("https://server.example/?token=do-not-import") }
        rejected { QrParser.parse("https://user:password@server.example/") }
    }
    @Test fun disconnectAndNewConnectInvalidateLateSuccess() {
        val gate = OperationGate();val first = gate.begin();gate.cancel();assertFalse(gate.current(first))
        val second = gate.begin();assertFalse(gate.current(first));assertTrue(gate.current(second))
    }
}
