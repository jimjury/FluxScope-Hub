package com.fluxscope.android.workspace

import java.io.InputStream
import java.io.IOException

/** WebResourceResponse reads byte[] and owns close(), including after EOF. */
class ResponseStream(private val source: InputStream, private val limit: Long,
    private val cancelled: () -> Boolean, private val released: (InputStream) -> Unit) : InputStream() {
    @Volatile private var finished=false
    private var count=0L
    private fun checkOpen() { if(finished || cancelled()) {close();throw IOException("设备资源加载已停止")} }
    private fun consume(n:Int):Int {
        if(n>0) {count+=n;if(count>limit) {close();throw IOException("设备资源超过加载上限")}}
        return n // EOF is not close: WebView may still query available()/read again.
    }
    override fun read():Int {checkOpen();val value=source.read();consume(if(value<0)-1 else 1);return value}
    override fun read(b:ByteArray):Int=read(b,0,b.size)
    override fun read(b:ByteArray,off:Int,len:Int):Int {checkOpen();return consume(source.read(b,off,len))}
    override fun available():Int=if(finished)0 else source.available()
    @Synchronized override fun close() {if(!finished){finished=true;try{source.close()}finally{released(this)}}}
}
