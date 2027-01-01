package com.fluxscope.android

import androidx.test.platform.app.InstrumentationRegistry
import com.fluxscope.android.data.CredentialVault
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.util.UUID

class CredentialVaultTest {
    @Test fun platformKeystoreRoundTripAndNoPlaintextCredentialInPreferences() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val name="instrumentation:"+UUID.randomUUID();val token="synthetic-only-"+UUID.randomUUID()
        val vault=CredentialVault(context)
        try {
            vault.write(name,JSONObject().put("token",token))
            assertEquals(token,CredentialVault(context).read(name)!!.getString("token"))
            val stored=context.getSharedPreferences("credentials-v1",0).getString(name,null)!!
            assertFalse(stored.contains(token));assertFalse(stored.contains("synthetic-only"))
        } finally { vault.remove(name) }
        assertNull(vault.read(name))
    }
}
