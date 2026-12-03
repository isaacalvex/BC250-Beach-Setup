#!/usr/bin/env python3
import argparse, json, os, platform, shutil, subprocess, pathlib, re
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
    rc, out = run(['vulkaninfo','--summary'])
    # Vulkan summary does not reliably expose active CU count; use OpenCL only if unambiguous.
    rc, cl = run(['clinfo','--raw'])
    vals=re.findall(r'^\s*\S*\s+CL_DEVICE_MAX_COMPUTE_UNITS\s+(\d+)\s*
    rows=[]
    def add(key,status,value): rows.append(dict(key=key,status=status,value=value))
    osname=distro()
    add('os','ok' if osname!='Unsupported' else 'warn',osname)
    k=platform.release()
    add('kernel','ok' if osname=='CachyOS' and 'bc250' in k else 'info',k)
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
    exe=shutil.which('kytyps5-native')
    images=list((P.home()/'Applications').glob('*Kyty*.AppImage'))
    add('emulator','ok' if exe or images else 'warn',exe or ', '.join(map(str,images)) or 'Not detected')
    hw=topology()
    add('cpu_cores','info',str(hw['cores']) if hw['cores'] is not None else 'Unknown')
    add('cpu_threads','info',str(hw['threads']) if hw['threads'] is not None else 'Unknown')
    add('gpu_cu','ok' if hw['cu']==40 else 'info',str(hw['cu']) if hw['cu'] is not None else 'Unknown')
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
,cl,re.M) if rc==0 else []
    # Do not attribute a generic OpenCL device to the BC250 without positive identification.
    cu=int(vals[0]) if len(vals)==1 and 'AMD' in cl and re.search(r'cyan.skillfish|bc.?250',cl,re.I) else None
    return {'cores':len(physical) or None,'threads':logical or None,'cu':cu}
def scan():
    rows=[]
    def add(key,status,value): rows.append(dict(key=key,status=status,value=value))
    osname=distro()
    add('os','ok' if osname!='Unsupported' else 'warn',osname)
    k=platform.release()
    add('kernel','ok' if osname=='CachyOS' and 'bc250' in k else 'info',k)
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
    exe=shutil.which('kytyps5-native')
    images=list((P.home()/'Applications').glob('*Kyty*.AppImage'))
    add('emulator','ok' if exe or images else 'warn',exe or ', '.join(map(str,images)) or 'Not detected')
    return {'os':osname,'rows':rows}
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

