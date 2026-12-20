from typing import Literal
from pydantic import Field
from .config import Strict
class Chat(Strict):
    prompt: str=Field(min_length=1,max_length=60000)
    system: str=Field(default='',max_length=4000)
    route: Literal['auto','economy','quality']='auto'
    model: str|None=Field(default=None,max_length=64)
    max_tokens: int=Field(default=128,ge=1,le=4096)
    temperature: float=Field(default=0,ge=0,le=2)
    cache: Literal['off','exact','semantic']='off'
    classification: Literal['public','synthetic']
    allow_fallback: bool=True
    namespace: str=Field(default='default',pattern=r'^[a-zA-Z0-9_-]{1,64}$')
class Completion(Strict):
    answer: str=Field(max_length=100000)
    prompt_tokens: int|None=Field(default=None,ge=0)
    completion_tokens: int|None=Field(default=None,ge=0)
    token_source: Literal['provider','mock_estimate','unknown']
