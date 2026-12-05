from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
import argparse,json,secrets
from engine import Store,route,canon
p=argparse.ArgumentParser();p.add_argument('--db',default='sessions-v03.sqlite');p.add_argument('--port',type=int,default=8765);a=p.parse_args();store=Store(a.db);token=secrets.token_urlsafe(32)
class Handler(BaseHTTPRequestHandler):
 def send(self,status,body,typ='application/json'):
  b=body.encode();self.send_response(status);self.send_header('Content-Type',typ+'; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(b)
 def do_GET(self):
  if self.headers.get('Host')!=f'127.0.0.1:{a.port}':self.send(403,'{}');return
  if self.path=='/':self.send(200,Path(__file__).with_name('index.html').read_text().replace('__TOKEN__',token),'text/html')
  elif self.path=='/renderer.bundle.js':
   f=Path(__file__).with_name('renderer.bundle.js')
   if f.is_file():self.send(200,f.read_text(),'application/javascript')
   else:self.send(503,'throw new Error("RENDERER_BUILD_REQUIRED")','application/javascript')
  else:self.send(404,'{}')
 def do_POST(self):
  try:
   if self.headers.get('Host')!=f'127.0.0.1:{a.port}' or self.headers.get('X-Local-Token')!=token: self.send(403,'{"error":"DENIED"}');return
   n=int(self.headers.get('Content-Length',0));
   if not 0<n<=20000:raise ValueError('BODY_SIZE')
   d=json.loads(self.rfile.read(n));op=self.path
   if op=='/new':out=store.read(store.create())
   elif op=='/read':out=store.read(d['session'])
   elif op=='/command':out=store.apply(d['session'],d['command'])
   elif op=='/mock':
    if d['command']['op']!='interpret':raise ValueError('MOCK_SCOPE')
    out=store.apply(d['session'],d['command'],'mock_ai')
   elif op=='/route':out=route(d['text'])
   else:raise ValueError('UNKNOWN_PATH')
   self.send(200,canon(out))
  except (ValueError,KeyError,TypeError,AssertionError,IndexError) as e:self.send(400,canon({'error':str(e)}))
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',a.port),Handler).serve_forever()
