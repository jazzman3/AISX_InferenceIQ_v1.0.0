import hashlib,json,time,math,asyncio
from collections import OrderedDict
def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def cosine(a,b):
    if len(a)!=len(b) or not a:return -1
    den=math.sqrt(sum(x*x for x in a)*sum(y*y for y in b))
    return sum(x*y for x,y in zip(a,b))/den if den else -1
class MemoryCache:
    def __init__(self,limit,ttl): self.data=OrderedDict();self.limit=limit;self.ttl=ttl
    async def get(self,scope,key,vector,threshold):
        now=time.time()
        for k,v in list(self.data.items()):
            if v['expires']<=now: self.data.pop(k,None)
        direct=self.data.get((scope,key))
        if direct:return direct,'exact'
        matches=[(cosine(vector,v['vector']),v) for (s,k),v in self.data.items() if s==scope and vector and v['vector']]
        best=max(matches,key=lambda x:x[0],default=(-1,None))
        return (best[1],'semantic') if best[0]>=threshold else (None,'miss')
    async def put(self,scope,key,item):
        self.data[(scope,key)]={**item,'expires':time.time()+self.ttl}
        self.data.move_to_end((scope,key))
        while len(self.data)>self.limit:self.data.popitem(last=False)
    async def ping(self):return True
    async def close(self):pass
class RedisCache:
    # Sorted set per scope, individual TTL entries. Bounded scan and prune per write.
    def __init__(self,url,limit,ttl):
        from redis.asyncio import Redis
        self.r=Redis.from_url(url,decode_responses=True,socket_timeout=2,socket_connect_timeout=2)
        self.limit=limit;self.ttl=ttl
    def base(self,s):return 'inferenceiq:v1:'+s
    async def get(self,scope,key,vector,threshold):
        base=self.base(scope); raw=await self.r.get(base+':'+key)
        if raw:return json.loads(raw),'exact'
        if not vector:return None,'miss'
        keys=await self.r.zrevrange(base+':index',0,self.limit-1)
        values=await self.r.mget([base+':'+k for k in keys]) if keys else []
        best=(-1,None)
        for raw in values:
            if raw:
                v=json.loads(raw)
                score=cosine(vector,v['vector'])
                if score>best[0]:best=score,v
        return (best[1],'semantic') if best[0]>=threshold else (None,'miss')
    async def put(self,scope,key,item):
        base=self.base(scope)
        # Atomic update and bounded index, old value keys expire automatically.
        async with self.r.pipeline(transaction=True) as p:
            p.set(base+':'+key,json.dumps(item),ex=self.ttl)
            p.zadd(base+':index',{key:time.time()})
            p.zremrangebyrank(base+':index',0,-self.limit-1)
            p.expire(base+':index',self.ttl)
            await p.execute()
    async def ping(self):return await self.r.ping()
    async def close(self):await self.r.aclose()
class Embedder:
    def __init__(self,path):
        from sentence_transformers import SentenceTransformer
        self.model=SentenceTransformer(path,local_files_only=True,trust_remote_code=False)
        self.lock=asyncio.Lock()
    async def encode(self,text):
        async with self.lock:
            return await asyncio.to_thread(lambda:self.model.encode(text,normalize_embeddings=True).tolist())
