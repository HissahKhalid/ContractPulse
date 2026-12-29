"""Real OpenAI-compatible chat completion adapter; no mock fallback."""
import json
from pathlib import Path
import httpx
from pydantic import ValidationError

class ModelUnavailable(Exception): pass
class ModelFormatError(Exception): pass

class LiveModel:
    def __init__(self,settings):
        self.settings=settings
    async def call(self,role,output_type,context,timeout):
        cfg=self.settings
        if not cfg.configured: raise ModelUnavailable("Live model not configured. Set server-side LLM_API_KEY and LLM_MODEL.")
        system=(Path(__file__).parent/"prompts"/f"{role}.txt").read_text()
        schema=output_type.model_json_schema()
        messages=[{"role":"system","content":system+"\nRequired JSON Schema:\n"+json.dumps(schema)},
                  {"role":"user","content":json.dumps(context,ensure_ascii=False)}]
        try:
            async with httpx.AsyncClient(timeout=timeout,follow_redirects=False,trust_env=False) as client:
                response=await client.post(cfg.llm_base_url+"/chat/completions",
                    headers={"Authorization":f"Bearer {cfg.llm_api_key}","Content-Type":"application/json"},
                    json={"model":cfg.llm_model,"messages":messages,"temperature":0,"response_format":{"type":"json_object"}})
            if response.status_code!=200:
                raise ModelUnavailable(f"Model provider returned HTTP {response.status_code}. Check configuration and quota.")
            content=response.json()["choices"][0]["message"]["content"]
            if not isinstance(content,str): raise ModelFormatError("Model did not return JSON text.")
            return output_type.model_validate_json(content)
        except (httpx.TimeoutException,httpx.NetworkError) as exc:
            raise ModelUnavailable("Model provider unavailable or timed out.") from exc
        except (ValidationError,ValueError,KeyError,IndexError,TypeError) as exc:
            raise ModelFormatError("Model output failed strict JSON validation.") from exc
