"""LoRA fine-tune on the Mac with MLX-LM (Apple Silicon).

Why MLX on the Mac: the brain already runs on the friend's 16 GB Apple-Silicon
Mac, and MLX trains on that same unified memory with no extra GPU. It reads the
JSONL this pipeline builds as-is (MLX-LM's chat format == our {"messages": ...}).

Base model size -- READ THIS
----------------------------
We fine-tune the 7B, not the 14B, and here's the honest reason:

  * qwen2.5-coder 7B in 4-bit is ~4.3 GB of weights. A LoRA run (rank 8, a few
    layers, batch 1, 2k context) fits in ~10-12 GB on a 16 GB Mac, leaving room
    for the OS. It trains in a couple of hours on an M-series chip.
  * The 14B in 4-bit is ~8.5 GB of weights; add LoRA optimiser state, the KV
    cache and activations and a 16 GB Mac starts swapping or runs out. It's not
    worth the risk on a borrowed machine.

This also fits the plan: the adapter only teaches FORMAT and GROUNDING, which a
7B learns fine. You can still keep 14B as the plain-RAG answerer (brain.py), and
use the fine-tuned 7B when you want the tidy explain/commands/source shape.
If you have a 32 GB+ Mac, pass --model <a 14B mlx repo> to train the 14B instead.

This script does not train by itself; it checks your data, writes a LoRA config,
and prints (or runs, with --run) the exact `mlx_lm.lora` command.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "finetune_data"
OUT = ROOT / "finetune_out"          # adapters + logs (kept out of git)

DEFAULT_BASE = "mlx-community/Qwen2.5-Coder-7B-Instruct-4bit"


def _check_data(data: Path) -> int:
    train = data / "train.jsonl"
    if not train.is_file():
        raise SystemExit(f"No training data at {train}. Run `python -m finetune build` first.")
    n = sum(1 for _ in train.open())
    # MLX-LM wants train.jsonl and valid.jsonl in the data folder.
    if not (data / "valid.jsonl").is_file():
        raise SystemExit(f"{data}/valid.jsonl is missing; re-run `python -m finetune build`.")
    # sanity: first line parses and is chat-format
    first = json.loads(train.open().readline())
    if "messages" not in first:
        raise SystemExit("train.jsonl is not in {'messages': [...]} chat format.")
    return n


def write_config(base: str, data: Path, out: Path, iters: int, rank: int,
                 layers: int, batch: int, max_seq: int) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    cfg = out / "lora_config.yaml"
    cfg.write_text(
        f"""# MLX-LM LoRA config  (mlx_lm.lora --config {cfg})
model: "{base}"
train: true
data: "{data}"
adapter_path: "{out / 'adapters'}"
fine_tune_type: lora
num_layers: {layers}
iters: {iters}
batch_size: {batch}
max_seq_length: {max_seq}
learning_rate: 1.0e-4
steps_per_report: 20
steps_per_eval: 200
save_every: 200
grad_checkpoint: true
seed: 7
lora_parameters:
  rank: {rank}
  scale: 20.0
  dropout: 0.05
"""
    )
    return cfg


def main(argv=None):
    ap = argparse.ArgumentParser(description="LoRA fine-tune on the Mac (MLX-LM).")
    ap.add_argument("--model", default=DEFAULT_BASE, help="base model (an MLX/HF repo)")
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--iters", type=int, default=800)
    ap.add_argument("--rank", type=int, default=8)
    ap.add_argument("--layers", type=int, default=8, help="how many top layers get LoRA")
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--max-seq", type=int, default=2048)
    ap.add_argument("--run", action="store_true", help="actually run mlx_lm.lora (needs a Mac)")
    args = ap.parse_args(argv)

    data, out = Path(args.data), Path(args.out)
    n = _check_data(data)
    cfg = write_config(args.model, data, out, args.iters, args.rank,
                       args.layers, args.batch, args.max_seq)
    print(f"Training data: {n} examples in {data}")
    print(f"LoRA config written: {cfg}")
    cmd = [sys.executable, "-m", "mlx_lm.lora", "--config", str(cfg)]
    print("\nRun this on the Mac (after `pip install mlx-lm`):\n  " + " ".join(cmd))
    print(f"\nThe adapter lands in {out / 'adapters'}.")
    print("Then: `python -m finetune export` to turn it into an Ollama model,")
    print("and  `python -m finetune eval` to see before-vs-after.")

    if args.run:
        if not shutil.which(sys.executable) or subprocess.run(
                [sys.executable, "-c", "import mlx_lm"], capture_output=True).returncode != 0:
            raise SystemExit("mlx-lm isn't installed here (it's Apple-Silicon only). "
                             "Run the printed command on the Mac.")
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
