package com.fluxscope.android.workspace

import java.io.InputStream
import java.io.IOException

/** WebResourceResponse reads byte[] and owns close(), including after EOF. */
class ResponseStream(private val source: InputStream, private val limit: Long,
    private val cancelled: () -> Boolean, private val layout:ResponseLayout=ResponseLayout(), private val released: (InputStream) -> Unit) : InputStream() {
    @Volatile private var finished=false
    private var count=0L
    private var prefix=layout.prefix
    private fun checkOpen() { if(finished || cancelled()) {close();throw IOException("设备资源加载已停止")} }
    private fun consume(n:Int):Int {
        if(n>0) {count+=n;if(count>limit) {close();throw IOException("设备资源超过加载上限")}}
        return n // EOF is not close: WebView may still query available()/read again.
    }
    override fun read():Int {checkOpen();val value=source.read();consume(if(value<0)-1 else 1);return value}
    override fun read(b:ByteArray):Int=read(b,0,b.size)
    override fun read(b:ByteArray,off:Int,len:Int):Int {checkOpen();return consume(source.read(b,off,len))}
    override fun available():Int {
        if(finished || layout.length>=0 && count>=layout.length)return 0
        // WebView derives Content-Length from available(), then appends supplied
        // headers. Supply one size through the stream, never a duplicate header.
        val size=if(layout.total>=0) layout.total-(layout.prefix-prefix)-count else layout.length-count
        return if(size>=0) size.coerceAtMost(Int.MAX_VALUE.toLong()).toInt() else source.available()
    }
    override fun skip(n:Long):Long {
        checkOpen();if(n<=0)return 0
        // The server already sliced a 206 body. Absorb Chromium's initial seek
        // without discarding these actual bytes a second time.
        if(count==0L && prefix>0) {val skipped=minOf(n,prefix);prefix-=skipped;return skipped}
        return super.skip(n)
    }
    @Synchronized override fun close() {if(!finished){finished=true;try{source.close()}finally{released(this)}}}
}
