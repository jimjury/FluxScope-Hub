"""Read-only action policies shared by native controllers and regression tests."""
from pathlib import Path
import re
from urllib.parse import urlsplit

LIVE={'CURRENT','RUNNING','RESTART_REQUIRED','LEGACY_UNVERIFIED','CONNECTED','ENABLED'}
OFF={'UNREACHABLE','NOT_RUNNING','DISABLED','NOT_INSTALLED'}

def manager(snapshot,busy=False,checking=False,software=False,source=False):
    rows={r['component']:r for r in snapshot.get('components',[])}
    def value(key):
        row=rows.get(key,{})
        if snapshot.get('check_failed'):return None
        if row.get('state') in LIVE:return True
        if row.get('state') in OFF:
            if row.get('listening') or row.get('owned_process'):return True if row.get('owned_process') else None
            return False
        return None
    resource,inference,funnel=(value(k) for k in ('resource','inference','funnel'))
    known=resource is not None and inference is not None
    offline=known and not resource and not inference
    why='请等待当前操作结束' if busy else ''
    state='' if known else '请先刷新并核验服务状态'
    rules={k:why for k in ('check','updates','sync','deps','export','device','choose','environment','bootstrap','login')}
    rules.update(coordinated=why or state or ('请先检测正式源码版本' if not source else ''),start=why or state or ('服务已全部运行' if resource and inference else ''),
                 stop=why or state or ('全部服务及本项目 Funnel 已停止' if offline and funnel is False else ''),
                 restart=why or state or ('没有运行中的服务' if offline else ''),
                 web=why or ('推理服务尚未确认在线' if inference is not True else ''),
                 offline=why or state or ('请先停止资源及推理服务' if not offline else ''),
                 enable=why or ('请先核验 Funnel 状态' if funnel is None else 'Funnel 已开启' if funnel else '请先启动资源服务' if resource is not True else ''),
                 disable=why or state or ('请先核验 Funnel 状态' if funnel is None else 'Funnel 已关闭' if not funnel else ''),
                 cleanup=why or state,
                 software=why or state or ('没有已核验的软件更新' if not software else '请先停止全部服务' if not offline else ''),
                 source=why or state or ('没有已核验的源码更新' if not source else '请先停止全部服务' if not offline else ''),
                 network=why or state or ('请先停止服务及本项目 Funnel' if not offline or funnel is not False else ''),
                 refresh=why or ('正在核验状态' if checking else ''))
    return rules

def device_origin(value):
    u=urlsplit(str(value).strip())
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):
        raise ValueError('请输入设备网页地址，不含账号、查询参数或额外路径')
    try:port=u.port
    except ValueError:raise ValueError('设备端口无效') from None
    if port is not None and not 1<=port<=65535:raise ValueError('设备端口无效')
    return u.scheme+'://'+u.netloc

def flash_reason(port,chip,capacity,address,firmware=None,require_file=True):
    if not str(port).strip():return '请先选择或输入串口'
    try:
        cap=int(capacity)*1024**2;offset=int(str(address),0)
        if offset<0 or offset%4096:return '烧录地址需按 4096 字节对齐'
    except (ValueError,TypeError):return 'Flash 容量或地址格式无效'
    if not require_file:return ''
    path=Path(firmware or '')
    try:
        if not path.is_file() or path.suffix.lower()!='.bin':return '请选择完整 BIN 文件'
        size=path.stat().st_size
    except OSError:return '无法读取所选固件'
    if not size:return '固件文件为空'
    if offset+size>cap:return '烧录地址或文件大小超出 Flash 容量'
    return ''
