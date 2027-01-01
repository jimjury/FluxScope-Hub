package com.fluxscope.android.workspace

import com.fluxscope.android.core.Origin

/** Additive CSP: a server's own restrictions are retained as a separate policy. */
object DeviceDocumentPolicy {
    fun csp(origin: Origin): String {
        require(origin.scheme == "http")
        val source = origin.value
        return "default-src $source; script-src $source 'unsafe-inline' 'unsafe-eval'; " +
            "style-src $source 'unsafe-inline'; img-src $source data: blob:; font-src $source data:; " +
            "connect-src $source blob:; worker-src $source blob:; child-src 'none'; frame-src 'none'; " +
            "object-src 'none'; base-uri $source; form-action $source; frame-ancestors 'none'"
    }
    fun append(original: String?, origin: Origin): String =
        listOfNotNull(original?.takeIf { it.isNotBlank() }, csp(origin)).joinToString(", ")
}
