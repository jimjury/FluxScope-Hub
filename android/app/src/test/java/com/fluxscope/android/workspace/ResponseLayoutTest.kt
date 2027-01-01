package com.fluxscope.android.workspace

import java.io.ByteArrayInputStream
import org.junit.Assert.*
import org.junit.Test

class ResponseLayoutTest {
    @Test fun socketAvailableZeroDoesNotReplaceKnownLength() {
        val source=object:ByteArrayInputStream("abcdefgh".toByteArray()){ override fun available()=0 }
        val stream=ResponseStream(source,100,{false},ResponseLayout.from(200,8,null)){}
        assertEquals(8,stream.available());assertEquals(3,stream.read(ByteArray(3)));assertEquals(5,stream.available())
        assertEquals("defgh",stream.readBytes().toString(Charsets.UTF_8));assertEquals(0,stream.available());stream.close()
    }
    @Test fun alreadySlicedNonzeroRangeSurvivesChromiumSeek() {
        val stream=ResponseStream(ByteArrayInputStream("ijklmnop".toByteArray()),100,{false},ResponseLayout.from(206,8,"bytes 8-15/16")){}
        assertEquals(16,stream.available());assertEquals(8,stream.skip(8));assertEquals(8,stream.available())
        assertEquals("ijklmnop",stream.readBytes().toString(Charsets.UTF_8));assertEquals(0,stream.available());stream.close()
    }
    @Test fun boundedRangeUsesOnlyActualBodyBytes() {
        val stream=ResponseStream(ByteArrayInputStream("ijkl".toByteArray()),100,{false},ResponseLayout.from(206,4,"bytes 8-11/16")){}
        assertEquals(16,stream.available());assertEquals(8,stream.skip(8));assertEquals("ijkl",stream.readBytes().toString(Charsets.UTF_8));assertEquals(0,stream.available());stream.close()
    }
    @Test fun malformedOrMismatchedRangeFailsClosed() {
        for(value in listOf("bytes 8-15/8","bytes 15-8/16","bytes 0-7/*","bytes 0-6/16")) {
            try{ResponseLayout.from(206,8,value);fail(value)}catch(_:IllegalArgumentException){}catch(_:IllegalStateException){}
        }
    }
}
