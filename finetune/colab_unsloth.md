# Fine-tune on a free Google Colab GPU (Unsloth)

If the Mac is busy or you want it faster, train on a **free Colab T4 GPU**
(about 2–4× faster than the 16 GB Mac for this). You only upload the training
files this pipeline builds; nothing else leaves your machine.

Colab free tier gives a ~15 GB T4. A 7B base in 4-bit + LoRA fits comfortably;
the 14B is too tight, so **train the 7B here too** (same reasoning as the Mac).

## 1. Build the data locally and upload it
```bash
python -m finetune build         # makes finetune_data/train.jsonl, valid.jsonl
```
Upload `finetune_data/train.jsonl` and `valid.jsonl` to the Colab session
(Files ▸ upload), or mount Google Drive and copy them there.

## 2. Notebook cells

```python
# Cell 1 — install (Colab, GPU runtime: Runtime ▸ Change runtime type ▸ T4 GPU)
%pip install -q "unsloth[colab-new] @ git+https://github.com/unslothai/unsloth.git"
%pip install -q --no-deps "trl<0.9.0" peft accelerate bitsandbytes
```

```python
# Cell 2 — load the 7B in 4-bit
from unsloth import FastLanguageModel
model, tok = FastLanguageModel.from_pretrained(
    "unsloth/Qwen2.5-Coder-7B-Instruct-bnb-4bit",
    max_seq_length=2048, load_in_4bit=True,
)
model = FastLanguageModel.get_peft_model(
    model, r=8, lora_alpha=16, lora_dropout=0.05,
    target_modules=["q_proj","k_proj","v_proj","o_proj",
                    "gate_proj","up_proj","down_proj"],
    use_gradient_checkpointing="unsloth", random_state=7,
)
```

```python
# Cell 3 — load OUR jsonl (already in chat format) and render with qwen's template
import json
from datasets import Dataset
rows = [json.loads(l) for l in open("train.jsonl")]
def render(r): return {"text": tok.apply_chat_template(
        r["messages"], tokenize=False, add_generation_prompt=False)}
ds = Dataset.from_list(rows).map(render)
```

```python
# Cell 4 — train
from trl import SFTTrainer
from transformers import TrainingArguments
SFTTrainer(
    model=model, tokenizer=tok, train_dataset=ds,
    dataset_text_field="text", max_seq_length=2048,
    args=TrainingArguments(
        per_device_train_batch_size=2, gradient_accumulation_steps=4,
        warmup_steps=10, max_steps=800, learning_rate=1e-4,
        logging_steps=20, optim="adamw_8bit", seed=7,
        output_dir="outputs", fp16=True),
).train()
```

```python
# Cell 5 — export straight to a GGUF Ollama can load, then download it
model.save_pretrained_gguf("brain-qwen-ft", tok, quantization_method="q4_k_m")
# -> brain-qwen-ft/unsloth.Q4_K_M.gguf  (download it to the Mac)
```

## 3. Back on the Mac
Put the downloaded `.gguf` next to the repo and run:
```bash
python -m finetune export --gguf /path/to/unsloth.Q4_K_M.gguf
```
That writes the Modelfile and runs `ollama create brain-qwen-ft`.

## Notes
- Free Colab can disconnect after a while; 800 steps on this data finishes well
  inside a session. Lower `--max-examples` when you build if you want it quicker.
- Keep `finetune_data/LICENSES.txt` with the data — it lists each source's licence.
