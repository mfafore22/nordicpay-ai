"""Step 1 of quantization: merge the LoRA adapter into TinyLlama.

Produces a normal Hugging Face model folder with the fine-tuning baked into
the weights, which llama.cpp can then convert to GGUF.

Usage (from the repo root):
    python scripts/merge_lora.py
    python scripts/merge_lora.py --adapter ./nordic-bank-model --out ./models/nordic-bank-merged
"""
import argparse
import json
import os

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="./nordic-bank-model")
    ap.add_argument("--out", default="./models/nordic-bank-merged")
    args = ap.parse_args()

    with open(os.path.join(args.adapter, "adapter_config.json"), encoding="utf-8") as f:
        base_id = json.load(f)["base_model_name_or_path"]

    # float16 halves memory (~2.2 GB instead of ~4.4 GB), which matters on 8 GB machines.
    print(f"Loading base model {base_id} (float16)...")
    base = AutoModelForCausalLM.from_pretrained(base_id, dtype=torch.float16, low_cpu_mem_usage=True)

    print(f"Applying LoRA adapter from {args.adapter}...")
    model = PeftModel.from_pretrained(base, args.adapter)

    print("Merging adapter into the base weights...")
    model = model.merge_and_unload()

    print(f"Saving merged model to {args.out}...")
    os.makedirs(args.out, exist_ok=True)
    model.save_pretrained(args.out, safe_serialization=True)

    # Use the tokenizer saved with the adapter, so the chat template matches training.
    AutoTokenizer.from_pretrained(args.adapter).save_pretrained(args.out)
    print("Done.")


if __name__ == "__main__":
    main()
