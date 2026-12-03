#!/usr/bin/env python3
import argparse, json, os, platform, shutil, subprocess, pathlib, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from secrets import token_urlsafe
P=pathlib.Path
ROOT=P(__file__).resolve().parent
TOKEN=token_urlsafe(32)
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
class Handler(BaseHTTPRequestHandler):
    def send(self,data,kind='application/json',status=200):
        body=data if isinstance(data,bytes) else json.dumps(data).encode()
        self.send_response(status); self.send_header('Content-Type',kind); self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.headers.get('Host')!='127.0.0.1:8765': return self.send({},status=403)
        path=urlsplit(self.path).path
        if path=='/': return self.send((ROOT/'index.html').read_bytes().replace(b'__TOKEN__',TOKEN.encode()),'text/html; charset=utf-8')
        if path=='/api/scan': return self.send(scan())
        if path=='/api/logs':
            return self.send({'value':run(['journalctl','-k','-b','--no-pager','-n','300'])[1][-24000:]})
        self.send({},status=404)
    def do_POST(self):
        if self.headers.get('Host')!='127.0.0.1:8765' or self.headers.get('X-Token')!=TOKEN: return self.send({},status=403)
        if self.path!='/api/inspect': return self.send({},status=404)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=8192: raise ValueError()
            return self.send(inspect(json.loads(self.rfile.read(n))['path']))
        except (ValueError,KeyError,TypeError,OSError): return self.send({},status=400)
if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--scan',action='store_true'); a=parser.parse_args()
    if a.scan: print(json.dumps(scan(),indent=2))
    else: ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()
