"""One immutable snapshot, one disposable directory per test, no client secrets."""
import difflib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer

PREFIX = 'plugins/cassettes/'
SOURCE = {PREFIX+p.name:p.read_text() for p in Path('/source').glob('*.py')}
BASE = os.environ['BASE']
assert re.fullmatch('[a-f0-9]{40}',BASE)

def trial(files):
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as logs:
        for path, content in files.items():
            (Path(work)/Path(path).name).write_text(content)
        try:
            proc = subprocess.run([sys.executable,'-IB','/opt/check.py'],cwd=work,
                env={'TMPDIR':work,'HOME':work,'LC_ALL':'C.UTF-8'},timeout=8,
                stdin=subprocess.DEVNULL,stdout=logs,stderr=logs)
        except subprocess.TimeoutExpired:
            return False, 'timeout'
        logs.seek(0)
        output = logs.read(131072).decode(errors='replace')[-6000:].replace(work,'<work>')
        return proc.returncode==0 and '\nOK' in output, output

def run(req):
    if req['base']!=BASE:
        raise ValueError('base')
    paths=req['paths']
    if not paths or any(p not in SOURCE for p in paths):
        raise ValueError('paths')
    files=SOURCE.copy()
    for edit in req['edits']:
        p, old, new=edit['file'],edit['before'],edit['after']
        if p not in paths or not old or files[p].count(old)!=1 or not isinstance(new,str):
            raise ValueError('Each before must match exactly once in an allowed file')
        files[p]=files[p].replace(old,new,1)
    if any(not files[p].endswith('\n') or '\x00' in files[p] for p in paths):
        raise ValueError('Check final newline and NUL')
    diff=''.join(''.join(difflib.unified_diff(SOURCE[p].splitlines(True), files[p].splitlines(True),
        'a/'+p,'b/'+p)) for p in sorted(set(paths)))
    if not diff or len(diff.encode())>16000:
        raise ValueError('Expected a non-empty patch up to 16 KB')
    # First run unmodified tests against changed production code.
    locked={p:(v if Path(p).name.startswith('test_') else files[p]) for p,v in SOURCE.items()}
    ok,original=trial(locked)
    passed,output=trial(files)
    return dict(ok=ok and passed,original=original,output=output,patch=diff,base=BASE)

class Handler(BaseHTTPRequestHandler):
    def send(self,data):
        body=json.dumps(data).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path=='/snapshot':
            self.send(dict(base=BASE,files=SOURCE))
        else:
            self.send_error(404)
    def do_POST(self):
        size=int(self.headers.get('Content-Length','0'))
        if self.path!='/test' or not 0<size<=96000:
            return self.send_error(400)
        try:
            self.send(run(json.loads(self.rfile.read(size))))
        except (ValueError,TypeError,KeyError,AttributeError):
            self.send(dict(ok=False,output='Invalid edit. Use exact unique before, valid path and final newline.'))
    def log_message(self,*args):
        pass

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:
        ok,log=trial(SOURCE)
        assert ok, log
        ok,log=trial({'test_deny.py':'''import unittest, socket, os
class Deny(unittest.TestCase):
 def test_deny(self):
  with self.assertRaises(PermissionError): socket.socket()
  with self.assertRaises(PermissionError): os.fork()
'''})
        assert ok,log
        try:
            run(dict(base=BASE,paths=['../private.py'],edits=[]))
        except ValueError:
            pass
        else:
            raise AssertionError('unsafe path accepted')
        print('Baseline, path restrictions and syscall filters passed')
    else:
        HTTPServer(('0.0.0.0',8090),Handler).serve_forever()
