package com.fluxscope.android.workspace

import android.webkit.WebView
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.fluxscope.android.core.*

object ProfileSessions {
    fun missingCapabilities(): List<String> = buildList {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) add("独立设备会话")
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) add("受限文件交互")
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) add("原文件名导出")
    }
    fun cookie(id: String, origin: Origin): String {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) error("请更新系统 WebView")
        return ProfileStore.getInstance().getOrCreateProfile(identityProfile("device", id)).cookieManager.getCookie(origin.value).orEmpty().split(';').map { it.trim() }.firstOrNull { it.startsWith("hub_session=") }.orEmpty()
    }
    fun attachCookie(d: VerifiedDevice, complete: () -> Unit, failed: () -> Unit) {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) error("请更新系统 WebView")
        val cookieManager = ProfileStore.getInstance().getOrCreateProfile(identityProfile("device", d.id)).cookieManager
        cookieManager.setCookie(d.origin.value, d.cookie + "; Path=/; HttpOnly; SameSite=Strict; Max-Age=3600") { ok ->
            if (ok) { cookieManager.flush();complete() } else failed()
        }
    }
    fun apply(view: WebView, spec: WorkspaceSpec) {
        require(missingCapabilities().isEmpty())
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) error("请更新系统 WebView")
        WebViewCompat.setProfile(view, spec.profileName)
        WebViewCompat.getProfile(view).cookieManager.setAcceptThirdPartyCookies(view, false)
    }
}
