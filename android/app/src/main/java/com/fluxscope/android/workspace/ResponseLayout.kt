package com.fluxscope.android.workspace

/** Chromium seeks an intercepted stream using the original Range before reading it. */
data class ResponseLayout(val length:Long=-1,val prefix:Long=0,val total:Long=-1) {
    companion object {
        fun from(status:Int,length:Long,contentRange:String?):ResponseLayout {
            if(status!=206)return ResponseLayout(length)
            val match=Regex("bytes (\\d+)-(\\d+)/(\\d+)").matchEntire(contentRange.orEmpty()) ?: error("不支持此分段响应")
            val (start,end,total)=match.destructured.toList().map { it.toLong() }
            require(start>=0 && end>=start && total>end && total<=Int.MAX_VALUE)
            val size=end-start+1
            require(length<0 || length==size)
            return ResponseLayout(size,start,total)
        }
    }
}
