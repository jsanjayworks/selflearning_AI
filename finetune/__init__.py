"""Fine-tuning pipeline for the Second Brain's hacking library.

Goal: a LoRA adapter on top of a qwen2.5-coder model that makes the brain
*use your retrieved library pages well* — answer in one clean shape (short
explanation, then the exact commands, then the source it used), and say plainly
when the retrieved pages don't cover the question instead of inventing commands.

It does NOT try to stuff security facts into the model's weights. The facts
still come from RAG at answer time; the adapter only teaches the model the
format and the habit of staying grounded in what RAG hands it.

Steps (see the README section "Fine-tuning the brain"):

    python -m finetune build        # library markdown -> training examples (JSONL)
    python -m finetune train-mac    # LoRA on the Mac with MLX-LM  (prints the command)
    #   or a free Google Colab GPU  (finetune/colab_unsloth.md)
    python -m finetune export       # fuse the adapter -> an Ollama model (Modelfile)
    python -m finetune eval         # before-vs-after on held-out questions
"""
