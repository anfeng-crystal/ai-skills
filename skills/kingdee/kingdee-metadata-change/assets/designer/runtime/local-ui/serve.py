#!/usr/bin/env python3
"""Serve only this designer and the installed public runtime on a loopback socket."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, unquote
from secrets import token_urlsafe, compare_digest
import argparse, json, mimetypes, os, shutil, subprocess, tempfile, threading, webbrowser

HERE=Path(__file__).resolve().parent
D=HERE.parent
SITE=D.parent if D.name=='runtime' else D.parents[1]/'designer'
COSMIC=Path(os.environ.get('KINGDEE_DESIGNER_HOME') or os.environ.get('COSMIC_HOME') or Path.home()/'utils/cosmic_zhgd').expanduser().resolve()
PUBLIC=COSMIC/'static-file-service/public'
KEY=token_urlsafe(28)
EXTRA={'js','css','theme','thirdjs','img','designer-base','form-designer','kd-libs','rule-designer','entity-designer'}
WIDGETS={'native-designer6','native-rule-designer6'}
SUFFIXES={'.js','.css','.json','.svg','.png','.jpg','.jpeg','.gif','.woff','.woff2','.ttf','.eot','.ico','.webp'}
class Native:
 def __init__(self,folder):
  self.folder=D/folder
  self.worker=None
  self.lock=threading.Lock()
  self.classes=None
 def start(self):
  # Build outside the plugin. Host-managed installs may be read-only.
  lib=COSMIC/'mservice-cosmic/lib'
  jdk=os.environ.get('JAVA_HOME')
  suffix='.exe' if os.name=='nt' else ''
  def tool(name):
   if jdk:return str(Path(jdk)/'bin'/(name+suffix))
   found=shutil.which(name)
   if found and Path(found).parent.name=='shims' and shutil.which('mise'):
    result=subprocess.run(['mise','which',name],capture_output=True,text=True,timeout=10)
    if not result.returncode and Path(result.stdout.strip()).is_file():return result.stdout.strip()
   return found or name
  main='NativePreview' if self is PREVIEW else 'NativeRules'
  self.classes=tempfile.TemporaryDirectory(prefix='cosmic-designer-')
  cp=os.pathsep.join([self.classes.name,*(str(lib/p/'*') for p in ('bos','lib','trd'))])
  sources=sorted(p.name for p in self.folder.glob('*.java'))
  subprocess.run([tool('javac'),'-proc:none','-encoding','UTF-8','-cp',cp,'-d',self.classes.name,*sources],
                 cwd=self.folder,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45)
  # Give the worker only the runtime paths, not the parent's credentials.
  env={k:os.environ[k] for k in ('SystemRoot','WINDIR','TEMP','TMP','LANG') if k in os.environ}
  cmd=[tool('java'),'-cp',cp,'-Xms32m','-Xmx256m','-Dfile.encoding=UTF-8','-Djava.awt.headless=true',
       '-Dorg.slf4j.simpleLogger.defaultLogLevel=error','-DappName=offline','-DclusterName=offline',
       '-Dlogfactory.className=LocalLog','-Dsdk.lib='+str(lib),'-Djava.security.manager',
       '-Djava.security.policy=='+(self.folder/'local.policy').as_uri(),main]
  return subprocess.Popen(cmd,cwd=self.classes.name,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
 def close(self):
  try:self.stop_worker()
  finally:
   if self.classes:
    self.classes.cleanup()
    self.classes=None
 def stop_worker(self):
  w,self.worker=self.worker,None
  if w is None:return
  try:w.stdin.close()
  except BrokenPipeError:pass
  try:w.wait(timeout=1.5)
  except subprocess.TimeoutExpired:
   w.terminate()
   try:w.wait(timeout=2)
   except subprocess.TimeoutExpired:w.kill();w.wait()
  w.stdout.close()
 def invoke(self,request):
  with self.lock:
   try:
    if not self.worker or self.worker.poll() is not None:
     self.close()
     self.worker=self.start()
    w=self.worker
    payload=json.dumps(request,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()+b'\n'
    if len(payload)>524288:raise ValueError()
    # Windows selectors do not support anonymous pipes. Killing a stalled child
    # releases both a blocked writer and a blocked reader on all three platforms.
    watchdog=threading.Timer(25,w.kill)
    watchdog.start()
    try:
     w.stdin.write(payload)
     w.stdin.flush()
     result=w.stdout.readline(2097153)
     if len(result)>2097152 or not result.endswith(b'\n'):raise ValueError()
    finally:
     watchdog.cancel()
     watchdog.join()
    answer=json.loads(result)
    if not isinstance(answer,dict):raise ValueError()
    return answer
   except Exception:
    self.close()
    return {'ok':False,'message':'原厂 JVM 未返回可用结果，请检查本机 JDK 与苍穹运行包。'}
NATIVE=Native('native-rules-pack6')
PREVIEW=Native('native-preview-pack6')
def valid_preview(req):
 if not isinstance(req,dict) or set(req)!={'id','root'} or not isinstance(req['id'],int):return False
 queue=[(req['root'],1)]
 count=0
 while queue:
  node,depth=queue.pop()
  count+=1
  if depth>64 or count>3000 or not isinstance(node,dict):return False
  if set(node)-{'id','key','name','tag','props','field','style','children','actions'}:return False
  if any(not isinstance(node.get(k),str) or len(node[k])>150 for k in ('id','key','tag')):return False
  if not isinstance(node.get('name',''),str) or len(node.get('name',''))>1024:return False
  props=node.get('props',{})
  if not isinstance(props,dict) or len(props)>180:return False
  if any(not k.isascii() or not k.isidentifier() or len(k)>128 or not isinstance(v,(str,int,float,bool)) or len(str(v))>1024 for k,v in props.items()):return False
  style=node.get('style',{})
  if not isinstance(style,dict) or set(style)-{'Margin','Padding','Border'}:return False
  for sides in style.values():
   if not isinstance(sides,dict) or set(sides)-{'Top','Right','Bottom','Left'}:return False
   if any(not isinstance(v,str) or len(v)>80 for v in sides.values()):return False
  for key in ('children','actions'):
   kids=node.get(key,[])
   if not isinstance(kids,list):return False
   queue.extend((n,depth+1) for n in kids)
  if 'field' in node:queue.append((node['field'],depth+1))
 return True
def validate(x):
 if not isinstance(x,dict) or not isinstance(x.get('rules'),list) or not isinstance(x.get('values'),dict):return False
 if x.get('event') not in ('Initialized','ItemAdded','FieldChanged','ItemReset','Reset','SelectRowChanged'):return False
 refs=x.get('references',{})
 if not isinstance(refs,dict) or len(refs)>512:return False
 for key,ref in refs.items():
  if not key.isascii() or not key.isidentifier() or len(key)>80:return False
  if ref is not None:
   if not isinstance(ref,dict) or set(ref)!={'id'}:return False
   if not str(ref['id']).isdigit() or len(str(ref['id']))>18:return False
 parent=x.get('parent')
 if parent is not None:
  if not isinstance(parent,dict) or set(parent)-{'level','number','longnumber','name','fullname'}:return False
  if any(v is not None and (not isinstance(v,(str,int)) or len(str(v))>256) for v in parent.values()):return False
 if len(x['rules'])>220 or len(x['values'])>1000:return False
 if any(not isinstance(v,(str,int,float,bool,type(None))) or len(str(v))>16000 or len(k)>128 for k,v in x['values'].items()):return False
 for r in x['rules']:
  if not isinstance(r,dict) or r.get('tag') not in ('BizRule','FormRule','ClientRule'):return False
  for b in ('trueActions','falseActions'):
   if not isinstance(r.get(b,[]),list) or len(r.get(b,[]))>120:return False
 return True
def asset(path):
 parts=path.lstrip('/').split('/')
 if any(not t or t.startswith('.') or '\\' in t or '\0' in t for t in parts):return
 if path=='/public/theme/kdicon.woff':return PUBLIC/'designer-base/fonts/749eaac4bd8c1b4ed315.woff'
 if path=='/public/lang/zh_CN.json':return PUBLIC/'lang/zh_CN.json'
 if path in ('/images/pc/emotion/bbmbqst.png','/images/mobile/emotion/zanwushuju_280_160.png'):return PUBLIC.parent/path.lstrip('/')
 if parts[0]=='public' and len(parts)>2 and parts[1] in EXTRA:root=PUBLIC/parts[1];parts=parts[2:]
 elif parts[0] in WIDGETS and len(parts)==2 and parts[1].startswith('native-'):root=D/parts[0];parts=parts[1:]
 else:return
 f=root.joinpath(*parts)
 if f.suffix.lower() in SUFFIXES and f.resolve()==f and f.is_file():return f

# Several JS chunks and fonts are requested together when the designer and preview open.
class LocalServer(ThreadingHTTPServer):
 request_queue_size=64

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def send(self,status,data,kind='application/json; charset=utf-8'):
  try:
   self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
   self.send_header('Cache-Control','no-store' if 'html' in kind or 'json' in kind else 'private, max-age=900')
   self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','SAMEORIGIN')
   self.send_header('Cross-Origin-Resource-Policy','same-origin');self.send_header('Referrer-Policy','no-referrer')
   self.end_headers();self.wfile.write(data)
  except (BrokenPipeError,ConnectionResetError):pass
 def allowed(self):
  return self.headers.get('Host')==self.server.address and self.headers.get('Sec-Fetch-Site') in (None,'none','same-origin')
 def do_GET(self):
  if not self.allowed():return self.send(403,b'{}')
  path=unquote(urlsplit(self.path).path)
  if path in ('/stage-bridge.js','/designer-page.js','/designer-actions.js'):return self.send(200,(HERE/path[1:]).read_bytes(),'application/javascript; charset=utf-8')
  if path in ('/stage-pc.html','/stage-mobile.html','/designer-page.html'):
   mobile=path=='/stage-mobile.html'
   files=['mobile_base.css','mobile-app.ff6521af.css','pretreatment-mobile.js','mobile-app.4864da79.js'] if mobile else ['web_base.css','web-app.556b280d.css','pretreatment.js','web-app.3163e105.js']
   html=(HERE/'stage-frame.html').read_text()
   if path=='/designer-page.html':
    html=html.replace('<script src="/stage-bridge.js">','<script src="/designer-actions.js"></script><script src="/designer-page.js"></script><script src="/stage-bridge.js">')
   for name,f in zip(['base.css','app.css','start.js','app.js'],files):html=html.replace('PLATFORM-'+name,f)
   return self.send(200,html.encode(),'text/html; charset=utf-8')
  if path=='/native.html':return self.send(200,(HERE/'native.html').read_bytes(),'text/html; charset=utf-8')
  if path in ('/','/index.html'):
   html=(SITE/'index.html').read_text(encoding='utf-8')
   html=html.replace("connect-src 'none'","connect-src 'self'").replace("object-src 'none'", "object-src 'none'; frame-src 'self'").replace(' file:',' '+"'self'")
   html=html.replace('<!--host-->','<meta name="local-runtime" content="'+KEY+'">')
   return self.send(200,html.encode(),'text/html; charset=utf-8')
  f=asset(path)
  if not f:return self.send(404,b'{}')
  return self.send(200,f.read_bytes(),mimetypes.guess_type(str(f))[0]or'application/octet-stream')
 def do_POST(self):
  if not self.allowed() or self.headers.get('Origin')!='http://'+self.server.address or not compare_digest(self.headers.get('X-Local-Session',''),KEY):return self.send(403,b'{}')
  if self.path not in ('/rules','/preview') or self.headers.get_content_type()!='application/json':return self.send(404,b'{}')
  try:
   size=int(self.headers.get('Content-Length','0'))
   if size<=0 or size>524288:raise ValueError()
   self.connection.settimeout(30)
   req=json.loads(self.rfile.read(size))
   worker,check=(PREVIEW,valid_preview) if self.path=='/preview' else (NATIVE,validate)
   if not check(req):raise ValueError()
  except (ValueError,RecursionError,TypeError,TimeoutError):return self.send(400,b'{}')
  self.send(200,json.dumps(worker.invoke(req),ensure_ascii=False).encode())
def main():
 p=argparse.ArgumentParser();p.add_argument('--no-open',action='store_true');args=p.parse_args()
 os.umask(0o077)
 if not (PUBLIC/'kd-libs/kdLibsRemoteEntry.js').is_file():raise SystemExit('找不到苍穹静态资源。请将 KINGDEE_DESIGNER_HOME 指向包含 static-file-service 和 mservice-cosmic 的安装根目录。')
 with LocalServer(('127.0.0.1',0),Handler) as server:
  server.address='%s:%d'%server.server_address
  link='http://'+server.address+'/'
  print(link,flush=True)
  if not args.no_open:
   print('本机苍穹设计器已启动。关闭此窗口或按 Control+C 结束服务。',flush=True)
   # A sandbox may allow the server but deny application registration.
   # Keep the printed local URL usable even if the desktop opener fails.
   opened=False
   if os.environ.get('CODEX_SANDBOX')!='seatbelt':
    try:opened=webbrowser.open(link)
    except (OSError,webbrowser.Error):pass
   if not opened:print('请使用已有浏览器打开上面的本机地址。',flush=True)
  try:server.serve_forever()
  except KeyboardInterrupt:pass
  finally:
   for worker in (NATIVE,PREVIEW):
    with worker.lock:worker.close()
if __name__=='__main__':main()
