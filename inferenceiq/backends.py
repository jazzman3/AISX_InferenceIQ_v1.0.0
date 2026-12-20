import asyncio, os, httpx
from .models import Completion
class BackendError(Exception):
    def __init__(self, retryable=True):
        self.retryable=retryable
def parse(data):
    try:
        answer=data['choices'][0]['message']['content']
        usage=data.get('usage') or {}
        p,c=usage.get('prompt_tokens'),usage.get('completion_tokens')
        if type(p)!=int or type(c)!=int: p=c=None
        return Completion(answer=answer,prompt_tokens=p,completion_tokens=c,token_source='provider' if p is not None else 'unknown')
    except (KeyError,TypeError,IndexError,ValueError): raise BackendError()
class Adapter:
    async def generate(self,b,r):
        if b.kind=='mock':
            await asyncio.sleep(b.mock_delay_ms/1000)
            answer='[SYNTHETIC FIXTURE] '+r.prompt[:min(120,r.max_tokens*4)]
            return Completion(answer=answer,prompt_tokens=max(1,len((r.system+r.prompt).split())),completion_tokens=len(answer.split()),token_source='mock_estimate')
        messages=([{'role':'system','content':r.system}] if r.system else [])+[{'role':'user','content':r.prompt}]
        try:
            if b.kind=='openai':
                async with httpx.AsyncClient(timeout=b.timeout,follow_redirects=False,trust_env=False) as client:
                    response=await client.post(b.endpoint.rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+os.environ[b.key_env]},json={'model':b.model,'messages':messages,'max_tokens':r.max_tokens,'temperature':r.temperature,'stream':False})
                if response.status_code!=200: raise BackendError(response.status_code in (408,429) or response.status_code>=500)
                return parse(response.json())
            import litellm
            result=await litellm.acompletion(model=b.model,api_base=b.endpoint,api_key=os.environ[b.key_env],messages=messages,max_tokens=r.max_tokens,temperature=r.temperature,stream=False,timeout=b.timeout,num_retries=0)
            return parse(result.model_dump())
        except BackendError: raise
        except (httpx.TimeoutException,httpx.NetworkError): raise BackendError()
        except Exception as exc:
            # Fail closed for unexpected SDK/configuration errors; never disclose upstream payload.
            status=getattr(exc,'status_code',None)
            raise BackendError(status in (408,429) or isinstance(status,int) and status>=500) from None
