package com.fluxscope.android.data

import com.fluxscope.android.core.*
import kotlinx.coroutines.runBlocking
import okhttp3.*
import okhttp3.mockwebserver.*
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.net.InetAddress
import java.net.Proxy
import java.util.concurrent.TimeUnit

/** Only this test client trusts the generated fixture CA; production TLS stays unchanged. */
class PairingApiTest {
    private fun fixture(test: suspend (MockWebServer, FluxApi, Origin, PairingRequest) -> Unit) = runBlocking {
        val certificate=HeldCertificate.Builder().addSubjectAlternativeName("server.example").build()
        val serverTls=HandshakeCertificates.Builder().heldCertificate(certificate).build()
        val clientTls=HandshakeCertificates.Builder().addTrustedCertificate(certificate.certificate).build()
        MockWebServer().use { s ->
            s.useHttps(serverTls.sslSocketFactory(),false);s.start()
            val client=OkHttpClient.Builder().proxy(Proxy.NO_PROXY).dns(object:Dns{override fun lookup(hostname:String)=listOf(InetAddress.getByName("127.0.0.1"))}).sslSocketFactory(clientTls.sslSocketFactory(),clientTls.trustManager)
                .addInterceptor { chain -> assertNull("HTTPS must not inherit the firmware Connection: close hint",chain.request().header("Connection"));chain.proceed(chain.request()) }
                .addNetworkInterceptor { chain -> assertEquals("TLS fixture must exercise real HTTP/2",Protocol.HTTP_2,chain.connection()!!.protocol());chain.proceed(chain.request()) }.build()
            val origin=Origin.parse("https://server.example:${s.port}",true)
            test(s,FluxApi(client),origin,PairingRequest(origin.value,"CLI_"+"1".repeat(24),"2".repeat(32),"3".repeat(43),2000000000))
        }
    }
    private fun reply(body:JSONObject)=MockResponse().setHeader("Content-Type","application/json").setBody(body.toString())
    @Test fun pendingDoesNotProduceTokensOrRepeatClaim() = fixture { s,api,_,p ->
        s.enqueue(reply(JSONObject().put("state","pending")));assertNull(api.claim(p));assertEquals(1,s.requestCount)
        val request=s.takeRequest();val body=JSONObject(request.body.readUtf8());assertEquals("claim",body.getString("action"));assertEquals(p.pairing,body.getString("pairing"));assertEquals(p.secret,body.getString("claim_secret"))
    }
    @Test fun independentScopesAndExplicitPermanentExpiryArePreserved() = fixture { s,api,_,p ->
        val resource="fsr_"+"r".repeat(43);val compute="fsc_"+"c".repeat(43)
        s.enqueue(reply(JSONObject().put("state","approved").put("client",p.client).put("tokens",JSONObject().put("resource",resource).put("compute",compute)).put("expires",JSONObject().put("resource",JSONObject.NULL).put("compute",1900000000))))
        val grants=api.claim(p)!!;assertEquals(resource,grants.resource!!.token);assertNull(grants.resource!!.expires);assertEquals(compute,grants.compute!!.token);assertEquals(1900000000L,grants.compute!!.expires)
    }
    @Test fun missingExpiryCannotBecomePermanent() = fixture { s,api,_,p ->
        s.enqueue(reply(JSONObject().put("state","approved").put("client",p.client).put("tokens",JSONObject().put("resource","fsr_"+"r".repeat(43))).put("expires",JSONObject())))
        try{api.claim(p);fail("missing expiry accepted")}catch(_:IllegalArgumentException){}
    }
    @Test fun resourceGrantDoesNotInventComputeGrant() = fixture { s,api,_,p ->
        s.enqueue(reply(JSONObject().put("state","approved").put("client",p.client).put("tokens",JSONObject().put("resource","fsr_"+"r".repeat(43))).put("expires",JSONObject().put("resource",JSONObject.NULL))))
        val grants=api.claim(p)!!;assertNotNull(grants.resource);assertNull(grants.compute)
    }
    @Test fun invalidInvitationNeverReachesServer() = fixture { s,api,origin,_ ->
        try{api.requestPairing(origin,"Synthetic client","wrong");fail("invalid invitation accepted")}catch(_:IllegalArgumentException){}
        assertNull(s.takeRequest(100,TimeUnit.MILLISECONDS))
    }
    @Test fun pendingThenApprovedClaimKeepsTlsSessionUsable() = fixture { s,api,_,p ->
        s.enqueue(reply(JSONObject().put("state","pending")))
        s.enqueue(reply(JSONObject().put("state","approved").put("client",p.client).put("tokens",JSONObject().put("resource","fsr_"+"r".repeat(43))).put("expires",JSONObject().put("resource",JSONObject.NULL))))
        assertNull(api.claim(p));assertNotNull(api.claim(p)?.resource)
        assertEquals(2,s.requestCount);assertEquals(0,s.takeRequest().sequenceNumber);assertEquals(1,s.takeRequest().sequenceNumber)
    }
}
