#!/usr/bin/env python3
import argparse, json, os, platform, shutil, subprocess, pathlib, re, tempfile, sys, shlex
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

VERSION='1.6.0-alpha'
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
        g=inspect(current) if gta_candidate(current) or s.get('manual_game_confirmed')==current and current else file_result('warn','none','selection_required')
        if g['status']=='warn':
            found,incomplete=suggested_local_files()
            if found:
                g=file_result('info','multiple',tr(str(len(found))+' candidato(s) localizado(s); selecione na opção de arquivos',str(len(found))+' candidate(s) found; select in the files menu'))
            elif incomplete:
                g=file_result('warn','unknown',tr('Busca incompleta; confira permissões ou selecione a pasta','Incomplete search; check permissions or select folder'))
            else:
                g=file_result('warn','unknown',tr('Nenhum formato reconhecido em Downloads','No recognized format in Downloads'))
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
        def describe(item):
            return tr(*{'extracted':('PASTA EXTRAÍDA','EXTRACTED FOLDER'),'extracted_candidate':('PASTA — NÃO VALIDADA','FOLDER — UNVERIFIED'),'pkg':('PKG','PKG'),'zar':('ZAR','ZAR')}.get(item['kind'],(item['kind'],item['kind'])))
        def select(item,manual=False):
            try: verified=classify_local(P(item['path']))
            except OSError: verified=None
            if not verified:
                print(tr('O caminho não está mais disponível. Atualize a busca.','The path is no longer available. Refresh the search.')); return False
            if not gta_candidate(verified['path']) and not manual:
                print(tr('O caminho não corresponde ao filtro GTA VI.','Path does not match GTA VI filter.')); return False
            if not gta_candidate(verified['path']) and s.get('manual_game_confirmed')!=verified['path']:
                if not confirm(tr('Nome não relacionado a GTA VI. Confirmar seleção manual?','Name does not match GTA VI. Confirm manual selection?')): return False
            previous=dict(s)
            s.update(path=verified['path'],game_kind=verified['kind'],manual_game_confirmed=verified['path'] if not gta_candidate(verified['path']) else '')
            if not save():
                s.clear(); s.update(previous); return False
            print(paint(tr('Selecionado: ','Selected: ')+describe(verified),32))
            print(verified['path'])
            print(tr('Formato identificado, compatibilidade não comprovada.','Format identified, compatibility not established.'))
            return True
        roots=download_roots()
        while True:
            print('\n'+tr('SELECIONAR ARQUIVOS LOCAIS','SELECT LOCAL FILES'))
            print(tr('Atual: ','Current: ')+(current or tr('Nenhum','None')))
            print(tr('Procurando em Downloads e subpastas…','Searching Downloads and subdirectories…'))
            found,limited=suggested_local_files()
            try: saved=classify_local(P(current)) if current and (gta_candidate(current) or s.get('manual_game_confirmed')==current) else None
            except OSError: saved=None
            if saved and not any(item['path']==saved['path'] for item in found):
                found.insert(0,saved)
            if limited:
                print(tr('Busca parcial; use M para indicar outra pasta.','Partial search; use M to specify another folder.'))
            if not found:
                print(tr('Nenhum candidato reconhecido.','No recognized candidates.'))
            for i,item in enumerate(found,1):
                marker=' '+tr('(atual)','(current)') if item['path']==current else ''
                print(paint(' ['+str(i)+'] ',36)+describe(item)+marker)
                print('     '+item['path'])
            if saved: print(' [0] '+tr('Manter seleção atual','Keep current selection'))
            print(' [M] '+tr('Informar arquivo ou pasta manualmente','Enter a file or directory manually'))
            print(' [R] '+tr('Atualizar busca','Refresh search'))
            print(' [V] '+tr('Voltar sem alterar','Back without changes'))
            choice=input(tr('Escolha o número ou opção: ','Choose a number or option: ')).strip().lower()
            if choice=='v': return bool(saved)
            if choice=='r': continue
            if choice=='0' and saved: return select(saved,manual=s.get('manual_game_confirmed')==saved['path'])
            if choice.isdigit() and 1<=int(choice)<=len(found):
                item=found[int(choice)-1]
                return select(item,manual=s.get('manual_game_confirmed')==item['path'])
            if choice=='m':
                raw=input(tr('Caminho local: ','Local path: ')).strip()
                if not raw: continue
                result=inspect(raw)
                if result['kind']=='multiple':
                    for i,item in enumerate(result['candidates'],1):
                        print(' ['+str(i)+'] '+describe(item)+'  '+item['path'])
                    n=input(tr('Número ou Enter para voltar: ','Number or Enter to go back: ')).strip()
                    if not n.isdigit() or not 1<=int(n)<=len(result['candidates']): continue
                    result=result['candidates'][int(n)-1]
                if result['status']=='warn':
                    print(tr('Caminho não reconhecido: ','Unrecognized path: ')+result['value']); continue
                return select(result,manual=True)
            print(tr('Opção inválida.','Invalid option.'))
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
    if run_all: return all_setup()
    while True:
        heading(tr('Preparação de software e arquivos locais','Software and local file preparation'))
        info=read('/etc/os-release')
        ver=next((line.split('=',1)[1].strip('"') for line in info.splitlines() if line.startswith('PRETTY_NAME=')),distro())
        print(tr('Sistema: ','System: ')+ver+' | '+platform.release())
        print('\n'+paint(tr('CONFIGURAÇÃO','SETUP'),36))
        actions={'1':(tr('Iniciar configuração guiada','Start guided setup'),guided),'2':(tr('Verificar requisitos','Check requirements'),lambda:show(check())),'3':(tr('Resolver dependências pendentes','Repair missing dependencies'),repairs),'4':(tr('Configurar executável local','Configure local executable'),set_emulator),'5':(tr('Selecionar ou trocar arquivos locais','Select or change local files'),set_game),'6':(tr('Configurar Gamescope','Configure Gamescope'),set_gamescope),'7':(tr('Criar atalho do emulador','Create emulator shortcut'),shortcut)}
        print(paint(' [A] ',96)+tr('Executar tudo — instalar dependências e configurar','Run all — install dependencies and configure'))
        for k,(text,fn) in actions.items(): print(paint(' ['+k+'] ',36)+text)
        print('\n'+paint(tr('FERRAMENTAS','TOOLS'),36))
        print(' [D] '+tr('Diagnóstico detalhado','Detailed diagnostics'))
        print(' [L] '+tr('Alterar idioma','Change language'))
        print(' [Q] '+tr('Sair','Quit'))
        choice=input('\n'+tr('Opção: ','Choice: ')).strip().lower()
        if choice=='q': return
        if choice=='l': s['lang']='en' if s['lang']=='pt' else 'pt'; save(); continue
        try:
            if choice=='a': all_setup()
            elif choice=='d': show(check(),advanced=True)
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
