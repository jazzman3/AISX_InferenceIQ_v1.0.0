import json, os, re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, model_validator
class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid', allow_inf_nan=False)
class Identity(Strict):
    tenant: str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    actor: str=Field(min_length=1,max_length=80)
    role: Literal['operator','client','reader']
class Backend(Strict):
    name: str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    model: str=Field(min_length=1,max_length=200)
    revision: str=Field(min_length=1,max_length=100)
    kind: Literal['mock','openai','litellm']
    endpoint: str|None=None
    key_env: str|None=None
    tier: Literal['economy','quality']='economy'
    precision: Literal['mock','fp16','bf16','int4','int8','other']='mock'
    context_chars: int=Field(default=16000,ge=100,le=100000)
    max_output: int=Field(default=512,ge=1,le=4096)
    input_per_million: float|None=Field(default=None,ge=0)
    output_per_million: float|None=Field(default=None,ge=0)
    timeout: float=Field(default=20,gt=0,le=120)
    mock_delay_ms: int=Field(default=30,ge=0,le=1000)
    @model_validator(mode='after')
    def valid(self):
        if self.kind!='mock':
            u=urlsplit(self.endpoint or '')
            if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or not u.path.rstrip('/').endswith('/v1'):
                raise ValueError('Operator endpoint must be http(s) base ending /v1')
            if not self.key_env or not os.getenv(self.key_env): raise ValueError('Backend credential missing')
            if self.precision=='mock': raise ValueError('Select actual precision')
            if u.scheme=='http' and os.getenv('INFERENCEIQ_PRIVATE_HTTP')!='1': raise ValueError('HTTP requires private-network opt-in')
        elif self.precision!='mock': raise ValueError('Mock precision must be mock')
        if (self.input_per_million is None)!=(self.output_per_million is None): raise ValueError('Supply both token prices or neither')
        return self
class Settings(Strict):
    backends: list[Backend]=Field(min_length=1,max_length=12)
    concurrency: int=Field(default=16,ge=1,le=128)
    request_timeout: float=Field(default=30,ge=1,le=180)
    cache_ttl: int=Field(default=300,ge=1,le=3600)
    cache_limit: int=Field(default=256,ge=1,le=2048)
    semantic_threshold: float=Field(default=.97,ge=.9,le=1)
    semantic_model_path: str|None=None
    semantic_revision: str|None=None
    allow_semantic: bool=False
    redis_url: str|None=None
    db: str='state/inferenceiq.db'
    @model_validator(mode='after')
    def valid(self):
        if len({b.name for b in self.backends})!=len(self.backends): raise ValueError('Duplicate backends')
        if any(b.kind=='mock' for b in self.backends) and any(b.kind!='mock' for b in self.backends): raise ValueError('Never mix mock and real backends')
        if self.allow_semantic and not (self.semantic_model_path and self.semantic_revision): raise ValueError('Semantic model local snapshot and revision required')
        return self
def load():
    path=os.environ.get('INFERENCEIQ_CONFIG','config/demo.json')
    cfg=json.loads(Path(path).read_text())
    if os.getenv('INFERENCEIQ_REDIS_URL'): cfg['redis_url']=os.environ['INFERENCEIQ_REDIS_URL']
    if os.getenv('INFERENCEIQ_DB'): cfg['db']=os.environ['INFERENCEIQ_DB']
    settings=Settings.model_validate(cfg)
    raw=json.loads(os.environ.get('INFERENCEIQ_TOKENS','{}'))
    if not raw or any(len(k)<32 for k in raw): raise ValueError('Configure tokens of at least 32 characters')
    return settings,{k:Identity.model_validate(v) for k,v in raw.items()}
