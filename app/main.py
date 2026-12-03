#!/usr/bin/env python3
import argparse, json, os, platform, shutil, subprocess, pathlib, re, tempfile, time, stat
P=pathlib.Path
ROOT=P(__file__).resolve().parent
def read(path):
    try: return P(path).read_text().strip()
    except OSError: return ""
def run(args):
    try:
        r=subprocess.run(args,capture_output=True,text=True,timeout=12)
        return r.returncode,(r.stdout+r.stderr).strip()
    except (OSError,subprocess.TimeoutExpired) as e: return 127,str(e)
def distro():
    s=read('/etc/os-release').lower()
    if 'bazzite' in s: return 'Bazzite'
    if 'cachyos' in s: return 'CachyOS'
    return 'Unsupported'
def detect_hardware_tools():
    home=P.home()
    def find(names,paths):
        return next((x for n in names if (x:=shutil.which(n))),None) or next((str(p) for p in paths if p.is_file()),'')
    cli=find(('bc250-control-center-cli',),(home/'.local/bin/bc250-control-center-cli',P('/usr/local/bin/bc250-control-center-cli'),P('/usr/bin/bc250-control-center-cli')))
    center=cli or find(('bc250-control-center',),(home/'.local/bin/bc250-control-center',P('/usr/bin/bc250-control-center')))
    if not center and P('/usr/libexec/bc250-control-center').is_dir(): center='/usr/libexec/bc250-control-center'
    toolkit=find(('bc250-toolkit','bc250-toolkit.sh'),[p/'bc250-toolkit.sh' for p in (home,home/'Downloads',home/'bc250-toolkit',home/'Downloads/bc250-toolkit',P('/usr/local/bin'),P('/opt/bc250-toolkit'))])
    return {'control_center':center,'control_cli':cli,'redbeard':toolkit}

def control_center_snapshot():
    path=P('/run/bc250-control-center/cu-live-state.json')
    try:
        parent=path.parent.lstat()
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=0 or parent.st_mode & 0o022: return None
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as stream:
            meta=os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid!=0 or meta.st_mode & 0o022 or meta.st_size>131072: return None
            data=json.loads(stream.read(131073))
        if not isinstance(data,dict) or data.get('schema')!=1 or data.get('producer')!='bc250-quick-access-helper' or data.get('helper_protocol')!=21: return None
        boot=read('/proc/sys/kernel/random/boot_id')
        if not boot or data.get('boot_id')!=boot: return None
        timestamp=data.get('observed_at_unix_ms')
        if type(timestamp) is not int or not 0<=time.time()-timestamp/1000<=300: return None
        active=data.get('cu_active_cus'); masks=data.get('cu_masks')
        if type(active) is not int or active not in range(24,41,2) or data.get('cu_total_cus')!=40: return None
        if not isinstance(masks,list) or len(masks)!=4 or any(type(m) is not int or not 0<=m<=31 for m in masks): return None
        if active!=sum(bin(m).count('1')*2 for m in masks): return None
        raw=data.get('raw_dashboard','')
        if not isinstance(raw,str): return None
        raw=re.sub(r'\x1b\[[0-9;?]*[A-Za-z]','',raw)
        if re.findall(r'CUs\s+active\s*&?\s*routed\s*:\s*(\d+)\s*/\s*40',raw,re.I)!=[str(active)]: return None
        return {'cu':active,'age':round(time.time()-timestamp/1000)}
    except (OSError,ValueError,TypeError):
        return None

def topology():
    rc, out = run(['lscpu','-p=CPU,CORE,SOCKET,ONLINE'])
    physical=set()
    logical=0
    if rc==0:
        for line in out.splitlines():
            if line.startswith('#'): continue
            parts=line.split(',')
            if len(parts)==4 and parts[3].upper() in ('Y','YES','1'):
                logical+=1
                if parts[1].isdigit() and parts[2].isdigit(): physical.add((parts[2],parts[1]))
    tools=detect_hardware_tools()
    cpu_source='Linux / lscpu'
    if tools['control_cli']:
        rc,raw=run([tools['control_cli'],'--json','telemetry'])
        if rc==0:
            try:
                data=json.loads(raw)
                if isinstance(data,dict) and type(data.get('physical_cores')) is int and data['physical_cores']==len(physical) and data.get('boot_id')==read('/proc/sys/kernel/random/boot_id'):
                    cpu_source='Control Center + lscpu'
            except (ValueError,TypeError): pass
    snapshot=control_center_snapshot() if tools['control_center'] else None
    rc, cl = run(['clinfo','--raw'])
    vals=[]
    if rc==0:
        for line in cl.splitlines():
            parts=line.split()
            if 'CL_DEVICE_MAX_COMPUTE_UNITS' in parts and parts[-1].isdigit():
                vals.append(int(parts[-1]))
    cu=vals[0] if len(vals)==1 and re.search(r'AMD',cl,re.I) and re.search(r'cyan.skillfish|bc.?250',cl,re.I) else None
    return {'cores':len(physical) or None,'threads':logical or None,'cu':snapshot['cu'] if snapshot else cu,'cu_source':'Control Center snapshot' if snapshot else 'OpenCL / driver' if cu is not None else 'Unavailable','cu_age':snapshot['age'] if snapshot else None,'cpu_source':cpu_source,'tools':tools}

def scan():
    rows=[]
    def add(key,status,value): rows.append(dict(key=key,status=status,value=value))
    osname=distro()
    add('os','ok' if osname!='Unsupported' else 'warn',osname)
    k=platform.release()
    add('kernel',('ok' if 'bc250' in k.lower() else 'warn') if osname=='CachyOS' else 'info',k)
    gpu=[]
    for p in P('/sys/class/drm').glob('card*/device'):
        if read(p/'vendor')=='0x1002': gpu.append(p)
    add('gpu','ok' if gpu else 'warn','AMD GPU' if gpu else 'Unknown')
    for key,name,target in [('vram','mem_info_vram_total',512*1024**2),('gtt','mem_info_gtt_total',14*1024**3)]:
        vals=[int(v) for p in gpu if (v:=read(p/name)).isdigit()]
        n=max(vals,default=0)
        add(key,('ok' if (n==target if key=='vram' else n>=target) else 'warn') if vals else 'info',f'{n/1024**3:.2f} GiB' if vals else 'Unknown')
    rc,v=run(['vulkaninfo','--summary'])
    add('vulkan','ok' if rc==0 and 'radv' in v.lower() else 'warn',v[-1800:])
    for name in ['sched_policy','vm_update_mode','cwsr_enable']:
        v=read('/sys/module/amdgpu/parameters/'+name)
        add(name,'info',v or 'Unknown')
    add('ttm','info',read('/sys/module/ttm/parameters/pages_limit') or 'Unknown')
    add('zswap','info',read('/sys/module/zswap/parameters/enabled') or 'Unknown')
    add('swap','info',run(['swapon','--show'])[1] or 'None')
    rc,v=run(['systemctl','is-active','kyty-lodhw.service'])
    add('helper','ok' if rc==0 else 'warn',v)
    exe=emulator_path('')
    add('emulator','ok' if exe else 'warn',exe or 'Not detected')
    hw=topology()
    add('cpu_cores','info',str(hw['cores'])+' / 8 · '+hw.get('cpu_source','Linux') if hw['cores'] is not None else 'Unknown')
    add('cpu_threads','info',str(hw['threads'])+' / 16 · Linux / lscpu' if hw['threads'] is not None else 'Unknown')
    add('gpu_cu','info',str(hw['cu'])+' / 40 · '+hw.get('cu_source','Unknown') if hw['cu'] is not None else 'Unknown')
    for key in ('control_center','redbeard'):
        add(key,'info',hw.get('tools',{}).get(key) or 'Not detected')
    return {'os':osname,'rows':rows,'hardware':hw}
