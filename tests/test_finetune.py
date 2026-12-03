"""Tests for the fine-tuning pipeline (no GPU, no network, no Ollama).

They cover the pure logic: splitting markdown into usable sections, generating
grounded answers, mixing in negatives, holding pages out of the test split,
keeping licences, the eval scorers, and the Modelfile text.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from finetune import build_dataset as bd
from finetune import evaluate as ev
from finetune import export_ollama as ex
from finetune.prompt import SYSTEM, build_user_turn


SAMPLE = r"""---
title: "find"
source: "GTFOBins"
source_url: "https://gtfobins.github.io"
licence: "GPL-3.0"
retrieved: "2026-12-03"
original: "_gtfobins/find"
topics: "linux, privesc"
---
# find

The find binary can be used in several ways on a Linux system during an
authorised assessment. It is a standard tool, so it is often available.

## sudo
If find is allowed to run under sudo it keeps those elevated privileges for the
command it spawns, which is a common way to get a root shell during a test. This
works because the spawned process inherits the privileges of find itself.

```sh
sudo find . -exec /bin/sh \; -quit
```

## file-read
When find runs with higher privileges it can read files you otherwise could not,
by spawning a reader for each matched path. This is useful for reading protected
configuration files during an authorised review of a host.

```sh
find file.txt -exec cat {} \;
```
"""


def _md_dir(tmp_path: Path) -> Path:
    base = tmp_path / "md"
    # several pages per source so the 3-way page-held-out split is non-trivial
    for i in range(8):
        d = base / "gtfobins"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"find{i}.md").write_text(SAMPLE.replace('"find"', f'"find{i}"'))
        d2 = base / "owasp"
        d2.mkdir(parents=True, exist_ok=True)
        (d2 / f"xss{i}.md").write_text(
            SAMPLE.replace("GTFOBins", "OWASP").replace('"find"', f'"xss{i}"')
                  .replace("GPL-3.0", "CC BY-SA 4.0"))
    return base


def test_code_blocks_and_lead():
    assert bd.code_blocks("x\n```sh\nid\n```\n")[0].strip().startswith("```")
    assert "find binary" in bd.lead_sentences("The find binary can be used. More text here.")


def test_sections_split_on_headings(tmp_path):
    pages = list(bd.read_pages(_md_dir(tmp_path) / "gtfobins"))
    assert len(pages) == 8
    secs = bd.sections(pages[0])
    heads = {s.heading for s in secs}
    assert "sudo" in heads and "file-read" in heads
    sudo = next(s for s in secs if s.heading == "sudo")
    assert sudo.code and "find" in sudo.code[0]


def test_grounded_answer_has_shape(tmp_path):
    pages = list(bd.read_pages(_md_dir(tmp_path) / "gtfobins"))
    sec = next(s for s in bd.sections(pages[0]) if s.heading == "sudo")
    ans = bd.grounded_answer(sec)
    assert ans and "Source:" in ans and "```" in ans
    # answer's commands must come from the section (grounded by construction)
    assert ev.grounded_fraction(ans, f"## {sec.heading}\n{sec.text}") == 1.0


def test_build_writes_splits_and_licences(tmp_path):
    out = tmp_path / "out"
    stats = bd.build([("gtfobins", _md_dir(tmp_path) / "gtfobins"),
                      ("owasp", _md_dir(tmp_path) / "owasp")],
                     out, negatives=0.3, distractors=1, seed=1, max_examples=None)
    for split in ("train", "valid", "test"):
        assert (out / f"{split}.jsonl").is_file()
        assert (out / f"{split}.meta.jsonl").is_file()
    rows = [json.loads(l) for l in (out / "train.jsonl").open()]
    assert rows and rows[0]["messages"][0]["content"] == SYSTEM
    assert "GPL-3.0" in (out / "LICENSES.txt").read_text()
    assert stats["positives"] > 0


def test_build_holds_pages_out_of_test(tmp_path):
    # a page in test must not also appear in train
    out = tmp_path / "out"
    bd.build([("gtfobins", _md_dir(tmp_path) / "gtfobins"),
              ("owasp", _md_dir(tmp_path) / "owasp")],
             out, negatives=0.0, distractors=1, seed=3, max_examples=None)
    def pages(split):
        return {json.loads(l)["page"] for l in (out / f"{split}.meta.jsonl").open()}
    assert pages("test").isdisjoint(pages("train"))


def test_scorers():
    ctx = "## sudo\n```sh\nid\n```"
    good = "Explanation here.\n\n```sh\nid\n```\n\nSource: find - GTFOBins"
    assert ev.has_source_line(good)
    assert ev.score_one(good, ctx, "positive", ref_had_code=True)["format"]
    # invents a command not in context -> grounded drops
    bad = "Do this.\n\n```sh\nrm -rf /\n```\n\nSource: x - y"
    assert ev.grounded_fraction(bad, ctx) == 0.0
    # negative: must decline and show no code
    dec = "The retrieved pages don't cover this question."
    assert ev.score_one(dec, ctx, "negative", ref_had_code=False)["format"]
    assert ev.declined(dec)
    withcode = "Sure.\n\n```sh\nid\n```"
    assert not ev.score_one(withcode, ctx, "negative", ref_had_code=False)["format"]


def test_modelfile_embeds_system_and_path(tmp_path):
    gguf = tmp_path / "m.gguf"
    gguf.write_bytes(b"x")
    text = ex.modelfile_text(gguf)
    assert str(gguf.resolve()) in text or "m.gguf" in text
    assert "SYSTEM" in text and "Source:" in text  # our prompt made it in
    assert "<|im_end|>" in text


def test_build_user_turn_layout():
    u = build_user_turn("q?", [{"title": "T", "source_title": "S",
                                "source_url": "http://x", "text": "body"}])
    assert "Context:" in u and "[1] T - S (http://x)" in u and "Question: q?" in u


def test_build_refuses_empty(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit):
        bd.build([("empty", empty)], tmp_path / "o", 0.2, 1, 1, None)
