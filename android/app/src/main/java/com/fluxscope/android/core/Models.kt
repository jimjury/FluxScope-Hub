package com.fluxscope.android.core

data class DeviceRecord(val id: String, val name: String, val address: String, val version: String, val lastSeen: Long)
data class ServerRecord(val origin: String, val name: String)
data class MobileState(val origin: Origin, val hostname: String, val passwordSet: Boolean, val viaAp: Boolean, val authenticated: Boolean)
data class VerifiedDevice(val id: String, val name: String, val version: String, val cookie: String, val origin: Origin)
data class PairingRequest(val server: String, val client: String, val pairing: String, val secret: String, val expires: Long)
data class Grant(val token: String, val expires: Long?) { fun locallyExpired(now: Long = System.currentTimeMillis() / 1000) = expires?.let { it <= now } ?: false }
data class ServerGrants(val server: String, val resource: Grant?, val compute: Grant?)
data class WorkspaceSpec(val origin: Origin, val identity: String, val kind: String, val title: String, val route: String) {
    val profileName get() = identityProfile(kind, identity)
}
enum class ConnectionPhase { Disconnected, Checking, LoginRequired, LoggingIn, Ready, Failed }
data class ConnectionUi(val phase: ConnectionPhase = ConnectionPhase.Disconnected, val message: String = "选择设备后连接", val mobile: MobileState? = null, val device: VerifiedDevice? = null, val expectedId: String? = null)
data class FoundDevice(val name: String, val address: String)
