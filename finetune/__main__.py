"""`python -m finetune <step>` dispatcher."""
import sys

STEPS = {
    "build": ("finetune.build_dataset", "main"),
    "train-mac": ("finetune.train_mlx", "main"),
    "export": ("finetune.export_ollama", "main"),
    "eval": ("finetune.evaluate", "main"),
}


def _usage():
    print("Usage: python -m finetune <step> [options]\n\nSteps:")
    print("  build       library markdown -> training examples (JSONL)")
    print("  train-mac   print/run the MLX-LM LoRA command for the Mac")
    print("  export      fuse the adapter into an Ollama model (+ Modelfile)")
    print("  eval        before-vs-after answers on held-out questions")
    print("\n(For a free GPU instead of the Mac, see finetune/colab_unsloth.md)")


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        _usage()
        sys.exit(0 if len(sys.argv) >= 2 else 1)
    step = sys.argv[1]
    if step not in STEPS:
        print(f"Unknown step: {step}\n")
        _usage()
        sys.exit(2)
    mod_name, fn = STEPS[step]
    import importlib
    mod = importlib.import_module(mod_name)
    getattr(mod, fn)(sys.argv[2:])


if __name__ == "__main__":
    main()
