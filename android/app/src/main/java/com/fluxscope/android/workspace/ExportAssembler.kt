package com.fluxscope.android.workspace

import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest

/** An operation owns exactly one app-cache file. It never accepts a path from JS. */
class ExportAssembler(private val file: File, private val maxBytes: Long = 128L * 1024 * 1024) {
    private var expected = -1L;private var sequence = 0;private var output: FileOutputStream? = null;private var begun = false
    private val digest = MessageDigest.getInstance("SHA-256")
    var written = 0L;private set
    fun start(bytes: Long) {
        check(!begun);require(bytes in 0..maxBytes)
        expected = bytes;output = FileOutputStream(file);begun = true
    }
    fun startUnknownLength() { check(!begun);expected = -1;output = FileOutputStream(file);begun = true }
    fun append(seq: Int, data: ByteArray) {
        check(output != null);require(seq == sequence && seq < 8192 && data.size in 1..32768 && written + data.size <= maxBytes && (expected < 0 || written + data.size <= expected))
        output!!.write(data);digest.update(data);written += data.size;sequence++
    }
    fun finish(seq: Int): String {
        check(output != null);require(seq == sequence && (expected < 0 || written == expected))
        output!!.fd.sync();output!!.close();output = null
        return digest.digest().joinToString("") { "%02x".format(it) }
    }
    fun discard() { runCatching { output?.close() };output = null;file.delete() }
}
