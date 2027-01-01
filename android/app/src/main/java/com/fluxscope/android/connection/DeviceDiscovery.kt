package com.fluxscope.android.connection

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.os.Handler
import android.os.Looper
import com.fluxscope.android.core.FoundDevice
import com.fluxscope.android.core.Origin

/** One bounded DNS-SD operation; never scans the subnet or reconnects on resume. */
class DeviceDiscovery(context: Context) {
    private val manager = context.getSystemService(NsdManager::class.java)
    private val wifi = context.applicationContext.getSystemService(WifiManager::class.java)
    private val handler = Handler(Looper.getMainLooper())
    private var generation = 0L
    private var listener: NsdManager.DiscoveryListener? = null
    private var lock: WifiManager.MulticastLock? = null
    private var resolving = false
    private val queue = ArrayDeque<NsdServiceInfo>()
    fun start(found: (FoundDevice) -> Unit, finished: (String) -> Unit) {
        stop();val current = ++generation
        lock = wifi.createMulticastLock("fluxscope.discovery").apply { setReferenceCounted(false);acquire() }
        fun next() {
            if (current != generation || resolving || queue.isEmpty()) return
            resolving = true
            @Suppress("DEPRECATION") manager.resolveService(queue.removeFirst(), object : NsdManager.ResolveListener {
                override fun onResolveFailed(info: NsdServiceInfo, error: Int) { handler.post { if (current == generation) { resolving = false;next() } } }
                override fun onServiceResolved(info: NsdServiceInfo) { handler.post {
                    if (current != generation) return@post
                    resolving = false
                    @Suppress("DEPRECATION") val address = info.host?.hostAddress
                    if (address != null && Origin.privateIpv4(address) && info.port in 1..65535) found(FoundDevice(info.serviceName, "http://$address:${info.port}"))
                    next()
                } }
            })
        }
        listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(type: String) = Unit
            override fun onDiscoveryStopped(type: String) = Unit
            override fun onServiceLost(info: NsdServiceInfo) = Unit
            override fun onServiceFound(info: NsdServiceInfo) { handler.post {
                if (current == generation && info.serviceName.lowercase().startsWith("fluxscope") && queue.size < 16) { queue.add(info);next() }
            } }
            override fun onStartDiscoveryFailed(type: String, code: Int) { handler.post { if (current == generation) { stop();finished("发现服务不可用，可扫码或输入地址") } } }
            override fun onStopDiscoveryFailed(type: String, code: Int) = Unit
        }
        try { manager.discoverServices("_http._tcp.", NsdManager.PROTOCOL_DNS_SD, listener!!) }
        catch (_: Exception) { stop();finished("无法启动局域网发现，请检查权限和网络");return }
        handler.postDelayed({ if (current == generation) { stop();finished("本次局域网发现已结束；未找到时可扫码或输入地址") } }, 8000)
    }
    fun stop() {
        generation++
        listener?.let { runCatching { manager.stopServiceDiscovery(it) } };listener = null
        lock?.let { if (it.isHeld) it.release() };lock = null;queue.clear();resolving = false
    }
}
