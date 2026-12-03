"""Before-vs-after: does the adapter actually make answers better?

Scores answers on held-out questions (finetune_data/test.jsonl) with cheap,
honest, automatic checks -- no second LLM judging:

  format    : positives end with a 'Source:' line and include a code block when
              the reference answer had one; negatives decline and show NO code.
  grounded  : every command line the answer prints also appears in the context
              it was given (so it isn't inventing commands).
  declines  : on negative items (context doesn't answer), the model says so.

It asks two Ollama models the same questions -- the base model and your
fine-tuned one -- and prints a side-by-side score. Point it at them with
--base-model / --ft-model (defaults: qwen2.5-coder:7b and brain-qwen-ft).

With no Ollama reachable, it runs a SELF-CHECK instead: it scores the reference
answers in the test file, proving the metrics work and showing the target the
fine-tuned model is being trained toward. It says clearly that no model was run.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from finetune.prompt import SYSTEM  # noqa: E402

DATA = ROOT / "finetune_data"
FENCE = re.compile(r"```[^\n]*\n(.*?)\n```", re.S)
DECLINE = re.compile(r"don'?t cover|not cover|can'?t (?:give|provide|answer)|no .*in the library|"
                     r"isn'?t in the|not in the (?:context|library|pages)", re.I)


# ----------------------------------------------------------------- metrics
def code_lines(text: str) -> List[str]:
    out = []
    for m in FENCE.finditer(text):
        out += [ln.strip() for ln in m.group(1).splitlines() if ln.strip()]
    return out


def has_source_line(text: str) -> bool:
    return bool(re.search(r"(?mi)^\s*Source:\s*\S", text))


def declined(text: str) -> bool:
    return bool(DECLINE.search(text))


def grounded_fraction(answer: str, context: str) -> float:
    """Share of the answer's command lines that appear in the context."""
    lines = code_lines(answer)
    if not lines:
        return 1.0
    ctx = context
    hit = sum(1 for ln in lines if ln in ctx or ln.lstrip("$# ").strip() in ctx)
    return hit / len(lines)


def score_one(answer: str, context: str, kind: str, ref_had_code: bool) -> dict:
    ans_code = bool(code_lines(answer))
    if kind == "negative":
        fmt = declined(answer) and not ans_code
        return {"format": fmt, "grounded": 1.0, "declines": declined(answer)}
    fmt = has_source_line(answer) and (ans_code if ref_had_code else True) and not declined(answer)
    return {"format": fmt, "grounded": grounded_fraction(answer, context),
            "declines": True}  # n/a for positives; counted only on negatives


# --------------------------------------------------------------- ollama io
def ollama_chat(host: str, model: str, system: str, user: str, timeout: float = 120) -> Optional[str]:
    body = json.dumps({"model": model, "stream": False,
                       "messages": [{"role": "system", "content": system},
                                    {"role": "user", "content": user}],
                       "options": {"temperature": 0.2}}).encode()
    req = urllib.request.Request(host.rstrip("/") + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())["message"]["content"]
    except (urllib.error.URLError, KeyError, TimeoutError, OSError):
        return None


def ollama_up(host: str) -> bool:
    try:
        urllib.request.urlopen(host.rstrip("/") + "/api/tags", timeout=3).read()
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ report
def load_test(n: Optional[int]):
    rows = [json.loads(l) for l in (DATA / "test.jsonl").open()]
    metas = [json.loads(l) for l in (DATA / "test.meta.jsonl").open()]
    items = list(zip(rows, metas))
    if n:
        items = items[:n]
    return items


def summarise(scores: List[dict], kinds: List[str]) -> dict:
    n = len(scores) or 1
    fmt = sum(s["format"] for s in scores) / n
    pos = [s for s, k in zip(scores, kinds) if k == "positive"]
    neg = [s for s, k in zip(scores, kinds) if k == "negative"]
    grounded = sum(s["grounded"] for s in pos) / (len(pos) or 1)
    declines = sum(s["declines"] for s in neg) / (len(neg) or 1)
    return {"format": fmt, "grounded": grounded, "declines": declines}


def run_model(items, host, model):
    scores, kinds = [], []
    for row, meta in items:
        user = row["messages"][1]["content"]
        ref = row["messages"][2]["content"]
        context = user.split("\n\nQuestion:")[0]
        ref_had_code = bool(code_lines(ref))
        ans = ollama_chat(host, model, SYSTEM, user)
        if ans is None:
            return None
        scores.append(score_one(ans, context, meta["kind"], ref_had_code))
        kinds.append(meta["kind"])
    return summarise(scores, kinds), scores


def self_check(items):
    scores, kinds = [], []
    for row, meta in items:
        user = row["messages"][1]["content"]
        ref = row["messages"][2]["content"]
        context = user.split("\n\nQuestion:")[0]
        ref_had_code = bool(code_lines(ref))
        scores.append(score_one(ref, context, meta["kind"], ref_had_code))
        kinds.append(meta["kind"])
    return summarise(scores, kinds)


def _row(label, s):
    return f"  {label:22} format {s['format']*100:5.1f}%   grounded {s['grounded']*100:5.1f}%   declines {s['declines']*100:5.1f}%"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Before-vs-after evaluation on held-out questions.")
    ap.add_argument("--base-model", default="qwen2.5-coder:7b")
    ap.add_argument("--ft-model", default="brain-qwen-ft")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--n", type=int, default=40, help="how many held-out items to test")
    args = ap.parse_args(argv)

    if not (DATA / "test.jsonl").is_file():
        raise SystemExit("No test set. Run `python -m finetune build` first.")
    items = load_test(args.n)
    print(f"Held-out items: {len(items)}  (format = right shape, grounded = commands came "
          f"from the context, declines = says so when the context can't answer)\n")

    if not ollama_up(args.host):
        print("No Ollama reachable, so no model was run. SELF-CHECK of the reference answers")
        print("(the target the fine-tune aims at — every reference is grounded by construction):")
        print(_row("target (reference)", self_check(items)))
        print("\nTo compare real models, run this on the Mac with Ollama up:")
        print(f"  python -m finetune eval --base-model {args.base_model} --ft-model {args.ft_model}")
        return

    print("Asking the base model...")
    base = run_model(items, args.host, args.base_model)
    print("Asking the fine-tuned model...")
    ft = run_model(items, args.host, args.ft_model)
    print()
    if base:
        print(_row(f"base: {args.base_model}", base[0]))
    else:
        print(f"  base model {args.base_model} didn't respond.")
    if ft:
        print(_row(f"fine-tuned: {args.ft_model}", ft[0]))
    else:
        print(f"  fine-tuned model {args.ft_model} didn't respond (create it with `finetune export`).")
    print("\nHigher is better on all three. The fine-tune should lift 'format' and 'declines'")
    print("most; 'grounded' starts high because the context already holds the commands.")


if __name__ == "__main__":
    main()