def inspect(path):
    def result(status, kind, value, p=None, candidates=None):
        return {'status':status,'kind':kind,'value':value,'path':str(p) if p else '', 'candidates':candidates or []}
    if not isinstance(path,str) or not path.strip(): return result('warn','none','no_path')
    try:
        p=P(path.strip()).expanduser().resolve()
        def extracted(d):
            return d.is_dir() and (d/'eboot.bin').is_file() and (d/'sce_sys/param.json').is_file()
        def file_kind(d):
            return d.suffix.lower()[1:] if d.is_file() and d.suffix.lower() in ('.zar','.pkg') else None
        def classify(d):
            if extracted(d): return result('ok','extracted','structure_present',d)
            kind=file_kind(d)
            if kind: return result('info',kind,'archive_present',d)
            return None
        direct=classify(p)
        if direct: return direct
        if p.is_dir():
            matches=[]
            for child in sorted(p.iterdir(),key=lambda x:x.name.casefold()):
                item=classify(child)
                if item: matches.append(item)
                if len(matches)>=100: break
            if len(matches)==1: return matches[0]
            if matches: return result('warn','multiple','choose_candidate',p,matches)
            return result('warn','unknown','missing_structure',p)
        return result('warn','unknown','missing_path',p)
    except (OSError,ValueError,RuntimeError):
        return result('warn','unknown','unreadable')

def emulator_path(value):
    def valid(p):
        return p.is_file() and os.access(p,os.X_OK)
    def candidates(folder):
        if not folder.is_dir(): return []
        return [p.resolve() for p in folder.iterdir() if valid(p) and 'kyty' in p.name.casefold() and (p.suffix.casefold()=='.appimage' or p.name.casefold() in ('kyty','kytyps5-native','kytyps5'))]
    try:
        if value:
            p=P(value).expanduser()
            if p.is_dir():
                matches=list(dict.fromkeys(candidates(p)))
                return str(matches[0]) if len(matches)==1 else ''
            return str(p.resolve()) if valid(p) else ''
        exe=shutil.which('kytyps5-native')
        if exe and valid(P(exe)): return str(P(exe).resolve())
        matches=list(dict.fromkeys(p for folder in (P.home()/'Applications',P.home()/'.local/bin',P.home()/'Emuladores/KyTyPS5') for p in candidates(folder)))
        return str(matches[0]) if len(matches)==1 else ''
    except (OSError,ValueError,RuntimeError):
        return ''

def gamescope_args(enabled, resolution, refresh, fullscreen):
    if not enabled: return []
    width,height=map(int,resolution.split('x'))
    hz=int(refresh)
    if not (320<=width<=7680 and 240<=height<=4320 and 20<=hz<=360):
        raise ValueError('Invalid Gamescope settings')
    executable=shutil.which('gamescope')
    if not executable: raise ValueError('Gamescope not installed')
    return [executable,'-W',str(width),'-H',str(height),'-r',str(hz)]+(['-f'] if fullscreen else [])+['--']

def desktop_dir():
    rc,out=run(['xdg-user-dir','DESKTOP'])
    if rc==0 and out and P(out).is_absolute() and P(out).is_dir() and P(out).resolve()!=P.home().resolve(): return P(out)
    for name in ('Desktop','Área de Trabalho','Área de trabalho'):
        p=P.home()/name
        if p.is_dir(): return p
    raise ValueError('Desktop directory not found')

def emulator_shortcut(config_path):
    target=desktop_dir()/'bc250-local-emulator.desktop'
    launcher=P.home()/'.local/bin/bc250-beach-setup'
    if not launcher.is_file(): raise ValueError('Application launcher not installed')
    if any(ch in str(launcher) for ch in ('\n','\r','"','\\','%','$','\x60')):
        raise ValueError('Unsupported launcher path')
    data='[Desktop Entry]\nType=Application\nName=BC250 Local Emulator\nExec="'+str(launcher)+'" --open-emulator\nIcon=applications-games\nTerminal=false\nCategories=Game;\n'
    fd,tmp=tempfile.mkstemp(dir=target.parent,prefix='.bc250-emulator-')
    try:
        with os.fdopen(fd,'w') as stream: stream.write(data)
        os.chmod(tmp,0o755); os.replace(tmp,target)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return str(target)

def open_emulator():
    cfg=P(os.environ.get('XDG_CONFIG_HOME',str(P.home()/'.config')))/'bc250-beach-setup'/'settings.json'
    settings=json.loads(cfg.read_text())
    exe=emulator_path(settings.get('emulator',''))
    if not exe: raise SystemExit('Configured executable is unavailable')
    args=gamescope_args(settings.get('gamescope',False),settings.get('resolution','1920x1080'),settings.get('refresh','60'),settings.get('fullscreen',False))
    os.chdir(str(P(exe).parent))
    os.execv(args[0] if args else exe,args+[exe])

def package_action(osname, key, which=shutil.which):
    package={'vulkan':'vulkan-tools','gamescope':'gamescope'}.get(key)
    if not package or not which('pkexec'): return None
    if osname=='CachyOS' and which('pacman'):
        return [which('pkexec'),'--disable-internal-agent',which('pacman'),'-S','--needed','--noconfirm',package]
    if osname=='Bazzite' and which('rpm-ostree'):
        return [which('pkexec'),'--disable-internal-agent',which('rpm-ostree'),'install','--idempotent',package]
    return None

def pending_plan(data, game, emulator, gamescope_enabled, which=shutil.which):
    rows={r['key']:r for r in data.get('rows',[])}
    keys=[k for k,r in rows.items() if r['status']=='warn' and k!='emulator']
    if not emulator: keys.append('emulator')
    if game.get('status')=='warn': keys.append('game')
    if gamescope_enabled and not which('gamescope'): keys.append('gamescope')
    packages={}
    if 'vulkan' in keys and not which('vulkaninfo') and package_action(data.get('os'),'vulkan',which): packages['vulkan']='vulkan-tools'
    if 'gamescope' in keys and package_action(data.get('os'),'gamescope',which): packages['gamescope']='gamescope'
    return [(key,packages.get(key)) for key in keys]

