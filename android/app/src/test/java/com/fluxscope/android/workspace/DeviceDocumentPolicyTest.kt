package com.fluxscope.android.workspace

import com.fluxscope.android.core.Origin
import org.junit.Assert.*
import org.junit.Test

class DeviceDocumentPolicyTest {
    @Test fun selectedOriginIsExactAndWorkersHaveConnectionPolicy() {
        val value=DeviceDocumentPolicy.csp(Origin.parse("http://192.168.42.17:8080"))
        assertTrue(value.contains("connect-src http://192.168.42.17:8080 blob:;"))
        assertTrue(value.contains("worker-src http://192.168.42.17:8080 blob:;"))
        assertTrue(value.contains("frame-src 'none'"));assertTrue(value.contains("form-action http://192.168.42.17:8080"))
        assertFalse(value.contains("https:"));assertFalse(value.contains("*"))
    }
    @Test fun upstreamPolicyIsRetainedAsAdditionalIntersection() {
        val value=DeviceDocumentPolicy.append("script-src 'none'",Origin.parse("192.168.4.1"))
        assertTrue(value.startsWith("script-src 'none', default-src http://192.168.4.1;"))
    }
}
