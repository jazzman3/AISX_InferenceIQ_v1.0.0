import unittest,tempfile,os,asyncio
from pathlib import Path
from fastapi.testclient import TestClient
from inferenceiq.config import Settings,Identity,Backend
from inferenceiq.api import create_app
from inferenceiq.backends import BackendError,parse,Adapter
from inferenceiq.models import Completion
from inferenceiq.cache import MemoryCache,cosine
from inferenceiq.service import Gateway
from inferenceiq.models import Chat
A='a'*40;B='b'*40;C='c'*40;D='d'*40
def token(t):return {'Authorization':'Bearer '+t}
class FakeAdapter:
    def __init__(self,fail=(),reject=False):self.calls=[];self.fail=fail;self.reject=reject
    async def generate(self,b,r):
        self.calls.append(b.name)
        if b.name in self.fail:raise BackendError(not self.reject)
        return Completion(answer='result '+r.prompt,prompt_tokens=10,completion_tokens=5,token_source='provider')
class FakeEmbed:
    async def encode(self,text):return [1.,0.] if text in ('hello','hi') else [0.,1.]
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=Settings(backends=[Backend(name='a',model='one',revision='v1',kind='mock',input_per_million=1,output_per_million=2),Backend(name='b',model='two',revision='v1',kind='mock',input_per_million=2,output_per_million=3),Backend(name='q',model='quality',revision='v1',kind='mock',tier='quality')],db=str(Path(self.tmp.name)/'metrics.db'))
        self.tokens={A:Identity(tenant='alpha',actor='one',role='client'),B:Identity(tenant='beta',actor='one',role='client'),C:Identity(tenant='alpha',actor='reader',role='reader'),D:Identity(tenant='alpha',actor='other',role='client')}
        self.fake=FakeAdapter();self.client=TestClient(create_app(self.s,self.tokens,self.fake))
    def tearDown(self):self.client.close();self.tmp.cleanup()
    def chat(self,auth=A,**kw):
        return self.client.post('/v1/chat',headers=token(auth),json={'prompt':'hello','classification':'synthetic',**kw})
    def test_health_schema_static(self):
        self.assertEqual(self.client.get('/ready').status_code,200);self.assertEqual(self.client.get('/').status_code,200);self.assertEqual(self.client.get('/v1/schema',headers=token(A)).status_code,200)
    def test_auth(self):
        self.assertEqual(self.client.get('/v1/models').status_code,401);self.assertEqual(self.chat('bad').status_code,401)
    def test_reader(self):self.assertEqual(self.chat(C).status_code,403)
    def test_route(self):
        self.assertEqual(self.chat().json()['backend'],'a');self.assertEqual(self.chat(prompt='x'*801).json()['backend'],'q')
    def test_pin(self):self.assertEqual(self.chat(model='b').json()['backend'],'b')
    def test_cost(self):self.assertAlmostEqual(self.chat().json()['estimated_token_cost_usd'],.00002)
    def test_unknown_cost(self):self.assertIsNone(self.chat(route='quality').json()['estimated_token_cost_usd'])
    def test_cache_exact(self):
        self.assertEqual(self.chat(cache='exact').json()['cache'],'miss');r=self.chat(cache='exact').json();self.assertEqual(r['cache'],'exact');self.assertEqual(r['usage']['completion_tokens'],0);self.assertEqual(len(self.fake.calls),1)
    def test_cache_isolation(self):
        self.chat(cache='exact');self.assertEqual(self.chat(B,cache='exact').json()['cache'],'miss');self.assertEqual(self.chat(D,cache='exact').json()['cache'],'miss')
    def test_namespace_parameters(self):
        self.chat(cache='exact')
        for kwargs in ({'namespace':'x'},{'system':'x'},{'max_tokens':32},{'model':'b'},{'classification':'public'}):self.assertEqual(self.chat(cache='exact',**kwargs).json()['cache'],'miss')
    def test_cache_disabled(self):
        self.assertEqual(self.chat(cache='semantic').status_code,422);self.assertEqual(self.chat(cache='exact',temperature=.5).status_code,422)
    def test_semantic(self):
        s=self.s.model_copy(update={'allow_semantic':True,'semantic_revision':'test','semantic_model_path':'fixture'})
        c=TestClient(create_app(s,self.tokens,self.fake,FakeEmbed()))
        def send(p):return c.post('/v1/chat',headers=token(A),json={'prompt':p,'classification':'synthetic','cache':'semantic'}).json()
        self.assertEqual(send('hello')['cache'],'miss');self.assertEqual(send('hi')['cache'],'semantic');self.assertEqual(send('unrelated')['cache'],'miss');c.close()
    def test_fallback(self):
        self.fake.fail=('a',);r=self.chat().json();self.assertEqual(r['backend'],'b');self.assertEqual(r['attempts'],2)
    def test_no_fallback_pin(self):
        self.fake.fail=('a',);self.assertEqual(self.chat(model='a').status_code,503)
    def test_no_fallback_request(self):
        self.fake.fail=('a',);self.assertEqual(self.chat(allow_fallback=False).status_code,503)
    def test_nonretryable(self):
        self.fake.fail=('a',);self.fake.reject=True;self.assertEqual(self.chat().status_code,502);self.assertEqual(self.fake.calls,['a'])
    def test_breaker(self):
        self.fake.fail=('a',)
        for _ in range(3):self.assertEqual(self.chat().status_code,200)
        n=len(self.fake.calls);self.chat();self.assertEqual(self.fake.calls[n:],['b'])
    def test_validation(self):
        self.assertEqual(self.chat(max_tokens=4096).status_code,422);self.assertEqual(self.chat(model='bad').status_code,422);self.assertEqual(self.chat(classification='private').status_code,422)
    def test_body_limit(self):self.assertEqual(self.client.post('/v1/chat',headers=token(A),content=b'x'*270000).status_code,413)
    def test_tenant_metrics(self):
        self.chat();self.chat(cache='exact');self.chat(cache='exact')
        m=self.client.get('/v1/metrics',headers=token(A)).json()['total'];self.assertEqual(m['requests'],3);self.assertEqual(m['cache_hits'],1)
        self.assertEqual(self.client.get('/v1/metrics',headers=token(B)).json()['total']['requests'],0)
    def test_persistence(self):
        self.chat();c=TestClient(create_app(self.s,self.tokens));self.assertEqual(c.get('/v1/metrics',headers=token(A)).json()['total']['requests'],1);c.close()
    def test_provider_parse(self):
        self.assertEqual(parse({'choices':[{'message':{'content':'x'}}]}).token_source,'unknown')
        with self.assertRaises(BackendError):parse({'choices':[]})
    def test_openai_http_contract(self):
        import httpx,json
        from unittest.mock import patch
        async def check():
            with patch.dict(os.environ,{"TEST_WORKER_KEY":"fixture-key"}):
                b=Backend(name="real",model="model-id",revision="sha",kind="openai",endpoint="https://worker.invalid/v1",key_env="TEST_WORKER_KEY",precision="bf16")
                req=Chat(prompt="fixture",classification="synthetic",system="instruction",max_tokens=25)
                def handler(request):
                    self.assertEqual(str(request.url),"https://worker.invalid/v1/chat/completions")
                    self.assertEqual(request.headers["Authorization"],"Bearer fixture-key")
                    body=json.loads(request.content)
                    self.assertEqual(body["model"],"model-id");self.assertEqual(body["max_tokens"],25)
                    self.assertFalse(body["stream"]);self.assertEqual(body["messages"][0]["role"],"system")
                    return httpx.Response(200,json={"choices":[{"message":{"content":"fixture output"}}],"usage":{"prompt_tokens":10,"completion_tokens":2}})
                original=httpx.AsyncClient
                with patch("inferenceiq.backends.httpx.AsyncClient",side_effect=lambda **kw:original(transport=httpx.MockTransport(handler),**kw)):
                    result=await Adapter().generate(b,req)
                self.assertEqual(result.answer,"fixture output");self.assertEqual(result.token_source,"provider")
        asyncio.run(check())
    def test_openai_http_status_policy(self):
        import httpx
        from unittest.mock import patch
        async def check():
            with patch.dict(os.environ,{"TEST_WORKER_KEY":"fixture-key"}):
                b=Backend(name="real",model="model-id",revision="sha",kind="openai",endpoint="https://worker.invalid/v1",key_env="TEST_WORKER_KEY",precision="bf16")
                req=Chat(prompt="fixture",classification="synthetic")
                original=httpx.AsyncClient
                for status,retryable in ((429,True),(503,True),(401,False),(400,False),(307,False)):
                    with patch("inferenceiq.backends.httpx.AsyncClient",side_effect=lambda **kw:original(transport=httpx.MockTransport(lambda r:httpx.Response(status)),**kw)):
                        with self.assertRaises(BackendError) as error:await Adapter().generate(b,req)
                        self.assertEqual(error.exception.retryable,retryable)
        asyncio.run(check())
    def test_concurrency(self):
        async def check():
            gate=Gateway(self.s.model_copy(update={'concurrency':1}),Adapter())
            req=Chat(prompt='a',classification='synthetic');t=asyncio.create_task(gate.complete(req,self.tokens[A]));await asyncio.sleep(.001)
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as e:await gate.complete(req,self.tokens[A])
            self.assertEqual(e.exception.status_code,429);await t
        asyncio.run(check())
    def test_ttl_and_limit(self):
        async def check():
            c=MemoryCache(1,.01);await c.put('a','x',{'vector':[1.],'completion':{}});await c.put('a','y',{'vector':[1.],'completion':{}});self.assertIsNone((await c.get('a','x',None,.99))[0]);await asyncio.sleep(.02);self.assertIsNone((await c.get('a','y',None,.99))[0])
        asyncio.run(check())
if __name__=='__main__':unittest.main()
