"""Native scoped access management; local private registry, never public admin HTTP."""
import datetime
import json
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
import urllib.request
import native_controls as N
import native_layout as L
from access_registry import Registry, AccessError, SCOPES
import service_identity as I

LABEL={'resource':'资源令牌','compute':'推理令牌'}
STATE={'legacy':'未受管流量','pending':'待批准','allowed':'已批准','paused':'已暂停','blocked':'黑名单','reauthorize':'待重新授权'}
ACTIONS={'pause':'暂停','resume':'恢复访问','disconnect':'断开','revoke':'撤销授权','expiry':'调整期限','issue':'重新签发','block':'加入黑名单','unblock':'移出黑名单'}


def date(value):
    return '永久有效' if value is None else time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(value))


def credential_state(key, now=None):
    if not key:return '未签发'
    if key['revoked']:return '已撤销'
    if key['expires'] is not None and key['expires'] <= (time.time() if now is None else now):return '已到期'
    if key['paused']:return '已暂停'
    if key['disconnected']:return '已断开'
    return '有效'


def expiry_value(choice,count='1',unit='天',absolute='',now=None):
    now=time.time() if now is None else now
    presets={'1小时':3600,'1天':86400,'7天':604800,'30天':2592000,'90天':7776000}
    if choice=='永久有效':return None
    if choice in presets:return now+presets[choice]
    if choice=='自定义':
        if not str(count).isdigit():raise ValueError('自定义期限须为正整数。')
        days=int(count)*(7 if unit=='周' else 1)
        if not 1<=days<=36500:raise ValueError('期限须为1至36500天；长期访问可选择永久有效。')
        return now+days*86400
    if choice=='指定时间':
        try:value=datetime.datetime.strptime(absolute.strip(),'%Y-%m-%d %H:%M:%S').timestamp()
        except ValueError:raise ValueError('到期时间格式：2027-01-31 18:00:00') from None
        if not now<value<=now+36500*86400:raise ValueError('请选择未来的到期时间。')
        return value
    raise ValueError('请选择授权期限。')


