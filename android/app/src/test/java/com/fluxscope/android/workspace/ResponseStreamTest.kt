package com.fluxscope.android.workspace

import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException

class ResponseStreamTest {
    @Test fun byteArrayReadsKeepEofOpenUntilConsumerCloses() {
        val expected=ByteArray(23017){(it%251).toByte()};var releases=0
        val stream=ResponseStream(ByteArrayInputStream(expected),expected.size.toLong(),{false}){releases++}
        val actual=ByteArrayOutputStream();val buffer=ByteArray(4096)
        while(true){val n=stream.read(buffer);if(n<0)break;actual.write(buffer,0,n)}
        assertArrayEquals(expected,actual.toByteArray());assertEquals(-1,stream.read(buffer));assertEquals(0,stream.available());assertEquals(0,releases)
        stream.close();stream.close();assertEquals(1,releases)
    }
    @Test fun boundsAndCancellationCloseExactlyOnce() {
        var releases=0
        val stream=ResponseStream(ByteArrayInputStream(ByteArray(8)),4,{false}){releases++}
        try{stream.read(ByteArray(8));fail("Oversized stream accepted")}catch(_:IOException){}
        stream.close();assertEquals(1,releases)
        var cancel=false
        val other=ResponseStream(ByteArrayInputStream(byteArrayOf(1,2)),8,{cancel}){releases++}
        assertEquals(1,other.read());cancel=true
        try{other.read();fail("Cancelled stream read")}catch(_:IOException){}
        assertEquals(2,releases)
    }
}
