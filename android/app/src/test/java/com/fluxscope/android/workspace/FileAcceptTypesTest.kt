package com.fluxscope.android.workspace

import org.junit.Assert.*
import org.junit.Test

class FileAcceptTypesTest {
    @Test fun csvKeepsWebAndAndroidProviderNames() {
        val actual=FileAcceptTypes.normalize(arrayOf(".csv,text/csv")) { if(it=="csv") "text/comma-separated-values" else null }
        assertEquals(setOf("text/csv","text/comma-separated-values","application/csv"),actual.toSet())
    }
    @Test fun extensionsAndMimeFiltersRemainIndividual() {
        assertArrayEquals(arrayOf("application/json","text/plain"),FileAcceptTypes.normalize(arrayOf(".JSON","text/plain","application/json")) { if(it=="json") "application/json" else null })
    }
    @Test fun unknownExtensionKeepsOriginalParserReachable() {
        assertArrayEquals(arrayOf("*/*"),FileAcceptTypes.normalize(arrayOf(".unknown","application/json")) { null })
        assertArrayEquals(arrayOf("*/*"),FileAcceptTypes.normalize(emptyArray()) { null })
    }
}
