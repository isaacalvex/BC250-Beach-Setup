#!/usr/bin/env python3
import argparse, json, os, platform, shutil, subprocess, pathlib, re, tempfile, sys, shlex, urllib.request, urllib.error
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
    return {'os':osname,'rows':rows,'hardware':{}}
def file_result(status, kind, value, p=None, candidates=None):
    return {'status':status,'kind':kind,'value':value,'path':str(p) if p else '', 'candidates':candidates or []}

def classify_local(p):
    if p.is_dir():
        # Case-insensitive names; incomplete structures are candidates, not validated games.
        names={x.name.casefold():x for x in p.iterdir()}
        boot=names.get('eboot.bin')
        if boot and boot.is_file():
            sce=names.get('sce_sys')
            if sce and sce.is_dir():
                metadata={x.name.casefold() for x in sce.iterdir() if x.is_file()}
                if metadata.intersection({'param.json','param.sfo'}):
                    return file_result('ok','extracted','structure_present',p)
            return file_result('info','extracted_candidate','metadata_not_confirmed',p)
    if p.is_file() and p.suffix.lower() in ('.zar','.pkg'):
        return file_result('info',p.suffix.lower()[1:],'archive_present',p)
    return None

def search_local(roots, max_matches=100, accept=None):
    # Traverse every accessible nested directory; never follow directory symlinks.
    matches={}; incomplete=False
    def add(item):
        if item and (accept is None or accept(item['path'])):
            matches[item['path']]=item
    def on_error(exc):
        nonlocal incomplete
        incomplete=True
    for root in roots:
        if root.is_symlink(): continue
        if root.is_file():
            found=classify_local(root)
            add(found)
            continue
        if not root.is_dir(): continue
        for folder, dirs, files in os.walk(root,followlinks=False,onerror=on_error):
            p=P(folder)
            dirs[:]=sorted((d for d in dirs if not (p/d).is_symlink()),key=str.casefold)
            try:
                # Only inspect directory structure when a candidate boot file exists.
                if any(n.casefold()=='eboot.bin' for n in files):
                    found=classify_local(p)
                    add(found)
                for filename in sorted(files,key=str.casefold):
                    q=p/filename
                    if q.suffix.lower() in ('.pkg','.zar') and not q.is_symlink() and q.is_file():
                        add(file_result('info',q.suffix.lower()[1:],'archive_present',q))
            except OSError:
                incomplete=True
            if len(matches)>=max_matches:
                return list(matches.values())[:max_matches],True
    return list(matches.values()),incomplete

def inspect(path):
    if not isinstance(path,str) or not path.strip(): return file_result('warn','none','no_path')
    try:
        p=P(path.strip()).expanduser().resolve()
        direct=classify_local(p)
        if direct: return direct
        if p.is_dir():
            matches,limited=search_local([p])
            if len(matches)==1 and not limited: return matches[0]
            if matches: return file_result('warn','multiple','search_limited' if limited else 'choose_candidate',p,matches)
            return file_result('warn','unknown','search_limited' if limited else 'missing_structure',p)
        return file_result('warn','unknown','missing_path',p)
    except (OSError,ValueError,RuntimeError):
        return file_result('warn','unknown','unreadable')

def download_roots():
    rc,value=run(['xdg-user-dir','DOWNLOAD'])
    path=P(value) if rc==0 and value else None
    roots=[]
    for p in (path,P.home()/'Downloads',P.home()/'downloads'):
        if p and p.is_absolute() and p.is_dir() and p.resolve()!=P.home().resolve() and p.resolve() not in roots:
            roots.append(p.resolve())
    return roots

def gta_candidate(path):
    # Name-based discovery only; the title of an archive is not verified.
    for part in P(path).parts:
        normalized=re.sub(r'[^a-z0-9]','',part.casefold())
        if re.match(r'^(?:gta|grandtheftauto)(?:6(?![0-9])|vi(?!ce|i|v))',normalized):
            return True
    return False

def suggested_local_files(downloads=None):
    roots=[P(downloads)] if downloads is not None else download_roots()
    matches,incomplete=search_local(roots,accept=gta_candidate)
    matches.sort(key=lambda item:(item['kind']!='extracted',item['path'].casefold()))
    return matches,incomplete

