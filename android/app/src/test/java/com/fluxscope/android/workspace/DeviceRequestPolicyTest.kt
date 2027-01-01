package com.fluxscope.android.workspace

import org.junit.Assert.*
import org.junit.Test

class DeviceRequestPolicyTest {
    @Test fun originalNodeBindingAuthorizationAndRangeAreRetained() {
        val original=mapOf("X-Flux-Server" to "https://selected.example","Authorization" to "Bearer synthetic-only",
            "Range" to "bytes=0-7","If-Range" to "synthetic-etag","Accept" to "application/json","User-Agent" to "Synthetic WebView")
        assertEquals(original,DeviceRequestPolicy.headers(original))
    }
    @Test fun transportCookieCompressionAndCacheValidatorsAreNotCopied() {
        val original=mapOf("Cookie" to "not-the-selected-session","ORIGIN" to "http://unselected.example","HOST" to "unselected.example",
            "Connection" to "keep-alive","Accept-Encoding" to "br","Content-Length" to "999","If-None-Match" to "stale","If-Modified-Since" to "stale")
        assertTrue(DeviceRequestPolicy.headers(original).isEmpty())
    }
    @Test fun originalErrorsAndPartialResponsesPassButRedirectsDoNot() {
        for(code in listOf(200,206,400,401,403,404,409,429,500,503))assertTrue("HTTP $code",DeviceRequestPolicy.responseAllowed(code))
        for(code in listOf(0,100,101,301,302,304,307,308,600))assertFalse("HTTP $code",DeviceRequestPolicy.responseAllowed(code))
    }
}