def desktop():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    import threading, queue
    from tkinter import font as tkfont
    root=tk.Tk()
    root.title('BC250 Beach Setup')
    root.geometry('1200x820')
    root.minsize(900,650)
    BG='#101218'; SIDE='#151821'; PANEL='#1b202b'; BORDER='#303747'
    TEXT='#edf0f7'; MUTED='#a5afc2'; ACCENT='#66ddc7'; DARK='#263a3d'
    GREEN='#70dfa9'; AMBER='#f1bf76'
    FONT=tkfont.nametofont('TkDefaultFont').actual('family')
    root.configure(bg=BG)
    style=ttk.Style(root); style.theme_use('clam')
    style.configure('Beach.Vertical.TScrollbar',background=BORDER,troughcolor=BG,arrowcolor=MUTED,bordercolor=BG,lightcolor=BORDER,darkcolor=BORDER,width=10,arrowsize=9)
    style.configure('Beach.TCombobox',fieldbackground=PANEL,background=BORDER,foreground=TEXT,arrowcolor=TEXT,bordercolor=BORDER,padding=6)
    style.map('Beach.TCombobox',fieldbackground=[('readonly',PANEL)],foreground=[('readonly',TEXT)],selectbackground=[('readonly',PANEL)],selectforeground=[('readonly',TEXT)])
    root.option_add('*TCombobox*Listbox.background',PANEL)
    root.option_add('*TCombobox*Listbox.foreground',TEXT)
    root.option_add('*TCombobox*Listbox.selectBackground',DARK)
    root.option_add('*TCombobox*Listbox.selectForeground',ACCENT)
    cfg=P(os.environ.get('XDG_CONFIG_HOME',str(P.home()/'.config')))/'bc250-beach-setup'/'settings.json'
    try: saved=json.loads(cfg.read_text())
    except (OSError,ValueError): saved={}
    if not isinstance(saved,dict): saved={}
    lang=tk.StringVar(value=saved.get('lang') if saved.get('lang') in ('pt','en') else 'pt')
    path=tk.StringVar(value=str(saved.get('path','')))
    emu_path=tk.StringVar(value=str(saved.get('emulator','') or emulator_path('')))
    gs=tk.BooleanVar(value=bool(saved.get('gamescope',False)))
    resolution=tk.StringVar(value=str(saved.get('resolution','1920x1080')))
    hz=tk.StringVar(value=str(saved.get('refresh','60')))
    fullscreen=tk.BooleanVar(value=bool(saved.get('fullscreen',False)))
    def tr(pt,en): return pt if lang.get()=='pt' else en
    def save():
        try:
            cfg.parent.mkdir(parents=True,exist_ok=True)
            cfg.write_text(json.dumps({'lang':lang.get(),'path':path.get(),'emulator':emu_path.get(),'gamescope':gs.get(),'resolution':resolution.get(),'refresh':hz.get(),'fullscreen':fullscreen.get()}))
        except OSError: pass
    if emu_path.get() and not saved.get('emulator'): save()
    def sync_emulator():
        current=emu_path.get().strip()
        detected=emulator_path(current)
        if detected and detected!=current:
            emu_path.set(detected); save()
        return detected
    def frame(parent,bg=BG,**kw): return tk.Frame(parent,bg=bg,**kw)
    def label(parent,text='',size=10,color=TEXT,bg=BG,bold=False,**kw):
        return tk.Label(parent,text=text,font=(FONT,size,'bold' if bold else 'normal'),fg=color,bg=bg,anchor='w',**kw)
    def rounded(canvas,x1,y1,x2,y2,r,fill,outline=''):
        r=max(0,min(r,(x2-x1)/2,(y2-y1)/2))
        points=[x1+r,y1,x2-r,y1,x2,y1,x2,y1+r,x2,y2-r,x2,y2,x2-r,y2,x1+r,y2,x1,y2,x1,y2-r,x1,y1+r,x1,y1]
        return canvas.create_polygon(points,smooth=True,splinesteps=24,fill=fill,outline=outline)
    class RoundButton(tk.Canvas):
        def __init__(self,parent,text,cmd,primary=False,bg=PANEL):
            super().__init__(parent,bg=parent.cget('bg'),highlightthickness=0,bd=0,takefocus=1,cursor='hand2')
            self.caption=text; self.command=cmd; self.fill=ACCENT if primary else bg
            self.fg='#102a28' if primary else TEXT; self.primary=primary
            self.anchor='center'; self.px=14; self.py=8; self.disabled=False
            self.hover=False; self.focused=False; self.pressed=False
            self.font=tkfont.Font(family=FONT,size=10,weight='normal')
            self.bind('<Configure>',lambda e:self.paint())
            self.bind('<Enter>',lambda e:self.mark('hover',True))
            self.bind('<Leave>',lambda e:self.mark('hover',False))
            self.bind('<FocusIn>',lambda e:self.mark('focused',True))
            self.bind('<FocusOut>',lambda e:self.mark('focused',False))
            self.bind('<ButtonPress-1>',self.press)
            self.bind('<ButtonRelease-1>',self.release)
            self.bind('<Return>',self.invoke); self.bind('<space>',self.invoke)
            self.resize()
        def mark(self,key,value):
            setattr(self,key,value); self.paint()
        def press(self,event):
            if not self.disabled: self.focus_set(); self.mark('pressed',True)
        def release(self,event):
            was=self.pressed; self.mark('pressed',False)
            if was and 0<=event.x<self.winfo_width() and 0<=event.y<self.winfo_height(): self.invoke()
        def invoke(self,event=None):
            if not self.disabled: self.command()
            return 'break'
        def resize(self):
            super().configure(width=self.font.measure(self.caption)+2*self.px+4,height=max(34,self.font.metrics('linespace')+2*self.py+4))
            self.paint()
        def configure(self,cnf=None,**kw):
            if cnf is not None:
                if not isinstance(cnf,dict): return super().configure(cnf,**kw)
                kw={**cnf,**kw}
            for key,attr in [('text','caption'),('bg','fill'),('fg','fg'),('anchor','anchor'),('padx','px'),('pady','py')]:
                if key in kw: setattr(self,attr,kw.pop(key))
            if 'state' in kw: self.disabled=kw.pop('state')=='disabled'
            if kw: super().configure(**kw)
            self.resize()
        config=configure
        def paint(self):
            self.delete('all')
            w=max(self.winfo_width(),int(self.cget('width'))); h=max(self.winfo_height(),int(self.cget('height')))
            bg=self.fill
            if self.disabled: bg=BORDER
            elif self.pressed: bg=DARK if not self.primary else '#43bfa9'
            elif self.hover: bg='#7be9d7' if self.primary else '#303c4a'
            rounded(self,1,1,w-1,h-1,10,bg,ACCENT if self.focused and not self.disabled else '')
            self.create_text(self.px+2 if self.anchor=='w' else w/2,h/2,text=self.caption,anchor='w' if self.anchor=='w' else 'center',fill=MUTED if self.disabled else self.fg,font=self.font)
    def button(parent,text,cmd,primary=False,bg=PANEL):
        return RoundButton(parent,text,cmd,primary,bg)
    def surface(parent,bg=PANEL,radius=12):
        shell=tk.Canvas(parent,bg=parent.cget('bg'),highlightthickness=0,bd=0,height=1)
        inner=frame(shell,bg)
        item=shell.create_window(radius,6,window=inner,anchor='nw',tags='body')
        def redraw(event=None):
            width=max(2*radius+1,shell.winfo_width())
            height=max(1,inner.winfo_reqheight()+12)
            if int(shell.cget('height'))!=height: shell.configure(height=height)
            shell.itemconfigure(item,width=max(1,width-2*radius))
            shell.delete('shape')
            shape=rounded(shell,0,0,width,height,radius,bg)
            shell.addtag_withtag('shape',shape); shell.tag_lower('shape')
        shell.bind('<Configure>',redraw); inner.bind('<Configure>',redraw)
        return shell,inner
    def field(parent,var):
        holder=frame(parent,BG)
        ent=tk.Entry(holder,textvariable=var,bg=BG,fg=TEXT,insertbackground=TEXT,relief='flat',bd=0,font=(FONT,10),highlightthickness=1,highlightcolor=ACCENT,highlightbackground=BORDER)
        ent.pack(fill='x',ipady=7)
        return holder,ent
    shell=frame(root); shell.pack(fill='both',expand=True)
    side=frame(shell,SIDE,width=220); side.pack_propagate(False)
    brand=frame(side,SIDE); brand.pack(fill='x',padx=24,pady=(26,26))
    label(brand,'BC250',21,ACCENT,SIDE,True).pack(anchor='w')
    label(brand,'Beach Setup',11,TEXT,SIDE,True).pack(anchor='w')
    label(brand,'0.8 ALPHA',8,MUTED,SIDE).pack(anchor='w',pady=(9,0))
    nav=frame(side,SIDE); nav.pack(fill='x',padx=12)
    setup_label=label(nav,size=9,color=MUTED,bg=SIDE,bold=True); setup_label.pack(anchor='w',padx=12,pady=(0,8))
    main=frame(shell); main.pack(side='left',fill='both',expand=True,padx=28,pady=24)
    head=frame(main); head.pack(fill='x')
    headings=frame(head); headings.pack(side='left',fill='x',expand=True)
    title=label(headings,size=19,bold=True); title.pack(anchor='w')
    subtitle=label(headings,size=9,color=MUTED); subtitle.pack(anchor='w',pady=(4,0))
    toolbar=frame(main); toolbar.pack(fill='x',pady=(14,0))
    top_nav=frame(main); top_nav.pack(fill='x',pady=(14,0))
    refresh=button(toolbar,'',lambda:start_scan()); refresh.pack(side='right')
    resolve_btn=button(toolbar,'',lambda:resolve_pending(),True); resolve_btn.pack(side='right',padx=(0,8))
    cards=frame(main); cards.pack(fill='x',pady=(18,10))
    card_titles=[]; card_values=[]; card_notes=[]; card_shells=[]
    for i in range(4):
        cards.columnconfigure(i,weight=1,uniform='cards')
        shell_card,card=surface(cards,bg=BG,radius=16)
        card_shells.append(shell_card)
        shell_card.grid(row=0,column=i,sticky='nsew',padx=(0 if i==0 else 6,0 if i==3 else 6))
        a=label(card,size=9,color=MUTED,bg=BG); a.pack(fill='x',padx=3,pady=(8,5)); card_titles.append(a)
        b=label(card,'—',13,TEXT,BG,True); b.pack(fill='x',padx=3); card_values.append(b)
        c=label(card,size=9,color=MUTED,bg=BG); c.pack(fill='x',padx=3,pady=(5,8)); card_notes.append(c)
    card_columns=4
    def reflow_cards(event):
        nonlocal card_columns
        cols=2 if event.width<680 else 4
        if cols==card_columns: return
        card_columns=cols
        for i in range(4): cards.columnconfigure(i,weight=1 if i<cols else 0,uniform='cards' if i<cols else '')
        for i,w in enumerate(card_shells):
            w.grid(row=i//cols,column=i%cols,sticky='nsew',padx=(0 if i%cols==0 else 6,0 if i%cols==cols-1 else 6),pady=(0,6) if cols==2 else 0)
    cards.bind('<Configure>',reflow_cards)
    statusbar=frame(main); statusbar.pack(fill='x',pady=(0,14))
    status_text=label(statusbar,size=10,color=MUTED); status_text.pack(side='left',pady=6)
    progress=tk.Canvas(statusbar,width=150,height=8,bg=BG,highlightthickness=0); progress.pack(side='right',padx=12)
    body=frame(main); body.pack(fill='both',expand=True)
    canvas=tk.Canvas(body,bg=BG,highlightthickness=0)
    scroll=ttk.Scrollbar(body,orient='vertical',command=canvas.yview,style='Beach.Vertical.TScrollbar')
    canvas.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y'); canvas.pack(side='left',fill='both',expand=True)
    content=frame(canvas); window=canvas.create_window((0,0),window=content,anchor='nw')
    content.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>',lambda e:canvas.itemconfigure(window,width=e.width))
    def wheel(e):
        if e.num==4: canvas.yview_scroll(-3,'units')
        elif e.num==5: canvas.yview_scroll(3,'units')
        elif e.delta: canvas.yview_scroll(-int(e.delta/120),'units')
    canvas.bind_all('<Button-4>',wheel); canvas.bind_all('<Button-5>',wheel); canvas.bind_all('<MouseWheel>',wheel)
    footer=frame(main); footer.pack(fill='x',pady=(10,0))
    logs=frame(main,PANEL)
    log_text=tk.Text(logs,height=8,bg='#09121e',fg=TEXT,insertbackground=TEXT,relief='flat',font=('DejaVu Sans Mono',10),wrap='word',padx=10,pady=8)
    log_text.pack(fill='both',expand=True,padx=1,pady=1); log_text.configure(state='disabled')
    expanded=False
    def log(s):
        log_text.configure(state='normal'); log_text.insert('end',str(s)+'\n'); log_text.see('end'); log_text.configure(state='disabled')
    def toggle():
        nonlocal expanded
        expanded=not expanded
        if expanded: logs.pack(fill='x',before=footer,pady=(8,0))
        else: logs.pack_forget()
        update_footer()
    toggle_btn=button(footer,'',toggle); toggle_btn.pack(side='left')
    footnote=label(footer,size=9,color=MUTED); footnote.pack(side='right')
    next_btn=button(footer,'',lambda:move_step(1),True)
    prev_btn=button(footer,'',lambda:move_step(-1))
    def update_footer():
        toggle_btn.configure(text=('▾  ' if expanded else '▸  ')+tr('Terminal de operações','Operation log'))
        footnote.configure(text=tr('Diagnóstico experimental • local','Experimental diagnostics • local'))
    state={'page':'setup','data':None,'game':inspect(path.get()),'busy':False,'error':None}
    jobs=queue.Queue()
    steps=[('setup','','Requisitos','Requirements'),('files','','Arquivos','Files')]
    utilities=[('diag','','Diagnóstico','Diagnostics'),('settings','','Ajustes','Settings')]
    pages=steps+utilities
    nav_buttons={}
    def switch(page):
        state['page']=page; render(); canvas.yview_moveto(0)
    def move_step(delta):
        keys=[s[0] for s in steps]
        if state['page'] in keys:
            i=keys.index(state['page'])+delta
            if 0<=i<len(keys): switch(keys[i])
    for key,num,pt,en in steps:
        b=button(top_nav,'',lambda k=key:switch(k),bg=BG)
        b.configure(padx=14,pady=7); b.pack(side='left',padx=(0,6)); nav_buttons[key]=b
    bottom=frame(side,SIDE); bottom.pack(side='bottom',fill='x',padx=14,pady=16)
    frame(bottom,BORDER,height=1).pack(fill='x',pady=(0,10))
    utility_label=label(bottom,size=9,color=MUTED,bg=SIDE,bold=True); utility_label.pack(anchor='w',padx=8,pady=(0,4))
    for key,num,pt,en in utilities:
        b=button(top_nav,'',lambda k=key:switch(k),bg=BG)
        b.configure(padx=14,pady=7); b.pack(side='right',padx=(6,0)); nav_buttons[key]=b
    frame(bottom,BORDER,height=1).pack(fill='x',pady=10)
    label(bottom,'PT / EN',9,MUTED,SIDE,True).pack(anchor='w')
    def change_lang():
        lang.set('en' if lang.get()=='pt' else 'pt'); save(); render()
    lang_btn=button(top_nav,'',change_lang,bg=PANEL); lang_btn.pack(side='right',padx=6)
    names={'os':('Sistema operacional','Operating system'),'kernel':('Kernel Linux','Linux kernel'),'gpu':('Dispositivo gráfico','Graphics device'),'vram':('Memória VRAM','VRAM'),'gtt':('Memória GTT','GTT'),'vulkan':('Driver Vulkan','Vulkan driver'),'ttm':('Limite TTM','TTM limit'),'zswap':('Zswap','Zswap'),'swap':('Swap','Swap'),'helper':('Serviço auxiliar','Helper service'),'emulator':('KytyPS5-Native','KytyPS5-Native'),'cpu_cores':('Núcleos físicos','Physical cores'),'cpu_threads':('Processadores lógicos','Logical processors'),'gpu_cu':('Compute Units ativos','Active Compute Units'),'sched_policy':('AMDGPU sched_policy','AMDGPU sched_policy'),'vm_update_mode':('AMDGPU vm_update_mode','AMDGPU vm_update_mode'),'cwsr_enable':('AMDGPU cwsr_enable','AMDGPU cwsr_enable')}
    def kind_name(k):
        return {'none':tr('Não configurado','Not configured'),'extracted':tr('Jogo extraído','Extracted game'),'zar':'ZAR','pkg':'PKG','multiple':tr('Vários itens','Multiple items'),'unknown':tr('Desconhecido','Unknown')}.get(k,k)
    def check_path():
        state['game']=inspect(path.get()); save(); render()
    def pick(folder):
        p=filedialog.askdirectory(parent=root) if folder else filedialog.askopenfilename(parent=root,filetypes=[('PKG / ZAR',('*.pkg','*.zar','*.PKG','*.ZAR')),('All files','*')])
        if p: path.set(p); check_path()
    def choose(p): path.set(p); check_path()
    def worker(kind,fn):
        def work():
            try: jobs.put((kind,fn()))
            except Exception as e: jobs.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def start_scan():
        if state['busy']: return
        state['busy']=True; state['error']=None; log(tr('Analisando sistema…','Scanning system…')); render(); worker('scan',scan)
    def poll():
        try:
            while True:
                kind,data=jobs.get_nowait()
                if kind=='scan':
                    state['data']=data; state['busy']=False; sync_emulator(); log(json.dumps(data,ensure_ascii=False,indent=2)); render()
                elif kind=='logs': log(data)
                else: state['error']=data; state['busy']=False; log(data); render()
        except queue.Empty: pass
        root.after(100,poll)
    def section(pt,en):
        label(content,tr(pt,en),12,TEXT,BG,True).pack(fill='x',pady=(16,10))
    def message(text):
        outer,box=surface(content); outer.pack(fill='x',pady=5)
        label(box,text,10,MUTED,PANEL,wraplength=max(360,canvas.winfo_width()-44),justify='left').pack(fill='x',padx=14,pady=14)
    def row(name,status,value,action=None,action_label=None):
        box=frame(content); box.pack(fill='x',pady=1)
        box.columnconfigure(1,weight=1)
        colors={'ok':GREEN,'warn':AMBER,'info':MUTED}
        color=colors.get(status,MUTED)
        label(box,{'ok':'✓','warn':'!','info':'·'}.get(status,'·'),12,color,BG,True).grid(row=0,column=0,padx=(4,12),pady=9)
        words=frame(box); words.grid(row=0,column=1,sticky='nsew',pady=7)
        label(words,name,10,TEXT,BG,True).pack(fill='x')
        val=str(value).replace('\n',' | ')
        label(words,val[:160]+('…' if len(val)>160 else ''),9,MUTED,BG,wraplength=max(160,canvas.winfo_width()-290),justify='left').pack(fill='x',pady=(3,0))
        tag={'ok':tr('Pronto','Ready'),'warn':tr('Pendente','Pending'),'info':tr('Informativo','Info')}.get(status,'Info')
        label(box,tag,9,color,BG).grid(row=0,column=2,sticky='e',padx=8)
        if action:
            button(box,action_label or tr('Configurar','Configure'),action,bg=PANEL).grid(row=0,column=3,sticky='e',padx=(4,0),pady=5)
        else:
            frame(box,width=82,height=1).grid(row=0,column=3)
        frame(box,BORDER,height=1).grid(row=1,column=0,columnspan=4,sticky='ew')
    def fix(key):
        if key in ('emulator','game'): switch('files'); return
        if key in ('vulkan','gamescope'):
            if key=='gamescope': gs.set(True); save()
            if state['data'] and (key=='gamescope' or not shutil.which('vulkaninfo')) and package_action(state['data']['os'],key):
                resolve_pending(only=key); return
        details={
            'kernel':tr('CachyOS: confira o kernel BC250 compatível e o gerenciador de boot no projeto MastaG. Bazzite: use uma imagem compatível com a distribuição. A revisão não altera a entrada de boot automaticamente.','CachyOS: review the compatible BC250 kernel and boot manager with MastaG. Bazzite: use a compatible distribution image. No automatic boot changes.'),
            'vram':tr('Verifique a configuração de memória no utilitário oficial da placa. Não será alterada automaticamente.','Review memory configuration in the official board utility. No automatic change.'),
            'gtt':tr('Verifique a configuração GTT do sistema. Alterações de kernel não são automáticas.','Review system GTT configuration. Kernel changes are not automatic.'),
            'gpu':tr('Verifique se a GPU AMD é reconhecida pelo sistema.','Check whether the AMD GPU is recognized by the system.'),
            'helper':tr('O serviço não está ativo. Consulte o fornecedor do serviço e confira os logs.','Service is not active. Consult its provider and review logs.'),
            'vulkan':tr('Verifique o driver Vulkan e os pacotes da distribuição.','Review Vulkan driver and distribution packages.'),
            'gamescope':tr('Não há uma ação automática compatível disponível neste sistema.','No compatible automatic action is available on this system.'),
            'os':tr('Use uma distribuição suportada.','Use a supported distribution.')}
        messagebox.showinfo(tr('Orientação de correção','Correction guidance'),details.get(key,tr('Revise o diagnóstico. Nenhuma alteração automática disponível.','Review diagnostics. No automatic change available.')))
    def show_rows(items):
        for r in items:
            key=r['key']; value=r['value']; status=r['status']
            if key=='emulator':
                exe=emulator_path(emu_path.get())
                value=exe or tr('Selecione um executável válido','Select a valid executable'); status='ok' if exe else 'warn'
            row(tr(*names.get(key,(key,key))),status,value,(lambda k=key:fix(k)) if status=='warn' else None,tr('Corrigir','Fix'))
    def pick_emulator(folder=False):
        p=filedialog.askdirectory(parent=root) if folder else filedialog.askopenfilename(parent=root)
        if p: emu_path.set(p); save(); render()
    def save_launch():
        try:
            if gs.get(): gamescope_args(True,resolution.get(),hz.get(),fullscreen.get())
            save()
            log(tr('Preferências salvas.','Preferences saved.'))
            render()
        except ValueError as e: messagebox.showerror('BC250',str(e))
    def create_shortcut():
        try:
            if not emulator_path(emu_path.get()): raise ValueError(tr('Selecione um executável válido.','Select a valid executable.'))
            if gs.get(): gamescope_args(True,resolution.get(),hz.get(),fullscreen.get())
            save()
            location=emulator_shortcut(cfg)
            messagebox.showinfo('BC250',tr('Atalho criado: ','Shortcut created: ')+location)
        except (OSError,ValueError) as e: messagebox.showerror('BC250',str(e))
    def install_gamescope():
        if shutil.which('gamescope'):
            messagebox.showinfo('Gamescope',tr('Já instalado.','Already installed.')); return
        fix('gamescope')

    def resolve_pending(only=None):
        if state['busy'] or not state['data']: return
        plan=pending_plan(state['data'],state['game'],emulator_path(emu_path.get()),gs.get())
        if only: plan=[item for item in plan if item[0]==only]
        osname=state['data']['os']
        win=tk.Toplevel(root); win.title(tr('Resolver pendências','Resolve pending checks'))
        win.configure(bg=BG); win.geometry('720x610'); win.minsize(560,460); win.transient(root); win.grab_set()
        outer=frame(win); outer.pack(fill='both',expand=True,padx=24,pady=22)
        label(outer,tr('Resolver pendências','Resolve pending checks'),17,TEXT,BG,True).pack(fill='x')
        label(outer,tr('Somente ações verificadas; sem atualização geral.','Verified actions only; no full system upgrade.'),10,MUTED).pack(fill='x',pady=(4,10))
        count=label(outer,'0%',18,ACCENT,BG,True); count.pack(anchor='w')
        style.configure('Beach.Horizontal.TProgressbar',troughcolor=PANEL,background=ACCENT,bordercolor=PANEL,lightcolor=ACCENT,darkcolor=ACCENT)
        bar=tk.Canvas(outer,height=8,bg=BG,highlightthickness=0); bar.pack(fill='x',pady=(6,12))
        processed=0
        def paint_batch(event=None):
            w=max(1,bar.winfo_width()); bar.delete('all'); rounded(bar,0,0,w,8,4,BORDER)
            if processed: rounded(bar,0,0,w*processed/max(1,len(plan)),8,4,ACCENT)
        bar.bind('<Configure>',paint_batch)
        summary=label(outer,tr('Revise as ações antes de iniciar.','Review actions before starting.'),10,MUTED); summary.pack(fill='x')
        listbox=tk.Listbox(outer,height=7,bg=PANEL,fg=TEXT,relief='flat',font=(FONT,10),selectbackground=BORDER,highlightthickness=0,bd=0,activestyle='none',selectforeground=TEXT)
        listbox.pack(fill='both',expand=True,pady=8)
        def name(k):
            return tr(*names.get(k,('Diretório do jogo','Game directory') if k=='game' else ('Gamescope','Gamescope') if k=='gamescope' else (k,k)))
        for k,pkg in plan:
            listbox.insert('end',name(k)+'  —  '+(tr('Instalar ','Install ')+pkg if pkg else tr('Ação manual','Manual action')))
        label(outer,tr('Terminal de operações · somente leitura','Operation terminal · read only'),10,MUTED,BG,True).pack(fill='x')
        terminal=tk.Text(outer,height=7,bg='#09121e',fg=TEXT,relief='flat',font=('DejaVu Sans Mono',9),wrap='word',state='disabled',padx=12,pady=10,highlightthickness=0)
        terminal.pack(fill='x',pady=(5,8))
        actions=frame(outer); actions.pack(fill='x')
        active=False; done=False; events=queue.Queue()
        packages=list(dict.fromkeys(pkg for _,pkg in plan if pkg))
        def append(line):
            terminal.configure(state='normal'); terminal.insert('end',str(line)+'\n'); terminal.see('end'); terminal.configure(state='disabled')
            log(line)
        def close():
            if active: return
            win.destroy()
        close_btn=button(actions,tr('Fechar','Close'),close); close_btn.pack(side='right')
        def begin():
            nonlocal active
            if active or done: return
            active=True; start_btn.configure(state='disabled'); close_btn.configure(state='disabled')
            if packages:
                summary.configure(text=tr('Autorize a instalação na janela segura do sistema.','Authorize installation in the secure system dialog.'))
                append(tr('Aguardando autenticação do sistema. A senha não é capturada pelo aplicativo.','Waiting for system authentication. The app does not capture the password.'))
            def work():
                for i,(key,pkg) in enumerate(plan):
                    events.put(('current',(i,key,pkg)))
                    rc=1
                    if pkg:
                        try:
                            cmd=package_action(osname,key)
                            if not cmd: raise OSError('Package manager unavailable')
                            proc=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace',bufsize=1)
                            for line in proc.stdout: events.put(('log',line.rstrip()))
                            rc=proc.wait()
                        except OSError as exc:
                            events.put(('log',str(exc)))
                        events.put(('log',pkg+' — exit code: '+str(rc)))
                    verified=bool(pkg and rc==0 and shutil.which('vulkaninfo' if key=='vulkan' else 'gamescope'))
                    staged=bool(pkg and rc==0 and osname=='Bazzite' and not verified)
                    events.put(('step',(i,key,pkg,verified,staged)))
                try: events.put(('result',scan()))
                except Exception as exc: events.put(('scan_error',str(exc)))
            threading.Thread(target=work,daemon=True).start()
        start_btn=button(actions,tr('Autorizar e iniciar','Authorize and start'),begin,True); start_btn.pack(side='left')
        if not plan:
            start_btn.configure(state='disabled'); summary.configure(text=tr('Nenhuma pendência detectada.','No pending checks detected.'))
        elif not packages:
            start_btn.configure(text=tr('Revisar pendências','Review pending checks'))
        win.protocol('WM_DELETE_WINDOW',close)
        def pump():
            nonlocal active,done,processed
            if not win.winfo_exists(): return
            try:
                while True:
                    kind,value=events.get_nowait()
                    if kind=='log': append(value)
                    elif kind=='current':
                        i,key,pkg=value
                        summary.configure(text=(tr('Autorizando / instalando: ','Authorizing / installing: ')+pkg) if pkg else tr('Revisando: ','Reviewing: ')+name(key))
                        listbox.delete(i); listbox.insert(i,name(key)+'  —  '+tr('Em andamento','In progress'))
                    elif kind=='step':
                        i,key,pkg,verified,staged=value
                        status=tr('Dependência disponível','Dependency available') if verified else tr('Reinicialização pode ser necessária','Reboot may be required') if staged else tr('Ainda pendente','Still pending')
                        listbox.delete(i); listbox.insert(i,name(key)+'  —  '+status)
                        processed=i+1; paint_batch(); count.configure(text=str(round(100*(i+1)/max(1,len(plan))))+'%')
                    elif kind in ('result','scan_error'):
                        active=False; done=True; close_btn.configure(state='normal')
                        if kind=='result':
                            state['data']=value
                            sync_emulator()
                            remaining=pending_plan(value,state['game'],emulator_path(emu_path.get()),gs.get())
                            summary.configure(text=tr('Verificação concluída. Pendências restantes: ','Review complete. Remaining checks: ')+str(len(remaining)))
                            append(tr('Diagnóstico atualizado.','Diagnostics refreshed.')); render()
                        else:
                            summary.configure(text=tr('Falha ao verificar novamente.','Rescan failed.')); append(value)
            except queue.Empty: pass
            win.after(100,pump)
        win.after(100,pump)

    def render():
        for w in content.winfo_children(): w.destroy()
        p=state['page']; d=state['data']; rows=d['rows'] if d else []; h=d.get('hardware',{}) if d else {}; g=state['game']
        for key,num,pt,en in pages:
            active=p==key
            nav_buttons[key].configure(text=(num+'    ' if num else '    ')+tr(pt,en),bg=DARK if active else SIDE,fg=ACCENT if active else MUTED)
        setup_label.configure(text=tr('ETAPAS DE SETUP','SETUP STEPS'))
        utility_label.configure(text=tr('FERRAMENTAS','UTILITIES'))
        next_btn.pack_forget(); prev_btn.pack_forget(); footnote.pack_forget()
        keys=[s[0] for s in steps]
        if p in keys:
            i=keys.index(p)
            if i<len(keys)-1:
                next_btn.configure(text=tr('Próxima etapa →','Next step →')); next_btn.pack(side='right')
            if i>0:
                prev_btn.configure(text=tr('← Anterior','← Previous')); prev_btn.pack(side='right',padx=6)
        else: footnote.pack(side='right')
        lang_btn.configure(text='Português' if lang.get()=='pt' else 'English')
        page_titles={'setup':('Visão geral','Overview'),'hardware':('Hardware','Hardware'),'emulator':('Emulador','Emulator'),'files':('Arquivos','Files'),'diag':('Diagnóstico','Diagnostics'),'settings':('Preferências','Preferences')}
        title.configure(text='BC250 Beach Setup · '+tr(*page_titles[p]))
        subtitle.configure(text=tr('Central de preparação e diagnóstico da AMD BC-250','AMD BC-250 readiness and diagnostic center'))
        refresh.configure(text=tr('Analisando…','Scanning…') if state['busy'] else tr('Analisar sistema','Scan system'),state='disabled' if state['busy'] else 'normal')
        resolve_btn.configure(text=tr('Resolver pendências','Resolve pending checks'),state='disabled' if state['busy'] or not d else 'normal')
        values=[d['os'] if d else '—',next((r['value'] for r in rows if r['key']=='gpu'),'—'),str(h['cu'])+' / 40' if h.get('cu') is not None else '—',str(h.get('cores') or '?')+' / '+str(h.get('threads') or '?')]
        for i,(pt,en,npt,nen) in enumerate([('SISTEMA','SYSTEM','Distribuição','Distribution'),('HARDWARE','HARDWARE','GPU detectada','Detected GPU'),('GPU / CUs','GPU / CUs','Contagem ativa','Active count'),('CPU / THREADS','CPU / THREADS','Físicos / lógicos','Physical / logical')]):
            card_titles[i].configure(text=tr(pt,en)); card_values[i].configure(text=values[i]); card_notes[i].configure(text=tr(npt,nen))
        ok=sum(r['status']=='ok' for r in rows)
        pending=len(pending_plan(d,g,emulator_path(emu_path.get()),gs.get())) if d else 0
        status_text.configure(text=tr('Analisando hardware…','Scanning hardware…') if state['busy'] else tr('Pendências: ','Pending: ')+str(pending)+'  ·  '+tr('Verificações positivas: ','Positive checks: ')+str(ok))
        progress.delete('all'); rounded(progress,0,0,150,8,4,BORDER)
        if ok: rounded(progress,0,0,150*ok/max(1,len(rows)),8,4,ACCENT)
        update_footer()
        if state['error']: message(state['error'])
        if p=='setup':
            section('Requisitos de preparação','Setup requirements')
            entries=[dict(r) for r in rows]
            for r in entries:
                if r['key']=='emulator':
                    exe=emulator_path(emu_path.get()); r.update(status='ok' if exe else 'warn',value=exe or tr('Selecione o executável','Select executable'))
            entries.append({'key':'game','status':g['status'],'value':kind_name(g['kind'])+' '+g.get('path','')})
            gs_found=shutil.which('gamescope')
            entries.append({'key':'gamescope','status':'ok' if gs_found else 'warn' if gs.get() else 'info','value':gs_found or tr('Não instalado (opcional)','Not installed (optional)')})
            primary_keys=('os','kernel','gpu','vram','gtt','vulkan','helper','emulator','game','gamescope')
            groups=[([r for r in entries if r['key'] in primary_keys],None),([r for r in entries if r['key'] not in primary_keys],tr('Hardware e informações adicionais','Hardware and additional information'))]
            for group,heading in groups:
                if heading: label(content,heading,12,TEXT,BG,True).pack(fill='x',pady=(18,10))
                group.sort(key=lambda r: {'warn':0,'ok':1,'info':2}.get(r['status'],2))
                grid=frame(content); grid.pack(fill='x')
                cols=3 if main.winfo_width()>980 else 2
                for i in range(cols): grid.columnconfigure(i,weight=1,uniform='requirements')
                for i,r in enumerate(group):
                    key=r['key']; status=r['status']
                    bg={'warn':'#342125','ok':'#1c2928','info':PANEL}.get(status,PANEL)
                    color={'warn':'#ff969a','ok':GREEN,'info':MUTED}.get(status,MUTED)
                    outer,tile=surface(grid,bg=bg,radius=14)
                    outer.grid(row=i//cols,column=i%cols,sticky='nsew',padx=5,pady=5)
                    name=tr(*names.get(key,('Diretório do jogo','Game directory') if key=='game' else ('Gamescope','Gamescope') if key=='gamescope' else ('Control Center','Control Center') if key=='control_center' else ('Red Beard Setup Tool','Red Beard Setup Tool') if key=='redbeard' else (key,key)))
                    label(tile,name,10,TEXT,bg,True).pack(fill='x',pady=(7,4))
                    label(tile,{'warn':tr('Pendente','Pending'),'ok':tr('Pronto','Ready'),'info':tr('Informativo','Info')}[status],9,color,bg).pack(fill='x')
                    value=str(r['value']).replace('\n',' ')
                    if key=='vulkan': value=tr('RADV detectado','RADV detected') if status=='ok' else tr('Verifique o driver ou ferramenta Vulkan','Check driver or Vulkan tool')
                    label(tile,value[:110]+('…' if len(value)>110 else ''),9,MUTED,bg,wraplength=210,justify='left').pack(fill='x',pady=(6,8))
                    target={'vram':tr('Referência: 512 MiB','Reference: 512 MiB'),'gtt':tr('Referência: 14 GiB','Reference: 14 GiB'),'cpu_cores':tr('Referência opcional: 8','Optional reference: 8'),'cpu_threads':tr('Referência opcional: 16','Optional reference: 16'),'gpu_cu':tr('Referência opcional: 40','Optional reference: 40')}.get(key)
                    if target: label(tile,target,9,MUTED,bg).pack(fill='x',pady=(0,6))
                    if status=='warn':
                        automatic=(key in ('game','emulator') or (key=='gamescope' and package_action(d['os'],key)) or (key=='vulkan' and not shutil.which('vulkaninfo') and package_action(d['os'],key)))
                        button(tile,tr('Corrigir','Fix') if automatic else tr('Revisar correção','Review fix'),lambda k=key:fix(k),bg='#583036').pack(anchor='w',pady=(0,6))
                    else: frame(tile,bg,height=34).pack(fill='x',pady=(0,6))
        elif p=='hardware':
            section('Topologia e memória','Topology and memory')
            show_rows([r for r in rows if r['key'] in ('gpu','gpu_cu','cpu_cores','cpu_threads','vram','gtt','control_center','redbeard')])
            message(tr('Contagens desconhecidas não comprovam bloqueio. Nenhum desbloqueio é executado automaticamente.','Unknown counts do not establish a lock. No hardware unlock is executed automatically.'))
        elif p=='emulator':
            section('Componentes detectados','Detected components')
            show_rows([r for r in rows if r['key'] in ('emulator','helper')])
            message(tr('Compatibilidade do jogo não confirmada.','Game compatibility is not established.'))
        elif p=='files':
            section('Localização do emulador','Emulator location')
            ep_shell,ep=surface(content); ep_shell.pack(fill='x',pady=5)
            holder,entry=field(ep,emu_path); holder.pack(fill='x',padx=4,pady=12)
            eb=frame(ep,PANEL); eb.pack(fill='x',padx=14,pady=(0,14))
            button(eb,tr('Executável / AppImage','Executable / AppImage'),lambda:pick_emulator(),True).pack(side='left',padx=(0,6))
            button(eb,tr('Escolher pasta','Browse folder'),lambda:pick_emulator(True)).pack(side='left',padx=6)
            button(eb,tr('Salvar','Save'),lambda:(sync_emulator(),save(),render())).pack(side='left',padx=6)
            exe=emulator_path(emu_path.get())
            if not exe: row(tr('Executável do emulador','Emulator executable'),'warn',tr('Selecione um executável local válido','Select a valid local executable'),lambda:pick_emulator(),tr('Corrigir','Fix'))
            else: label(content,tr('Executável encontrado e disponível.','Executable found and available.'),9,GREEN).pack(fill='x',pady=(3,8))
            section('Gamescope · perfil de janela','Gamescope · window profile')
            row('Gamescope','ok' if shutil.which('gamescope') else 'warn',shutil.which('gamescope') or tr('Não encontrado','Not found'),install_gamescope if not shutil.which('gamescope') else None,tr('Corrigir','Fix'))
            gb_shell,gb=surface(content); gb_shell.pack(fill='x',pady=5)
            for text,var in [(tr('Usar Gamescope','Use Gamescope'),gs),(tr('Tela cheia','Fullscreen'),fullscreen)]:
                tk.Checkbutton(gb,text=text,variable=var,bg=PANEL,fg=TEXT,selectcolor=BG,activebackground=PANEL,activeforeground=TEXT).pack(anchor='w',padx=12,pady=4)
            fields=frame(gb,PANEL); fields.pack(fill='x',padx=12,pady=8)
            label(fields,tr('Resolução','Resolution'),10,bg=PANEL).pack(side='left',padx=(0,6))
            ttk.Combobox(fields,style='Beach.TCombobox',textvariable=resolution,values=('1280x720','1600x900','1920x1080','2560x1440','3840x2160'),state='readonly',width=13).pack(side='left')
            label(fields,'Hz',10,bg=PANEL).pack(side='left',padx=8)
            ttk.Combobox(fields,style='Beach.TCombobox',textvariable=hz,values=('30','40','45','60','90','120','144'),state='readonly',width=6).pack(side='left')
            button(gb,tr('Salvar perfil','Save profile'),save_launch,True).pack(anchor='w',padx=12,pady=8)
            button(gb,tr('Criar atalho do emulador','Create emulator shortcut'),create_shortcut).pack(anchor='w',padx=12,pady=(0,12))
            section('Localização do jogo','Game location')
            file_shell,box=surface(content); file_shell.pack(fill='x',pady=5)
            holder,ent=field(box,path); holder.pack(fill='x',padx=4,pady=12)
            ent.bind('<Return>',lambda e:check_path())
            buttons=frame(box,PANEL); buttons.pack(fill='x',padx=14,pady=(0,14))
            button(buttons,tr('Escolher pasta','Browse folder'),lambda:pick(True),True).pack(side='left',padx=(0,6))
            button(buttons,tr('Escolher arquivo','Browse file'),lambda:pick(False)).pack(side='left',padx=6)
            button(buttons,tr('Verificar','Check'),check_path).pack(side='left',padx=6)
            row(kind_name(g['kind']),g['status'],g.get('path','')+'  '+tr('Formato identificado; conteúdo não validado.','Format identified; contents not verified.') if g['kind'] in ('zar','pkg') else g.get('path','')+'  '+g['value'])
            for item in g['candidates']: row(kind_name(item['kind']),item['status'],item['path'],lambda p=item['path']:choose(p))
        elif p=='diag':
            section('Registros do sistema','System logs')
            message(tr('Leia o registro do kernel sem modificar o sistema. A saída fica no terminal recolhível.','Read the kernel log without changing the system. Output is in the collapsible operation log.'))
            def load():
                if not expanded: toggle()
                worker('logs',lambda:run(['journalctl','-k','-b','--no-pager','-n','300'])[1])
            button(content,tr('Carregar log do kernel','Load kernel log'),load,True).pack(anchor='w',pady=8)
        else:
            section('Idioma da interface','Interface language')
            button(content,tr('Mudar para inglês','Switch to Portuguese'),change_lang,True).pack(anchor='w')
            message(tr('Idioma e caminho ficam salvos localmente. Nenhuma atualização geral do sistema é iniciada pelo painel.','Language and path are stored locally. The dashboard does not start a full system upgrade.'))
    sync_emulator(); root.after(100,poll); render(); start_scan(); root.mainloop()
if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--scan',action='store_true'); parser.add_argument('--open-emulator',action='store_true'); a=parser.parse_args()
    if a.scan: print(json.dumps(scan(),indent=2))
    elif a.open_emulator: open_emulator()
    else: desktop()
