"""Turn a fine-tuned model into an Ollama model the brain can call.

Ollama runs GGUF files. There are two ways to get one, and this script handles
the last mile for both -- it writes the Modelfile (with the SAME system prompt
the model was trained on) and runs `ollama create`:

  Colab/Unsloth route:  you already have a merged .gguf -> pass --gguf PATH.
  Mac/MLX route:        you have a LoRA adapter folder -> pass --mlx-adapter DIR
                        (and --base the MLX repo). This fuses the adapter into
                        the base (mlx_lm.fuse) and then needs llama.cpp's
                        convert step to make the .gguf; the script prints those
                        commands when the tools aren't present, so nothing fails
                        silently.

The Modelfile pins qwen's chat template and our system prompt, so `ollama run
brain-qwen-ft` behaves exactly like the training data and like brain.py's
library answers.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from finetune.prompt import SYSTEM  # noqa: E402

OUT = ROOT / "finetune_out"
DEFAULT_NAME = "brain-qwen-ft"


def modelfile_text(gguf: Path) -> str:
    sys_escaped = SYSTEM.replace('"""', '\\"\\"\\"')
    return (
        f"FROM {gguf}\n\n"
        f'TEMPLATE """{{{{ if .System }}}}<|im_start|>system\n'
        f"{{{{ .System }}}}<|im_end|>\n{{{{ end }}}}{{{{ if .Prompt }}}}<|im_start|>user\n"
        f"{{{{ .Prompt }}}}<|im_end|>\n{{{{ end }}}}<|im_start|>assistant\n"
        f'{{{{ .Response }}}}<|im_end|>\n"""\n\n'
        f'SYSTEM """{sys_escaped}"""\n\n'
        "PARAMETER temperature 0.2\n"
        "PARAMETER top_p 0.9\n"
        'PARAMETER stop "<|im_end|>"\n'
    )


def write_modelfile(gguf: Path, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    mf = out / "Modelfile"
    mf.write_text(modelfile_text(gguf.resolve()))
    return mf


def _fuse_mlx(adapter: Path, base: str, out: Path) -> Path:
    """Run mlx_lm.fuse to merge the adapter into the base (Mac only)."""
    fused = out / "fused_model"
    cmd = [sys.executable, "-m", "mlx_lm.fuse", "--model", base,
           "--adapter-path", str(adapter), "--save-path", str(fused)]
    has_mlx = subprocess.run([sys.executable, "-c", "import mlx_lm"],
                             capture_output=True).returncode == 0
    if not has_mlx:
        print("mlx-lm not here (Apple-Silicon only). On the Mac, run:\n  " + " ".join(cmd))
        print("\nThen convert the fused model to GGUF with llama.cpp:")
        print("  git clone https://github.com/ggerganov/llama.cpp")
        print(f"  python llama.cpp/convert_hf_to_gguf.py {fused} "
              f"--outfile {out / 'brain-qwen-ft.gguf'} --outtype q4_k_m")
        print(f"\nFinally: python -m finetune export --gguf {out / 'brain-qwen-ft.gguf'}")
        raise SystemExit(0)
    subprocess.run(cmd, check=True)
    return fused


def main(argv=None):
    ap = argparse.ArgumentParser(description="Make an Ollama model from the fine-tune.")
    ap.add_argument("--gguf", help="a merged .gguf (Colab/Unsloth or after llama.cpp convert)")
    ap.add_argument("--mlx-adapter", help="a LoRA adapter folder from train-mac (Mac route)")
    ap.add_argument("--base", default="mlx-community/Qwen2.5-Coder-7B-Instruct-4bit",
                    help="base model for the MLX fuse step")
    ap.add_argument("--name", default=DEFAULT_NAME, help="Ollama model name to create")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args(argv)
    out = Path(args.out)

    if not args.gguf and not args.mlx_adapter:
        raise SystemExit("Give --gguf PATH (Colab route) or --mlx-adapter DIR (Mac route).")

    if args.mlx_adapter and not args.gguf:
        _fuse_mlx(Path(args.mlx_adapter), args.base, out)  # exits with next-step commands

    gguf = Path(args.gguf)
    if not gguf.is_file():
        raise SystemExit(f"GGUF not found: {gguf}")
    mf = write_modelfile(gguf, out)
    print(f"Wrote Modelfile: {mf}")
    cmd = ["ollama", "create", args.name, "-f", str(mf)]
    if shutil.which("ollama"):
        print("Creating the Ollama model:\n  " + " ".join(cmd))
        subprocess.run(cmd, check=True)
        print(f"\nDone. Use it with:  ollama run {args.name}")
        print(f"Or point the brain at it:  LIBRARY_LLM_MODEL={args.name} python brain.py --library \"...\"")
    else:
        print("Ollama isn't on this machine. On the Mac, run:\n  " + " ".join(cmd))
        print(f"Then set LIBRARY_LLM_MODEL={args.name} (or LLM_MODEL) to use it.")


if __name__ == "__main__":
    main()
