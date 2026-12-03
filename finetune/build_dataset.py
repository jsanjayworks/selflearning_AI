"""Turn the offline library's markdown into RAG-style training examples.

Each example is one chat exchange:

    system  -> finetune/prompt.py SYSTEM (the format + grounding rules)
    user    -> "Context:\n[1] <page>...\n\nQuestion: <q>"
    assistant -> a grounded answer: explanation, commands, Source line
                 (or, for a negative example, an honest "not covered").

How the assistant answers are produced (and why this way)
---------------------------------------------------------
We have no reliable "teacher" model we can run for free and offline, and the
whole point is to keep the model *grounded*. So by default the answers are
built deterministically from the very chunks shown in the context: the
explanation is drawn from the page's own prose, the commands are the code
blocks already in that page, and the Source line is the page's header. That
makes every training answer provably contained in its context -- the model
cannot learn to say anything the context didn't support, which is exactly the
habit we want. (Pass --teacher ollama to have a local qwen rewrite the prose
more naturally; it is still told to use only the context. Off by default so a
build is free, offline and repeatable.)

Negative examples (context that does NOT answer the question) are mixed in so
the model learns to decline instead of guessing. Their share is --negatives.

Nothing here downloads anything. Run the library's download+convert first, or
point --md-dir at a folder of converted markdown.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from finetune.prompt import SYSTEM, build_user_turn  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / "finetune_data"

# ----------------------------------------------------------------- markdown
FENCE = re.compile(r"```[^\n]*\n.*?\n```", re.S)
HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$", re.M)
YAML_LINK = re.compile(r"\[([^\]]+)\]\((?:[^)]+)\)")  # keep link text, drop target


def strip_markdown_noise(text: str) -> str:
    text = YAML_LINK.sub(r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)       # images
    text = re.sub(r"<[^>]+>", "", text)                    # stray html tags
    text = re.sub(r"[*_`>#]+", lambda m: m.group(0) if "`" in m.group(0) else "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def code_blocks(text: str) -> List[str]:
    out = []
    for m in FENCE.finditer(text):
        block = m.group(0)
        inner = block.split("\n", 1)[1].rsplit("\n```", 1)[0].strip()
        # keep short, command-shaped blocks; skip giant dumps and prose-only fences
        if inner and len(inner) <= 1500 and inner.count("\n") <= 25:
            out.append(block.strip())
    return out


def lead_sentences(prose: str, n: int = 3, limit: int = 600) -> str:
    prose = FENCE.sub("", prose)
    prose = strip_markdown_noise(prose)
    prose = re.sub(r"\s+", " ", prose).strip()
    if not prose:
        return ""
    sents = re.split(r"(?<=[.!?])\s+", prose)
    out = " ".join(sents[:n]).strip()
    return out[:limit].rsplit(" ", 1)[0] + ("..." if len(out) > limit else "")


# --------------------------------------------------------------- page model
class Page:
    __slots__ = ("title", "source_title", "source_url", "licence", "topics", "body", "rel")

    def __init__(self, meta: Dict[str, str], body: str, rel: str):
        self.title = (meta.get("title") or "").strip()
        self.source_title = (meta.get("source") or "").strip()
        self.source_url = (meta.get("source_url") or "").strip()
        self.licence = (meta.get("licence") or "").strip()
        self.topics = (meta.get("topics") or "").strip()
        self.body = body
        self.rel = rel

    def as_chunk(self, text: str) -> dict:
        return {"title": self.title, "source_title": self.source_title,
                "source_url": self.source_url, "licence": self.licence, "text": text}


class Section:
    """A heading and the text under it, within one page."""
    def __init__(self, page: Page, heading: str, text: str):
        self.page = page
        self.heading = heading.strip()
        self.text = text.strip()
        self.code = code_blocks(text)
        self.prose = lead_sentences(text)


def read_pages(md_dir: Path) -> Iterator[Page]:
    from library.convert import parse_header
    for f in sorted(md_dir.rglob("*.md")):
        try:
            raw = f.read_text(errors="replace")
        except OSError:
            continue
        meta, body = parse_header(raw)
        if not body.strip():
            continue
        yield Page(meta, body, f.relative_to(md_dir).as_posix())


def sections(page: Page, min_chars: int = 200, max_chars: int = 2500) -> List[Section]:
    text = page.body
    marks = list(HEADING.finditer(text))
    out: List[Section] = []
    if not marks:
        if len(text) >= min_chars:
            out.append(Section(page, page.title or "Overview", text[:max_chars]))
        return out
    for i, m in enumerate(marks):
        start = m.end()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        chunk = text[start:end].strip()
        if len(chunk) < min_chars:
            continue
        out.append(Section(page, m.group(2), chunk[:max_chars]))
    return out


# ------------------------------------------------------------ question text
def questions_for(sec: Section) -> List[str]:
    h = re.sub(r"\s+", " ", sec.heading).strip(" :.-")
    h = YAML_LINK.sub(r"\1", h)
    if not h or len(h) > 120:
        return []
    page = sec.page.title
    qs = []
    low = h.lower()
    if sec.code:
        qs.append(f"What commands do I use for {h.lower()}?")
        qs.append(f"How do I {h[0].lower() + h[1:]}?" if h[:1].isalpha() else f"How do I do {h.lower()}?")
    qs.append(f"Explain {h.lower()}." if not low.startswith(("how", "what", "why")) else h + "?")
    if page and page.lower() not in low:
        qs.append(f"In {page}, {h.lower()}?")
    # de-dup, keep natural ones
    seen, out = set(), []
    for q in qs:
        q = re.sub(r"\?+", "?", q).strip()
        if q and q.lower() not in seen:
            seen.add(q.lower())
            out.append(q)
    return out[:2]


# --------------------------------------------------------- answer synthesis
def source_line(sec: Section) -> str:
    p = sec.page
    s = f"Source: {sec.heading} - {p.source_title}" if sec.heading != p.title else f"Source: {p.title} - {p.source_title}"
    if p.source_url:
        s += f" ({p.source_url})"
    return s


def grounded_answer(sec: Section) -> Optional[str]:
    expl = sec.prose
    if not expl or len(expl) < 40:
        return None
    parts = [expl]
    if sec.code:
        parts.append("\n".join(sec.code[:2]))
    parts.append(source_line(sec))
    return "\n\n".join(parts)


def negative_answer(topic_hint: str) -> str:
    return (
        "The retrieved pages don't cover this question, so I can't give commands "
        "for it from the library. Try re-indexing with a source that covers "
        f"{topic_hint}, or rephrase the question to match what's in the library."
    )


# ---------------------------------------------------------------- assembly
def context_with_distractors(sec: Section, distractors: List[Section], rng: random.Random,
                             k: int) -> List[dict]:
    chunks = [sec.page.as_chunk(f"## {sec.heading}\n{sec.text}")]
    for d in rng.sample(distractors, min(k, len(distractors))):
        chunks.append(d.page.as_chunk(f"## {d.heading}\n{d.text[:1200]}"))
    rng.shuffle(chunks)
    return chunks


def ex(user: str, answer: str, sec: Section, kind: str) -> dict:
    return {
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user},
            {"role": "assistant", "content": answer},
        ],
        "_meta": {"kind": kind, "page": sec.page.rel, "source": sec.page.source_title,
                  "licence": sec.page.licence, "topics": sec.page.topics},
    }


def build(md_dirs: List[Tuple[str, Path]], out_dir: Path, negatives: float,
          distractors: int, seed: int, max_examples: Optional[int]) -> dict:
    rng = random.Random(seed)
    all_sections: List[Section] = []
    for name, d in md_dirs:
        if not d.exists():
            print(f"  (skip {name}: {d} not found)")
            continue
        n0 = len(all_sections)
        for page in read_pages(d):
            all_sections.extend(s for s in sections(page) if s.prose)
        print(f"  {name}: {len(all_sections) - n0} usable sections")
    if len(all_sections) < 4:
        raise SystemExit(
            "Not enough converted library markdown to build a training set. "
            "Run `python -m library download` then `python -m library convert` "
            "first, or pass --md-dir <folder of .md>.")

    rng.shuffle(all_sections)
    # split by page so a page never spans train/test
    by_page: Dict[str, List[Section]] = {}
    for s in all_sections:
        by_page.setdefault(s.page.rel, []).append(s)
    pages = list(by_page)
    rng.shuffle(pages)
    n_test = max(1, len(pages) // 10)
    n_val = max(1, len(pages) // 10)
    test_pages = set(pages[:n_test])
    val_pages = set(pages[n_test:n_test + n_val])

    buckets: Dict[str, List[dict]] = {"train": [], "valid": [], "test": []}

    def split_of(rel: str) -> str:
        return "test" if rel in test_pages else "valid" if rel in val_pages else "train"

    pos = 0
    for sec in all_sections:
        ans = grounded_answer(sec)
        if not ans:
            continue
        for q in questions_for(sec):
            others = [s for s in all_sections if s.page.rel != sec.page.rel]
            chunks = context_with_distractors(sec, others, rng, distractors)
            user = build_user_turn(q, chunks)
            buckets[split_of(sec.page.rel)].append(ex(user, ans, sec, "positive"))
            pos += 1
            if max_examples and pos >= max_examples:
                break
        if max_examples and pos >= max_examples:
            break

    # negatives: question from page A, context only from unrelated pages
    want_neg = int(pos * negatives)
    neg = 0
    secs_with_q = [s for s in all_sections if questions_for(s) and grounded_answer(s)]
    rng.shuffle(secs_with_q)
    for sec in secs_with_q:
        if neg >= want_neg:
            break
        qs = questions_for(sec)
        if not qs:
            continue
        others = [s for s in all_sections
                  if s.page.rel != sec.page.rel and s.page.source_title != sec.page.source_title]
        if len(others) < max(1, distractors):
            continue
        chunks = [o.page.as_chunk(f"## {o.heading}\n{o.text[:1200]}")
                  for o in rng.sample(others, max(1, distractors))]
        user = build_user_turn(qs[0], chunks)
        hint = sec.page.topics or sec.heading.lower()
        buckets[split_of(sec.page.rel)].append(ex(user, negative_answer(hint), sec, "negative"))
        neg += 1

    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for split, rows in buckets.items():
        rng.shuffle(rows)
        # training files: pure chat messages (what MLX-LM / Unsloth read)
        with (out_dir / f"{split}.jsonl").open("w") as f:
            for r in rows:
                f.write(json.dumps({"messages": r["messages"]}, ensure_ascii=False) + "\n")
        # sidecar: provenance + licence per row, kept OUT of training
        with (out_dir / f"{split}.meta.jsonl").open("w") as f:
            for r in rows:
                f.write(json.dumps(r["_meta"], ensure_ascii=False) + "\n")
        counts[split] = len(rows)
    (out_dir / "LICENSES.txt").write_text(_licence_report(all_sections))
    return {"counts": counts, "positives": pos, "negatives": neg,
            "sources": sorted({s.page.source_title for s in all_sections})}


def _licence_report(secs: List[Section]) -> str:
    lic: Dict[str, str] = {}
    for s in secs:
        lic.setdefault(s.page.source_title, s.page.licence)
    lines = ["Training examples are derived from these sources. Each source's",
             "licence governs the text taken from it. Keep this file with the data.", ""]
    for name in sorted(lic):
        lines.append(f"- {name}: {lic[name]}")
    return "\n".join(lines) + "\n"


def default_md_dirs() -> List[Tuple[str, Path]]:
    """The converted library folders, mirroring library.index.library_files."""
    try:
        from library import config, convert, parts
        from library.sources import SOURCES
    except Exception as e:
        print(f"  (library package not importable: {e})")
        return []
    dirs = [("start-here", config.MD_DIR / "start-here")]
    for s in SOURCES:
        if s.index and s.converter and convert.is_converted(s):
            try:
                dirs.append((s.name, parts.md_dir(s)))
            except Exception:
                pass
    return dirs


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build RAG training examples from the library.")
    ap.add_argument("--md-dir", action="append", default=[],
                    help="folder of converted .md to read (repeatable). Default: the whole library.")
    ap.add_argument("--out", default=str(DATA_DIR), help="output folder (kept out of git)")
    ap.add_argument("--negatives", type=float, default=0.25, help="negatives as a share of positives")
    ap.add_argument("--distractors", type=int, default=2, help="extra unrelated chunks per context")
    ap.add_argument("--max-examples", type=int, default=None, help="cap positives (for a quick build)")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args(argv)

    if args.md_dir:
        md_dirs = [(Path(d).name, Path(d)) for d in args.md_dir]
    else:
        md_dirs = default_md_dirs()
    if not md_dirs:
        raise SystemExit("No markdown to read. Convert the library first or pass --md-dir.")

    print("Reading converted markdown:")
    stats = build(md_dirs, Path(args.out), args.negatives, args.distractors, args.seed, args.max_examples)
    print("\nBuilt training set:")
    for split, n in stats["counts"].items():
        print(f"  {split:5}: {n} examples")
    print(f"  (positives {stats['positives']}, negatives {stats['negatives']})")
    print(f"  sources: {', '.join(stats['sources'])}")
    print(f"  written to {args.out}  (train.jsonl / valid.jsonl / test.jsonl + .meta + LICENSES.txt)")


if __name__ == "__main__":
    main()
