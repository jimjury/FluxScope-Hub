package com.fluxscope.android.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import com.fluxscope.android.core.*
import org.json.JSONArray
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Android Keystore + platform AES-GCM. Keys/tokens are excluded from app backup. */
class CredentialVault(context: Context) {
    private val prefs = context.getSharedPreferences("credentials-v1", Context.MODE_PRIVATE)
    private val alias = "fluxscope.credentials.v1"
    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build())
        }.generateKey()
    }
    @Synchronized fun write(name: String, value: JSONObject) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key());updateAAD(name.toByteArray()) }
        val raw = value.toString().toByteArray();require(raw.size <= 32768)
        val payload = JSONObject().put("v", 1).put("iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP)).put("data", Base64.encodeToString(cipher.doFinal(raw), Base64.NO_WRAP))
        check(prefs.edit().putString(name, payload.toString()).commit()) { "授权保存失败，请勿关闭当前页面" }
    }
    @Synchronized fun read(name: String): JSONObject? {
        val raw = prefs.getString(name, null) ?: return null
        try {
            val p = JSONObject(raw);require(p.getInt("v") == 1)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, Base64.decode(p.getString("iv"), Base64.NO_WRAP)));updateAAD(name.toByteArray()) }
            return JSONObject(String(cipher.doFinal(Base64.decode(p.getString("data"), Base64.NO_WRAP))))
        } catch (_: Exception) { throw IllegalStateException("本机授权无法解密，请重新配对；原业务记录仍保留") }
    }
    @Synchronized fun remove(name: String) { check(prefs.edit().remove(name).commit()) }
    fun grant(server: String): ServerGrants? {
        val p = read("grant:$server") ?: return null
        fun scope(name: String): Grant? = p.optJSONObject(name)?.let { Grant(it.getString("token"), if (it.isNull("expires")) null else it.getLong("expires")) }
        return ServerGrants(server, scope("resource"), scope("compute"))
    }
    fun saveGrant(g: ServerGrants) {
        fun value(v: Grant?) = v?.let { JSONObject().put("token", it.token).put("expires", it.expires ?: JSONObject.NULL) } ?: JSONObject.NULL
        write("grant:${g.server}", JSONObject().put("resource", value(g.resource)).put("compute", value(g.compute)))
    }
    fun pairing(server: String): PairingRequest? = read("pair:$server")?.let { PairingRequest(server, it.getString("client"), it.getString("pairing"), it.getString("secret"), it.getLong("expires")) }
    fun savePairing(p: PairingRequest) = write("pair:${p.server}", JSONObject().put("client", p.client).put("pairing", p.pairing).put("secret", p.secret).put("expires", p.expires))
}

class LocalStore(context: Context) {
    private val prefs = context.getSharedPreferences("device-records-v1", Context.MODE_PRIVATE)
    fun devices(): List<DeviceRecord> = parse("devices").map { DeviceRecord(it.getString("id"), it.getString("name"), it.getString("address"), it.getString("version"), it.getLong("lastSeen")) }
    fun remember(d: DeviceRecord) {
        val list = (listOf(d) + devices().filter { it.id != d.id }).take(32)
        check(prefs.edit().putString("devices", JSONArray(list.map { JSONObject().put("id", it.id).put("name", it.name).put("address", it.address).put("version", it.version).put("lastSeen", it.lastSeen) }).toString()).commit())
    }
    fun servers(): List<ServerRecord> = parse("servers").map { ServerRecord(it.getString("origin"), it.getString("name")) }
    fun remember(s: ServerRecord) {
        val list = (listOf(s) + servers().filter { it.origin != s.origin }).take(16)
        check(prefs.edit().putString("servers", JSONArray(list.map { JSONObject().put("origin", it.origin).put("name", it.name) }).toString()).commit())
    }
    private fun parse(key: String): List<JSONObject> = try { val a = JSONArray(prefs.getString(key, "[]"));(0 until a.length()).map { a.getJSONObject(it) } } catch (_: Exception) { emptyList() }
}
