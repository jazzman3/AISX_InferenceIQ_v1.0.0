import hmac,asyncio
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI,Request,HTTPException,Depends,Query
from fastapi.responses import JSONResponse,FileResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from .config import load
from .models import Chat
from .service import Gateway
class BodyLimit:
    def __init__(self,app,max_bytes=262144):self.app=app;self.max=max_bytes
    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or scope['method']!='POST':return await self.app(scope,receive,send)
        chunks=[];size=0
        while True:
            event=await receive()
            if event['type']=='http.disconnect':return
            part=event.get('body',b'');size+=len(part)
            if size>self.max:return await JSONResponse({'detail':'Request too large'},413)(scope,receive,send)
            chunks.append(part)
            if not event.get('more_body'):break
        sent=False
        async def replay():
            nonlocal sent
            if not sent:sent=True;return {'type':'http.request','body':b''.join(chunks),'more_body':False}
            return await receive()
        await self.app(scope,replay,send)
def create_app(settings=None,tokens=None,adapter=None,embedder=None,cache=None):
    if settings is None:settings,tokens=load()
    gateway=Gateway(settings,adapter,embedder,cache)
    @asynccontextmanager
    async def life(app):
        yield
        await gateway.cache.close()
    app=FastAPI(title='AISX InferenceIQ',version='1.0.0',docs_url=None,redoc_url=None,openapi_url=None,lifespan=life)
    @app.exception_handler(RequestValidationError)
    async def invalid(request,exc):
        return JSONResponse({"detail":"Request schema validation failed"},422)
    app.add_middleware(BodyLimit)
    app.state.gateway=gateway
    @app.middleware('http')
    async def headers(request,call_next):
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response
    def auth(request:Request):
        value=request.headers.get('authorization','')
        if not value.startswith('Bearer '):raise HTTPException(401,'Bearer token required')
        for k,v in tokens.items():
            if hmac.compare_digest(k.encode(),value[7:].encode()):return v
        raise HTTPException(401,'Invalid token')
    @app.get('/health')
    def health():return {'status':'ok'}
    @app.get('/ready')
    async def ready():
        try:
            with gateway.metrics.connect() as c:c.execute('SELECT 1')
            if not await gateway.cache.ping():raise ValueError()
            return {'status':'ready','scope':'storage only'}
        except Exception:raise HTTPException(503,'Storage not ready')
    @app.get('/v1/me')
    def me(identity=Depends(auth)):return identity
    @app.get('/v1/schema')
    def schema(identity=Depends(auth)):return app.openapi()
    @app.get('/v1/models')
    def models(identity=Depends(auth)):
        return [{'name':b.name,'model':b.model,'revision':b.revision,'tier':b.tier,'precision':b.precision,'synthetic':b.kind=='mock','context_chars':b.context_chars,'max_output':b.max_output} for b in settings.backends]
    @app.post('/v1/chat')
    async def chat(r:Chat,identity=Depends(auth)):
        if identity.role=='reader':raise HTTPException(403,'Reader cannot generate')
        return await gateway.complete(r,identity)
    @app.get('/v1/metrics')
    def metrics(window_seconds:int=Query(300,ge=10,le=86400),identity=Depends(auth)):
        return gateway.metrics.summary(identity.tenant,window_seconds)
    static=Path(__file__).parent/'static'
    app.mount('/static',StaticFiles(directory=static),name='static')
    @app.get('/')
    def root():return FileResponse(static/'index.html')
    return app
