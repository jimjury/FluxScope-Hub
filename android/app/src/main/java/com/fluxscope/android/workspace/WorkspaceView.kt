package com.fluxscope.android.workspace

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.net.http.SslError
import android.webkit.*
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.fluxscope.android.BuildConfig
import com.fluxscope.android.core.*
import org.json.JSONObject
import java.io.ByteArrayInputStream

@SuppressLint("SetJavaScriptEnabled")
class WorkspaceView(context: Context, val spec: WorkspaceSpec, grants: ServerGrants?,
    private val onStatus: (String) -> Unit, private val onRendererFailure: () -> Unit,
    private val onExternal: (Uri) -> Unit, private val onChooseInput: (ValueCallback<Array<Uri>>, Array<String>, Boolean) -> Unit,
    chooseOutput: (StagedExport) -> Unit) : WebView(context) {
    private val files: WorkspaceFiles
    private val deviceResources: DeviceResourceLoader?
    private var disposed = false
    private val credentialsApplied = mutableSetOf<String>()
    init {
        require(spec.kind != "server" || spec.origin.scheme == "https")
        ProfileSessions.apply(this, spec)
        // ProfileStore/profile selection stay on the UI thread; only CookieManager's
        // thread-safe read is used by background shouldInterceptRequest callbacks.
        deviceResources = if (spec.kind == "device" && WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) {
            val cookies = WebViewCompat.getProfile(this).cookieManager
            DeviceResourceLoader(spec) { cookies.getCookie(spec.origin.value).orEmpty().split(';').map { it.trim() }.firstOrNull { it.startsWith("hub_session=") }.orEmpty() }
        } else null
        setBackgroundColor(android.graphics.Color.rgb(245, 247, 250))
        settings.apply {
            javaScriptEnabled = true;domStorageEnabled = true;allowFileAccess = false;allowContentAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            javaScriptCanOpenWindowsAutomatically = false;setSupportMultipleWindows(false)
            setGeolocationEnabled(false);setSupportZoom(true);builtInZoomControls = true;displayZoomControls = false
            safeBrowsingEnabled = true;mediaPlaybackRequiresUserGesture = true
        }
        setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        files = WorkspaceFiles(context, this, spec, chooseOutput, onStatus)
        webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (spec.origin.contains(request.url.toString())) return false
                if (request.isForMainFrame && request.hasGesture() && request.url.scheme in listOf("https", "http")) onExternal(request.url)
                return true
            }
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                val url = request.url.toString()
                if (spec.origin.contains(url)) {
                    if (deviceResources != null) {
                        if (request.method == "GET") return deviceResources.load(url, request.isForMainFrame, request.requestHeaders)
                        if (request.isForMainFrame) return DeviceResourceLoader.blocked()
                    }
                    return null
                }
                if (url.startsWith("blob:${spec.origin.value}/")) return null
                return WebResourceResponse("text/plain", "UTF-8", 403, "Blocked origin", mapOf("Cache-Control" to "no-store"), ByteArrayInputStream("Origin not selected".toByteArray()))
            }
            override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) { handler.cancel();onStatus("证书校验失败，已停止连接") }
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) { if (request.isForMainFrame) onStatus("工作区未加载完成，请检查连接后明确重试") }
            override fun onPageFinished(view: WebView, url: String) {
                if (!spec.origin.contains(url)) { stopLoading();onStatus("已阻止未选择的来源");return }
                onStatus("")
                if (spec.kind == "server" && grants?.server == spec.origin.value) {
                    val page = Uri.parse(url).path.orEmpty()
                    val resource = if ("resource:$page" in credentialsApplied) null else grants.resource?.takeUnless { it.locallyExpired() }?.token
                    val compute = if ("compute:$page" in credentialsApplied) null else grants.compute?.takeUnless { it.locallyExpired() }?.token
                    val tokenScript = """(()=>{if(window!==top||location.origin!==${JSONObject.quote(spec.origin.value)})return;
                        const resource=${JSONObject.quote(resource)},compute=${JSONObject.quote(compute)};
                        const read=document.getElementById('read-token');if(resource&&read&&!read.value){read.value=resource;document.getElementById('auth-load')?.click()}
                        const input=document.getElementById('compute-token');if(compute&&input){let tries=0;const fill=()=>{if(input.disabled){if(++tries<120)setTimeout(fill,500);return}if(!input.value){input.value=compute;document.getElementById('connect-compute')?.click()}};fill()}
                        return JSON.stringify({resource:!!read&&!!resource,compute:!!input&&!!compute});
                    })();""".trimIndent()
                    evaluateJavascript(tokenScript) { raw ->
                        if (!disposed && spec.origin.contains(this@WorkspaceView.url.orEmpty()) && Uri.parse(this@WorkspaceView.url).path.orEmpty() == page) {
                            val applied = runCatching { JSONObject(org.json.JSONTokener(raw).nextValue() as String) }.getOrNull()
                            if (applied?.optBoolean("resource") == true) credentialsApplied.add("resource:$page")
                            if (applied?.optBoolean("compute") == true) credentialsApplied.add("compute:$page")
                        }
                    }
                }
                if (spec.route.contains("#history")) {
                    evaluateJavascript("(()=>{let tries=0;const show=()=>{if(window.FluxWorkbenchReady){document.querySelector('.nav[data-tab=history]')?.click()}else if(++tries<100)setTimeout(show,200)};show()})()", null)
                }
            }
            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                dispose();onRendererFailure();return true
            }
        }
        webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) { request.deny() }
            override fun onGeolocationPermissionsShowPrompt(origin: String?, callback: GeolocationPermissions.Callback) { callback.invoke(origin, false, false) }
            override fun onShowFileChooser(webView: WebView, filePathCallback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                if (!spec.origin.contains(webView.url.orEmpty())) { filePathCallback.onReceiveValue(null);return true }
                val types = FileAcceptTypes.normalize(params.acceptTypes) { android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(it) }
                onChooseInput(filePathCallback, types, params.mode == FileChooserParams.MODE_OPEN_MULTIPLE);return true
            }
            override fun onConsoleMessage(consoleMessage: ConsoleMessage): Boolean = true // No credentials or page payloads in logcat.
        }
        val capture = """(()=>{if(window!==top)return;const capture=a=>{if(a instanceof HTMLAnchorElement&&a.hasAttribute('download'))window.__fluxDownload={url:a.href,name:a.download}};document.addEventListener('click',e=>capture(e.target.closest?.('a[download]')),true);const original=HTMLAnchorElement.prototype.click;Object.defineProperty(HTMLAnchorElement.prototype,'click',{configurable:true,writable:true,value:function click(...args){capture(this);return Reflect.apply(original,this,args)}})})();"""
        val diagnostics = if(BuildConfig.DEBUG) """(()=>{if(window!==top)return;window.__fluxDiagnostics={errors:[],policies:[]};const record=(key,value)=>{const list=window.__fluxDiagnostics[key];if(list.length<8)list.push(value)};addEventListener('error',e=>record('errors',{message:String(e.message||'resource-error').slice(0,220),file:String(e.filename||e.target?.src||'').split(/[?#]/)[0].split('/').pop()}),true);document.addEventListener('securitypolicyviolation',e=>record('policies',{directive:e.effectiveDirective,blocked:e.blockedURI==='inline'?'inline':e.blockedURI.startsWith('blob:')?'blob':'network'}))})();""" else ""
        if (WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) WebViewCompat.addDocumentStartJavaScript(this, capture+diagnostics, setOf(spec.origin.value))
        setDownloadListener { url, _, disposition, type, _ ->
            evaluateJavascript("JSON.stringify(window.__fluxDownload||null)") { raw ->
                val value = runCatching { JSONObject(org.json.JSONTokener(raw).nextValue() as String) }.getOrNull()
                val hint = value?.takeIf { it.optString("url") == url }?.optString("name")
                files.download(url, disposition, type, hint)
            }
        }
        loadUrl(spec.origin.url(spec.route))
    }
    fun saveExport(result: StagedExport, uri: Uri?) { files.destination(result, uri) }
    fun pauseVisibleWork() {
        if (disposed) return
        evaluateJavascript("(()=>{if(typeof S!=='undefined'&&S.active&&!S.paused){document.getElementById('pauseBtn')?.click();return true}return false})()", null)
        onPause()
    }
    fun resumeVisibleWork() { if (!disposed) onResume() }
    fun back(exit: (Boolean) -> Unit) {
        if (disposed) { exit(false);return }
        evaluateJavascript("(()=>{if(document.querySelector('dialog[open]')){history.back();return 'handled'}return typeof S!=='undefined'&&S.active&&!S.remoteSource?'local':'exit'})()") { value ->
            if (disposed) return@evaluateJavascript
            when(value) { "\"handled\"" -> Unit;"\"local\"" -> exit(true);else -> if (canGoBack()) goBack() else exit(false) }
        }
    }
    fun dispose() {
        if (disposed) return;disposed = true;deviceResources?.close();files.close();stopLoading();webChromeClient = null
        (parent as? android.view.ViewGroup)?.removeView(this);destroy()
    }
}
