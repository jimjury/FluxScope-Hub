package com.fluxscope.android.core

import java.net.URI
import java.security.MessageDigest

/** Canonical origins are compared as parsed authorities, never URL prefixes. */
data class Origin private constructor(val scheme: String, val host: String, val port: Int) {
    val value: String get() = "$scheme://$host" + if (port == if (scheme == "https") 443 else 80) "" else ":$port"
    fun contains(url: String): Boolean = runCatching { from(URI(url)) == this }.getOrDefault(false)
    fun url(path: String): String {
        require(path.startsWith('/') && !path.startsWith("//"))
        val result = value + path
        require(contains(result))
        return result
    }
    companion object {
        fun parse(text: String, server: Boolean = false): Origin {
            val trimmed = text.trim()
            require(trimmed.isNotEmpty() && trimmed.length <= 2048 && trimmed.none { it.code < 32 || it == '\\' }) { "地址无效" }
            val uri = URI(if (trimmed.contains("://")) trimmed else "http://$trimmed")
            require(uri.rawUserInfo == null && uri.rawQuery == null && uri.rawFragment == null) { "地址不能包含密码、参数或操作指令" }
            require(uri.rawPath.isNullOrEmpty() || uri.rawPath == "/" || (!server && uri.rawPath in listOf("/mobile.html", "/index.html", "/fluxscope/"))) { "请输入设备或服务器的根地址" }
            val origin = from(uri)
            if (server) require(origin.scheme == "https") { "服务器必须使用 HTTPS" }
            else require(origin.scheme == "http" && (privateIpv4(origin.host) || Regex("fluxscope-[a-f0-9]{6}\\.local").matches(origin.host))) { "设备地址应为局域网 IPv4 或 FluxScope 域名" }
            return origin
        }
        private fun from(uri: URI): Origin {
            val scheme = uri.scheme?.lowercase()
            require(scheme == "http" || scheme == "https") { "仅支持 HTTP/HTTPS 地址" }
            val host = uri.host?.lowercase()?.removeSuffix(".") ?: error("主机名无效")
            require(uri.rawUserInfo == null && host.isNotBlank() && host.length <= 253 && !host.contains('%')) { "主机名无效" }
            val port = if (uri.port == -1) if (scheme == "https") 443 else 80 else uri.port
            require(port in 1..65535)
            return Origin(scheme, host, port)
        }
        fun privateIpv4(host: String): Boolean {
            val parts = host.split('.')
            if (parts.size != 4 || parts.any { it.isEmpty() || it.length > 3 || it.any { c -> !c.isDigit() } || (it.length > 1 && it[0] == '0') }) return false
            val n = parts.map { it.toInt() }
            if (n.any { it !in 0..255 }) return false
            return n[0] == 10 || n[0] == 192 && n[1] == 168 || n[0] == 172 && n[1] in 16..31 || n[0] == 169 && n[1] == 254
        }
    }
}

fun identityProfile(kind: String, id: String): String {
    require(kind in listOf("device", "server") && id.isNotBlank())
    return "flux_" + MessageDigest.getInstance("SHA-256").digest("$kind\u0000$id".toByteArray()).joinToString("") { "%02x".format(it) }
}

sealed interface ScannedTarget {
    data class Address(val origin: Origin) : ScannedTarget
    data class Server(val origin: Origin) : ScannedTarget
    data class Wifi(val ssid: String, val password: String, val security: String) : ScannedTarget
}

object QrParser {
    fun parse(text: String): ScannedTarget {
        require(text.length <= 4096 && text.none { it == '\u0000' }) { "二维码内容无效" }
        if (!text.startsWith("WIFI:")) return if (text.trim().startsWith("https://", true)) ScannedTarget.Server(Origin.parse(text, true)) else ScannedTarget.Address(Origin.parse(text))
        val fields = linkedMapOf<String, String>();val part = StringBuilder();var escaped = false
        fun field() { val value = part.toString();val i = value.indexOf(':');if (i > 0) { require(fields.put(value.substring(0, i), value.substring(i + 1)) == null) };part.clear() }
        for (ch in text.substring(5)) {
            when { escaped -> { part.append(ch);escaped = false };ch == '\\' -> escaped = true;ch == ';' -> field();else -> part.append(ch) }
        }
        require(!escaped);field()
        val ssid = fields["S"].orEmpty();val password = fields["P"].orEmpty();val security = fields["T"] ?: "nopass"
        require(ssid.toByteArray().size in 1..32 && ssid.startsWith("FluxScope-")) { "请选择 FluxScope 设备热点码" }
        require(ssid.none { it.code < 32 }) { "热点名称包含无效字符" }
        require(security in listOf("WPA", "WPA2", "nopass") && password.length <= 63) { "不支持此热点认证方式" }
        require(security == "nopass" || password.length >= 8)
        require(security == "nopass" || password.all { it.code in 32..126 }) { "热点密码应为8至63位可打印英文、数字或符号" }
        return ScannedTarget.Wifi(ssid, password, security)
    }
}

/** Every callback carries its operation generation; disconnect invalidates all earlier work. */
class OperationGate {
    private var generation = 0L
    @Synchronized fun begin(): Long = ++generation
    @Synchronized fun cancel() { generation++ }
    @Synchronized fun current(value: Long): Boolean = value == generation
}
