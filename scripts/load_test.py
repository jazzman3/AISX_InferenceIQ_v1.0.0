"""Bounded authenticated HTTP benchmark; distinguish cold inference from exact cache tests."""
import argparse,asyncio,json,math,os,time,sys
from pathlib import Path
import httpx
async def run(args):
    token=os.environ['INFERENCEIQ_API_TOKEN'];sem=asyncio.Semaphore(args.concurrency)
    async with httpx.AsyncClient(base_url=args.url,headers={'Authorization':'Bearer '+token},timeout=190,follow_redirects=False,trust_env=False) as client:
        async def request(i):
            async with sem:
                t=time.perf_counter()
                prompt='Summarize synthetic document '+str(i) if args.cache=='off' else 'Summarize synthetic document A'
                try:
                    res=await client.post('/v1/chat',json={'prompt':prompt,'classification':'synthetic','route':args.route,'model':args.model,'cache':args.cache,'namespace':args.namespace,'max_tokens':64})
                    data=res.json() if res.status_code==200 else {}
                    return {'status':res.status_code,'client_ms':(time.perf_counter()-t)*1000,'backend':data.get('backend'),'cache':data.get('cache'),'usage':data.get('usage',{}),'cost':data.get('estimated_token_cost_usd'),'synthetic':data.get('synthetic')}
                except (httpx.HTTPError,ValueError):return {'status':0,'client_ms':(time.perf_counter()-t)*1000}
        # Warmup outside measurement; for cache tests intentionally warm same prompt.
        for i in range(args.warmup):await request(-1-i)
        start=time.perf_counter();rows=await asyncio.gather(*(request(i) for i in range(args.requests)));elapsed=time.perf_counter()-start
    ok=[r for r in rows if r['status']==200];lat=sorted(x['client_ms'] for x in ok)
    p=lambda q:round(lat[math.ceil(len(lat)*q)-1],3) if lat else None
    report={'requests':len(rows),'successes':len(ok),'errors':len(rows)-len(ok),'concurrency':args.concurrency,'elapsed_seconds':round(elapsed,4),'successful_rps':round(len(ok)/elapsed,3),'p50_ms':p(.5),'p95_ms':p(.95),'p99_ms':p(.99),'cache_hits':sum(x['cache'] in ('exact','semantic') for x in ok),'backend_output_tokens_per_second':round(sum(x['usage'].get('completion_tokens') or 0 for x in ok)/elapsed,3),'unknown_cost_successes':sum(x['cost'] is None for x in ok),'known_estimated_token_cost_usd':sum(x['cost'] or 0 for x in ok),'synthetic_backend_successes':sum(x['synthetic'] is True for x in ok),'status_counts':{str(s):sum(x['status']==s for x in rows) for s in sorted({x['status'] for x in rows})},'rows':rows}
    Path(args.output).write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='rows'},indent=2))
    return 0 if len(ok)==len(rows) else 2
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8000');p.add_argument('--requests',type=int,default=50);p.add_argument('--concurrency',type=int,default=4);p.add_argument('--warmup',type=int,default=2);p.add_argument('--route',choices=['auto','economy','quality'],default='auto');p.add_argument('--model');p.add_argument('--cache',choices=['off','exact'],default='off');p.add_argument('--namespace',default='benchmark');p.add_argument('--output',default='benchmark.json');a=p.parse_args()
    if not (1<=a.requests<=1000 and 1<=a.concurrency<=64 and 0<=a.warmup<=20):p.error('Bounded to 1000 requests, concurrency 64, warmup 20')
    sys.exit(asyncio.run(run(a)))