def graphical_picker(folder, directory=True, title='Select local path'):
    """Return (selected/cancelled/unavailable, path), without invoking a shell."""
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        return 'unavailable',''
    desktop=(os.environ.get('XDG_CURRENT_DESKTOP','')+' '+os.environ.get('DESKTOP_SESSION','')).casefold()
    kde='kde' in desktop or 'plasma' in desktop
    gnome=any(x in desktop for x in ('gnome','gtk','xfce','cinnamon','mate'))
    tools=('zenity','kdialog') if gnome and not kde else ('kdialog','zenity')
    for tool in tools:
        exe=shutil.which(tool)
        if not exe: continue
        if tool=='kdialog':
            args=[exe,'--title',title,'--getexistingdirectory' if directory else '--getopenfilename',str(folder)]
            if not directory: args.append('*.pkg *.PKG *.zar *.ZAR')
        else:
            args=[exe,'--file-selection','--title='+title,'--filename='+str(folder).rstrip('/')+'/']
            if directory: args.append('--directory')
            else: args.append('--file-filter=PKG / ZAR | *.pkg *.PKG *.zar *.ZAR')
        try:
            result=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,check=False)
        except OSError:
            continue
        path=result.stdout.rstrip('\r\n')
        if result.returncode==0 and path: return 'selected',path
        if result.returncode==1 and not result.stderr.strip(): return 'cancelled',''
        if result.returncode==1:
            # Desktop toolkits may emit warnings even when the user cancels.
            # Do not open another dialog automatically after a cancellation.
            return 'cancelled',''
    return 'unavailable',''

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

VERSION='1.9.0-alpha'
CFG=P(os.environ.get('XDG_CONFIG_HOME',str(P.home()/'.config')))/'bc250-beach-setup'/'settings.json'
def load_settings():
    try:
        data=json.loads(CFG.read_text())
        if isinstance(data,dict): return data
    except (OSError,ValueError): pass
    return {}
def store_settings(data):
    CFG.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.settings-',dir=CFG.parent)
    try:
        with os.fdopen(fd,'w') as stream: json.dump(data,stream,ensure_ascii=False,indent=2)
        os.replace(tmp,CFG)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def terminal_package(osname, key, which=shutil.which):
    pkg={'vulkan':'vulkan-tools','gamescope':'gamescope'}.get(key)
    if not pkg or not which('sudo'): return None
    if osname=='CachyOS' and which('pacman'):
        return [which('sudo'),which('pacman'),'-S','--needed',pkg]
    if osname=='Bazzite' and which('rpm-ostree'):
        return [which('sudo'),which('rpm-ostree'),'install','--idempotent',pkg]
    return None
MASTAG_KERNELS=('linux-cachyos-bc250','linux-cachyos-rc-bc250','linux-cachyos-bore-bc250')
MASTAG_EMULATOR='kytyps5-native-git'
def release_metadata(repo, tag='repo'):
    allowed={'MastaG/linux-cachyos-bc250','MastaG/bc250-emulators','superkeka/KytyPS5-Native'}
    if repo not in allowed or tag not in ('repo','latest'): raise ValueError('Unsupported release source')
    suffix='latest' if tag=='latest' else 'tags/repo'
    url='https://api.github.com/repos/'+repo+'/releases/'+suffix
    req=urllib.request.Request(url,headers={'Accept':'application/vnd.github+json','User-Agent':'BC250-Beach-Setup'})
    try:
        with urllib.request.urlopen(req,timeout=10) as response:
            raw=response.read(4*1024*1024+1)
        if len(raw)>4*1024*1024: return None,'response_too_large'
        data=json.loads(raw)
        if not isinstance(data,dict) or data.get('draft') or data.get('prerelease'): return None,'unverified_release'
        return data,''
    except (OSError,ValueError,urllib.error.URLError) as e:
        return None,str(e)

def package_release_version(data,package):
    if not isinstance(data,dict): return ''
    pattern=re.compile(r'^'+re.escape(package)+r'-(.+)-x86_64\.pkg\.tar\.(?:zst|xz|gz)$')
    versions=[]
    for asset in data.get('assets',[]):
        if not isinstance(asset,dict): continue
        match=pattern.fullmatch(str(asset.get('name','')))
        if match: versions.append(match.group(1))
    if not versions: return ''
    best=versions[0]
    for candidate in versions[1:]:
        rc,out=run(['vercmp',candidate,best])
        if rc!=0 or out not in ('-1','0','1'): return ''
        if out=='1': best=candidate
    return best

