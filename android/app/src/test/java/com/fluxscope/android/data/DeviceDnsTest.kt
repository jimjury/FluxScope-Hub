package com.fluxscope.android.data

import org.junit.Assert.*
import org.junit.Test
import java.net.InetAddress
import java.net.UnknownHostException

class DeviceDnsTest {
    @Test fun privateAndLinkLocalAddressesAreAccepted() {
        for(ip in listOf("192.168.42.17","10.0.2.2","172.16.0.8","169.254.2.1")) {
            assertEquals(ip,DeviceDns.validate(listOf(InetAddress.getByName(ip))).single().hostAddress)
        }
    }
    @Test fun emptyPublicLoopbackIpv6AndMixedDnsAnswersAreRejected() {
        for(ips in listOf(emptyList(),listOf("8.8.8.8"),listOf("127.0.0.1"),listOf("::1"),listOf("192.168.1.3","1.1.1.1"))) {
            try { DeviceDns.validate(ips.map { InetAddress.getByName(it) });fail("Untrusted DNS was accepted") } catch(_:UnknownHostException) { }
        }
    }
}
