import asyncio,time,hmac,uuid
from .cache import MemoryCache, RedisCache, Embedder, digest
from .backends import Adapter,BackendError
from .metrics import Metrics
from fastapi import HTTPException
class Gateway:
    def __init__(self,settings,adapter=None,embedder=None,cache=None):
        self.s=settings;self.adapter=adapter or Adapter()
        self.cache=cache or (RedisCache(settings.redis_url,settings.cache_limit,settings.cache_ttl) if settings.redis_url else MemoryCache(settings.cache_limit,settings.cache_ttl))
        self.embedder=embedder or (Embedder(settings.semantic_model_path) if settings.allow_semantic else None)
        self.metrics=Metrics(settings.db);self.active=0;self.failures={};self.cooldown={};self.inflight={b.name:0 for b in settings.backends}
    def candidates(self,r):
        eligible=[b for b in self.s.backends if len(r.prompt)+len(r.system)<=b.context_chars and r.max_tokens<=b.max_output]
        if r.model:
            exact=[b for b in eligible if b.name==r.model]
            if not exact: raise HTTPException(422,'Unknown backend or context/output limit exceeded')
            # Explicit model pin never falls back to a different model.
            return exact
        tier=r.route if r.route!='auto' else ('quality' if len(r.prompt)+len(r.system)>800 or r.max_tokens>256 else 'economy')
        fit=[b for b in eligible if b.tier==tier]
        if not fit:raise HTTPException(422,'No eligible backend for requested tier')
        # Only fallback within the same tier; operator must define equivalent alternatives.
        def rank(b):
            known=b.input_per_million is not None
            return (self.inflight[b.name],(b.input_per_million+b.output_per_million) if known else float('inf'),b.name)
        return sorted(fit,key=rank)
    async def complete(self,r,identity):
        start=time.perf_counter();rid=str(uuid.uuid4());attempts=0;backend='none';cache_status='off'
        if self.active>=self.s.concurrency:
            self.metrics.record(identity.tenant,backend,'overloaded','off',0)
            raise HTTPException(429,'Gateway concurrency limit reached',headers={'Retry-After':'1'})
        self.active+=1
        try:
            candidates=self.candidates(r)
            if r.cache!='off' and r.temperature!=0:raise HTTPException(422,'Caching requires temperature=0')
            if r.cache=='semantic' and not self.s.allow_semantic:raise HTTPException(422,'Semantic caching disabled')
            # Namespace must identify application data/context-policy revision.
            vector=None
            if r.cache=='semantic':
                async with asyncio.timeout(min(10,self.s.request_timeout)):
                    vector=await self.embedder.encode(r.prompt)
            for b in candidates:
                backend=b.name
                if self.cooldown.get(b.name,0)>time.monotonic():continue
                scope=digest([identity.tenant,identity.actor,r.classification,r.namespace,b.name,b.model,b.revision,b.precision,r.system,r.max_tokens,r.temperature,r.cache,self.s.semantic_revision])
                key=digest(r.prompt)
                if r.cache!='off':
                    try:
                        item,cache_status=await self.cache.get(scope,key,vector,self.s.semantic_threshold)
                    except Exception:item=None;cache_status='unavailable'
                    if item:
                        return self.success(identity.tenant,rid,b,item['completion'],cache_status,start,attempts)
                remain=self.s.request_timeout-(time.perf_counter()-start)
                if remain<=0:break
                attempts+=1;self.inflight[b.name]+=1
                try:
                    async with asyncio.timeout(min(b.timeout,remain)):result=await self.adapter.generate(b,r)
                except (BackendError,TimeoutError) as e:
                    retryable=not isinstance(e,BackendError) or e.retryable
                    if retryable:
                        self.failures[b.name]=self.failures.get(b.name,0)+1
                        if self.failures[b.name]>=3:self.cooldown[b.name]=time.monotonic()+30;self.failures[b.name]=0
                    if not retryable:raise HTTPException(502,'Backend rejected request') from None
                    if not r.allow_fallback:break
                    continue
                finally:self.inflight[b.name]-=1
                self.failures[b.name]=0;self.cooldown.pop(b.name,None)
                data=result.model_dump()
                if r.cache!='off':
                    try:await self.cache.put(scope,key,{'completion':data,'vector':vector})
                    except Exception:cache_status='unavailable'
                return self.success(identity.tenant,rid,b,data,cache_status,start,attempts)
            raise HTTPException(503,'No eligible backend available')
        except (TimeoutError,HTTPException) as e:
            self.metrics.record(identity.tenant,backend,'error',cache_status,(time.perf_counter()-start)*1000,attempts=attempts)
            if isinstance(e,TimeoutError):raise HTTPException(504,'Request deadline exceeded') from None
            raise
        finally:self.active-=1
    def success(self,tenant,rid,b,result,cache_status,start,attempts):
        hit=cache_status in ('exact','semantic')
        p,o=result['prompt_tokens'],result['completion_tokens'];cost=None
        if hit:cost=0.
        elif p is not None and o is not None and b.input_per_million is not None:
            cost=(p*b.input_per_million+o*b.output_per_million)/1e6
        latency=round((time.perf_counter()-start)*1000,3)
        self.metrics.record(tenant,b.name,'ok',cache_status,latency,0 if hit else p,0 if hit else o,cost,result['token_source'],attempts)
        return {'id':rid,'backend':b.name,'model':b.model,'revision':b.revision,'precision':b.precision,'synthetic':b.kind=='mock','answer':result['answer'],'cache':cache_status,'latency_ms':latency,'attempts':attempts,'usage':{'prompt_tokens':0 if hit else p,'completion_tokens':0 if hit else o,'source':'cache' if hit else result['token_source']},'estimated_token_cost_usd':cost}
