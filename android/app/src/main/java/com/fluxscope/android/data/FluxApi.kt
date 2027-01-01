package com.fluxscope.android.data

import com.fluxscope.android.core.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.job
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.MediaType.Companion.toMediaType
import org.json.JSONObject
import java.util.concurrent.TimeUnit

class ApiRejected(val status: Int, val errorCode: String, message: String) : IllegalStateException(message)

class FluxApi(baseClient: OkHttpClient? = null) {
    // These small control requests must not recover by replaying a mutation.
    // HTTP/1 controls explicitly close; retain the standard pool for safe HTTP/2 multiplexing.
    // A zero-idle pool can race HTTP/2's reader on a newly established TLS connection.
    private val client = (baseClient ?: OkHttpClient()).newBuilder().connectTimeout(8, TimeUnit.SECONDS).readTimeout(15, TimeUnit.SECONDS).callTimeout(20, TimeUnit.SECONDS).followRedirects(false).followSslRedirects(false).retryOnConnectionFailure(false).build()
    private val deviceClient = if (baseClient != null) client else client.newBuilder().dns(DeviceDns).proxy(java.net.Proxy.NO_PROXY).build()
    private suspend fun request(origin: Origin, path: String, body: JSONObject? = null, cookie: String = ""): Pair<JSONObject, String> = withContext(Dispatchers.IO) {
        require(path.startsWith("/api/"))
        val builder = Request.Builder().url(origin.url(path)).header("Accept", "application/json").header("Cache-Control", "no-store").header("Origin", origin.value)
        // HTTP device firmware may close HTTP/1.0 sockets immediately. Never apply
        // this hop-by-hop close hint to a TLS server's multiplexed HTTP/2 session.
        if (origin.scheme == "http") builder.header("Connection", "close")
        if (cookie.isNotEmpty()) builder.header("Cookie", cookie)
        if (body != null) builder.post(body.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
        val call = (if (origin.scheme == "http") deviceClient else client).newCall(builder.build());val cancel = currentCoroutineContext().job.invokeOnCompletion { if (it != null) call.cancel() }
        try {
            call.execute().use { response ->
                require(response.code !in 300..399) { "目标返回了重定向，已停止连接" }
                val source = response.body?.source() ?: error("服务器未返回内容")
                require(!source.request(256 * 1024L + 1)) { "设备响应过大" }
                val raw = source.readUtf8()
                if (!response.isSuccessful) {
                    val code = runCatching { JSONObject(raw).optString("error") }.getOrDefault("")
                    val message = when {
                        code == "ACCESS_INVITATION_INVALID" -> "邀请码无效，请管理员核对或重新签发"
                        code == "ACCESS_PAIRING_EXPIRED" -> "申请领取期限已过，请管理员核对"
                        code == "ACCESS_PAIRING_CONSUMED" -> "领取入口已使用，请管理员核对原授权"
                        code == "ACCESS_PAIRING_INVALID" -> "申请凭证无效，请管理员核对原申请"
                        code == "ACCESS_BLOCKED" -> "客户端已被封禁；解除后仍需管理员重新授权"
                        code == "ACCESS_APPROVAL_REQUIRED" -> "客户端尚未获批准"
                        code == "ACCESS_SCOPE_DENIED" -> "当前凭据不具备所需权限"
                        code == "ACCESS_PAUSED" -> "当前权限已暂停，请管理员处理"
                        code == "ACCESS_EXPIRED" -> "当前授权已到期，请管理员重新签发"
                        code == "ACCESS_REVOKED" -> "当前授权已撤销，请管理员重新签发"
                        code == "ACCESS_DISCONNECTED" -> "当前授权连接已断开，请管理员核对"
                        raw.contains("DEVICE_SETUP_AP") -> "首次设密需连接 ESP32 自身热点"
                        response.code == 403 -> "登录或授权被拒绝，请检查密码、接口或管理员状态"
                        response.code == 429 -> "操作过于频繁，请稍后明确重试"
                        else -> "请求失败（HTTP ${response.code}）"
                    }
                    throw ApiRejected(response.code, code, message)
                }
                JSONObject(raw) to response.headers.values("Set-Cookie").joinToString("; ") { it.substringBefore(';') }
            }
        } finally { cancel.dispose() }
    }
    suspend fun probe(origin: Origin, cookie: String = ""): MobileState {
        val d = request(origin, "/api/mobile/state", cookie = cookie).first
        val hostname = d.getString("hostname").lowercase()
        require(Regex("fluxscope-[a-f0-9]{6}").matches(hostname)) { "目标不是可识别的 FluxScope 设备" }
        return MobileState(origin, hostname, d.getBoolean("password_set"), d.getBoolean("via_ap"), d.getBoolean("authenticated"))
    }
    suspend fun login(m: MobileState, password: String, expected: String?): VerifiedDevice {
        require(password.length in 6..63 && password.all { it.code in 33..126 }) { "密码应为6至63位英文、数字或符号，不含空格" }
        require(m.passwordSet || m.viaAp) { "首次设密需连接 ESP32 自身热点" }
        val cookie = request(m.origin, "/api/mobile/login", JSONObject().put("password", password)).second
        require(cookie.startsWith("hub_session=")) { "设备未签发有效登录会话" }
        return identity(m.origin, cookie, expected)
    }
    suspend fun identity(origin: Origin, cookie: String, expected: String?): VerifiedDevice {
        val d = request(origin, "/api/device/status", cookie = cookie).first
        val id = d.getString("device_id").uppercase();require(Regex("[A-F0-9]{12}").matches(id)) { "设备身份无效" }
        require(expected == null || expected == id) { "此地址已属于另一台设备，未关联到原记录；请从新设备入口核对" }
        return VerifiedDevice(id, d.optString("name", "FluxScope · ${id.takeLast(6)}"), d.getString("version"), cookie, origin)
    }
    suspend fun requestPairing(server: Origin, name: String, invitation: String): PairingRequest {
        require(server.scheme == "https")
        val input=PairingInput.parse(name,invitation)
        val d = request(server, "/api/access/pair", JSONObject().put("action", "request").put("name", input.name).put("invitation", input.invitation)).first
        require(Regex("CLI_[a-f0-9]{24}").matches(d.getString("client")) && Regex("[a-f0-9]{32}").matches(d.getString("pairing")) && Regex("[A-Za-z0-9_-]{43}").matches(d.getString("claim_secret")) && d.getLong("expires")>0) { "申请响应不完整，请管理员核对提交结果" }
        return PairingRequest(server.value, d.getString("client"), d.getString("pairing"), d.getString("claim_secret"), d.getLong("expires"))
    }
    suspend fun claim(p: PairingRequest): ServerGrants? {
        val d = request(Origin.parse(p.server, true), "/api/access/pair", JSONObject().put("action", "claim").put("pairing", p.pairing).put("claim_secret", p.secret)).first
        if (d.optString("state") == "pending") return null
        require(d.optString("state") == "approved" && d.getString("client") == p.client) { "领取结果身份或状态不匹配，请管理员核对" }
        val tokens = d.getJSONObject("tokens");val expires = d.getJSONObject("expires")
        require(tokens.length() in 1..2 && tokens.keys().asSequence().all { it in listOf("resource","compute") }) { "领取权限范围无效" }
        fun scope(name: String): Grant? {
            if (!tokens.has(name)) return null
            val token=tokens.getString(name);val prefix=if(name=="resource") "fsr_" else "fsc_"
            require(Regex(prefix+"[A-Za-z0-9_-]{43}").matches(token) && expires.has(name)) { "领取权限或期限不完整，请管理员核对" }
            val expiry=if(expires.isNull(name)) null else expires.getLong(name).also { require(it>0) }
            return Grant(token,expiry)
        }
        return ServerGrants(p.server, scope("resource"), scope("compute"))
    }
}
