package com.fluxscope.android.data

import com.fluxscope.android.core.*
import kotlinx.coroutines.runBlocking
import okhttp3.Dns
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.Assert.*
import org.junit.Test
import java.net.InetAddress
import java.util.concurrent.TimeUnit

/** The private test hostname is resolved to loopback only by this injected test client. */
class FluxApiTest {
    private fun api() = FluxApi(OkHttpClient.Builder().dns(object : Dns { override fun lookup(hostname: String) = listOf(InetAddress.getByName("127.0.0.1")) }).proxy(java.net.Proxy.NO_PROXY).build())
    private fun origin(s: MockWebServer) = Origin.parse("http://fluxscope-820bd8.local:${s.port}")
    private fun json(value: String) = MockResponse().setHeader("Content-Type", "application/json").setBody(value)
    @Test fun loginUsesIssuedCookieAndVerifiesFullIdentity() = runBlocking {
        MockWebServer().use { s ->
            s.enqueue(json("""{"hostname":"fluxscope-820bd8","password_set":true,"via_ap":true,"authenticated":false}"""))
            s.enqueue(json("{}").setHeader("Set-Cookie", "hub_session=test-only; Path=/; HttpOnly; SameSite=Strict"))
            s.enqueue(json("""{"device_id":"cc68c7820bd8","version":"1.2.43"}"""))
            val api = api();val o = origin(s);val result = api.login(api.probe(o), "test-only-password", "CC68C7820BD8")
            assertEquals("CC68C7820BD8", result.id)
            val probe=s.takeRequest();assertEquals("/api/mobile/state",probe.path);assertEquals("close",probe.getHeader("Connection"))
            val login = s.takeRequest();assertEquals("POST", login.method);assertEquals(o.value, login.getHeader("Origin"))
            val identity = s.takeRequest();assertEquals("/api/device/status", identity.path);assertEquals("hub_session=test-only", identity.getHeader("Cookie"))
        }
    }
    @Test fun changedDeviceCannotBeAttachedToPreviousRecord() = runBlocking {
        MockWebServer().use { s ->
            s.enqueue(json("""{"device_id":"000000820bd8","version":"1.2.43"}"""))
            try { api().identity(origin(s), "hub_session=test-only", "CC68C7820BD8");fail("different full identity accepted") } catch (_: IllegalArgumentException) { }
        }
    }
    @Test fun firstSetupAwayFromApDoesNotPostPassword() = runBlocking {
        MockWebServer().use { s ->
            val state = MobileState(origin(s), "fluxscope-820bd8", false, false, false)
            try { api().login(state, "test-only-password", null);fail("non-AP setup accepted") } catch (_: IllegalArgumentException) { }
            assertNull(s.takeRequest(100, TimeUnit.MILLISECONDS))
        }
    }
    @Test fun redirectIsNotFollowed() = runBlocking {
        MockWebServer().use { s ->
            s.enqueue(MockResponse().setResponseCode(302).setHeader("Location", "http://127.0.0.1:${s.port}/credential-target"))
            try { api().probe(origin(s));fail("redirect accepted") } catch (_: IllegalArgumentException) { }
            assertEquals(1, s.requestCount)
        }
    }
    @Test fun disconnectedPostIsNotRetried() = runBlocking {
        MockWebServer().use { s ->
            s.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            val state = MobileState(origin(s), "fluxscope-820bd8", true, true, false)
            try { api().login(state, "test-only-password", null);fail("lost reply accepted") } catch (_: java.io.IOException) { }
            assertEquals(1, s.requestCount)
        }
    }
    @Test fun oversizedResponseIsRejected() = runBlocking {
        MockWebServer().use { s ->
            s.enqueue(json(" ".repeat(262145)))
            try { api().probe(origin(s));fail("oversized response accepted") } catch (_: IllegalArgumentException) { }
        }
    }
    @Test fun unknownServerErrorDoesNotEchoSensitivePayload() = runBlocking {
        MockWebServer().use { s ->
            val privateValue = "synthetic-private-value"
            s.enqueue(json("""{"error":"ACCESS_$privateValue"}""").setResponseCode(403))
            try { api().probe(origin(s));fail("HTTP failure accepted") } catch(e: IllegalStateException) { assertFalse(e.message.orEmpty().contains(privateValue)) }
        }
    }
    @Test fun closedProbeConnectionDoesNotLoseLoginPost() = runBlocking {
        MockWebServer().use { s ->
            s.enqueue(json("""{"hostname":"fluxscope-820bd8","password_set":true,"via_ap":true,"authenticated":false}""").setStatus("HTTP/1.0 200 OK").setSocketPolicy(SocketPolicy.DISCONNECT_AT_END))
            s.enqueue(json("{}").setStatus("HTTP/1.0 200 OK").setHeader("Set-Cookie","hub_session=test-only; Path=/; HttpOnly").setSocketPolicy(SocketPolicy.DISCONNECT_AT_END))
            s.enqueue(json("""{"device_id":"CC68C7820BD8","version":"1.2.43"}""").setStatus("HTTP/1.0 200 OK").setSocketPolicy(SocketPolicy.DISCONNECT_AT_END))
            val api=api();val state=api.probe(origin(s));val result=api.login(state,"test-only-password","CC68C7820BD8")
            assertEquals("CC68C7820BD8",result.id);assertEquals(3,s.requestCount)
            assertEquals("GET",s.takeRequest().method);assertEquals("POST",s.takeRequest().method);assertEquals("GET",s.takeRequest().method)
        }
    }
}