def pacman_installed(package):
    rc,out=run(['pacman','-Q',package])
    parts=out.split()
    return parts[1] if rc==0 and len(parts)==2 and parts[0]==package else ''

def pacman_owner(path):
    if not path: return ''
    rc,out=run(['pacman','-Qoq','--',str(path)])
    return out.strip() if rc==0 and len(out.split())==1 else ''

def configured_source(repo, expected):
    rc,out=run(['pacman-conf','--repo',repo,'Server'])
    return rc==0 and any(line.strip().rstrip('/')==expected for line in out.splitlines())

def version_relation(installed,available):
    if not installed: return 'not_installed'
    if not available: return 'unknown'
    rc,out=run(['vercmp',installed,available])
    if rc!=0: return 'unknown'
    return {'-1':'update','0':'current','1':'newer'}.get(out,'unknown')

def update_report(executable=''):
    report={'os':distro(),'running_kernel':platform.release(),'emulator_path':executable,'packages':[],'notes':[]}
    if report['os']=='CachyOS':
        for repo,section,pkgs in [('MastaG/linux-cachyos-bc250','bc250-cachyos',MASTAG_KERNELS),('MastaG/bc250-emulators','bc250-emulators',(MASTAG_EMULATOR,))]:
            data,error=release_metadata(repo)
            source=configured_source(section,'https://github.com/'+repo+'/releases/download/repo')
            for package in pkgs:
                installed=pacman_installed(package)
                if package in MASTAG_KERNELS[1:] and not installed: continue
                available=package_release_version(data,package)
                report['packages'].append({'package':package,'installed':installed,'available':available,'status':version_relation(installed,available),'source_configured':source,'error':error})
        report['emulator_owner']=pacman_owner(executable)
        # Presence of a package and configured server does not authenticate historical provenance.
        report['running_kernel_owner']=pacman_owner(P('/usr/lib/modules')/platform.release()/'vmlinuz')
    elif report['os']=='Bazzite':
        rc,out=run(['rpm-ostree','status','--json'])
        try:
            deployments=json.loads(out).get('deployments',[]) if rc==0 else []
            report['deployment']=next((d.get('version') or d.get('checksum') for d in deployments if d.get('booted')),'')
        except (ValueError,TypeError,AttributeError): report['deployment']=''
        data,error=release_metadata('superkeka/KytyPS5-Native','latest')
        report['upstream_release']=str(data.get('tag_name','')) if data else ''
        report['upstream_error']=error
        report['notes'].append('MastaG Pacman packages are not native Bazzite packages.')
    return report