class Panel:
    def __init__(self,manager,parent,common,backend=None):
        self.backend=backend
        self.m,self.C=manager,common;self.data={};self.root=None;self.supported=False;self.loading=False;self.working=False;self.next=0;self.results=queue.Queue();self.controls={};self.last_rows={};self.epoch=0;self.read_seq=0;self.read_issue=''
        self.frame,self.body,self.canvas=L.scrollable(parent,14)
        position=parent.index(manager.service_tab)+1
        parent.insert('end' if position==len(parent.tabs()) else position,self.frame,text='访问管理')
        head=ttk.Frame(self.body);head.pack(fill='x',pady=(0,10));head.columnconfigure(0,weight=1)
        self.info=tk.StringVar(value='等待读取访问状态');caption=ttk.Label(head,textvariable=self.info,wraplength=450);caption.grid(row=0,column=0,sticky='w')
        toolbar=ttk.Frame(self.body);toolbar.pack(fill='x');toolbar.columnconfigure(0,weight=1)
        self.search=tk.StringVar();ttk.Label(toolbar,text='搜索客户端 / IP').grid(row=0,column=0,sticky='w')
        ttk.Entry(toolbar,textvariable=self.search).grid(row=1,column=0,sticky='ew',padx=(0,12));self.search.trace_add('write',lambda *a:self.render())
        self.mode=tk.StringVar(value='客户端');ttk.Combobox(toolbar,textvariable=self.mode,values=['客户端','黑名单','待批准','访问记录'],state='readonly',width=10).grid(row=1,column=1,padx=(0,12));self.mode.trace_add('write',lambda *a:self.render())
        self.auto=tk.BooleanVar(value=True);ttk.Checkbutton(toolbar,text='5秒刷新',variable=self.auto).grid(row=1,column=2,padx=(0,8))
        ttk.Button(toolbar,image=N.icon(manager.w,'refresh'),command=lambda:self.refresh(True),width=3,takefocus=True).grid(row=1,column=3);ttk.Label(toolbar,text='刷新').grid(row=0,column=3)
        main=ttk.Frame(self.body);main.pack(fill='both',expand=True,pady=(14,0));main.columnconfigure(0,weight=1);main.columnconfigure(1,minsize=320);main.rowconfigure(0,weight=1)
        left=ttk.Frame(main);left.grid(row=0,column=0,sticky='nsew',padx=(0,14));left.rowconfigure(0,weight=1);left.columnconfigure(0,weight=1)
        self.table=ttk.Treeview(left,columns=('name','ip','resource','compute','state'),show='headings',selectmode='browse',height=6)
        for key,title,width in [('name','客户端',170),('ip','连接 IP',115),('resource','资源授权',86),('compute','推理授权',86),('state','状态',85)]:
            self.table.heading(key,text=title);self.table.column(key,width=width,minwidth=70,stretch=True)
        self.table.grid(row=0,column=0,sticky='nsew');scroll=ttk.Scrollbar(left,orient='vertical',command=self.table.yview);scroll.grid(row=0,column=1,sticky='ns');self.table.configure(yscrollcommand=scroll.set)
        self.table.bind('<<TreeviewSelect>>',lambda e:self.details());self.table.bind('<Double-1>',lambda e:self.full_details());self.table.bind('<Return>',lambda e:self.full_details())
        self.empty=tk.StringVar();ttk.Label(left,textvariable=self.empty).grid(row=1,column=0,sticky='w',pady=8)
        self.right=ttk.Frame(main);self.right.grid(row=0,column=1,sticky='new');self.right.configure(width=325)
        self.selection=tk.StringVar(value='选择客户端');ttk.Label(self.right,textvariable=self.selection,font=N.CARD_FONT,wraplength=315).pack(fill='x')
        buttons=ttk.Frame(self.right);buttons.pack(fill='x',pady=(8,12))
        for col,(key,title,fn) in enumerate([('details','完整详情',self.full_details),('block','加入黑名单',lambda:self.change('block')),('unblock','移出黑名单',lambda:self.change('unblock'))]):
            b=ttk.Button(buttons,text=title,command=fn);b.grid(row=0,column=0 if col==0 else 1,sticky='w',padx=(0,8),pady=(0,8));self.controls[key]=b
        self.tokens=ttk.Notebook(self.right);self.tokens.pack(fill='x')
        for scope in SCOPES:
            panel=ttk.Frame(self.tokens,padding=10);self.tokens.add(panel,text=LABEL[scope]);v=tk.StringVar(value='未选择');self.controls[scope+'_text']=v;ttk.Label(panel,textvariable=v,wraplength=290).grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,10))
            for i,key in enumerate(('pause','resume','expiry','disconnect','revoke','issue')):
                b=ttk.Button(panel,text=ACTIONS[key],command=lambda a=key,s=scope:self.change(a,s));b.grid(row=1+i//2,column=i%2,sticky='w',padx=(0,8),pady=(0,8));self.controls[scope+'_'+key]=b
        self.approve=ttk.Button(self.right,text='批准首次配对',command=self.approve_pair);self.approve.pack(anchor='w',pady=10)
        self.tasks_button=ttk.Button(self.right,text='查看服务器任务',command=self.tasks_dialog);self.tasks_button.pack(anchor='w')
        row=ttk.Frame(head);row.grid(row=0,column=1,sticky='e');self.invite=ttk.Button(row,text='创建一次性配对邀请',command=self.invitation);self.invite.pack(side='left',padx=(0,8));self.pairing_button=ttk.Button(row,text='打开配对页面',command=self.open_pairing);self.pairing_button.pack(side='left',padx=(0,8));self.policy_button=ttk.Button(row,text='共享令牌准入设置',command=self.strict_dialog);self.policy_button.pack(side='left')
        layout=[None]
        def arrange(event=None):
            stack=head.winfo_width()<980
            if layout[0]==stack:return
            layout[0]=stack;caption.grid_configure(columnspan=2 if stack else 1);row.grid_configure(row=1 if stack else 0,column=0 if stack else 1,columnspan=2 if stack else 1,sticky='w' if stack else 'e',pady=(8 if stack else 0,0))
        head.bind('<Configure>',arrange,add='+');self.layout_after=head.after_idle(arrange)
        self.feedback=tk.StringVar(value='资源令牌与推理令牌独立管理；暂停或封禁保留已提交的服务器任务。');ttk.Label(self.body,textvariable=self.feedback,wraplength=1000).pack(fill='x',pady=(10,0))
        self.feedback.trace_add('write',lambda *args:N.set_value(self.m.status,self.feedback.get()) if self.working or not self.m.busy else None)
        self.history=tk.Text(left,height=8,wrap='word',state='disabled');self.history.grid(row=2,column=0,columnspan=2,sticky='ew');self.history.grid_remove()
        self.frame.bind('<Destroy>',self.destroy,add='+');self.closed=False;self.timer=self.frame.after(250,self.tick)

    def destroy(self,event):
        if event.widget is self.frame:
            self.closed=True
            for pending in (self.timer,self.layout_after):
                try:self.frame.after_cancel(pending)
                except tk.TclError:pass

    def selected(self):
        ids=self.table.selection();return next((x for x in self.data.get('clients',[]) if ids and x['id']==ids[0]),None)

    def open_pairing(self):
        if self.backend is not None:return self.m.open_pairing()
        __import__('webbrowser').open((self.m.public.rstrip('/') if self.m.public else self.C.local_url(Path(self.m.path.get()).resolve()))+'/access.html')

    def key(self,cid,scope):
        return next((k for k in self.data.get('credentials',[]) if k['client']==cid and k['scope']==scope),None)

    def refresh(self,force=False):
        if self.working or self.loading and not force:return
        issue=self.m.access_preflight() if self.backend and hasattr(self.m,'access_preflight') else ''
        if issue:
            self.read_issue=issue;self.supported=False;self.data={};self.next=time.monotonic()+5;N.set_value(self.feedback,issue);self.render();return
        backend=self.backend() if self.backend else None
        root=Path(self.m.path.get()).resolve();self.loading=True;self.read_seq+=1;context=(root,self.read_seq,self.epoch)
        def work():
            try:
                if backend is not None:
                    self.results.put(('snapshot',context,backend.read_snapshot()));return
                path=root/'private/access-control.sqlite3';data=Registry(path).snapshot() if path.exists() else {}
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                supported=False
                try:
                    with opener.open(self.C.local_url(root)+'/health',timeout=2) as response:h=json.loads(response.read(32768))
                    supported=h.get('access_protocol')==1 and I.compare(root,'resource',{'status':200,'body':h})=='CURRENT'
                except (OSError,ValueError):pass
                self.results.put(('snapshot',context,(data,supported)))
            except Exception as e:self.results.put(('read_error',context,str(e)))
        threading.Thread(target=work,daemon=True).start()

    def tick(self):
        if self.closed:return
        root=Path(self.m.path.get()).resolve()
        if self.root!=root:
            self.root=root;self.data={};self.supported=False;self.next=0;self.epoch+=1;self.loading=False;self.render()
        try:
            while True:
                kind,context,result=self.results.get_nowait()
                if kind in ('snapshot','read_error'):
                    if context!=(root,self.read_seq,self.epoch):continue
                    context=root
                if kind=='snapshot':
                    self.loading=False
                    if context!=root:continue
                    had_issue=self.read_issue;self.data,self.supported=result;self.read_issue=''
                    if had_issue and self.supported and self.backend:N.set_value(self.feedback,'访问状态已刷新')
                    observed={}
                    for req in self.data.get('requests',[]):
                        if req['client'] is None and req.get('ip') not in observed:
                            ip=req.get('ip') or '未知';observed[ip]={'id':'unmanaged_'+ip,'name':'共享/未认证流量（来源聚合）','state':'legacy','ip':ip,'peer':req.get('peer'),'last':req.get('started'),'created':req.get('started'),'agent':req.get('agent'),'reason':'无法证明唯一设备身份'}
                    self.data.setdefault('clients',[]).extend(observed.values());self.next=time.monotonic()+5;self.render()
                elif kind=='mutation':
                    self.working=False;self.m.busy=False
                    if context!=root:continue
                    self.feedback.set(result[0]);self.next=0
                    if result[1]:self.secret_dialog(result[0],result[1])
                    self.supported=False;self.refresh(True)
                else:
                    self.loading=False
                    if kind=='mutation_error':self.working=False;self.m.busy=False
                    if context==root:
                        self.read_issue='读取或操作失败：'+result;self.supported=False;self.feedback.set(self.read_issue);self.next=time.monotonic()+5;self.render()
                        if kind=='mutation_error':self.supported=False;self.refresh(True)
        except queue.Empty:pass
        visible=self.m.tabs.select()==str(self.frame)
        if visible and (self.auto.get() and time.monotonic()>=self.next or not self.data and self.next==0):self.refresh()
        self.details();self.timer=self.frame.after(250,self.tick)

    def render(self):
        if not hasattr(self,'table'):return
        selected=self.table.selection();term=self.search.get().casefold();rows={}
        for c in self.data.get('clients',[]):
            if self.mode.get()=='黑名单' and c['state']!='blocked':continue
            if self.mode.get()=='待批准' and c['state']!='pending':continue
            if term and term not in ' '.join(str(c.get(k,'')) for k in ('id','name','ip')).casefold():continue
            pair=self.data.get('pairing_states',{}).get(c['id'],{})
            state=STATE.get(c['state'],c['state'])
            if pair.get('state')=='approved' and pair.get('expires',0)>time.time():state='等待领取'
            elif c['state']=='pending' and pair.get('expires',0)<=time.time():state='申请已过期'
            latest=next((r for r in self.data.get('requests',[]) if r['client']==c['id']),None)
            shown_ip=(latest['forwarded'].split(',')[-1].strip()+'（代理上报）') if latest and latest.get('forwarded') else c.get('ip') or '未知'
            rows[c['id']]=(c['name'],shown_ip,credential_state(self.key(c['id'],'resource')),credential_state(self.key(c['id'],'compute')),state)
        for iid in self.table.get_children():
            if iid not in rows:self.table.delete(iid)
        for iid,values in rows.items():
            if not self.table.exists(iid):self.table.insert('', 'end',iid=iid,values=values)
            elif tuple(self.table.item(iid,'values'))!=values:self.table.item(iid,values=values)
        if not self.table.selection() and rows:self.table.selection_set(next(iter(rows)))
        N.set_value(self.empty,'' if rows else '没有匹配的客户端；可先创建配对邀请。' if self.supported else '尚未读取客户端；请先连接资源服务。')
        active=sum(r['ended'] is None and r['lease']>time.time() for r in self.data.get('requests',[]))
        status=self.read_issue or ('访问管理可用' if self.supported else '访问管理未连接；请在“云端部署 / 资源”查看状态或启动服务。' if self.backend else '服务尚未加载访问管理；请更新服务源码并重启后操作。')
        N.set_value(self.info,status+' · 活动请求 '+str(active)+' · '+time.strftime('%Y-%m-%d %H:%M:%S'))
        if self.mode.get()=='访问记录':
            self.history.grid();lines=[]
            for e in self.data.get('events',[]):
                lines.append(date(e['time'])+' | '+str(e.get('client') or '本机管理')+' | '+LABEL.get(e.get('scope'),'客户端')+' | '+ACTIONS.get(e['action'],{'pair_requested':'申请配对','pair_approved':'配对已批准','credential_issued':'授权已签发','invitation_created':'创建配对邀请','strict_enabled':'已禁用共享授权','strict_disabled':'允许共享授权'}.get(e['action'],e['action']))+' '+e['detail'])
            for r in self.data.get('requests',[]):
                lines.append(date(r['started'])+' | '+str(r.get('client') or '共享/未认证')+' | '+LABEL[r['scope']]+' | '+str(r['status'] if r['ended'] else '活动请求')+' | '+str(r['ip'])+' | '+str(r['bytes'])+' B')
            text='操作、请求各显示最近500条；请求保留最多30天。\n'+('\n'.join(lines) or '暂无操作记录')
            if self.history.get('1.0','end-1c')!=text:self.history.configure(state='normal');self.history.delete('1.0','end');self.history.insert('1.0',text);self.history.configure(state='disabled')
        else:self.history.grid_remove()
        self.details()

    def details(self):
        c=self.selected();ready=bool(c and c['state']!='legacy' and self.supported and not self.working and not self.m.busy)
        N.set_value(self.selection,c['name'] if c else '选择客户端')
        for k in ('block','unblock'):
            if c and (c['state']=='blocked')==(k=='unblock'):
                if not self.controls[k].winfo_manager():self.controls[k].grid()
            elif self.controls[k].winfo_manager():self.controls[k].grid_remove()
            N.apply_state(self.controls[k],'normal' if ready and (c['state']=='blocked' if k=='unblock' else c['state']!='blocked') else 'disabled')
        N.apply_state(self.controls['details'],'normal' if c else 'disabled');N.apply_state(self.invite,'normal' if self.supported and not self.m.busy else 'disabled')
        N.apply_state(self.tasks_button,'normal' if ready else 'disabled')
        for button in (self.pairing_button,self.policy_button):N.apply_state(button,'normal' if self.supported and not self.m.busy else 'disabled')
        if c and c['state']=='pending':
            if self.tokens.winfo_manager():self.tokens.pack_forget()
            if not self.approve.winfo_manager():self.approve.pack(anchor='w',pady=10,before=self.tasks_button)
        else:
            if self.approve.winfo_manager():self.approve.pack_forget()
            if not self.tokens.winfo_manager():self.tokens.pack(fill='x',before=self.tasks_button)
        N.apply_state(self.approve,'normal' if ready and c['state']=='pending' and self.data.get('pairings',{}).get(c['id'],0)>time.time() else 'disabled')
        for scope in SCOPES:
            key=self.key(c['id'],scope) if c else None;state=credential_state(key)
            N.set_value(self.controls[scope+'_text'],state+('\n'+date(key['expires']) if key else ''))
            for action in ('pause','resume','expiry','disconnect','revoke','issue'):
                allow=ready and c['state']=='allowed' and (state in ('有效','已暂停','已断开') if action not in ('issue',) else True)
                if action=='issue':
                    pair=self.data.get('pairing_states',{}).get(c['id'],{}) if c else {}
                    allow=ready and c['state'] in ('allowed','reauthorize') and not (pair.get('state')=='approved' and pair.get('expires',0)>time.time())
                if action=='pause':allow=allow and state=='有效'
                if action=='resume':allow=allow and state in ('已暂停','已断开')
                if action=='disconnect':allow=allow and state=='有效'
                N.apply_state(self.controls[scope+'_'+action],'normal' if allow else 'disabled')

    def mutate(self,fn,message):
        if self.working or self.m.busy:return
        backend=self.backend() if self.backend else None
        root=Path(self.m.path.get()).resolve();self.epoch+=1;self.read_seq+=1;self.loading=False;self.working=True;self.m.busy=True;self.feedback.set('正在处理：'+message);self.details()
        def run():
            try:
                result=fn(backend if backend is not None else Registry(root/'private/access-control.sqlite3'))
                self.results.put(('mutation',root,(message,result)))
            except Exception as e:self.results.put(('mutation_error',root,str(e)))
        threading.Thread(target=run,daemon=True).start()

    def invitation(self):
        if not self.supported:return
        if messagebox.askyesno('创建配对邀请','创建10分钟有效的一次性邀请；新客户端仍须在此批准后才能获得访问权限。确认？',parent=self.m.w):
            self.mutate(lambda r:r.invite(),'配对邀请已创建')

    def secret_dialog(self,title,values):
        w=tk.Toplevel(self.m.w);w.title(title);w.transient(self.m.w);body=ttk.Frame(w,padding=18);body.pack(fill='both',expand=True)
        ttk.Label(body,text='请妥善保存；此窗口关闭后无法再次查看原值。',wraplength=520).pack(anchor='w',pady=(0,12))
        for key,value in values.items():
            if key=='ok':continue
            label={'resource':'资源令牌','compute':'推理令牌','token':'新令牌','invitation':'一次性配对邀请码','expires':'邀请到期时间'}.get(key,key)
            row=ttk.Frame(body);row.pack(fill='x',pady=(0,10));ttk.Label(row,text=label).pack(anchor='w');v=date(value) if key=='expires' else str(value)
            field=ttk.Entry(row,width=58);field.insert(0,v);field.configure(state='readonly');field.pack(side='left',fill='x',expand=True)
            ttk.Button(row,text='复制',command=lambda s=v:(w.clipboard_clear(),w.clipboard_append(s))).pack(side='left',padx=(8,0))
        ttk.Button(body,text='关闭',command=w.destroy).pack(anchor='e',pady=(6,0));w.bind('<Escape>',lambda e:w.destroy());L.fit_window(w,650,260)

    def full_details(self):
        c=self.selected()
        if not c:return
        w=tk.Toplevel(self.m.w);w.title('客户端详情');w.transient(self.m.w)
        rows=['客户端：'+c['name'],'客户端 ID：'+c['id'],'状态：'+STATE.get(c['state'],c['state']),'连接 IP：'+str(c.get('ip') or '未知'),'来源：'+('本机/代理，对外来源未验证' if c.get('peer') in ('127.0.0.1','::1') else '服务端直连对端'),'客户端申报：'+str(c.get('agent') or '未知'),'首次访问：'+date(c['created']),'最近访问：'+(date(c['last']) if c.get('last') else '尚无认证请求'),'封禁原因：'+c['reason'],'采集时间：'+date(self.data.get('updated',time.time()))]
        latest=next((r for r in self.data.get('requests',[]) if r['client']==c['id'] or c['state']=='legacy' and r['client'] is None and r['ip']==c['ip']),None)
        if latest:rows+=['对端端口：'+(str(latest.get('port')) if latest.get('port') else '未知')]
        if latest and latest.get('forwarded'):rows+=['代理上报地址（未经核验，不用于身份或封禁）：'+latest['forwarded']]
        for scope in SCOPES:
            k=self.key(c['id'],scope);rows+=['',LABEL[scope]+'：'+credential_state(k)]+(['授权 ID：'+k['id'],'到期时间：'+date(k['expires'])] if k else [])
        rows+=['','最近请求（连接时间不等于持续在线）：']
        for r in self.data.get('requests',[]):
            if r['client']==c['id'] or c['state']=='legacy' and r['client'] is None and r['ip']==c['ip']:rows.append(date(r['started'])+' | '+LABEL[r['scope']]+' | '+str(r['status'] if r['ended'] else '传输中' if r['lease']>time.time() else '状态已过期')+' | '+str(r['bytes'])+' B')
        text=tk.Text(w,wrap='word');text.pack(fill='both',expand=True,padx=16,pady=16);text.insert('1.0','\n'.join(rows));text.configure(state='disabled');ttk.Button(w,text='复制详情',command=lambda:(w.clipboard_clear(),w.clipboard_append('\n'.join(rows)))).pack(anchor='e',padx=16,pady=(0,12));w.bind('<Escape>',lambda e:w.destroy());L.fit_window(w,720,620)

    def tasks_dialog(self):
        c=self.selected()
        if not c or not self.supported or self.m.busy:return
        rows=[r for r in self.data.get('jobs',[]) if r['client']==c['id'] and r.get('run')]
        w=tk.Toplevel(self.m.w);w.title(c['name']+' · 服务器任务');w.transient(self.m.w)
        body=ttk.Frame(w,padding=16);body.pack(fill='both',expand=True)
        body.columnconfigure(0,weight=1);body.rowconfigure(1,weight=1)
        ttk.Label(body,text='暂停、撤销授权和封禁不终止这些任务。',wraplength=650).grid(row=0,column=0,sticky='w',pady=(0,12))
        table=ttk.Treeview(body,columns=('id','state'),show='headings',selectmode='browse',height=8);table.heading('id',text='任务');table.column('id',width=390);table.heading('state',text='实际状态');table.column('state',width=140);table.grid(row=1,column=0,sticky='nsew')
        status=tk.StringVar(value='请选择任务并检查实际状态。' if rows else '该客户端暂无已登记的服务器任务。');ttk.Label(body,textvariable=status,wraplength=650).grid(row=2,column=0,sticky='ew',pady=10)
        known={};inbox=queue.Queue();context=Path(self.m.path.get()).resolve();pending=[False];closed=[False];timer=[None]
        for r in rows:table.insert('','end',iid=r['run'],values=(r['run'],'尚未检查'))
        backend=self.backend() if self.backend else None
        def request(path,payload=None,token=None):
            if backend is not None:return backend.task_request(c['id'],path,payload)
            headers={'Content-Type':'application/json'}
            if token:headers['X-Flux-Token']=token
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(urllib.request.Request(self.C.local_url(context,True)+path,data=json.dumps(payload).encode() if payload is not None else None,headers=headers),timeout=10) as response:return json.loads(response.read(2*1024**2))
        def work(cancel=False):
            ids=table.selection()
            if pending[0] or not ids or Path(self.m.path.get()).resolve()!=context:return
            rid=ids[0]
            if cancel and not messagebox.askyesno('终止服务器任务',c['name']+'\n'+rid+'\n未完成计算将中断，已有结果保留。确认终止？',parent=w):return
            pending[0]=True;status.set('正在请求实际任务状态…');check.configure(state='disabled');stop.configure(state='disabled')
            def run():
                try:
                    health=request('/health')
                    if backend is None and I.compare(context,'inference',{'status':200,'body':health})!='CURRENT':raise RuntimeError('推理服务身份未核验，拒绝控制。')
                    value=request('/api/run?id='+rid)
                    if cancel and value.get('status') in ('running','loading','paused','queued'):
                        boot=request('/api/bootstrap');request('/api/control',{'id':rid,'stop':True},boot['token'])
                        value=request('/api/run?id='+rid)
                    state=value.get('status','unknown')
                    if value.get('control',{}).get('stop') and state in ('running','loading','paused','queued'):state='stopping'
                    inbox.put((rid,state,None))
                except Exception as e:inbox.put((rid,None,str(e)))
            threading.Thread(target=run,daemon=True).start()
        buttons=ttk.Frame(body);buttons.grid(row=3,column=0,sticky='ew');check=ttk.Button(buttons,text='检查任务',command=lambda:work(False));check.pack(side='left',padx=(0,8));stop=ttk.Button(buttons,text='终止任务',command=lambda:work(True));stop.pack(side='left');stop.configure(state='disabled')
        def poll():
            if closed[0] or not w.winfo_exists():return
            try:
                while True:
                    rid,state,error=inbox.get_nowait();pending[0]=False
                    if Path(self.m.path.get()).resolve()!=context:continue
                    if error:status.set('检查或控制失败：'+error)
                    else:
                        known[rid]=state;table.item(rid,values=(rid,{'completed':'已完成','running':'运行中','loading':'加载中','queued':'排队中','paused':'已暂停','failed':'失败','interrupted':'已中断','stopped':'已停止','finalizing':'正在结束','stopping':'正在停止'}.get(state,state)));status.set('已读取服务端实际状态；提交终止后请再次检查是否已停止。')
            except queue.Empty:pass
            ids=table.selection();available=not pending[0] and bool(ids) and Path(self.m.path.get()).resolve()==context and not self.m.busy
            N.apply_state(check,'normal' if available else 'disabled');N.apply_state(stop,'normal' if available and known.get(ids[0]) in ('running','loading','paused','queued') else 'disabled');timer[0]=w.after(300,poll)
        def destroyed(event):
            if event.widget is not w:return
            closed[0]=True
            if timer[0] is not None:
                try:w.after_cancel(timer[0])
                except tk.TclError:pass
        def close():closed[0]=True;w.destroy()
        w.bind('<Destroy>',destroyed,add='+');w.protocol('WM_DELETE_WINDOW',close);w.bind('<Escape>',lambda e:close());L.fit_window(w,720,480);poll()

    def change(self,action,scope=None):
        c=self.selected()
        if not c or not self.supported or self.m.busy:return
        if action in ('expiry','issue'):return self.grant_dialog(c,action,scope)
        name=ACTIONS[action];reason=''
        if action=='block':
            from tkinter.simpledialog import askstring
            reason=askstring('封禁原因','填写封禁原因（最多120字）：',parent=self.m.w)
            if reason is None:return
            if not reason.strip() or len(reason)>120:messagebox.showerror('封禁原因','请输入1至120字的原因。',parent=self.m.w);return
        detail={'unblock':'移出后需要重新签发令牌；旧令牌仍失效，历史记录保留。','block':'撤销该客户端的资源和推理令牌，并中止活动传输。可从黑名单移出。','disconnect':'中止该范围的活动传输，并阻止再次访问，直到管理员点击恢复访问。','resume':'允许该范围重新访问；原到期时间保持不变。','pause':'暂停该范围的访问并中止活动传输。','revoke':'撤销该范围的令牌；另一类令牌不受影响。'}[action]
        if messagebox.askyesno(name,c['name']+'\n'+(LABEL[scope] if scope else '该客户端全部授权')+'\n\n'+detail+'\n已提交的服务器任务继续运行。',parent=self.m.w):
            cid,version=c['id'],c['version']
            self.mutate(lambda r:r.change(cid,action,version,scope=scope,reason=reason) and None,name+'完成')

    def approve_pair(self):
        c=self.selected()
        if c:self.grant_dialog(c,'approve')

    def grant_dialog(self,c,action,scope=None):
        if self.m.busy:return
        w=tk.Toplevel(self.m.w);w.title('批准首次配对' if action=='approve' else LABEL[scope]+' · '+ACTIONS[action]);w.transient(self.m.w);w.grab_set()
        outer,body,canvas=L.scrollable(w,18);outer.pack(fill='both',expand=True)
        ttk.Label(body,text=c['name']+'\n'+c['id'],wraplength=540).pack(anchor='w',pady=(0,12))
        chosen={s:tk.BooleanVar(value=s=='resource' if action=='approve' else s==scope) for s in SCOPES}
        if action=='approve':
            row=ttk.Frame(body);row.pack(fill='x',pady=(0,12))
            for s in SCOPES:ttk.Checkbutton(row,text=LABEL[s],variable=chosen[s]).pack(side='left',padx=(0,16))
        choice=tk.StringVar(value='30天');count=tk.StringVar(value='1');unit=tk.StringVar(value='天');absolute=tk.StringVar();ack=tk.BooleanVar()
        k=self.key(c['id'],scope) if scope else None
        if action=='expiry' and k:
            choice.set('永久有效' if k['expires'] is None else '指定时间');absolute.set('' if k['expires'] is None else date(k['expires']))
        ttk.Label(body,text='授权有效期').pack(anchor='w');ttk.Combobox(body,textvariable=choice,state='readonly',values=['1小时','1天','7天','30天','90天','永久有效','自定义','指定时间'],width=24).pack(anchor='w',pady=(4,12))
        custom=ttk.Frame(body);ttk.Label(custom,text='时长').grid(row=0,column=0,sticky='w');ttk.Entry(custom,textvariable=count,width=10).grid(row=1,column=0,padx=(0,12));ttk.Label(custom,text='单位').grid(row=0,column=1,sticky='w');ttk.Combobox(custom,textvariable=unit,state='readonly',values=['天','周'],width=7).grid(row=1,column=1)
        exact=ttk.Frame(body);ttk.Label(exact,text='本机时区的到期时间（年-月-日 时:分:秒）').pack(anchor='w');ttk.Entry(exact,textvariable=absolute,width=28).pack(anchor='w',pady=4)
        permanent=ttk.Checkbutton(body,text='确认永久有效，仍可随时暂停、封禁或撤销',variable=ack)
        summary=tk.StringVar();description=ttk.Label(body,textvariable=summary,wraplength=520,justify='left');description.pack(fill='x',pady=12)
        error=tk.StringVar();ttk.Label(body,textvariable=error,foreground='#a03030',wraplength=520).pack(fill='x')
        def update(*args):
            custom.pack_forget();exact.pack_forget();permanent.pack_forget()
            if choice.get()=='自定义':custom.pack(before=description,anchor='w',pady=(0,8))
            if choice.get()=='指定时间':exact.pack(before=description,anchor='w',pady=(0,8))
            if choice.get()=='永久有效':permanent.pack(before=description,anchor='w',pady=(0,8))
            try:end=date(expiry_value(choice.get(),count.get(),unit.get(),absolute.get()))
            except ValueError as e:end=str(e)
            summary.set('范围：'+'、'.join(LABEL[s] for s in SCOPES if chosen[s].get())+'\n到期时间：'+end+'\n已提交任务保留。'+('新令牌仅显示一次，旧的同类令牌将失效。' if action=='issue' else ''))
        for v in (choice,count,unit,absolute,*chosen.values()):v.trace_add('write',update)
        def save():
            try:
                expires=expiry_value(choice.get(),count.get(),unit.get(),absolute.get());scopes=[s for s in SCOPES if chosen[s].get()]
                if not scopes:raise ValueError('至少选择一种访问权限。')
                if expires is None and not ack.get():raise ValueError('请确认永久有效。')
            except ValueError as e:error.set(str(e));return
            if not messagebox.askyesno('确认授权',c['name']+'\n'+summary.get(),parent=w):return
            cid,version=c['id'],c['version'];w.destroy()
            def apply(r):
                if action=='approve':r.approve(cid,{s:expires for s in scopes},version);return None
                result=r.change(cid,action,version,scope=scope,expires=expires)
                return {LABEL[scope]:result['token']} if action=='issue' else None
            self.mutate(apply,'配对已批准，请客户端领取令牌' if action=='approve' else LABEL[scope]+'授权已更新')
        row=ttk.Frame(body);row.pack(fill='x',pady=(14,0));ttk.Button(row,text='取消',command=w.destroy).pack(side='right',padx=(8,0));ttk.Button(row,text='确认授权',command=save).pack(side='right');w.bind('<Escape>',lambda e:w.destroy());update();w.update_idletasks()
        L.fit_window(w,580,max(420,body.winfo_reqheight()),min_width=500,min_height=360)

    def strict_dialog(self):
        if not self.supported or self.m.busy:return
        w=tk.Toplevel(self.m.w);w.title('共享令牌准入');w.transient(self.m.w);body=ttk.Frame(w,padding=18);body.pack(fill='both',expand=True)
        ttk.Label(body,text='关闭共享授权后，该范围只接受已批准的客户端令牌。\n旧设备需先完成配对；旧共享任务请先保存结果。\n不会取消已提交任务；必要时可明确恢复共享准入读取旧任务。',wraplength=520).pack(anchor='w',pady=(0,12))
        values={s:tk.BooleanVar(value=not self.data.get('strict',{}).get(s,False)) for s in SCOPES}
        for s in SCOPES:ttk.Checkbutton(body,text='允许旧共享'+LABEL[s],variable=values[s]).pack(anchor='w',pady=5)
        def save():
            settings={s:not v.get() for s,v in values.items()}
            if not messagebox.askyesno('确认准入设置','资源共享授权：'+('禁用' if settings['resource'] else '允许')+'\n推理共享授权：'+('禁用' if settings['compute'] else '允许')+'\n请确认旧客户端已迁移。',parent=w):return
            version=self.data.get('policy_version',0);w.destroy();self.mutate(lambda r:r.set_policy(settings,version),'共享准入设置已保存')
        row=ttk.Frame(body);row.pack(fill='x',pady=(14,0));ttk.Button(row,text='保存',command=save).pack(side='right');ttk.Button(row,text='取消',command=w.destroy).pack(side='right',padx=8);w.bind('<Escape>',lambda e:w.destroy())
