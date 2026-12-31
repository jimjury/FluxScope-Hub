package com.fluxscope.android.workspace

import android.webkit.WebResourceResponse
import com.fluxscope.android.core.Origin
import com.fluxscope.android.core.WorkspaceSpec
import com.fluxscope.android.data.DeviceDns
import okhttp3.Call
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.FilterInputStream
import java.io.InputStream
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

/** Selected-device GETs only. No proxy bridge, mutation replay, or cross-origin redirect. */
class DeviceResourceLoader(private val spec: WorkspaceSpec, private val cookie: () -> String) {
    private val calls = ConcurrentHashMap.newKeySet<Call>()
    private val streams = ConcurrentHashMap.newKeySet<InputStream>()
    @Volatile private var closed = false
    private val client = OkHttpClient.Builder().dns(DeviceDns).proxy(java.net.Proxy.NO_PROXY)
        .followRedirects(false)
        .followSslRedirects(false).retryOnConnectionFailure(false).connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS).callTimeout(30, TimeUnit.SECONDS).build()

    init { require(spec.kind == "device" && spec.origin.scheme == "http" && Origin.privateIpv4(spec.origin.host)) }

    private fun bytes(url: String, session: String, limit: Long): Pair<ByteArray, Map<String, String>> {
        check(!closed)
        require(spec.origin.contains(url))
        val request = Request.Builder().url(url).header("Cookie", session).header("Origin", spec.origin.value)
            .header("Cache-Control", "no-cache").header("Connection", "close").build()
        val call = client.newCall(request);calls.add(call)
        try {
            return call.execute().use { response ->
                check(!closed)
                require(response.isSuccessful) { "设备资源未成功返回" } // Includes all 3xx: never followed.
                val source = response.body?.source() ?: error("设备资源为空")
                require(!source.request(limit + 1)) { "设备网页资源超过加载上限" }
                val headers = linkedMapOf<String, String>()
                response.headers.names().forEach { name ->
                    if (name.lowercase() !in setOf("content-length", "content-encoding", "transfer-encoding", "set-cookie", "connection")) {
                        headers[name] = response.headers.values(name).joinToString(", ")
                    }
                }
                source.readByteArray() to headers
            }
        } finally { calls.remove(call) }
    }
    fun load(url: String, mainFrame: Boolean): WebResourceResponse {
        try {
            val session = cookie()
            require(session.startsWith("hub_session="))
            if (mainFrame) {
                val (status, _) = bytes(spec.origin.url("/api/device/status"), session, 256 * 1024)
                require(JSONObject(String(status, Charsets.UTF_8)).getString("device_id").uppercase() == spec.identity) { "设备身份已变化" }
            }
            val call = client.newCall(Request.Builder().url(url).header("Cookie", session).header("Origin", spec.origin.value).header("Cache-Control", "no-cache").header("Connection", "close").build())
            calls.add(call)
            val response = try { call.execute() } catch(e: Exception) { calls.remove(call);throw e }
            val stream = try {
                check(!closed);require(response.isSuccessful)
                val body = response.body ?: error("设备资源为空")
                object : FilterInputStream(body.byteStream()) {
                    var count = 0L;var finished = false
                    fun consume(n: Int): Int {
                        if (n < 0) close() else {
                            count += n
                            if (closed || count > if(mainFrame) 4 * 1024 * 1024L else 128 * 1024 * 1024L) { close();throw java.io.IOException("设备资源加载已停止") }
                        }
                        return n
                    }
                    override fun read(): Int { val value=super.read();consume(if(value<0) -1 else 1);return value }
                    override fun read(b: ByteArray, off: Int, len: Int): Int = consume(`in`.read(b, off, len))
                    override fun close() { if(!finished) { finished=true;super.close();response.close();calls.remove(call);streams.remove(this) } }
                }
            } catch(e: Exception) { response.close();calls.remove(call);throw e }
            streams.add(stream)
            if(closed) { stream.close();return blocked() }
            val headers = linkedMapOf<String,String>()
            response.headers.names().forEach { name ->
                if(name.lowercase() !in setOf("content-length","content-encoding","transfer-encoding","set-cookie","connection")) headers[name]=response.headers.values(name).joinToString(", ")
            }
            val original = headers.entries.firstOrNull { it.key.equals("Content-Security-Policy", true) }?.value
            headers.keys.filter { it.equals("Content-Security-Policy", true) }.toList().forEach { headers.remove(it) }
            // Also present on Worker scripts: their fetch/importScripts obey the same origin policy.
            headers["Content-Security-Policy"] = DeviceDocumentPolicy.append(original, spec.origin)
            headers["Referrer-Policy"] = "no-referrer"
            headers["Cache-Control"] = "no-store"
            val contentType = headers.entries.firstOrNull { it.key.equals("Content-Type", true) }?.value.orEmpty()
            val mime = contentType.substringBefore(';').ifBlank { "application/octet-stream" }
            return WebResourceResponse(mime, if (mime.startsWith("text/") || mime.contains("javascript") || mime.contains("json")) "UTF-8" else null,
                response.code, response.message.ifBlank { "OK" }, headers, stream)
        } catch (_: Exception) { return blocked() }
    }
    fun close() { closed = true;calls.forEach { it.cancel() };streams.forEach { runCatching { it.close() } };streams.clear();calls.clear();client.connectionPool.evictAll() }
    companion object {
        fun blocked() = WebResourceResponse("text/plain", "UTF-8", 403, "Blocked device resource",
            mapOf("Cache-Control" to "no-store", "Content-Security-Policy" to "default-src 'none'"),
            ByteArrayInputStream("设备资源未通过来源、会话或身份检查，请返回设备页重新连接".toByteArray(Charsets.UTF_8)))
    }
}
