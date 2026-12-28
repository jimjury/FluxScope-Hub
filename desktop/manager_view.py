"""Native manager layout; controller callbacks remain in manager.Manager."""
from tkinter import ttk
import tkinter as tk
import native_layout as L
import native_controls as N
import setup_wizard as W

ROLES={'复制资源令牌':'copy_token','联合更新':'coordinated','打开设备更新':'device','启动全部':'start','停止服务':'stop','重启服务':'restart','打开推理网页':'web','清理旧服务':'cleanup','检查本地 / 公网':'check','开启 Funnel':'enable','关闭 Funnel':'disable','刷新状态':'refresh','核验设备':'device','检测更新':'updates','更新软件':'software','应用源码更新':'source','同步固件镜像':'sync','导入实验资源 ZIP':'offline','准备全部数据缓存':'offline','准备浏览器模型':'offline','清理旧版缓存':'offline','更新访问令牌':'offline','安装 Parquet 依赖':'deps','下载 / 更新项目源码':'bootstrap','准备独立 CPU 环境':'offline','保存网络配置（先停止服务）':'network','复制公网地址':'copy_url','复制令牌':'copy_token','复制推理令牌':'copy_compute','禁用远程推理':'disable_compute','启用 / 更新远程推理令牌':'compute','导出诊断包':'export'}