def terminal(run_all=False):
    s=load_settings()
    if s.get('lang') not in ('pt','en'): s['lang']='pt'
    color=sys.stdout.isatty() and os.environ.get('TERM') not in ('dumb',None) and 'NO_COLOR' not in os.environ
    def tr(pt,en): return pt if s['lang']=='pt' else en
    def paint(t,n): return '\033['+str(n)+'m'+str(t)+'\033[0m' if color else str(t)
    def pause(): input('\n'+tr('Enter para voltar...','Press Enter to return...'))
    def save():
        try: store_settings(s); return True
        except OSError as e: print(paint(tr('Não foi possível salvar: ','Could not save: ')+str(e),31)); return False
    def confirm(msg): return input(msg+' [s/y/N] ').strip().lower() in ('s','sim','y','yes')
    def heading(title):
        if color: print('\033[2J\033[H',end='')
        width=min(76,max(40,shutil.get_terminal_size((76,24)).columns))
        print(paint('═'*width,36))
        print(paint(' BC250 BEACH SETUP  ·  '+VERSION,96))
        print(' '+title)
        print(paint('═'*width,36))
    def local_exe():
        found=emulator_path(str(s.get('emulator','')))
        if found and not s.get('emulator'):
            s['emulator']=found; save()
        return found
    def check():
        d=scan()
        exe=local_exe()
        for row in d['rows']:
            if row['key']=='emulator': row.update(status='ok' if exe else 'warn',value=exe or 'Not detected')
        current=str(s.get('path',''))
        try: g=classify_local(P(current)) if current else None
        except OSError: g=None
        if not g: g=file_result('warn','none',tr('Selecione os arquivos na opção 5','Select files in option 5'))
        d['rows'].append({'key':'game','status':g['status'],'value':g.get('path') or g['value']})
        gs=shutil.which('gamescope')
        d['rows'].append({'key':'gamescope','status':'ok' if gs else 'warn' if s.get('gamescope') else 'info','value':gs or 'Not installed'})
        return d
    names={'os':('Sistema','System'),'kernel':('Kernel','Kernel'),'gpu':('GPU AMD','AMD GPU'),'vram':('VRAM','VRAM'),'gtt':('GTT','GTT'),'vulkan':('Vulkan','Vulkan'),'helper':('Serviço auxiliar','Helper service'),'emulator':('Emulador','Emulator'),'game':('Arquivos locais','Local files'),'gamescope':('Gamescope','Gamescope')}
    def name(k): return tr(*names.get(k,(k,k)))
    def show(d, advanced=False):
        for r in d['rows']:
            if not advanced and r['key'] not in names: continue
            status=r['status']; v=str(r['value']).replace('\n',' ')
            if r['key']=='vulkan': v=tr('RADV detectado','RADV detected') if status=='ok' else tr('Ferramenta ou driver indisponível','Tool or driver unavailable')
            tag= {'ok':paint('[ OK ]',32),'warn':paint('[ !  ]',31),'info':paint('[ -- ]',33)}.get(status,'[ -- ]')
            print(tag+' '+name(r['key'])+': '+v[:160])
    def install_component(key,osname):
        cmd=terminal_package(osname,key)
        if not cmd:
            print(tr('Gerenciador de pacotes ou sudo indisponível.','Package manager or sudo unavailable.')); return False
        if key=='vulkan' and shutil.which('vulkaninfo'):
            print(tr('A ferramenta existe; o driver precisa de diagnóstico.','Tool exists; driver needs diagnosis.')); return False
        print('\n'+shlex.join(cmd))
        if not confirm(tr('Autorizar instalação deste pacote?','Authorize this package installation?')): return False
        try:
            rc=subprocess.run(cmd,check=False).returncode
        except OSError as e: print(str(e)); return False
        if rc:
            print(paint(tr('Falha ou cancelamento. Nenhuma atualização geral será tentada.','Failed or cancelled. No full upgrade will be attempted.'),31)); return False
        if osname=='Bazzite':
            print(tr('Verifique o deployment. Pode ser necessário reiniciar e executar novamente.','Check the deployment. A reboot and rerun may be required.'))
        return bool(shutil.which('vulkaninfo' if key=='vulkan' else 'gamescope'))
    def set_emulator():
        found=local_exe()
        print(tr('Executável atual: ','Current executable: ')+(found or tr('Não localizado','Not found')))
        raw=input(tr('Caminho do executável local ou pasta (Enter mantém): ','Local executable or directory (Enter keeps): ')).strip()
        if not raw: return bool(found)
        exe=emulator_path(raw)
        if not exe:
            print(tr('Não foi encontrado um executável válido e único. Selecione o arquivo diretamente.','No unique valid executable found. Select the file directly.')); return False
        s['emulator']=exe; return save()
    def set_game():
        current=str(s.get('path',''))
        roots=download_roots()
        folder=roots[0] if roots else P.home()
        try:
            saved=classify_local(P(current)) if current else None
        except OSError: saved=None
        if saved:
            try: folder=P(current).parent.resolve()
            except OSError: pass
        page=0
        def select(p):
            try: item=classify_local(p.resolve())
            except (OSError,RuntimeError): item=None
            if not item:
                print(tr('Selecione um PKG, ZAR ou uma pasta com estrutura reconhecida.','Select a PKG, ZAR or folder with recognized structure.')); return False
            print(tr('Selecionar: ','Select: ')+item['path']+' ['+item['kind']+']')
            if not confirm(tr('Confirmar este caminho local?','Confirm this local path?')): return False
            previous=dict(s)
            s.update(path=item['path'],game_kind=item['kind'],manual_game_confirmed=item['path'])
            if not save():
                s.clear(); s.update(previous); return False
            print(paint(tr('Localização salva.','Location saved.'),32))
            print(tr('Formato identificado; compatibilidade não comprovada.','Format identified; compatibility not established.'))
            return True
        # Prefer the desktop's native chooser; keep the existing terminal
        # browser available for headless sessions and users who prefer it.
        graphical=bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')) and any(shutil.which(t) for t in ('kdialog','zenity'))
        while graphical:
            print('\n'+paint(tr('SELECIONAR ARQUIVOS LOCAIS','SELECT LOCAL FILES'),96))
            print(tr('Atual: ','Current: ')+(current or tr('Nenhuma seleção','No selection')))
            print(' [1] '+tr('Abrir janela para selecionar pasta','Open folder chooser'))
            print(' [2] '+tr('Abrir janela para selecionar arquivo PKG ou ZAR','Open PKG or ZAR file chooser'))
            print(' [T] '+tr('Navegar pelo terminal','Browse in terminal'))
            if saved: print(' [0] '+tr('Manter seleção salva','Keep saved selection'))
            print(' [V] '+tr('Voltar ao menu','Back to menu'))
            choice=input(tr('Opção [1]: ','Choice [1]: ')).strip().lower() or '1'
            if choice=='v': return bool(saved)
            if choice=='0' and saved: return True
            if choice=='t': break
            if choice not in ('1','2'):
                print(tr('Opção inválida.','Invalid option.')); continue
            status,path=graphical_picker(folder,choice=='1',tr('Selecionar pasta local','Select local folder') if choice=='1' else tr('Selecionar arquivo local','Select local file'))
            if status=='unavailable':
                print(tr('Seletor gráfico indisponível. Usando navegador do terminal.','Graphical chooser unavailable. Using terminal browser.')); break
            if status=='cancelled':
                print(tr('Seleção cancelada; caminho anterior preservado.','Selection cancelled; previous path preserved.')); continue
            p=P(path).expanduser()
            try:
                folder=p if p.is_dir() else p.parent
                if select(p): return True
            except (OSError,RuntimeError) as e: print(str(e))
        while True:
            print('\n'+paint(tr('NAVEGAR POR PASTAS','BROWSE FOLDERS'),96))
            print(tr('Pasta: ','Folder: ')+str(folder))
            if current: print(tr('Seleção salva: ','Saved selection: ')+current)
            try:
                dirs=[]; files=[]
                for p in folder.iterdir():
                    if p.is_dir(): dirs.append(p)
                    elif p.is_file() and p.suffix.lower() in ('.pkg','.zar'): files.append(p)
                entries=sorted(dirs,key=lambda p:p.name.casefold())+sorted(files,key=lambda p:p.name.casefold())
                here=classify_local(folder)
            except (OSError,RuntimeError) as e:
                print(tr('Não foi possível ler esta pasta: ','Cannot read this folder: ')+str(e))
                folder=folder.parent if folder.parent!=folder else P.home()
                page=0; continue
            per=20; last=max(0,(len(entries)-1)//per); page=min(page,last)
            shown=entries[page*per:(page+1)*per]
            if not shown: print(tr('Nenhuma subpasta ou arquivo compatível visível.','No visible subfolders or compatible files.'))
            for i,p in enumerate(shown,1):
                tag='DIR' if p in dirs else p.suffix[1:].upper()
                print(paint(' ['+str(i)+'] ',36)+'['+tag+'] '+p.name)
            print(tr('Página ','Page ')+str(page+1)+'/'+str(last+1))
            print(' [S] '+tr('Selecionar pasta atual','Select current folder')+(' ✓' if here else ''))
            print(' [..] '+tr('Voltar uma pasta','Parent directory'))
            print(' [D] Downloads   [H] '+tr('Pasta pessoal','Home'))
            if page<last: print(' [N] '+tr('Próxima página','Next page'))
            if page>0: print(' [P] '+tr('Página anterior','Previous page'))
            if saved: print(' [0] '+tr('Manter seleção salva','Keep saved selection'))
            print(' [M] '+tr('Digitar caminho','Enter path')+'   [V] '+tr('Voltar ao menu','Back to menu'))
            choice=input(tr('Opção: ','Choice: ')).strip().lower()
            if choice=='v': return bool(saved)
            if choice=='0' and saved: return True
            if choice=='..': folder=folder.parent; page=0; continue
            if choice=='d': folder=roots[0] if roots else P.home(); page=0; continue
            if choice=='h': folder=P.home(); page=0; continue
            if choice=='n' and page<last: page+=1; continue
            if choice=='p' and page>0: page-=1; continue
            if choice=='s':
                if select(folder): return True
                continue
            if choice=='m':
                raw=input(tr('Caminho: ','Path: ')).strip()
                if not raw: continue
                p=P(raw).expanduser()
            elif choice.isdigit() and 1<=int(choice)<=len(shown):
                p=shown[int(choice)-1]
            else:
                print(tr('Opção inválida.','Invalid option.')); continue
            try:
                if p.is_dir(): folder=p.resolve(); page=0
                elif select(p): return True
            except (OSError,RuntimeError) as e: print(str(e))
    def set_gamescope(enabled=None):
        print(tr('Gamescope é opcional.','Gamescope is optional.'))
        if enabled is None: enabled=confirm(tr('Ativar Gamescope?','Enable Gamescope?'))
        if not enabled:
            s['gamescope']=False; return save()
        if not shutil.which('gamescope') and not install_component('gamescope',distro()): return False
        default_res=str(s.get('resolution','1920x1080')); default_hz=str(s.get('refresh','60'))
        res=input(tr('Resolução','Resolution')+' ['+default_res+']: ').strip() or default_res
        hz=input(tr('Frequência','Refresh')+' ['+default_hz+']: ').strip() or default_hz
        full=confirm(tr('Tela cheia?','Fullscreen?'))
        try: gamescope_args(True,res,hz,full)
        except ValueError as e: print(str(e)); return False
        s.update(gamescope=True,resolution=res,refresh=hz,fullscreen=full)
        return save()
    def shortcut():
        if not local_exe():
            print(tr('Configure primeiro o executável local.','Configure the local executable first.')); return False
        try:
            gamescope_args(bool(s.get('gamescope')),str(s.get('resolution','1920x1080')),str(s.get('refresh','60')),bool(s.get('fullscreen')))
            if not save(): return False
            print(tr('Atalho: ','Shortcut: ')+emulator_shortcut(CFG)); return True
        except (OSError,ValueError) as e: print(str(e)); return False
    def preparation():
        d=check(); show(d)
        if d['os']=='Unsupported':
            print(tr('Distribuição não suportada. Nenhuma alteração feita.','Unsupported distribution. No changes made.')); return False
        missing=next((r for r in d['rows'] if r['key']=='vulkan' and r['status']=='warn'),None)
        if missing:
            if not install_component('vulkan',d['os']): return False
        d=check()
        pending=[r for r in d['rows'] if r['key'] in ('os','kernel','gpu','vram','gtt','vulkan') and r['status']=='warn']
        if pending:
            print(paint(tr('Revisão manual necessária antes de continuar:','Manual review required before continuing:'),33))
            for r in pending: print(' - '+name(r['key']))
            print(tr('Kernel, boot e memória não são modificados automaticamente.','Kernel, boot and memory are not modified automatically.'))
            return False
        return True
    def guided():
        phases=[(tr('Preparação do sistema','System preparation'),preparation),(tr('Executável local','Local executable'),set_emulator),(tr('Arquivos locais','Local files'),set_game),(tr('Gamescope opcional','Optional Gamescope'),set_gamescope),(tr('Atalho','Shortcut'),shortcut)]
        for i,(title,fn) in enumerate(phases,1):
            print(paint('\n'+str(i)+'/'+str(len(phases))+'  '+title,96))
            if not fn():
                print(tr('Etapa não concluída. Preferências anteriores preservadas; retome pelo menu.','Step incomplete. Previous preferences preserved; resume from the menu.')); return
        print(tr('Fluxo concluído. Compatibilidade do jogo não foi verificada.','Workflow complete. Game compatibility has not been verified.'))
    def repairs():
        d=check(); show(d)
        if d['os']=='Unsupported': return
        candidates=[r for r in d['rows'] if r['status']=='warn' and r['key'] in ('vulkan','gamescope')]
        for i,r in enumerate(candidates,1):
            print(paint('\n'+str(i)+'/'+str(len(candidates))+' '+name(r['key']),96))
            if not install_component(r['key'],d['os']):
                print(tr('Correção não confirmada. Revise antes de repetir.','Repair not confirmed. Review before retrying.'))
                break
        print('\n'+tr('Estado após a revisão:','Status after review:')); show(check())
    def all_setup():
        heading(tr('Executar tudo','Run all'))
        if os.geteuid()==0 or distro()=='Unsupported' or platform.machine().lower() not in ('x86_64','amd64'):
            print(tr('Use um usuário normal em CachyOS ou Bazzite x86-64. Nenhuma alteração realizada.','Use a normal user on x86-64 CachyOS or Bazzite. No changes made.')); return False
        osname=distro()
        print(tr('Sistema: ','System: ')+osname+' | '+platform.release())
        print(paint('[1/6] '+tr('Verificação inicial','Initial checks'),96))
        d=check(); show(d)
        want_gs=confirm(tr('Incluir Gamescope (opcional) no setup completo?','Include optional Gamescope in full setup?'))
        checks=[('vulkan','vulkaninfo','vulkan-tools')]
        if want_gs: checks.append(('gamescope','gamescope','gamescope'))
        missing=[(key,pkg) for key,exe,pkg in checks if not shutil.which(exe)]
        print(paint('\n[2/6] '+tr('Dependências','Dependencies'),96))
        if missing:
            for key,pkg in missing: print(' + '+pkg)
            first=terminal_package(osname,missing[0][0])
            if not first:
                print(tr('Gerenciador de pacotes ou sudo indisponível.','Package manager or sudo unavailable.')); return False
            cmd=first[:-1]+[pkg for _,pkg in missing]
            print(shlex.join(cmd))
            if not confirm(tr('Instalar todos os pacotes listados, sem atualizar o sistema inteiro?','Install all listed packages without a full system upgrade?')): return False
            try: rc=subprocess.run(cmd,check=False).returncode
            except OSError as exc: print(str(exc)); return False
            if rc:
                print(paint(tr('Instalação falhou ou foi cancelada. Confira a saída acima e execute novamente.','Installation failed or was cancelled. Review output and rerun.'),31)); return False
            absent=[exe for key,exe,pkg in checks if not shutil.which(exe)]
            if absent:
                print(paint(tr('Dependências ainda indisponíveis: ','Dependencies still unavailable: ')+', '.join(absent),33))
                if osname=='Bazzite': print(tr('A implantação pode exigir reinicialização. Depois, execute [A] novamente.','The deployment may require reboot. Then run [A] again.'))
                return False
        else: print(paint(tr('Dependências selecionadas já disponíveis.','Selected dependencies already available.'),32))
        failures=[]
        print(paint('\n[3/6] '+tr('Executável local','Local executable'),96))
        if not local_exe() and not set_emulator(): failures.append(tr('Executável local','Local executable'))
        elif local_exe(): print(local_exe())
        print(paint('\n[4/6] '+tr('Arquivos locais','Local files'),96))
        if not set_game(): failures.append(tr('Arquivos locais','Local files'))
        print(paint('\n[5/6] '+tr('Perfil de execução','Launch profile'),96))
        if want_gs:
            if not set_gamescope(True): failures.append('Gamescope')
        else:
            s['gamescope']=False
            if not save(): failures.append(tr('Preferências','Preferences'))
        print(paint('\n[6/6] '+tr('Atalho e verificação final','Shortcut and final verification'),96))
        if local_exe() and confirm(tr('Criar atalho do executável local?','Create local executable shortcut?')):
            if not shortcut(): failures.append(tr('Atalho','Shortcut'))
        final=check(); show(final)
        for row in final['rows']:
            if row['status']=='warn':
                text=name(row['key'])
                if text not in failures: failures.append(text)
        if failures:
            print(paint(tr('Pendências restantes: ','Remaining checks: ')+', '.join(failures),33))
            print(tr('Revise os itens indicados. Kernel, boot e memória não são modificados automaticamente.','Review listed checks. Kernel, boot and memory are not changed automatically.'))
        else:
            print(paint(tr('Verificações concluídas; compatibilidade não comprovada.','Checks completed; compatibility is not established.'),32))
        return not failures
    def updates():
        heading(tr('Atualizações — Kyty e kernel','Updates — Kyty and kernel'))
        print(tr('Consultando versões nas fontes de referência…','Checking versions from reference sources…'),flush=True)
        report=update_report(local_exe())
        print(tr('Kernel em execução: ','Running kernel: ')+report['running_kernel'])
        print(tr('Executável: ','Executable: ')+(report['emulator_path'] or tr('Não encontrado','Not found')))
        if report['os']=='CachyOS':
            print(tr('Pacote proprietário do executável: ','Executable package owner: ')+(report.get('emulator_owner') or tr('Não identificado','Unknown')))
            print(tr('Pacote proprietário do kernel ativo: ','Active kernel package owner: ')+(report.get('running_kernel_owner') or tr('Não identificado','Unknown')))
            labels={'not_installed':tr('Não instalado','Not installed'),'unknown':tr('Não confirmado','Unconfirmed'),'update':tr('Atualização disponível','Update available'),'current':tr('Atualizado','Current'),'newer':tr('Local mais recente','Local newer')}
            for item in report['packages']:
                print('\n'+item['package']+' — '+labels[item['status']])
                print('  '+tr('Instalada: ','Installed: ')+(item['installed'] or '—')+' | '+tr('Publicada: ','Published: ')+(item['available'] or '—'))
                print('  '+tr('Fonte configurada: ','Source configured: ')+('OK' if item['source_configured'] else tr('Não confirmada','Unconfirmed')))
                if item['error']: print('  '+tr('Consulta falhou: ','Query failed: ')+item['error'])
            print('\n'+tr('Somente consulta. O projeto recomenda atualização coordenada do sistema; não serão feitas atualizações parciais, alterações de confiança ou troca de kernel.','Read-only check. The project recommends a coordinated system upgrade; no partial updates, trust changes or kernel replacement are performed.'))
        elif report['os']=='Bazzite':
            print(tr('Deployment ativo: ','Active deployment: ')+(report.get('deployment') or '—'))
            print(tr('Release do projeto upstream (não equivale ao fork MastaG): ','Upstream release (not equivalent to MastaG fork): ')+(report.get('upstream_release') or '—'))
            if report.get('upstream_error'): print(report['upstream_error'])
            print(tr('Pacotes Pacman do MastaG não são nativos do Bazzite. Use o atualizador da distribuição e o mecanismo oficial do emulador instalado.','MastaG Pacman packages are not native Bazzite packages. Use the distribution updater and the installed emulator official update mechanism.'))
        else: print(tr('Distribuição não suportada.','Unsupported distribution.'))
        print(tr('Nenhum arquivo, pacote ou parâmetro do sistema foi alterado.','No system files, packages or parameters were changed.'))
    if run_all: return all_setup()
    while True:
        heading(tr('Preparação de software e arquivos locais','Software and local file preparation'))
        info=read('/etc/os-release')
        ver=next((line.split('=',1)[1].strip('"') for line in info.splitlines() if line.startswith('PRETTY_NAME=')),distro())
        print(tr('Sistema: ','System: ')+ver+' | '+platform.release())
        print('\n'+paint(tr('CONFIGURAÇÃO','SETUP'),36))
        actions={'1':(tr('Iniciar configuração guiada','Start guided setup'),guided),'2':(tr('Verificar requisitos','Check requirements'),lambda:show(check())),'3':(tr('Resolver dependências pendentes','Repair missing dependencies'),repairs),'4':(tr('Configurar executável local','Configure local executable'),set_emulator),'5':(tr('Navegar e selecionar arquivos locais','Browse and select local files'),set_game),'6':(tr('Configurar Gamescope','Configure Gamescope'),set_gamescope),'7':(tr('Criar atalho do emulador','Create emulator shortcut'),shortcut)}
        print(paint(' [A] ',96)+tr('Executar tudo — instalar dependências e configurar','Run all — install dependencies and configure'))
        for k,(text,fn) in actions.items(): print(paint(' ['+k+'] ',36)+text)
        print('\n'+paint(tr('FERRAMENTAS','TOOLS'),36))
        print(' [D] '+tr('Diagnóstico detalhado','Detailed diagnostics'))
        print(' [U] '+tr('Verificar atualizações do Kyty e kernel','Check Kyty and kernel updates'))
        print(' [L] '+tr('Alterar idioma','Change language'))
        print(' [Q] '+tr('Sair','Quit'))
        choice=input('\n'+tr('Opção: ','Choice: ')).strip().lower()
        if choice=='q': return
        if choice=='l': s['lang']='en' if s['lang']=='pt' else 'pt'; save(); continue
        try:
            if choice=='a': all_setup()
            elif choice=='d': show(check(),advanced=True)
            elif choice=='u': updates()
            elif choice in actions: actions[choice][1]()
            else: print(tr('Opção inválida.','Invalid option.'))
        except (OSError,ValueError,RuntimeError) as e: print(paint(str(e),31))
        pause()
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--scan',action='store_true')
    parser.add_argument('--all',action='store_true',help='Run guided batch setup interactively')
    parser.add_argument('--open-emulator',action='store_true')
    parser.add_argument('--version',action='version',version=VERSION)
    a=parser.parse_args()
    if a.scan: print(json.dumps(scan(),indent=2))
    elif a.open_emulator: open_emulator()
    elif not sys.stdin.isatty(): parser.error('Open the setup in an interactive terminal.')
    else:
        try:
            result=terminal(a.all)
            if a.all and not result: sys.exit(1)
        except (KeyboardInterrupt,EOFError):
            print('\nExit.'); sys.exit(130)
