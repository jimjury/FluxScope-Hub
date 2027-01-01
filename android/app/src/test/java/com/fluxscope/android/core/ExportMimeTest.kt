package com.fluxscope.android.core

import org.junit.Assert.*
import org.junit.Test

class ExportMimeTest {
    @Test fun charsetDoesNotTurnOriginalCsvIntoUnknownBinary() {
        assertEquals("text/csv",exportMime("text/csv;charset=utf-8"))
        assertEquals("application/json",exportMime(" Application/JSON; charset=utf-8 "))
        assertEquals("application/octet-stream",exportMime(null))
        assertEquals("application/octet-stream",exportMime("not-a-mime"))
    }
}
