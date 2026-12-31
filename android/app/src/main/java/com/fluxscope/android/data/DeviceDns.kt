package com.fluxscope.android.data

import com.fluxscope.android.core.Origin
import okhttp3.Dns
import java.net.Inet4Address
import java.net.InetAddress
import java.net.UnknownHostException

/** Validate the addresses actually handed to the socket, not just the typed hostname. */
object DeviceDns : Dns {
    override fun lookup(hostname: String): List<InetAddress> {
        return validate(Dns.SYSTEM.lookup(hostname))
    }
    internal fun validate(addresses: List<InetAddress>): List<InetAddress> {
        if (addresses.isEmpty() || addresses.any { it !is Inet4Address || !Origin.privateIpv4(it.hostAddress.orEmpty()) }) {
            throw UnknownHostException("设备域名未解析到有效局域网 IPv4，已停止连接")
        }
        return addresses
    }
}
