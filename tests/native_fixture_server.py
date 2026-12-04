"""Local scripted Responses fixture: no external model, auth key or billing."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4


class NativeFixtureServer:
    def __init__(self, outputs, case_ref):
        self.outputs=outputs;self.case_ref=case_ref;self.requests=[]
        owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                self.send_response(404);self.end_headers()
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
                owner.requests.append({'body':body,'authorization_header_present':bool(self.headers.get('Authorization'))})
                encoded=json.dumps(body)
                role=next((r for r in ('A1','A2','A3') if ('Runtime role '+r) in encoded),None)
                if role is None:
                    self.send_response(400);self.end_headers();return
                # First request per evidence role asks the single native dynamic tool.
                previous=sum(1 for r in owner.requests[:-1] if ('Runtime role '+role) in json.dumps(r['body']))
                rid='resp_fixture_'+uuid4().hex
                if role in ('A1','A2') and previous==0:
                    name='get_similarity_bundle' if role=='A1' else 'get_text_bundle'
                    item={'type':'function_call','id':'fc_'+uuid4().hex,'call_id':'call_'+uuid4().hex,'name':name,'arguments':json.dumps({'case_ref':owner.case_ref}),'status':'completed'}
                else:
                    item={'type':'message','id':'msg_'+uuid4().hex,'role':'assistant','status':'completed','content':[{'type':'output_text','text':json.dumps(owner.outputs[role]),'annotations':[]}],'phase':'final_answer'}
                events=[{'type':'response.created','response':{'id':rid,'status':'in_progress','output':[]}},
                        {'type':'response.output_item.added','output_index':0,'item':item},
                        {'type':'response.output_item.done','output_index':0,'item':item},
                        {'type':'response.completed','response':{'id':rid,'status':'completed','output':[item],'usage':{'input_tokens':100,'output_tokens':20,'total_tokens':120,'input_tokens_details':{'cached_tokens':0},'output_tokens_details':{'reasoning_tokens':0}}}}]
                self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Connection','close');self.end_headers()
                for event in events:self.wfile.write(('data: '+json.dumps(event)+'\n\n').encode())
                self.wfile.flush()
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
    def __enter__(self):self.thread.start();return self
    def __exit__(self,*args):self.server.shutdown();self.server.server_close();self.thread.join()
    @property
    def provider(self):
        return {'model_provider':'synthetic_fixture','model_providers.synthetic_fixture.name':'Synthetic fixture, no model or billing','model_providers.synthetic_fixture.base_url':f'http://127.0.0.1:{self.server.server_port}/v1','model_providers.synthetic_fixture.wire_api':'responses','model_providers.synthetic_fixture.requires_openai_auth':False,'model_providers.synthetic_fixture.request_max_retries':0,'model_providers.synthetic_fixture.stream_max_retries':0,'model':'gpt-6.1-sol'}
