package com.fluxscope.android

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.net.wifi.WifiNetworkSuggestion
import android.content.pm.PackageManager
import android.webkit.ValueCallback
import android.webkit.WebView
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import com.fluxscope.android.core.*
import com.fluxscope.android.workspace.*
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

@OptIn(ExperimentalLayoutApi::class)
class MainActivity : ComponentActivity() {
    private val model: AppModel by viewModels()
    private var pendingNetworkAction: (() -> Unit)? = null
    private var inputCallback: ValueCallback<Array<Uri>>? = null
    private var inputOwner: WorkspaceView? = null
    private var inputInFlight = false
    private var inputMultiple = false
    private var stagedExport: StagedExport? = null
    private var exportOwner: WorkspaceView? = null
    private var workspaceView: WorkspaceView? = null
    private var exportMessage by mutableStateOf("")
    private val permission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val action = pendingNetworkAction;pendingNetworkAction = null
        if (granted) action?.invoke() else model.showMessage("局域网权限未允许；可在设置中授权后再次连接")
    }
    private val openFiles = registerForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        completeInput(if (uris.isEmpty()) null else (if (inputMultiple) uris else uris.take(1)).toTypedArray())
    }
    private val openSingleFile = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        completeInput(uri?.let { arrayOf(it) })
    }
    private fun completeInput(uris: Array<Uri>?) {
        val cb = inputCallback;val owner = inputOwner;inputCallback = null;inputOwner = null;inputInFlight = false
        cb?.onReceiveValue(if (owner === workspaceView) uris else null)
    }
    private val wifiSettings = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        model.showMessage(if (result.resultCode == RESULT_OK) "系统已处理网络配置，请核对 Wi-Fi 连接后再连接设备" else "已取消网络配置，原设备连接未自动恢复")
    }
    private fun connectWifi(wifi: ScannedTarget.Wifi) {
        if (Build.VERSION.SDK_INT >= 30) {
            val builder = WifiNetworkSuggestion.Builder().setSsid(wifi.ssid)
            if (wifi.security != "nopass") builder.setWpa2Passphrase(wifi.password)
            val intent = Intent(Settings.ACTION_WIFI_ADD_NETWORKS).putParcelableArrayListExtra(Settings.EXTRA_WIFI_NETWORK_LIST, arrayListOf(builder.build()))
            try { wifiSettings.launch(intent);return } catch (_: android.content.ActivityNotFoundException) { }
        }
        startActivity(Intent(Settings.ACTION_WIFI_SETTINGS))
    }
    private val createFile = registerForActivityResult(object : ActivityResultContracts.CreateDocument("application/octet-stream") {
        override fun createIntent(context: android.content.Context, input: String): Intent =
            super.createIntent(context, input).setType(stagedExport?.mime ?: "application/octet-stream")
    }) { uri ->
        val pending = stagedExport;val owner = exportOwner;stagedExport = null;exportOwner = null
        if (pending != null && owner === workspaceView) owner?.saveExport(pending, uri) else pending?.file?.delete()
    }
    private var wifiTarget by mutableStateOf<ScannedTarget.Wifi?>(null)
    private var serverTarget by mutableStateOf<Origin?>(null)
    private val scan = registerForActivityResult(ScanContract()) { result ->
        val content = result.contents ?: return@registerForActivityResult
        try {
            when (val target = QrParser.parse(content)) {
                is ScannedTarget.Address -> networkAction { model.connect(target.origin.value) }
                is ScannedTarget.Server -> serverTarget = target.origin
                is ScannedTarget.Wifi -> wifiTarget = target
            }
        } catch (_: Exception) { model.showMessage("无法识别此设备二维码，请核对后重试或手动输入地址") }
    }
    private fun networkAction(action: () -> Unit) {
        if (Build.VERSION.SDK_INT >= 37 && checkSelfPermission("android.permission.ACCESS_LOCAL_NETWORK") != PackageManager.PERMISSION_GRANTED) {
            pendingNetworkAction = action;permission.launch("android.permission.ACCESS_LOCAL_NETWORK")
        } else action()
    }
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState);enableEdgeToEdge()
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = Color(0xFF3C70B8), primaryContainer = Color(0xFFE6EEF8), secondary = Color(0xFF556B83), secondaryContainer = Color(0xFFE6EEF8), onSecondaryContainer = Color(0xFF335D8D), background = Color(0xFFF5F7FA), surface = Color.White, surfaceTint = Color.Transparent, surfaceContainer = Color(0xFFF5F7FA), surfaceContainerHigh = Color.White, surfaceContainerHighest = Color(0xFFEDF2F8), surfaceVariant = Color(0xFFEDF2F8), outline = Color(0xFFD4DDE8), outlineVariant = Color(0xFFDCE3EC), onSurface = Color(0xFF243448))) {
                AppContent()
            }
        }
    }
    override fun onPause() { workspaceView?.pauseVisibleWork();super.onPause() }
    override fun onResume() { super.onResume();workspaceView?.resumeVisibleWork();model.refreshCapabilities() }
    override fun onDestroy() {
        inputCallback?.onReceiveValue(null);inputCallback = null;workspaceView?.dispose();workspaceView = null;super.onDestroy()
    }
    @Composable private fun AppContent() {
        var page by rememberSaveable { mutableIntStateOf(0) }
        var confirmExit by remember { mutableStateOf(false) }
        var rendererFailed by remember(model.workspace?.profileName) { mutableStateOf(false) }
        var external by remember { mutableStateOf<Uri?>(null) }
        var editingServer by remember { mutableStateOf(false) }
        val imeVisible = WindowInsets.ime.getBottom(LocalDensity.current) > 0
        val spec = model.workspace
        if (spec != null) {
            BackHandler { workspaceView?.back { active -> if (active) confirmExit = true else model.closeWorkspace() } ?: model.closeWorkspace() }
            if (rendererFailed) {
                Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).safeDrawingPadding().padding(24.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    Text("工作区已中断", style = MaterialTheme.typography.headlineSmall)
                    Text("网页进程已结束。本机计算不能视为完成；原服务器任务和已保存记录仍保留。")
                    Button(onClick = { rendererFailed = false;if(spec.kind=="device") { model.closeWorkspace();model.enterDevice(spec.route) } }) { Text("重新打开工作区") }
                    OutlinedButton(onClick = model::closeWorkspace) { Text("返回设备") }
                }
            } else {
                Box(Modifier.fillMaxSize().safeDrawingPadding()) {
                    key(spec.profileName, spec.route) {
                        AndroidView(factory = { context ->
                            WorkspaceView(context, spec, model.credentials(spec), { exportMessage = it }, { rendererFailed = true }, { uri ->
                                if (uri.scheme in listOf("http", "https") && uri.userInfo == null) external = uri.buildUpon().clearQuery().fragment(null).build()
                            }, { cb, types, multiple ->
                                if (inputInFlight || stagedExport != null) { cb.onReceiveValue(null);exportMessage = "请先完成或取消当前系统文件选择" }
                                else {
                                    inputCallback = cb;inputOwner = workspaceView;inputInFlight = true;inputMultiple = multiple
                                    try { if (multiple) openFiles.launch(types) else openSingleFile.launch(types) }
                                    catch (_: android.content.ActivityNotFoundException) { completeInput(null);exportMessage = "未找到系统文件选择器" }
                                }
                            }, { pending ->
                                if (stagedExport != null || inputInFlight) { workspaceView?.saveExport(pending, null);exportMessage = "请先完成或取消当前系统文件选择" }
                                else {
                                    stagedExport = pending;exportOwner = workspaceView
                                    try { createFile.launch(pending.name) }
                                    catch (_: android.content.ActivityNotFoundException) { stagedExport = null;exportOwner = null;workspaceView?.saveExport(pending, null);exportMessage = "未找到系统文件保存器" }
                                }
                            }).also { workspaceView = it }
                        }, onRelease = { view ->
                            if (inputOwner === view) { inputCallback?.onReceiveValue(null);inputCallback = null;inputOwner = null }
                            view.dispose();if (workspaceView === view) workspaceView = null
                        }, modifier = Modifier.fillMaxSize())
                    }
                    if (exportMessage.isNotEmpty()) Surface(Modifier.align(Alignment.BottomCenter).padding(12.dp), tonalElevation = 3.dp, shape = MaterialTheme.shapes.medium) {
                        Row(Modifier.padding(start = 16.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(exportMessage, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                            IconButton(onClick = { exportMessage = "" }) { Icon(Icons.Outlined.Close, "关闭提示") }
                        }
                    }
                }
            }
        } else {
            val titles = listOf("设备", "观测", "档案", "设置")
            val icons = listOf(Icons.Outlined.Devices, Icons.Outlined.ShowChart, Icons.Outlined.FolderOpen, Icons.Outlined.Settings)
            Scaffold(containerColor = MaterialTheme.colorScheme.background,
                topBar = { Row(Modifier.fillMaxWidth().statusBarsPadding().padding(horizontal = 20.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(painterResource(R.drawable.ic_fluxscope), null, Modifier.size(40.dp), tint = Color.Unspecified)
                    Text("FluxScope", Modifier.padding(start = 10.dp).weight(1f), fontWeight = FontWeight.Bold, fontSize = 23.sp)
                    if (page == 0) IconButton(onClick = { scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setPrompt("扫描设备热点码或网页码").setBeepEnabled(false).setOrientationLocked(false)) }) { Icon(Icons.Outlined.QrCodeScanner, "扫描设备二维码") }
                } },
                bottomBar = { if (!imeVisible) NavigationBar(containerColor = Color.White) { titles.forEachIndexed { index, title -> NavigationBarItem(selected = page == index, onClick = { page = index }, icon = { Icon(icons[index], title) }, label = { Text(title) }) } } }
            ) { insets ->
                Column(Modifier.fillMaxSize().padding(insets).imePadding().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(top = 8.dp, bottom = 20.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    Text(titles[page], style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                    when(page) {
                        0 -> DevicePage()
                        1 -> ObservationPage { page = 0 }
                        2 -> ArchivePage { page = 0 }
                        else -> SettingsPage { editingServer = true }
                    }
                    if (model.notice.isNotEmpty()) Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = MaterialTheme.shapes.medium) {
                        Row(Modifier.padding(start = 14.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(model.notice, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                            IconButton(onClick = { model.showMessage("") }) { Icon(Icons.Outlined.Close, "关闭提示") }
                        }
                    }
                }
            }
        }
        if (confirmExit) AlertDialog(onDismissRequest = { confirmExit = false }, title = { Text("离开本机运行？") }, text = { Text("离开会结束当前网页的本机执行，未保存结果可能丢失。已提交的服务器任务不会因此取消。") }, confirmButton = { TextButton(onClick = { confirmExit = false;model.closeWorkspace() }) { Text("离开") } }, dismissButton = { TextButton(onClick = { confirmExit = false }) { Text("继续查看") } })
        external?.let { uri -> AlertDialog(onDismissRequest = { external = null }, title = { Text("打开外部网页？") }, text = { Text(uri.host.orEmpty()) }, confirmButton = { TextButton(onClick = { external = null;runCatching { startActivity(Intent(Intent.ACTION_VIEW, uri)) } }) { Text("系统浏览器打开") } }, dismissButton = { TextButton(onClick = { external = null }) { Text("取消") } }) }
        wifiTarget?.let { wifi -> AlertDialog(onDismissRequest = { wifiTarget = null }, title = { Text("连接设备热点") }, text = { Column(verticalArrangement = Arrangement.spacedBy(8.dp)) { Text(wifi.ssid);Text("请在系统网络页面确认连接。连接后返回，使用设备热点入口登录。") } }, confirmButton = { TextButton(onClick = { wifiTarget = null;connectWifi(wifi) }) { Text("由系统确认连接") } }, dismissButton = { TextButton(onClick = { wifiTarget = null }) { Text("取消") } }) }
        if (editingServer) ServerDialog { editingServer = false }
        serverTarget?.let { origin -> AlertDialog(onDismissRequest = { serverTarget = null }, title = { Text("添加此服务器？") }, text = { Text(origin.value) }, confirmButton = { TextButton(onClick = { serverTarget = null;model.saveServer(origin.value, origin.host) }) { Text("添加") } }, dismissButton = { TextButton(onClick = { serverTarget = null }) { Text("取消") } }) }
    }
    @Composable private fun Panel(title: String, content: @Composable ColumnScope.() -> Unit) {
        OutlinedCard(Modifier.fillMaxWidth(), colors = CardDefaults.outlinedCardColors(containerColor = Color.White)) {
            Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(title, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.titleMedium);content()
            }
        }
    }
    @Composable private fun DevicePage() {
        var address by rememberSaveable { mutableStateOf("") };var password by remember { mutableStateOf("") };var reveal by remember { mutableStateOf(false) }
        val connection = model.connection;val busy = connection.phase in listOf(ConnectionPhase.Checking, ConnectionPhase.LoggingIn)
        val keyboard = LocalSoftwareKeyboardController.current;val focus = LocalFocusManager.current
        val canLogin = !busy && password.length in 6..63 && (connection.mobile?.passwordSet == true || connection.mobile?.viaAp == true)
        val submitLogin: () -> Unit = { if (canLogin) { val value=password;password="";focus.clearFocus();keyboard?.hide();model.login(value) } }
        Panel("连接设备") {
            Text("输入设备自身热点或同网 IPv4 地址。域名可用于识别；进入观测台请使用设备 IP。", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            OutlinedTextField(address, { address = it }, Modifier.fillMaxWidth(), label = { Text("设备地址") }, placeholder = { Text("192.168.4.1") }, singleLine = true, enabled = !busy, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(onClick = { networkAction { model.connect(address) } }, enabled = address.isNotBlank() && !busy) { Text("连接") }
                OutlinedButton(onClick = { networkAction { model.discover() } }, enabled = !model.discovering && !busy) { Icon(Icons.Outlined.Radar, null, Modifier.size(18.dp));Spacer(Modifier.width(6.dp));Text("发现") }
                if (busy || model.discovering) TextButton(onClick = { model.disconnect();model.stopDiscovery() }) { Text("取消") }
            }
            TextButton(onClick = { address = "192.168.4.1";networkAction { model.connect(address) } }, enabled = !busy) { Text("已连接设备自身热点？使用固定入口") }
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            Text(connection.message, style = MaterialTheme.typography.bodyMedium, color = if (connection.phase == ConnectionPhase.Failed) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant)
            if (connection.phase in listOf(ConnectionPhase.LoginRequired, ConnectionPhase.LoggingIn)) {
                OutlinedTextField(password, { password = it }, Modifier.fillMaxWidth(), label = { Text(if (connection.mobile?.passwordSet == false) "设置设备密码" else "设备密码") }, singleLine = true, enabled = !busy, visualTransformation = if (reveal) VisualTransformation.None else PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { submitLogin() }), trailingIcon = { IconButton(onClick = { reveal = !reveal }) { Icon(if (reveal) Icons.Outlined.VisibilityOff else Icons.Outlined.Visibility, if (reveal) "隐藏密码" else "显示密码") } })
                Button(onClick = submitLogin, enabled = canLogin) { Text(if (connection.mobile?.passwordSet == false) "设置并登录" else "登录") }
            }
            connection.device?.let { d ->
                HorizontalDivider();Text(d.name, fontWeight = FontWeight.SemiBold);Text("固件 V${d.version} · ${d.origin.value}", style = MaterialTheme.typography.bodySmall)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) { Button(onClick = { model.enterDevice() }, enabled = model.missingCapabilities.isEmpty()) { Text("打开观测台") };OutlinedButton(onClick = { model.enterDevice("/") }, enabled = model.missingCapabilities.isEmpty()) { Text("设备主页") };TextButton(onClick = model::disconnect) { Text("断开") } }
            }
        }
        if (model.found.isNotEmpty()) Panel("发现的候选设备") { model.found.forEach { d -> ListItem(headlineContent = { Text(d.name) }, supportingContent = { Text(d.address) }, trailingContent = { TextButton(onClick = { address = d.address;networkAction { model.connect(d.address) } }) { Text("核对") } }) } }
        if (model.devices.isNotEmpty()) Panel("最近设备") { model.devices.forEach { d -> ListItem(headlineContent = { Text(d.name) }, supportingContent = { Text("${d.id.takeLast(6)} · ${d.address}") }, trailingContent = { TextButton(onClick = { address = d.address;networkAction { model.connect(d.address, d.id) } }) { Text("连接") } }) } }
    }
    @Composable private fun ObservationPage(selectDevice: () -> Unit) {
        Panel("设备观测台") {
            Text("沿用模型、权重、数据和实验设置，查看完整预测轨迹、指标与输入信号。")
            if (model.connection.phase == ConnectionPhase.Ready) {
                Button(onClick = { model.enterDevice() }, enabled = model.missingCapabilities.isEmpty()) { Text("进入观测台") }
                OutlinedButton(onClick = { model.enterDevice("/resources.html") }, enabled = model.missingCapabilities.isEmpty()) { Text("设备资源库") }
            } else Button(onClick = selectDevice) { Text("选择并连接设备") }
        }
        model.selectedServer?.let { s -> Panel("服务器工作区") { Text(s.name);Text(s.origin, style = MaterialTheme.typography.bodySmall);Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Button(onClick = { model.enterServer("/pc.html") }) { Text("打开观测台") };OutlinedButton(onClick = { model.enterServer("/compute.html") }) { Text("云端推理") } } } }
    }
    @Composable private fun ArchivePage(selectDevice: () -> Unit) {
        Panel("本机运行档案") {
            Text("档案按设备与服务器隔离，在对应工作区查看、回放、导入和导出。")
            if (model.connection.phase == ConnectionPhase.Ready) Button(onClick = { model.enterDevice("/fluxscope/#history") }) { Text("查看当前设备档案") }
            else OutlinedButton(onClick = selectDevice) { Text("连接设备后查看") }
            model.servers.forEach { s -> ListItem(headlineContent = { Text(s.name) }, supportingContent = { Text(s.origin) }, trailingContent = { TextButton(onClick = { model.chooseServer(s);model.enterServer("/pc.html#history") }) { Text("查看") } }) }
        }
    }
    @Composable private fun SettingsPage(addServer: () -> Unit) {
        var clientName by rememberSaveable { mutableStateOf("我的 Android 客户端") };var invitation by remember { mutableStateOf("") };var abandon by remember { mutableStateOf(false) };var acknowledgeUnknown by remember { mutableStateOf(false) }
        Panel("资源与推理服务器") {
            model.servers.forEach { s -> Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) { RadioButton(selected = model.selectedServer == s, onClick = { model.chooseServer(s) }, enabled = !model.serverBusy);Column(Modifier.weight(1f)) { Text(s.name);Text(s.origin, style = MaterialTheme.typography.bodySmall) } } }
            OutlinedButton(onClick = addServer, enabled = !model.serverBusy) { Icon(Icons.Outlined.Add, null, Modifier.size(18.dp));Spacer(Modifier.width(6.dp));Text("添加服务器") }
            if (model.selectedServer != null) {
                HorizontalDivider()
                val pending = model.pairing
                if (pending != null) {
                    Text("申请已保存，等待管理员批准")
                    Text("客户端 ${pending.client}", style = MaterialTheme.typography.bodySmall)
                    Button(onClick = model::claim, enabled = !model.serverBusy) { Text("检查批准并领取") }
                    TextButton(onClick = { abandon = true }, enabled = !model.serverBusy) { Text("移除本机申请记录") }
                } else if (model.pairingUnknown) {
                    Text("上次申请结果未知，请先由管理员核对。此处不会自动重复提交。")
                    OutlinedButton(onClick = { acknowledgeUnknown = true }, enabled = !model.serverBusy) { Text("已核对，改用新邀请") }
                } else {
                    OutlinedTextField(clientName, { clientName = it }, Modifier.fillMaxWidth(), label = { Text("客户端名称") }, singleLine = true, enabled = !model.serverBusy)
                    OutlinedTextField(invitation, { invitation = it }, Modifier.fillMaxWidth(), label = { Text("一次性邀请码") }, visualTransformation = PasswordVisualTransformation(), singleLine = true, enabled = !model.serverBusy)
                    Button(onClick = { model.pair(clientName, invitation);invitation = "" }, enabled = !model.serverBusy && clientName.isNotBlank() && invitation.isNotBlank()) { Text("提交配对申请") }
                }
                if (model.serverBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
                fun label(g: Grant?) = when { g == null -> "未领取";g.locallyExpired() -> "已到期";g.expires == null -> "已保存 · 永久期限";else -> "已保存 · 有期限" }
                Text("资源凭据：${label(model.grants?.resource)}")
                Text("推理凭据：${label(model.grants?.compute)}")
                Text("实际准入由服务器检查；暂停、封禁和重新授权由 Manager 管理。", style = MaterialTheme.typography.bodySmall)
            }
        }
        Panel("诊断与帮助") {
            val provider = WebView.getCurrentWebViewPackage()
            Text("Android ${Build.VERSION.RELEASE} · App ${BuildConfig.VERSION_NAME}", style = MaterialTheme.typography.bodyMedium)
            Text("构建 ${BuildConfig.BUILD_COMMIT.take(12)}", style = MaterialTheme.typography.bodySmall)
            Text("网页组件：${provider?.versionName ?: "无法读取"}", style = MaterialTheme.typography.bodySmall)
            Text(if (model.missingCapabilities.isEmpty()) "独立会话与文件交互能力可用" else "缺少：${model.missingCapabilities.joinToString()}", color = if (model.missingCapabilities.isEmpty()) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.error)
            OutlinedButton(onClick = { startActivity(Intent(Settings.ACTION_SETTINGS)) }) { Text("打开系统设置") }
            OutlinedButton(onClick = { runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/jimjury/FluxScope-Hub/releases?q=android-v"))) }.onFailure { model.showMessage("未找到可打开下载页面的浏览器") } }) { Text("App 下载与更新") }
            Text("手机开启热点时，将 ESP32 接入该热点；无法发现时可使用设备热点入口。设备 HTTP 与服务器 HTTPS 分开处理。", style = MaterialTheme.typography.bodySmall)
        }
        if (abandon) AlertDialog(onDismissRequest = { abandon = false }, title = { Text("移除本机申请记录？") }, text = { Text("服务器原申请不会取消。若已获批准但尚未领取，请先向管理员核对，避免丢失领取入口。") }, confirmButton = { TextButton(onClick = { abandon = false;model.abandonPairing() }) { Text("移除") } }, dismissButton = { TextButton(onClick = { abandon = false }) { Text("保留") } })
        if (acknowledgeUnknown) AlertDialog(onDismissRequest = { acknowledgeUnknown = false }, title = { Text("已由管理员核对原申请？") }, text = { Text("确认已处理原申请并获得新邀请后再继续。此操作不会覆盖服务器批准或恢复旧授权。") }, confirmButton = { TextButton(onClick = { acknowledgeUnknown = false;model.acknowledgeUnknownPairing() }) { Text("已核对") } }, dismissButton = { TextButton(onClick = { acknowledgeUnknown = false }) { Text("取消") } })
    }
    @Composable private fun ServerDialog(close: () -> Unit) {
        var name by remember { mutableStateOf("") };var address by remember { mutableStateOf("") }
        AlertDialog(onDismissRequest = close, title = { Text("添加服务器") }, text = { Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { OutlinedTextField(name, { name = it }, label = { Text("名称") }, singleLine = true);OutlinedTextField(address, { address = it }, label = { Text("HTTPS 地址") }, placeholder = { Text("https://server.example") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri)) } }, confirmButton = { TextButton(onClick = { model.saveServer(address, name);close() }, enabled = address.isNotBlank()) { Text("保存") } }, dismissButton = { TextButton(onClick = close) { Text("取消") } })
    }
}
