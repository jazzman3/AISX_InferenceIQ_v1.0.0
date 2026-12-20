import sqlite3,time,math
from pathlib import Path
class Metrics:
    def __init__(self,path):
        self.path=path
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.execute('CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, tenant TEXT NOT NULL, ts REAL, backend TEXT, outcome TEXT, cache TEXT, latency REAL, input INTEGER, output INTEGER, cost REAL, source TEXT, attempts INTEGER)')
            c.execute('CREATE INDEX IF NOT EXISTS events_tenant ON events(tenant,ts)')
    def connect(self):return sqlite3.connect(self.path,timeout=3)
    def record(self,tenant,backend,outcome,cache,latency,p=None,o=None,cost=None,source='unknown',attempts=0):
        with self.connect() as c:
            c.execute('INSERT INTO events(tenant,ts,backend,outcome,cache,latency,input,output,cost,source,attempts) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(tenant,time.time(),backend,outcome,cache,latency,p,o,cost,source,attempts))
    def summary(self,tenant,seconds):
        now=time.time()
        with self.connect() as c:
            c.row_factory=sqlite3.Row
            rows=[dict(x) for x in c.execute('SELECT * FROM events WHERE tenant=? AND ts>=? ORDER BY ts DESC LIMIT 10001',(tenant,now-seconds))]
        truncated=len(rows)>10000;rows=rows[:10000]
        def aggregate(group):
            ok=[x for x in group if x['outcome']=='ok'];lat=sorted(x['latency'] for x in ok)
            backend=[x for x in ok if x['cache'] not in ('exact','semantic')]
            known=[x for x in backend if x['cost'] is not None]
            return {'requests':len(group),'successes':len(ok),'errors':len(group)-len(ok),'cache_hits':len(ok)-len(backend),'p50_ms':round(lat[math.ceil(len(lat)*.5)-1],2) if lat else None,'p95_ms':round(lat[math.ceil(len(lat)*.95)-1],2) if lat else None,'requests_per_second':round(len(group)/seconds,3),'backend_completion_tokens_per_second':round(sum(x['output'] or 0 for x in backend)/seconds,3),'known_estimated_cost_usd':round(sum(x['cost'] for x in known),8),'unpriced_backend_successes':len(backend)-len(known),'fallback_successes':sum(x['attempts']>1 for x in ok),'mock_token_events':sum(x['source']=='mock_estimate' for x in backend)}
        return {'window_seconds':seconds,'truncated':truncated,'total':aggregate(rows),'by_backend':{k:aggregate([x for x in rows if x['backend']==k]) for k in sorted({x['backend'] for x in rows})}}
