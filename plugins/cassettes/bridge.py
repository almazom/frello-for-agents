"""Loopback panel for a single-user Mac."""
import atexit
import http.client
import json
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess as sp
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

base = Path(__file__).resolve().parent
config = json.loads((Path.home()/'.config/frello/t3.json').read_text())
os.environ['PATH'] = str(Path.home()/'.local/bin')+':'+str(Path.home()/'.local/share/mise/installs/direnv/latest') + ':/opt/homebrew/bin:/usr/sbin:/usr/bin:/bin:' + os.environ.get('PATH','')
origin = 'http://127.0.0.1:%s' % config['port']
lock = threading.Lock()
proc = None
tokens = {}


def stop():
    global proc
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(3)
        except sp.TimeoutExpired:
            proc.kill()
    proc = None


atexit.register(stop)


def forward():
    global proc, port
    if proc is None or proc.poll() is not None:
        proc = sp.Popen(config['forward'], cwd=Path(config['cwd']).expanduser(),
                        stdout=sp.PIPE, text=True)
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout, selectors.EVENT_READ)
            if not sel.select(15):
                stop()
                raise TimeoutError()
            match = re.match(r'Forwarding from 127\.0\.0\.1:(\d+)', proc.stdout.readline())
            if not match:
                stop()
                raise ConnectionError()
            port = int(match[1])
            threading.Thread(target=drain,
                             args=(proc.stdout,),daemon=True).start()
    return port


def drain(stream):
    for _ in stream:
        pass


def rpc(role, msg):
    with lock:
        if role not in tokens:
            tokens[role] = sp.check_output(['pass','show',config['prefix']+'/'+role],
                                           text=True, timeout=20).splitlines()[0]
        conn = http.client.HTTPConnection('127.0.0.1',forward(),timeout=15)
        try:
            conn.request('POST','/mcp',json.dumps(msg),{
                'Authorization':'Bearer '+tokens[role], 'Content-Type':'application/json',
                'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-06-18'})
            res = conn.getresponse()
            if res.status == 202:
                return None
            if res.status != 200:
                tokens.pop(role,None)
                raise ConnectionError()
            return json.load(res)
        except Exception:
            stop()
            raise
        finally:
            conn.close()


def call(name,args):
    result = rpc('owner-write' if name == 'decide' else 'owner-read',
                 dict(jsonrpc='2.0',id=1,method='tools/call',
                      params=dict(name='cassette_'+name,arguments=args)))
    if 'error' in result or result['result'].get('isError'):
        raise ValueError('conflict')
    return result['result']['structuredContent']


def api(req):
    if req['op']=='list':
        args = {'limit':100}
        items = []
        while True:
            page = call('list',args)
            items.extend(page['items'])
            if not page.get('next'):
                return {'items':items,'project':config['project']}
            args['after'] = page['next']
    if req['op']=='get':
        return call('get',{'id':req['id']})
    if req['op']=='decide':
        return call('decide',{k:req[k] for k in ('id','revision','choice','reply') if k in req})
    raise ValueError()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,status,data,mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get('Host')!=origin[7:]:
            return self.send(403,b'{}')
        files={'/':('index.html','text/html'),'/app.js':('app.js','text/javascript')}
        if self.path=='/health':
            return self.send(200,b'{"service":"frello-panel"}')
        if self.path not in files:
            return self.send(404,b'{}')
        name,mime=files[self.path]
        self.send(200,(base/name).read_bytes(),mime)

    def do_POST(self):
        if (self.path!='/api' or self.headers.get('Host')!=origin[7:] or
            self.headers.get('Origin')!=origin or self.headers.get('X-Frello')!='panel' or
            self.headers.get_content_type()!='application/json' or
            self.headers.get('Sec-Fetch-Site')!='same-origin'):
            return self.send(403,b'{}')
        try:
            size=int(self.headers['Content-Length'])
            if not 0<size<=24576:
                return self.send(413,b'{}')
            # Only a client process of the local desktop user may use the owner view.
            peer = '127.0.0.1:%s->%s' % (self.client_address[1],origin[7:])
            sockets=sp.run(['/usr/sbin/lsof','-nP','-a','-u',str(os.getuid()),
                            '-iTCP:'+str(config['port']),'-Fn'],capture_output=True,text=True,timeout=4)
            if 'n'+peer not in sockets.stdout.splitlines():
                return self.send(403,b'{}')
            result = api(json.loads(self.rfile.read(size)))
        except (ValueError,TypeError,KeyError):
            return self.send(409,b'{}')
        except Exception:
            return self.send(503,b'{}')
        self.send(200,json.dumps(result).encode())


def main():
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
    if sys.argv[1:]==['panel']:
        try:
            server=ThreadingHTTPServer(('127.0.0.1',config['port']),Handler)
        except OSError:
            conn=http.client.HTTPConnection('127.0.0.1',config['port'],timeout=2)
            conn.request('GET','/health')
            if json.load(conn.getresponse()).get('service')=='frello-panel':
                return
            raise
        print(origin,flush=True)
        with server:
            server.serve_forever()
    else:
        sys.exit('Use panel')


if __name__=='__main__':
    main()