def desktop():
    import tkinter as tk
    from tkinter import ttk, filedialog
    import threading, queue
    root=tk.Tk()
    root.title('BC250 Beach Setup')
    root.geometry('1080x780')
    root.minsize(780,600)
    bg='#0b1420'; panel='#152636'; fg='#e6eef5'; accent='#38d9cb'
    root.configure(bg=bg)
    s=ttk.Style(root); s.theme_use('clam')
    s.configure('.',background=panel,foreground=fg)
    s.configure('TButton',padding=7,background=panel,foreground=fg)
    s.map('TButton',background=[('active','#234354')])
    s.configure('TEntry',fieldbackground=bg,foreground=fg)
    s.configure('Treeview',background=panel,fieldbackground=panel,foreground=fg,rowheight=29)
    s.configure('Treeview.Heading',background='#234354',foreground=fg)
    s.map('Treeview',background=[('selected','#34556a')])
    s.configure('TNotebook',background=bg); s.configure('TNotebook.Tab',padding=(12,8))
    s.map('TNotebook.Tab',background=[('selected','#234354')])
    lang=tk.StringVar(value='pt')
    config=P(os.environ.get('XDG_CONFIG_HOME',str(P.home()/'.config')))/'bc250-beach-setup'/'settings.json'
    try: saved=json.loads(config.read_text())
    except (OSError,ValueError): saved={}
    if saved.get('lang') in ('pt','en'): lang.set(saved['lang'])
    path=tk.StringVar(value=str(saved.get('path','')))
    def tr(pt,en): return pt if lang.get()=='pt' else en
    def save():
        try:
            config.parent.mkdir(parents=True,exist_ok=True)
            config.write_text(json.dumps({'lang':lang.get(),'path':path.get()}))
        except OSError: pass
    header=ttk.Frame(root,padding=12); header.pack(fill='x')
    ttk.Label(header,text='BC250 BEACH SETUP',font=('TkDefaultFont',20,'bold'),foreground=accent).pack(side='left')
    chooser=ttk.Combobox(header,textvariable=lang,values=('pt','en'),state='readonly',width=6); chooser.pack(side='right')
    cards=ttk.Frame(root,padding=10); cards.pack(fill='x')
    card_vars=[tk.StringVar(value='—') for _ in range(4)]
    card_titles=[]
    for i,v in enumerate(card_vars):
        frame=ttk.Frame(cards,padding=8); frame.grid(row=0,column=i,sticky='nsew',padx=4); cards.columnconfigure(i,weight=1)
        title=ttk.Label(frame); title.pack(anchor='w'); card_titles.append(title)
        ttk.Label(frame,textvariable=v,font=('TkDefaultFont',15,'bold'),foreground=accent).pack(anchor='w')
    tabs=ttk.Notebook(root); tabs.pack(fill='both',expand=True,padx=12,pady=8)
    pages=[ttk.Frame(tabs,padding=10) for _ in range(6)]
    for p in pages: tabs.add(p,text='')
    setup,hardware,emu,files,diag,settings=pages
    toolbar=ttk.Frame(setup); toolbar.pack(fill='x')
    summary=tk.StringVar(value='—'); ttk.Label(toolbar,textvariable=summary).pack(side='left')
    refresh=ttk.Button(toolbar); refresh.pack(side='right')
    def tree(parent):
        holder=ttk.Frame(parent); holder.pack(fill='both',expand=True,pady=6)
        w=ttk.Treeview(holder,columns=('item','status','value'),show='headings')
        bar=ttk.Scrollbar(holder,orient='vertical',command=w.yview); w.configure(yscrollcommand=bar.set)
        bar.pack(side='right',fill='y'); w.pack(side='left',fill='both',expand=True)
        for col,width in [('item',210),('status',100),('value',540)]: w.column(col,width=width,anchor='w')
        for key,color in [('ok','#4ade80'),('warn','#fbbf24'),('info','#a7b7c7')]: w.tag_configure(key,foreground=color)
        return w
    checks=tree(setup); hw_tree=tree(hardware); emu_tree=tree(emu)
    game_button=ttk.Button(setup,command=lambda:tabs.select(files)); game_button.pack(anchor='w')
    hw_note=ttk.Label(hardware,wraplength=720); hw_note.pack(anchor='w')
    emu_note=ttk.Label(emu,wraplength=720); emu_note.pack(anchor='w')
    ttk.Entry(files,textvariable=path).pack(fill='x',pady=8)
    buttons=ttk.Frame(files); buttons.pack(fill='x')
    result=tk.StringVar(value='—'); ttk.Label(files,textvariable=result,wraplength=740).pack(anchor='w',pady=8)
    candidates=tk.Listbox(files,bg=bg,fg=fg,height=7); candidates.pack(fill='x')
    matches=[]
    state={'data':None,'game':None}
    def inspect_game():
        r=inspect(path.get()); state['game']=r; save()
        labels={'extracted':tr('Jogo extraído','Extracted game'),'zar':'ZAR','pkg':'PKG','multiple':tr('Vários itens','Multiple items'),'none':tr('Não configurado','Not configured'),'unknown':tr('Desconhecido','Unknown')}
        result.set(labels.get(r['kind'],r['kind'])+' — '+r.get('path','')+' | '+r['value'])
        matches[:]=r['candidates']; candidates.delete(0,'end')
        for item in matches: candidates.insert('end',item['kind'].upper()+' — '+item['path'])
        render()
    def pick(folder):
        p=filedialog.askdirectory() if folder else filedialog.askopenfilename(filetypes=[('PKG / ZAR',('*.pkg','*.zar','*.PKG','*.ZAR')),('All files','*')])
        if p: path.set(p); inspect_game()
    def use_candidate():
        selected=candidates.curselection()
        if selected: path.set(matches[selected[0]]['path']); inspect_game()
    folder_btn=ttk.Button(buttons,command=lambda:pick(True)); folder_btn.pack(side='left')
    file_btn=ttk.Button(buttons,command=lambda:pick(False)); file_btn.pack(side='left')
    check_btn=ttk.Button(buttons,command=inspect_game); check_btn.pack(side='left')
    choose_btn=ttk.Button(files,command=use_candidate); choose_btn.pack(anchor='w')
    candidates.bind('<Double-1>',lambda e:use_candidate())
    diag_note=ttk.Label(diag,wraplength=740); diag_note.pack(anchor='w')
    log_btn=ttk.Button(diag); log_btn.pack(anchor='w',pady=8)
    settings_note=ttk.Label(settings,wraplength=740); settings_note.pack(anchor='w')
    log_frame=ttk.Frame(root,padding=6)
    log_text=tk.Text(log_frame,height=9,bg=bg,fg=fg,wrap='word'); log_text.pack(fill='both',expand=True)
    log_text.configure(state='disabled')
    expanded=False
    def toggle():
        nonlocal expanded
        expanded=not expanded
        if expanded: log_frame.pack(fill='x',padx=12,pady=4)
        else: log_frame.pack_forget()
        toggle_btn.configure(text=('▾ ' if expanded else '▸ ')+tr('Terminal de operações','Operation log'))
    toggle_btn=ttk.Button(root,command=toggle); toggle_btn.pack(fill='x',padx=12,pady=4)
    def log(value):
        log_text.configure(state='normal'); log_text.insert('end',value+'\n'); log_text.see('end'); log_text.configure(state='disabled')
    jobs=queue.Queue()
    def worker(kind,fn):
        def work():
            try: jobs.put((kind,fn()))
            except Exception as e: jobs.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def start_scan():
        refresh.configure(state='disabled'); log(tr('Analisando sistema…','Scanning system…')); worker('scan',scan)
    def poll():
        try:
            while True:
                kind,data=jobs.get_nowait()
                if kind=='scan': state['data']=data; refresh.configure(state='normal'); log(json.dumps(data,ensure_ascii=False,indent=2)); render()
                elif kind=='logs': log(data); 
                else: log(data); refresh.configure(state='normal')
        except queue.Empty: pass
        root.after(100,poll)
    def render():
        for i,(pt,en) in enumerate([('Sistema','System'),('Hardware','Hardware'),('GPU / CUs','GPU / CUs'),('CPU / Threads','CPU / Threads')]): card_titles[i].configure(text=tr(pt,en))
        for i,(pt,en) in enumerate([('Preparação','Setup'),('Hardware','Hardware'),('Emulador','Emulator'),('Arquivos','Files'),('Diagnóstico','Diagnostics'),('Ajustes','Settings')]): tabs.tab(i,text=tr(pt,en))
        for w in (checks,hw_tree,emu_tree):
            for k,pt,en in [('item','Item','Item'),('status','Status','Status'),('value','Valor','Value')]: w.heading(k,text=tr(pt,en))
            w.delete(*w.get_children())
        refresh.configure(text=tr('Analisar sistema','Scan system'))
        game_button.configure(text=tr('Configurar diretório do jogo','Configure game directory'))
        folder_btn.configure(text=tr('Escolher pasta','Browse folder')); file_btn.configure(text=tr('Escolher arquivo','Browse file')); check_btn.configure(text=tr('Verificar','Check')); choose_btn.configure(text=tr('Usar selecionado','Use selected'))
        log_btn.configure(text=tr('Ler log do kernel','Read kernel log'))
        toggle_btn.configure(text=('▾ ' if expanded else '▸ ')+tr('Terminal de operações','Operation log'))
        hw_note.configure(text=tr('Desbloqueios são opcionais. Contagens desconhecidas não comprovam bloqueio. Nenhum script de desbloqueio é executado automaticamente.','Unlocks are optional. Unknown counts do not establish a lock. No unlock script is automatically executed.'))
        diag_note.configure(text=tr('Os resultados aparecem no terminal recolhível abaixo.','Results appear in the collapsible operation log below.'))
        settings_note.configure(text=tr('Idioma e caminho são salvos localmente.','Language and path are stored locally.'))
        d=state['data']
        if not d: return
        h=d['hardware']; card_vars[0].set(d['os']); card_vars[1].set(next((r['value'] for r in d['rows'] if r['key']=='gpu'),'Unknown'))
        card_vars[2].set(str(h['cu'])+' / 40' if h['cu'] is not None else tr('Não verificado','Unknown'))
        card_vars[3].set(str(h['cores'] or '?')+' / '+str(h['threads'] or '?'))
        emu_note.configure(text=tr('Caminho CachyOS: pacman / MastaG.','CachyOS path: pacman / MastaG.') if d['os']=='CachyOS' else tr('Caminho Bazzite: AppImage / Decky.','Bazzite path: AppImage / Decky.') if d['os']=='Bazzite' else tr('Sistema não suportado.','Unsupported system.'))
        labels={'os':tr('Sistema operacional','Operating system'),'cpu_cores':tr('Núcleos físicos (opcional)','Physical cores (optional)'),'cpu_threads':'Threads','gpu_cu':tr('CUs ativos (opcional)','Active CUs (optional)')}
        for r in d['rows']:
            vals=(labels.get(r['key'],r['key']),r['status'].upper(),r['value'].replace('\n',' | '))
            checks.insert('', 'end',values=vals,tags=(r['status'],))
            if r['key'] in ('gpu','gpu_cu','cpu_cores','cpu_threads','vram','gtt'): hw_tree.insert('','end',values=vals,tags=(r['status'],))
            if r['key'] in ('emulator','helper'): emu_tree.insert('','end',values=vals,tags=(r['status'],))
        g=state['game'] or {'kind':'none','status':'warn','path':''}
        checks.insert('','end',values=(tr('Diretório do jogo','Game directory'),g['status'].upper(),g['kind']+' '+g.get('path','')),tags=(g['status'],))
        summary.set(tr('Verificações positivas: ','Positive checks: ')+str(sum(r['status']=='ok' for r in d['rows']))+' / '+str(len(d['rows'])))
    refresh.configure(command=start_scan)
    log_btn.configure(command=lambda:worker('logs',lambda:run(['journalctl','-k','-b','--no-pager','-n','300'])[1]))
    chooser.bind('<<ComboboxSelected>>',lambda e:(save(),inspect_game(),render()))
    root.after(100,poll); inspect_game(); render(); start_scan(); root.mainloop()
if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--scan',action='store_true'); a=parser.parse_args()
    if a.scan: print(json.dumps(scan(),indent=2))
    else: desktop()
