package com.fluxscope.android

import android.app.Application
import android.security.NetworkSecurityPolicy
import androidx.compose.runtime.*
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.fluxscope.android.connection.DeviceDiscovery
import com.fluxscope.android.core.*
import com.fluxscope.android.data.*
import com.fluxscope.android.workspace.ProfileSessions
import kotlinx.coroutines.*
import org.json.JSONObject

class AppModel(app: Application) : AndroidViewModel(app) {
    private val api = FluxApi();private val store = LocalStore(app);private val vault = CredentialVault(app)
    private val connectionGate = OperationGate();private var connectionJob: Job? = null
    private val pairingGate = OperationGate();private var pairingJob: Job? = null
    private val discovery = DeviceDiscovery(app)
    var devices by mutableStateOf(store.devices());private set
    var servers by mutableStateOf(store.servers());private set
    var connection by mutableStateOf(ConnectionUi());private set
    var found by mutableStateOf<List<FoundDevice>>(emptyList());private set
    var discovering by mutableStateOf(false);private set
    var notice by mutableStateOf("");private set
    var workspace by mutableStateOf<WorkspaceSpec?>(null);private set
    var serverBusy by mutableStateOf(false);private set
    var pairing by mutableStateOf<PairingRequest?>(null);private set
    var grants by mutableStateOf<ServerGrants?>(null);private set
    var selectedServer by mutableStateOf<ServerRecord?>(servers.firstOrNull());private set
    var missingCapabilities by mutableStateOf(ProfileSessions.missingCapabilities());private set
    var pairingUnknown by mutableStateOf(false);private set
    init { selectedServer?.let { chooseServer(it) } }
    private fun message(e: Throwable): String = when(e) {
        is java.net.SocketTimeoutException -> "连接超时，请核对网络和地址后重试"
        is javax.net.ssl.SSLException -> "服务器证书校验失败，连接已停止"
        is java.net.ConnectException -> "无法连接目标，请检查同一网络及设备供电"
        is java.net.URISyntaxException -> "地址格式无效，请只填写设备或服务器根地址"
        is org.json.JSONException -> "目标响应格式无效，请核对服务版本与来源"
        else -> e.message?.take(220) ?: "操作未完成，请重试"
    }
    fun showMessage(value: String) { notice = value }
    fun connect(text: String, expectedId: String? = null) {
        disconnect();val generation = connectionGate.begin()
        val origin = try { Origin.parse(text) } catch(e: Exception) { connection = ConnectionUi(ConnectionPhase.Failed, message(e));return }
        if (!NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted(origin.host)) {
            connection = ConnectionUi(ConnectionPhase.Failed, "此地址未允许 HTTP 访问。可连接 ESP32 自身热点后使用 192.168.4.1。");return
        }
        connection = ConnectionUi(ConnectionPhase.Checking, "正在核对设备…", expectedId = expectedId)
        connectionJob = viewModelScope.launch {
            try {
                val cookie = if (expectedId != null && missingCapabilities.isEmpty()) ProfileSessions.cookie(expectedId, origin) else ""
                val state = api.probe(origin, cookie)
                if (!connectionGate.current(generation)) return@launch
                require(expectedId == null || state.hostname.endsWith(expectedId.takeLast(6).lowercase())) { "此地址的设备与原记录不一致，请从新设备入口核对" }
                if (state.authenticated && cookie.isNotEmpty()) ready(api.identity(origin, cookie, expectedId), generation)
                else connection = ConnectionUi(ConnectionPhase.LoginRequired, if (state.passwordSet) "设备可达，请输入设备密码" else if (state.viaAp) "首次连接，请设置设备密码" else "请连接 ESP32 自身热点完成首次设密", state, expectedId = expectedId)
            } catch(e: Exception) { if (e !is CancellationException && connectionGate.current(generation)) connection = ConnectionUi(ConnectionPhase.Failed, message(e)) }
        }
    }
    fun login(password: String) {
        val state = connection.mobile ?: return
        if (connection.phase != ConnectionPhase.LoginRequired) return
        val expected = connection.expectedId;val generation = connectionGate.begin()
        connection = connection.copy(phase = ConnectionPhase.LoggingIn, message = "正在登录并核验身份…")
        connectionJob = viewModelScope.launch {
            try { ready(api.login(state, password, expected), generation) }
            catch(e: Exception) { if (e !is CancellationException && connectionGate.current(generation)) connection = ConnectionUi(ConnectionPhase.LoginRequired, message(e), state, expectedId = expected) }
        }
    }
    private fun ready(d: VerifiedDevice, generation: Long, afterReady: () -> Unit = {}) {
        if (!connectionGate.current(generation)) return
        val done: () -> Unit = {
            if (connectionGate.current(generation)) {
                try {
                    store.remember(DeviceRecord(d.id, d.name, d.origin.value, d.version, System.currentTimeMillis()));devices = store.devices()
                    connection = ConnectionUi(ConnectionPhase.Ready, "设备登录有效", device = d)
                    afterReady()
                } catch(e: Exception) { connection = ConnectionUi(ConnectionPhase.Failed, "设备已响应，但本机记录未保存，请检查存储空间后重试") }
            }
        }
        if (missingCapabilities.isEmpty()) ProfileSessions.attachCookie(d, done) {
            if (connectionGate.current(generation)) connection = ConnectionUi(ConnectionPhase.Failed, "未能保存独立登录会话，请重新登录")
        } else { notice = "设备身份已核对；请更新系统 WebView 以使用独立会话工作区";done() }
    }
    fun disconnect() {
        connectionGate.cancel();connectionJob?.cancel();connectionJob = null;discovery.stop();discovering = false;found = emptyList()
        connection = ConnectionUi();if (workspace?.kind == "device") workspace = null
    }
    fun discover() {
        discovery.stop();found = emptyList();discovering = true;notice = "正在发现 FluxScope 局域网服务…"
        discovery.start({ d -> found = (found + d).distinctBy { it.address } }, { result -> discovering = false;notice = result })
    }
    fun stopDiscovery() { discovery.stop();discovering = false }
    fun enterDevice(route: String = "/fluxscope/") {
        val d = connection.device ?: run { notice = "请先连接并登录设备";return }
        if (!Origin.privateIpv4(d.origin.host)) { notice = "工作区暂需设备的局域网 IPv4 地址，请使用发现列表中的 IP 重新连接；域名工作区尚未完成网络边界验收";return }
        if (connection.phase != ConnectionPhase.Ready) return
        if (missingCapabilities.isNotEmpty()) { notice = "系统 WebView 缺少：${missingCapabilities.joinToString()}，请更新后再进入";return }
        val generation=connectionGate.begin();connectionJob?.cancel();discovery.stop();discovering=false
        connection=ConnectionUi(ConnectionPhase.Checking,"正在复核设备身份与登录…",expectedId=d.id)
        notice="正在复核设备身份与登录…"
        connectionJob=viewModelScope.launch {
            try {
                val cookie=ProfileSessions.cookie(d.id,d.origin);val state=api.probe(d.origin,cookie)
                if(!connectionGate.current(generation)) return@launch
                require(state.hostname.endsWith(d.id.takeLast(6).lowercase())) { "此地址的设备与原记录不一致，请从新设备入口核对" }
                if(!state.authenticated || cookie.isBlank()) {
                    connection=ConnectionUi(ConnectionPhase.LoginRequired,"设备登录已失效，请重新登录",state,expectedId=d.id);notice="设备登录已失效，请重新登录"
                } else {
                    val verified=api.identity(d.origin,cookie,d.id)
                    ready(verified,generation) { notice="";workspace=WorkspaceSpec(verified.origin,verified.id,"device",verified.name,route) }
                }
            } catch(e:Exception) { if(e !is CancellationException && connectionGate.current(generation)) { connection=ConnectionUi(ConnectionPhase.Failed,message(e));notice=message(e) } }
        }
    }
    fun closeWorkspace() { workspace = null }
    fun refreshCapabilities() { missingCapabilities = ProfileSessions.missingCapabilities() }
    fun chooseServer(s: ServerRecord) {
        pairingGate.cancel();pairingJob?.cancel();serverBusy = false;selectedServer = s;pairingUnknown = false
        try { pairing = vault.pairing(s.origin);grants = vault.grant(s.origin);pairingUnknown = vault.read("pair-unknown:${s.origin}") != null
            if (pairingUnknown) notice = "上次申请结果未知，请先由管理员核对；已有邀请可能已经使用"
        } catch(e: Exception) { pairing = null;grants = null;notice = message(e) }
    }
    fun saveServer(address: String, name: String) {
        try { val origin = Origin.parse(address, true);val s = ServerRecord(origin.value, name.trim().ifEmpty { origin.host });store.remember(s);servers = store.servers();chooseServer(s);notice = "服务器已保存，授权需管理员批准" }
        catch(e: Exception) { notice = message(e) }
    }
    fun pair(name: String, invitation: String) {
        val s = selectedServer ?: return
        if (serverBusy || pairing != null || pairingUnknown) return
        val input=try { PairingInput.parse(name,invitation) } catch(e: IllegalArgumentException) { notice=message(e);return }
        val generation = pairingGate.begin();serverBusy = true;notice = "正在提交配对申请…"
        pairingJob = viewModelScope.launch {
            try {
                vault.write("pair-unknown:${s.origin}", JSONObject().put("created", System.currentTimeMillis()).put("name", name.take(80)))
                if (pairingGate.current(generation)) pairingUnknown = true
                val result = api.requestPairing(Origin.parse(s.origin, true), input.name, input.invitation)
                // Preserve a received pending request even if the page was left; never resubmit it.
                vault.savePairing(result);vault.remove("pair-unknown:${s.origin}")
                if (pairingGate.current(generation)) { pairing = result;pairingUnknown = false;notice = "申请已提交，请管理员在 Manager 中批准" }
            } catch(e: Exception) { if (e !is CancellationException && pairingGate.current(generation)) {
                val rejected=e is ApiRejected && e.errorCode in setOf("ACCESS_INVITATION_INVALID","ACCESS_NAME_INVALID","ACCESS_CLIENT_LIMIT","ACCESS_PAIRING_LIMIT")
                if(rejected) {
                    try { vault.remove("pair-unknown:${s.origin}");pairingUnknown=false;notice=message(e) }
                    catch(_:Exception) { notice="申请被拒绝，但本机状态未保存，请检查存储后再核对" }
                }
                else notice = message(e) + "；若提交结果未知，请先由管理员核对，勿重复申请"
            } }
            finally { if (pairingGate.current(generation)) serverBusy = false }
        }
    }
    fun claim() {
        val p = pairing ?: return;if (serverBusy) return
        val generation = pairingGate.begin();serverBusy = true;notice = "正在检查批准并领取…"
        pairingJob = viewModelScope.launch {
            try {
                val result = api.claim(p)
                if (result != null) { vault.saveGrant(result);vault.remove("pair:${p.server}") }
                if (pairingGate.current(generation)) {
                    if (result == null) notice = "管理员尚未批准，请稍后明确检查"
                    else { grants = result;pairing = null;notice = "授权已保存；资源与推理权限分别生效" }
                }
            } catch(e: Exception) { if (e !is CancellationException && pairingGate.current(generation)) notice = message(e) + "；领取结果未知或已消费时，请管理员核对并按需重新签发" }
            finally { if (pairingGate.current(generation)) serverBusy = false }
        }
    }
    fun abandonPairing() {
        val p = pairing ?: return;if (serverBusy) return
        vault.remove("pair:${p.server}");pairing = null;notice = "本机申请记录已移除，服务器原申请不会被取消"
    }
    fun acknowledgeUnknownPairing() {
        val s = selectedServer ?: return;if (serverBusy) return
        vault.remove("pair-unknown:${s.origin}");pairingUnknown = false;notice = "可使用管理员新签发的邀请；此操作未取消服务器原申请"
    }
    fun enterServer(route: String) {
        val s = selectedServer ?: run { notice = "请先保存服务器";return }
        if (missingCapabilities.isNotEmpty()) { notice = "请先更新系统 WebView";return }
        workspace = WorkspaceSpec(Origin.parse(s.origin, true), s.origin, "server", s.name, route)
    }
    fun credentials(spec: WorkspaceSpec): ServerGrants? = if (spec.kind == "server") vault.grant(spec.origin.value) else null
    override fun onCleared() { connectionGate.cancel();pairingGate.cancel();discovery.stop();super.onCleared() }
}
