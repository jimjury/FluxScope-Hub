package com.fluxscope.android.workspace

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.webkit.URLUtil
import android.webkit.WebView
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.fluxscope.android.core.WorkspaceSpec
import com.fluxscope.android.core.exportMime
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

data class StagedExport(val file: File, val name: String, val mime: String, val bytes: Long, val sha256: String)

// Constructor rejects missing features; all asynchronous bridge calls retain that checked lifetime.
@android.annotation.SuppressLint("RequiresFeature")
class WorkspaceFiles(private val context: Context, private val webView: WebView, private val spec: WorkspaceSpec,
    private val chooseDestination: (StagedExport) -> Unit, private val status: (String) -> Unit) {
    private val main = Handler(Looper.getMainLooper());private val io = Executors.newSingleThreadExecutor()
    private val closed = AtomicBoolean(false);@Volatile private var nonce: String? = null;private var assembler: ExportAssembler? = null
    @Volatile private var stagedComplete = false
    private var staged: File? = null;private var name = "";private var mime = "application/octet-stream"
    private val http = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false).callTimeout(180, TimeUnit.SECONDS).build()
    init {
        check(WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) && WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE))
        WebViewCompat.addWebMessageListener(webView, "FluxScopeFiles", setOf(spec.origin.value)) { _, message, source, mainFrame, reply ->
            if (closed.get() || !mainFrame || !spec.origin.contains(source.toString()) || message.type != WebMessageCompat.TYPE_STRING) return@addWebMessageListener
            val raw = message.data ?: return@addWebMessageListener
            if (raw.length > 65536) return@addWebMessageListener
            val packet = runCatching { JSONObject(raw) }.getOrNull() ?: return@addWebMessageListener
            if (packet.optInt("v") != 1 || packet.optString("nonce") != nonce || nonce == null) return@addWebMessageListener
            io.execute { receive(packet, reply) }
        }
    }
    private fun receive(p: JSONObject, reply: JavaScriptReplyProxy) {
        val token = p.optString("nonce");val seq = p.optInt("seq", -1)
        if (closed.get() || nonce != token || stagedComplete) return
        try {
            when (p.getString("op")) {
                "start" -> { assembler!!.start(p.getLong("bytes"));main.post { if (nonce == token && !closed.get()) status("正在准备导出…") } }
                "chunk" -> {
                    val data = p.getString("data");require(data.length <= 43692 && Regex("[A-Za-z0-9+/]*={0,2}").matches(data))
                    assembler!!.append(seq, Base64.decode(data, Base64.NO_WRAP));val bytes = assembler!!.written
                    main.post { if (nonce == token) status("正在准备导出 · $bytes 字节") }
                }
                "done" -> {
                    val hash = assembler!!.finish(seq);stagedComplete = true;val result = StagedExport(staged!!, name, mime, assembler!!.written, hash)
                    main.post { if (!closed.get() && nonce == token) { status("请选择保存位置");chooseDestination(result) } }
                }
                else -> error("未知文件消息")
            }
            main.post { if (!closed.get() && nonce == token) reply.postMessage(JSONObject().put("nonce", token).put("seq", seq).put("ok", true).toString()) }
        } catch (_: Exception) {
            assembler?.discard()
            main.post { if (!closed.get() && nonce == token) { nonce = null;status("导出准备失败，没有保存成功");reply.postMessage(JSONObject().put("nonce", token).put("seq", seq).put("ok", false).toString()) } }
        }
    }
    fun download(url: String, disposition: String?, mimeType: String?, nameHint: String? = null) {
        if (closed.get() || !spec.origin.contains(webView.url.orEmpty())) return
        val blob = url.startsWith("blob:" + spec.origin.value + "/")
        if (!blob && !spec.origin.contains(url)) { status("已阻止外部来源的文件请求");return }
        if (nonce != null) { status("请先完成或取消当前导出");return }
        name = (nameHint?.takeIf { it.isNotBlank() } ?: URLUtil.guessFileName(url, disposition, mimeType)).takeIf { it.isNotBlank() && it.length <= 240 && it.none { c -> c == '/' || c == '\\' || c.code < 32 } } ?: "FluxScope-export.bin"
        mime = exportMime(mimeType)
        if (context.cacheDir.usableSpace < 160L * 1024 * 1024) { status("应用暂存空间不足，请释放空间后重试");return }
        staged = File.createTempFile("flux-export-", ".part", context.cacheDir);assembler = ExportAssembler(staged!!);val ownedAssembler = assembler!!;stagedComplete = false;val token = UUID.randomUUID().toString();nonce = token
        if (blob) {
            val js = """(async()=>{
              const channel=window.FluxScopeFiles,nonce=${JSONObject.quote(token)};
              const send=p=>new Promise((resolve,reject)=>{const previous=channel.onmessage;const cleanup=()=>{if(channel.onmessage===receive)channel.onmessage=previous||null};const timer=setTimeout(()=>{cleanup();reject(Error('export timeout'))},30000);function receive(e){let r;try{r=JSON.parse(e.data)}catch{return}if(r.nonce!==nonce||r.seq!==p.seq)return;clearTimeout(timer);cleanup();r.ok?resolve():reject(Error('export rejected'))}channel.onmessage=receive;try{channel.postMessage(JSON.stringify({v:1,nonce,...p}))}catch(e){clearTimeout(timer);cleanup();reject(e)}});
              const r=await fetch(${JSONObject.quote(url)});const blob=await r.blob();await send({op:'start',seq:-1,bytes:blob.size});
              let seq=0;const reader=blob.stream().getReader();for(;;){const r=await reader.read();if(r.done)break;for(let i=0;i<r.value.length;i+=32768){const b=r.value.subarray(i,i+32768);await send({op:'chunk',seq:seq++,data:btoa(String.fromCharCode(...b))})}}
              await send({op:'done',seq});
            })().catch(()=>{});""".trimIndent()
            webView.evaluateJavascript(js, null)
        } else {
            val cookie = WebViewCompat.getProfile(webView).cookieManager.getCookie(spec.origin.value).orEmpty()
            io.execute {
                try {
                    http.newCall(Request.Builder().url(url).header("Cookie", cookie).header("Cache-Control", "no-store").build()).execute().use { r ->
                        require(r.code == 200);val body = r.body ?: error("无文件内容");val length = body.contentLength();require(length in -1..(128L * 1024 * 1024))
                        if (length < 0) assembler!!.startUnknownLength() else assembler!!.start(length)
                        var seq = 0;body.byteStream().use { input -> val buf = ByteArray(32768);while (true) { val n = input.read(buf);if (n < 0) break;require(nonce == token && !closed.get());assembler!!.append(seq++, buf.copyOf(n)) } }
                        val hash = assembler!!.finish(seq);stagedComplete = true;val result = StagedExport(staged!!, name, mime, assembler!!.written, hash)
                        main.post { if (!closed.get() && nonce == token) chooseDestination(result) }
                    }
                } catch (_: Exception) { ownedAssembler.discard();main.post { if (!closed.get() && nonce == token) { nonce = null;status("下载未完成，没有保存成功") } } }
            }
        }
        main.postDelayed({ if (!closed.get() && nonce == token && !stagedComplete) { nonce = null;io.execute { ownedAssembler.discard() };status("导出操作已到达等待上限，请明确重试") } }, 300000)
    }
    fun destination(result: StagedExport, uri: Uri?) {
        if (uri == null) { result.file.delete();nonce = null;status("已取消保存");return }
        io.execute {
            try {
                check(!closed.get());require(uri.scheme == "content")
                context.contentResolver.openOutputStream(uri, "w")!!.use { output -> result.file.inputStream().use { check(it.copyTo(output, 32768) == result.bytes) };output.flush() }
                val digest = java.security.MessageDigest.getInstance("SHA-256");var count = 0L
                context.contentResolver.openInputStream(uri)!!.use { input -> val buf = ByteArray(32768);while (true) { val n = input.read(buf);if (n < 0) break;digest.update(buf, 0, n);count += n } }
                check(count == result.bytes && digest.digest().joinToString("") { "%02x".format(it) } == result.sha256)
                main.post { if (!closed.get()) status("已保存 ${result.name} · ${result.bytes} 字节") }
            } catch (_: Exception) { main.post { if (!closed.get()) status("保存失败，目标文件可能不完整；原运行记录仍保留") } }
            finally { result.file.delete();nonce = null }
        }
    }
    fun close() { if (!closed.compareAndSet(false, true)) return;nonce = null;http.dispatcher.cancelAll();runCatching { WebViewCompat.removeWebMessageListener(webView, "FluxScopeFiles") };io.execute { assembler?.discard() };io.shutdown() }
}
