package com.fluxscope.android.workspace

import java.nio.file.Files
import org.junit.Assert.*
import org.junit.Test

class ExportAssemblerTest {
    @Test fun writesBinaryExactlyAndVerifiesDigest() {
        val p = Files.createTempFile("flux-test", ".bin").toFile()
        try {
            val payload = byteArrayOf(0, 1, 127, -128, -1);val a = ExportAssembler(p)
            a.start(5);a.append(0, payload.copyOfRange(0, 2));a.append(1, payload.copyOfRange(2, 5));val digest = a.finish(2)
            assertArrayEquals(payload, p.readBytes());assertEquals(64, digest.length)
        } finally { p.delete() }
    }
    @Test fun outOfOrderOverflowAndTruncationNeverComplete() {
        val p = Files.createTempFile("flux-test", ".bin").toFile();val a = ExportAssembler(p, 4)
        try {
            try { a.start(5);fail() } catch (_: IllegalArgumentException) {}
            a.start(4)
            try { a.append(1, byteArrayOf(1));fail() } catch (_: IllegalArgumentException) {}
            a.append(0, byteArrayOf(1, 2))
            try { a.append(1, byteArrayOf(3, 4, 5));fail() } catch (_: IllegalArgumentException) {}
            try { a.finish(1);fail() } catch (_: IllegalArgumentException) {}
        } finally { a.discard() };assertFalse(p.exists())
    }
}
