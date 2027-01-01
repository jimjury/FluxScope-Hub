package com.fluxscope.android.workspace

/** End-to-end metadata stays on the selected origin; transport/session headers are rebuilt. */
object DeviceRequestPolicy {
    private val excluded=setOf("host","connection","keep-alive","proxy-authenticate","proxy-authorization",
        "te","trailer","transfer-encoding","upgrade","content-length","accept-encoding","cookie","origin",
        "if-none-match","if-modified-since")
    fun headers(input:Map<String,String>):Map<String,String> = input.filterKeys {it.lowercase() !in excluded}
    fun responseAllowed(code:Int):Boolean = code in 200..299 || code in 400..599
}
