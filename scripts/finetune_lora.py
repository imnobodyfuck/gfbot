"""LoRA fine-tune on a free Colab T4 GPU. UNTESTED here (no GPU in my sandbox) - expect to adjust versions.
Colab: !pip install -U transformers peft trl datasets accelerate bitsandbytes
Upload data/finetune_train.jsonl + finetune_val.jsonl, then run this file."""
import torch
from datasets import load_dataset
from peft import LoraConfig
from trl import SFTConfig, SFTTrainer
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

BASE = "Qwen/Qwen2.5-3B-Instruct"   # small enough for a T4; multilingual
tok = AutoTokenizer.from_pretrained(BASE)
model = AutoModelForCausalLM.from_pretrained(BASE, quantization_config=BitsAndBytesConfig(
    load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16, bnb_4bit_quant_type="nf4"), device_map="auto")
ds = load_dataset("json", data_files={"train": "finetune_train.jsonl", "validation": "finetune_val.jsonl"})
cfg = SFTConfig(output_dir="rachel-lora", num_train_epochs=3, per_device_train_batch_size=4,
                gradient_accumulation_steps=4, learning_rate=1e-4, fp16=True, logging_steps=5,
                eval_strategy="epoch", save_strategy="epoch", assistant_only_loss=False, max_length=768)
SFTTrainer(model=model, args=cfg, train_dataset=ds["train"], eval_dataset=ds["validation"],
           processing_class=tok, peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
           target_modules="all-linear", task_type="CAUSAL_LM")).train()
model.save_pretrained("rachel-lora"); tok.save_pretrained("rachel-lora")
