"""Native flasher workspace with independent software/download settings."""
import tkinter as tk
from tkinter import ttk
import native_controls as N
import native_layout as L

def build(w,v,cmd,buttons,fields):
    N.theme(w,modern=True);w.title('FluxScope / ESP32 固件烧录');L.fit_window(w,1080,850,min_height=730)
    head=ttk.Frame(w,padding=(18,15,18,10));head.pack(fill='x');title=ttk.Label(head,text='FluxScope / ESP32 固件烧录',font=N.TITLE_FONT);title.pack(side='left');__import__('native_design').brand(head,title)
    footer=ttk.Frame(w,padding=(18,10,18,16));footer.pack(side='bottom',fill='x');feedback=ttk.Label(footer,textvariable=v['status'],wraplength=1000);feedback.pack(fill='x');feedback.bind('<Configure>',lambda e:feedback.configure(wraplength=max(100,e.width-2)));progress=__import__('operation_view').progress_overlay(w,footer)
    tabs=ttk.Notebook(w);tabs.pack(fill='both',expand=True,padx=18,pady=(0,8));body,flash,canvas=L.scrollable(tabs,14);settings_outer,settings,settings_canvas=L.scrollable(tabs,14);logs=ttk.Frame(tabs,padding=14)
    tabs.add(body,text='固件烧录');tabs.add(settings_outer,text='软件与下载设置');tabs.add(logs,text='运行日志')
    controls={}
    def button(parent,text,key,accent=False):
        b=ttk.Button(parent,text=text,command=cmd[key],style='Accent.TButton' if accent else 'TButton');b._action_key=key;buttons.append(b);controls.setdefault(key,[]).append(b)
        if not hasattr(parent,'_flow'):
            parent._flow=[]
            def arrange(event=None):
                width=max(parent.winfo_width(),1);x=0;y=0;h=0
                for child in parent._flow:
                    cw=child.winfo_reqwidth();ch=child.winfo_reqheight()
                    if x and x+cw>width:y+=h+8;x=0;h=0
                    child.place(x=x,y=y,width=cw,height=ch);x+=cw+8;h=max(h,ch)
                parent.configure(height=y+h)
            parent.bind('<Configure>',arrange,add='+');parent._arrange=arrange
        parent._flow.append(b);b.place(x=0,y=0);parent.after_idle(parent._arrange);return b
    def row(parent):r=N.grouped(parent);r.pack(fill='x',pady=(8,0));return r
    def section(parent,title):outer,inner=N.card(parent,title);outer.pack(fill='x',pady=(0,12));return inner
    toolbar=ttk.Frame(flash);toolbar.pack(fill='x',pady=(0,10));ttk.Label(toolbar,textvariable=v['engine_status']).pack(side='left');engine_row=ttk.Frame(toolbar);engine_row.pack(side='right');engine_button=ttk.Button(engine_row,text='检测引擎',command=cmd['engine']);engine_button._action_key='engine';engine_button.pack();buttons.append(engine_button);controls['engine']=[engine_button]
    grid=ttk.Frame(flash);grid.pack(fill='both',expand=True);left=ttk.Frame(grid);right=ttk.Frame(grid)
    form=section(left,'设备与串口');form.columnconfigure(0,weight=0);form.columnconfigure(1,weight=0);form.columnconfigure(2,weight=1)
    def field(label,key,r,c,values=None,width=12,editable=False):
        N.label(form,text=label).grid(row=r,column=c,sticky='w',padx=(0,14),pady=(0,3))
        item=ttk.Combobox(form,textvariable=v[key],values=values,state='normal' if editable else 'readonly',width=width) if values is not None else ttk.Entry(form,textvariable=v[key],width=width)
        item.grid(row=r+1,column=c,sticky='w',padx=(0,14),pady=(0,12));fields.append(item);item._readonly=values is not None and not editable;return item
    ports=field('串口','port',0,0,[''],18,True);field('芯片','chip',0,1,['esp32s3','esp32','esp32s2','esp32c3','esp32c6']);field('波特率','baud',0,2,['115200','230400','460800','921600'])
    field('Flash 容量 / MiB','size',2,0,['4','8','16','32'],8);field('烧录地址','addr',2,1,width=12)
    actions=N.grouped(form);button(actions,'刷新串口','scan');button(actions,'识别芯片','identify')
    device_label=N.label(form,variable=v['device_status'],muted=True)
    # The form uses grid exclusively; operation rows live below it.
    actions.grid(row=4,column=0,columnspan=3,sticky='ew',pady=(0,7));device_label.grid(row=5,column=0,columnspan=3,sticky='ew')
    firmware=section(left,'烧录固件');N.label(firmware,variable=v['firmware_status']).pack(fill='x')
    acquire=row(firmware);button(acquire,'检测更新','updates');button(acquire,'下载最新固件','download')
    profile_row=N.grouped(firmware);profile_row.pack(fill='x',pady=(10,0));N.label(profile_row,text='USB 模式').pack(side='left',padx=(0,10));profiles=ttk.Combobox(profile_row,textvariable=v['profile'],values=['rndis','ncm'],state='readonly',width=9);profiles.pack(side='left');profiles._readonly=True;fields.append(profiles)
    N.label(firmware,text='固件文件（完整合并 BIN）').pack(anchor='w',pady=(12,5));file_row=N.grouped(firmware);file_row.pack(fill='x');file_entry=ttk.Entry(file_row,textvariable=v['firm']);file_entry.pack(fill='x');fields.append(file_entry)
    file_actions=row(firmware);manual_button=button(file_actions,'手动选择 BIN','manual');folder_button=button(file_actions,'打开目录','folder');N.label(firmware,variable=v['file_status'],muted=True).pack(fill='x',pady=(8,0))
    commit=section(right,'烧录与备份');check=ttk.Checkbutton(commit,text='烧录前备份完整 Flash',variable=v['backup'],style='Card.TCheckbutton');check.pack(anchor='w');fields.append(check)
    N.label(commit,text='备份失败即停止，不继续写入。',muted=True).pack(fill='x',pady=(3,8));button(row(commit),'备份保存位置','backup_path');N.label(commit,variable=v['backup_status'],muted=True).pack(fill='x',pady=(5,0))
    burn_row=row(commit);burn_button=button(burn_row,'开始烧录','flash',True);backup_button=button(row(commit),'仅备份','backup');N.label(commit,variable=v['readiness'],muted=True).pack(fill='x',pady=(9,0));N.label(commit,text='设备操作时请勿关闭程序、改参数或拔出设备。',muted=True).pack(fill='x',pady=(6,0))
    entry=section(right,'设备网页');button(row(entry),'设备网页','web');button(row(entry),'设备插入提醒','watch');button(row(entry),'创建网页快捷方式','shortcut');N.label(entry,variable=v['watcher_status'],muted=True).pack(fill='x',pady=(8,0))
    def arrange(event=None):
        stack=grid.winfo_width()<900;left.grid(row=0,column=0,sticky='new',padx=(0,0 if stack else 14));right.grid(row=1 if stack else 0,column=0 if stack else 1,sticky='new');grid.columnconfigure(0,weight=1);grid.columnconfigure(1,weight=0)
    grid.bind('<Configure>',arrange,add='+');grid.after_idle(arrange)
    settings_columns=ttk.Frame(settings);settings_columns.pack(fill='x');software_column=ttk.Frame(settings_columns);network_column=ttk.Frame(settings_columns)
    software=section(software_column,'烧录工具软件');N.label(software,variable=v['update_status']).pack(fill='x');software_actions=row(software);button(software_actions,'检测更新','updates');button(software_actions,'更新软件','software')
    software_check=ttk.Checkbutton(software,text='更新后保留旧版 EXE 备份',variable=v['software_backup'],style='Card.TCheckbutton');software_check.pack(anchor='w',pady=9);fields.append(software_check)
    N.label(software,text='与设备 Flash 备份独立。新软件启动成功前保留临时回滚文件。',muted=True).pack(fill='x')
    network=section(network_column,'下载连接');network_actions=row(network);button(network_actions,'下载连接设置','network');button(network_actions,'连接诊断','diagnose');N.label(network,text='只影响本软件的下载，不修改系统代理。清单可读不等于大文件传输完成。',muted=True).pack(fill='x',pady=(8,0))
    if 'download_dir' in v:
        paths=section(software_column,'文件与引擎')
        N.label(paths,text='固件下载目录（留空使用默认缓存）').pack(anchor='w')
        path_entry=ttk.Entry(paths,textvariable=v['download_dir'],state='readonly');path_entry.pack(fill='x',pady=(5,0));path_entry._readonly=True;fields.append(path_entry)
        path_actions=row(paths);button(path_actions,'选择目录','download_dir');button(path_actions,'打开目录','open_download_dir');button(path_actions,'引擎目录','engine_dir')
        N.label(paths,text='下载固件按版本存放；引擎目录为当前内置 esptool 的位置。',muted=True).pack(fill='x',pady=(8,0))
    def arrange_settings(event=None):
        stack=settings_columns.winfo_width()<900
        software_column.grid(row=0,column=0,sticky='new',padx=(0,0 if stack else 14))
        network_column.grid(row=1 if stack else 0,column=0 if stack else 1,sticky='new')
        settings_columns.columnconfigure(0,weight=1,uniform='settings' if not stack else '')
        settings_columns.columnconfigure(1,weight=0 if stack else 1,uniform='settings' if not stack else '')
    settings_columns.bind('<Configure>',arrange_settings,add='+');settings_columns.after_idle(arrange_settings)
    ttk.Label(logs,text='清空显示不删除磁盘日志。').pack(anchor='w',pady=(0,8));log=tk.Text(logs,bg='#182821',fg='#d8eee1',insertbackground='white',wrap='word',font=('Consolas',10),state='disabled');log.pack(fill='both',expand=True)
    logbar=ttk.Frame(logs);logbar.pack(fill='x',side='bottom',before=log,pady=(8,0));clear_button=button(logbar,'清空显示','clear');diagnostic_button=button(logbar,'导出诊断包','export');button(logbar,'日志目录','logs')
    advanced=[child for child in form.winfo_children() if child.winfo_manager()=='grid' and int(child.grid_info().get('row',-1)) in (2,3)]
    for child in advanced:child.grid_remove()
    def toggle_advanced():
        expanded=any(child.winfo_manager() for child in advanced)
        for child in advanced:child.grid_remove() if expanded else child.grid()
    advanced_row=ttk.Frame(form);advanced_row.grid(row=6,column=0,columnspan=3,sticky='ew',pady=(8,0))
    advanced_toggle=ttk.Button(advanced_row,text='Flash 容量 / 烧录地址',command=toggle_advanced);advanced_toggle.pack(side='left')
    advanced_summary=tk.StringVar()
    def describe_advanced(*args):advanced_summary.set(v['size'].get()+' MiB · '+v['addr'].get())
    for key in ('size','addr'):v[key].trace_add('write',describe_advanced)
    describe_advanced();N.label(advanced_row,variable=advanced_summary,muted=True).pack(side='left',padx=10)
    __import__('native_design').finish(w,repaint=True)
    # Return concrete widgets for the existing updater and compatibility smoke callbacks.
    return dict(advanced_toggle=advanced_toggle,advanced_fields=advanced,body=body,tabs=tabs,flash_tab=body,settings_tab=settings_outer,logs_tab=logs,ports=ports,profiles=profiles,manual_button=manual_button,folder_button=folder_button,engine_button=engine_button,check_button=controls['updates'][0],download_button=controls['download'][0],diagnostic_button=diagnostic_button,clear_button=clear_button,log=log,progress=progress,controls=controls,canvas=canvas,settings_canvas=settings_canvas)