def build(m,w,C,R):
    N.theme(w,modern=True);w.title('FluxScope / 资源服务管理');L.fit_window(w,1120,860)
    header=ttk.Frame(w,padding=(18,15,18,10));header.pack(fill='x')
    import native_design as design
    title=ttk.Label(header,text='FluxScope / 资源服务管理',font=N.TITLE_FONT);title.pack(side='left');design.brand(header,title)
    ttk.Label(header,text='V'+R.VERSION).pack(side='right')
    m.path=tk.StringVar(value=str(m.root));m.py=tk.StringVar(value=(C.python_candidates(m.root) or [''])[0])
    config=ttk.Frame(w,padding=(18,0,18,10));config.pack(fill='x');config.columnconfigure(1,weight=1)
    for index,(title,var) in enumerate((('项目目录',m.path),('Python 环境',m.py))):
        ttk.Label(config,text=title).grid(row=index,column=0,sticky='w',padx=(0,8))
        field=ttk.Entry(config,textvariable=var) if index==0 else ttk.Combobox(config,textvariable=var,values=C.python_candidates(m.root))
        field.grid(row=index,column=1,sticky='ew',pady=3)
        if index==0:m.path_entry=field
        else:m.pybox=field
        choose=ttk.Button(config,text='浏览' if index==0 else '选择',command=lambda cmd=(m.choose_root if index==0 else m.choose_python):m.request('choose',cmd));choose._action_key='choose';m.buttons.append(choose)
        # Config fields use grid; remove only their temporary flow placement.
        choose.grid(row=index,column=2,padx=6,pady=3)
        folder=ttk.Button(config,text='目录',image=N.icon(w,'folder'),compound='left',command=lambda v=var:m.open_directory(v.get() if v is m.path else __import__('pathlib').Path(v.get()).parent))
        folder.grid(row=index,column=3,pady=3);m.buttons.append(folder);folder._action_key='choose'
    config.unbind('<Configure>');config._buttons=[]
    m.status=tk.StringVar(value='正在核验组件状态');foot=ttk.Frame(w,padding=(18,10,18,16));foot.pack(side='bottom',fill='x')
    m.feedback=ttk.Label(foot,textvariable=m.status,wraplength=1000);m.feedback.pack(fill='x');m.feedback.bind('<Configure>',lambda e:m.feedback.configure(wraplength=max(100,e.width-2)))
    m.progress=ttk.Progressbar(foot,mode='indeterminate');m.progress.pack(fill='x',pady=(5,0))
    tabs=ttk.Notebook(w);tabs.pack(fill='both',expand=True,padx=18,pady=(0,8));m.tabs=tabs
    service_outer,service,service_canvas=L.scrollable(tabs,14);maintenance_outer,maintenance,m.maintenance_canvas=L.scrollable(tabs,14);logs=ttk.Frame(tabs,padding=14)
    tabs.add(service_outer,text='服务与连接');tabs.add(maintenance_outer,text='资源与维护');tabs.add(logs,text='诊断日志')
    m.service_tab=service_outer;m.maintenance_tab=maintenance_outer;m.diagnostic_tab=logs;m.service_canvas=service_canvas
    toolbar=ttk.Frame(service);toolbar.pack(fill='x',pady=(0,12));m.metrics=tk.StringVar(value='本机组件 · 正在核验')
    metric=ttk.Frame(toolbar);metric.grid(row=0,column=0,sticky='w');ttk.Label(metric,textvariable=m.metrics).pack(side='left')
    token=ttk.Button(metric,text='复制资源令牌',command=lambda:m.request('copy_token',m.copy_token));token.pack(side='left',padx=(12,0));token._action_key='copy_token';m.buttons.append(token);m.token_panel=token
    options=ttk.Frame(toolbar);options.grid(row=0,column=1,sticky='e')
    ttk.Label(options,text='自动刷新').pack(side='left',padx=(0,8));m.refresh_choice=tk.StringVar(value='30分钟')
    m.refresh_box=ttk.Combobox(options,textvariable=m.refresh_choice,values=['关闭','30分钟','1小时','6小时','24小时','自定义'],state='readonly',width=12);m.refresh_box.pack(side='left');m.refresh_box.bind('<<ComboboxSelected>>',m.refresh_selected)
    for text,cmd in [('刷新状态',m.refresh_status),('检测更新',m.check_update)]:
        b=ttk.Button(options,text=text,command=lambda t=text,c=cmd:m.request(ROLES[t],c));b.pack(side='left',padx=(8,0));b._action_key=ROLES[text];m.buttons.append(b)
    toolbar.columnconfigure(0,weight=1);position=[None]
    def arrange_toolbar(event=None):
        stack=toolbar.winfo_width()<metric.winfo_reqwidth()+options.winfo_reqwidth()+16
        if stack==position[0]:return
        position[0]=stack;metric.grid_configure(columnspan=2 if stack else 1)
        options.grid(row=1 if stack else 0,column=0 if stack else 1,columnspan=2 if stack else 1,sticky='w' if stack else 'e',pady=(6 if stack else 0,0))
    toolbar.bind('<Configure>',arrange_toolbar);m.metrics.trace_add('write',lambda *args:toolbar.after_idle(arrange_toolbar));toolbar.after_idle(arrange_toolbar)
    grid=ttk.Frame(service);grid.pack(fill='both',expand=True);left=ttk.Frame(grid);right=ttk.Frame(grid)
    table_frame=ttk.Frame(left);table_frame.pack(fill='both',expand=True)
    m.system_table=ttk.Treeview(table_frame,columns=('component','installed','running','state'),show='headings',height=9,selectmode='browse')
    for key,title,width in [('component','组件',110),('installed','本地文件',125),('running','实际运行',125),('state','状态',220)]:
        m.system_table.heading(key,text=title);m.system_table.column(key,width=width,minwidth=70,stretch=True)
    y=ttk.Scrollbar(table_frame,orient='vertical',command=m.system_table.yview);y.pack(side='right',fill='y');m.system_table.configure(yscrollcommand=y.set);m.system_table.pack(fill='both',expand=True)
    m.system_table.tag_configure('healthy',foreground='#176044');m.system_table.tag_configure('attention',foreground='#9b371c')
    m.system_table.bind('<Double-1>',m.status_details);m.system_table.bind('<Return>',m.status_details)
    note=ttk.Label(left,text='设备版本从 ESP32 读取；本机 OTA 镜像版本不代表板上已安装。',wraplength=600);note.pack(fill='x',pady=8)
    row=ttk.Frame(left);row.pack(fill='x');m.btn(row,'核验设备',m.verify_device);m.btn(row,'设备地址',m.device_settings)
    m.device_text=tk.StringVar(value='USB 默认地址：http://192.168.10.1');ttk.Label(left,textvariable=m.device_text,wraplength=600).pack(fill='x',pady=(6,0))
    def card(title):
        outer,body=N.card(right,title);outer.pack(fill='x',pady=(0,12));return body
    body=card('服务控制');m.service_summary=tk.StringVar(value='资源服务：尚未核验 · 推理服务：尚未核验');N.label(body,variable=m.service_summary).pack(fill='x',pady=(0,8))
    row=N.grouped(body);row.pack(fill='x');m.btn(row,'启动全部',m.start_all,True);m.btn(row,'停止服务',m.stop_all);m.btn(row,'重启服务',m.restart)
    row=N.grouped(body);row.pack(fill='x',pady=(8,0));m.btn(row,'打开推理网页',lambda:__import__('webbrowser').open(C.local_url(m.root,True)));m.btn(row,'清理旧服务',m.clear_old)
    m.availability=tk.StringVar(value='请先核验服务状态');m.service_hint=N.label(body,variable=m.availability,muted=True);m.service_hint.pack(fill='x',pady=(5,0))
    body=card('Funnel 公网');m.funnel_text=tk.StringVar(value='尚未检查');N.label(body,variable=m.funnel_text,muted=True).pack(fill='x',pady=(0,8))
    for entries in [[('开启 Funnel',m.enable),('关闭 Funnel',m.disable_funnel)],[('检查本地 / 公网',m.check),('复制公网地址',m.copy_url)]]:
        row=N.grouped(body);row.pack(fill='x',pady=(0,7))
        for text,cmd in entries:m.btn(row,text,cmd)
    def arrange(event=None):
        width=grid.winfo_width();side=max(396,right.winfo_reqwidth());stack=width<side+480
        left.grid(row=0,column=0,sticky='new',padx=(0,0 if stack else 14));right.grid(row=1 if stack else 0,column=0 if stack else 1,sticky='new',pady=(12 if stack else 0,0));grid.columnconfigure(0,weight=1);grid.columnconfigure(1,weight=0,minsize=0 if stack else side)
        note.configure(wraplength=max(220,left.winfo_width()-8))
    grid.bind('<Configure>',arrange,add='+');grid.after_idle(arrange)
    ttk.Label(service,text='关闭窗口后，后台服务与 Funnel 继续运行；停止服务会一并关闭本项目 Funnel。',wraplength=950).pack(fill='x',pady=(12,0))
    columns=ttk.Frame(maintenance);columns.pack(fill='both',expand=True);cards={};twin=ttk.Frame(columns)
    def section(key,title,parent=columns):
        outer,body=N.card(parent,title);cards[key]=outer;return body
    def actions(parent,items):
        row=N.grouped(parent);row.pack(fill='x',pady=(8,0))
        for item in items:m.btn(row,item[0],item[1],bool(item[2]) if len(item)>2 else False)
    body=section('cache','数据与缓存');m.cache=tk.StringVar(value='缓存统计尚未生成');N.label(body,variable=m.cache).pack(fill='x')
    actions(body,[('准备全部数据缓存',m.prepare,True),('导入实验资源 ZIP',m.import_zip)]);actions(body,[('安装 Parquet 依赖',m.deps),('清理旧版缓存',m.clean)])
    body=section('model','模型与远程推理');actions(body,[('准备浏览器模型',m.prepare_browser)]);m.compute_text=tk.StringVar();N.label(body,variable=m.compute_text,muted=True).pack(fill='x',pady=(8,0))
    actions(body,[('启用 / 更新远程推理令牌',m.enable_compute)]);actions(body,[('复制推理令牌',m.copy_compute),('禁用远程推理',m.disable_compute)])
    body=section('software','软件与服务源码');m.update_info=tk.StringVar(value='管理器：尚未检测\n服务源码：尚未检测');N.label(body,variable=m.update_info).pack(fill='x')
    row=N.grouped(body);row.pack(fill='x',pady=(8,0));m.check_button=m.btn(row,'检测更新',m.check_update);m.btn(row,'更新软件',m.update_self)
    actions(body,[('联合更新',m.coordinated_update,True),('打开设备更新',m.open_device_ota)]);actions(body,[('应用源码更新',m.apply_update)])
    N.label(body,text='更新前停止服务；旧程序备份，数据、配置、令牌和实验记录保留。',muted=True).pack(fill='x',pady=(10,0))
    body=section('mirror','OTA 固件镜像',twin);m.mirror_text=tk.StringVar(value='尚未核验');N.label(body,variable=m.mirror_text).pack(fill='x');actions(body,[('同步固件镜像',m.sync_ota_mirror)])
    body=section('security','访问安全',twin);N.label(body,text='更新后，旧资源访问令牌失效。',muted=True).pack(fill='x');actions(body,[('更新访问令牌',m.rotate)])
    for index,key in enumerate(('mirror','security')):cards[key].grid(row=index,column=0,sticky='nsew',pady=(0,12 if index==0 else 0));twin.rowconfigure(index,weight=1)
    twin.columnconfigure(0,weight=1);m.maintenance_cards=cards
    def maintenance_layout(event=None):
        stack=columns.winfo_width()<850
        for index,card in enumerate((cards['cache'],cards['model'],cards['software'],twin)):
            card.grid(row=index if stack else index//2,column=0 if stack else index%2,sticky='new' if stack else 'nsew',padx=(0,14 if not stack and index%2==0 else 0),pady=(0,12))
        columns.columnconfigure(0,weight=1,uniform='' if stack else 'cards');columns.columnconfigure(1,weight=0 if stack else 1,uniform='' if stack else 'cards')
    columns.bind('<Configure>',maintenance_layout,add='+');columns.after_idle(maintenance_layout)
    m.log=tk.Text(logs,bg='#172820',fg='#d9eadf',insertbackground='white',font=('Consolas',10),wrap='word',state='disabled');m.log.pack(fill='both',expand=True)
    row=ttk.Frame(logs);row.pack(fill='x',side='bottom',before=m.log,pady=(8,0));actions_list=[('导出诊断包',m.export_log),('最近 HTTP 请求',m.recent),('清空显示',m.clear_log),('日志目录',lambda:m.open_directory(C.service_log(m.root,'资源').parent))]
    for text,cmd in actions_list:m.btn(row,text,cmd)
    W.build(m,tabs)
    summary=ttk.Frame(w,padding=(18,0,18,8));summary.pack(fill='x',before=foot)
    summary.pack_configure(before=tabs)
    caption=tk.StringVar()
    def describe(*args):
        value=m.path.get();caption.set('项目目录：'+value if len(value)<90 else '项目目录：…/'+__import__('pathlib').Path(value).name)
    describe();m.path.trace_add('write',describe)
    label=ttk.Label(summary,textvariable=caption,wraplength=700);label.pack(side='left',fill='x',expand=True)
    def toggle_config():
        if config.winfo_manager():
            config.pack_forget();summary.pack(fill='x',before=tabs)
        else:
            summary.pack_forget();config.pack(fill='x',before=tabs)
    m.config_toggle=ttk.Button(header,text='项目目录 / Python 环境',command=toggle_config);m.config_toggle.pack(side='right',padx=(8,12))
    m.config_panel=config
    if (m.root/'runtime/main.py').is_file():config.pack_forget()
    else:summary.pack_forget()
    design.finish(w)
