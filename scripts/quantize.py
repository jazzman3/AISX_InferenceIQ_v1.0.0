"""GPU host only. Quantize a reviewed local Hugging Face snapshot; no remote code."""
import argparse,json,time
from pathlib import Path
def main():
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',required=True);p.add_argument('--bits',type=int,choices=[4,8],required=True);a=p.parse_args()
    if not Path(a.source).is_dir() or Path(a.output).exists():p.error('Use an existing local snapshot and new output directory')
    import torch
    from transformers import AutoModelForCausalLM,AutoTokenizer,BitsAndBytesConfig
    if not torch.cuda.is_available():raise RuntimeError('CUDA GPU required')
    q=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',bnb_4bit_compute_dtype=torch.float16) if a.bits==4 else BitsAndBytesConfig(load_in_8bit=True)
    start=time.perf_counter()
    tokenizer=AutoTokenizer.from_pretrained(a.source,local_files_only=True,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained(a.source,local_files_only=True,trust_remote_code=False,use_safetensors=True,device_map='auto',quantization_config=q)
    model.save_pretrained(a.output,safe_serialization=True);tokenizer.save_pretrained(a.output)
    report={'bits':a.bits,'source':str(Path(a.source).resolve()),'memory_footprint_bytes':model.get_memory_footprint(),'elapsed_seconds':time.perf_counter()-start,'torch':torch.__version__}
    Path(a.output,'quantization_report.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
