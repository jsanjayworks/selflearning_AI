# Second Brain 🧠

A private, local AI knowledge base. Drop in your notes, then chat with them —
answers come from **your** notes, with sources, and nothing leaves the machine.

**Stack:** FastAPI · LlamaIndex · ChromaDB (vector store) · Ollama (local LLM + embeddings)

```
Notes (.md / .pdf)  ->  chunk  ->  embed  ->  ChromaDB
Your question       ->  embed  ->  find top chunks  ->  LLM  ->  answer + sources
```

---

## 1. Prerequisites (on the machine that runs it — the Mac)

Install Ollama and pull the two models the brain uses:

```bash
# install Ollama (macOS)
curl -fsSL https://ollama.com/install.sh | sh    # or: brew install ollama

ollama pull qwen2.5            # the model that answers (swap for any you like)
ollama pull nomic-embed-text  # turns your notes into vectors
```

## 2. Set up the project

```bash
cd second-brain
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env           # tweak models/paths if you want
```

## 3. Add notes and index them

Put any `.md` or `.pdf` files in the `notes/` folder, then:

```bash
python brain.py ingest
```

## 4. Use it

**From the terminal (quickest test):**
```bash
python brain.py "what did I note about SQL injection?"
```

**As an API server:**
```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```
Then from your own device:
```bash
curl -X POST localhost:8000/chat -H "Content-Type: application/json" \
     -d '{"question": "summarize my Linux notes"}'
```

---

## Offline security library

A second, much bigger knowledge base sitting next to your notes: the open
hacking guides, attack knowledge bases, exploits, CVEs and Linux/networking
foundations, all downloaded once so the brain still works with no internet.
It is built by `python -m library ...` and kept in `library_data/` (not in git,
and never mixed with your own `notes/`).

```
download  ->  library_data/raw/     (untouched files, readable in any editor)
convert   ->  library_data/md/      (markdown, a header on every page: source, licence, date)
index     ->  chroma_db/  collection "library"   (your notes stay in "second_brain")
Kiwix ZIMs -> library_data/zim/     (Wikipedia, Stack Exchange: searched in place, see below)
(Part 2, if you set one up, has the same raw/, md/ and zim/ folders.)
```

### What's in it

Sizes were measured on 3 Dec 2026 where I could download the source; the rest
are marked *est.* The download script always checks the real size (or a safe
estimate) against your free disk before it starts.

| Group | Sources | Licence | Raw size |
|---|---|---|---|
| Guides | HackTricks, HackTricks Cloud | CC BY-NC 4.0 | 28 MB + 32 MB |
| | PayloadsAllTheThings | MIT | 2 MB |
| | The Hacker Recipes | GPL-3.0 | 3 MB |
| | OWASP Testing Guide, Cheat Sheets, Mobile Testing Guide | CC BY-SA 4.0 | 3 + 4 + 9 MB |
| | GTFOBins, LOLBAS | GPL-3.0 | 2 + 2 MB |
| | MITRE ATT&CK (enterprise, mobile, ICS) | MITRE terms of use | 75 MB |
| | Atomic Red Team | MIT | 8 MB |
| | MITRE CWE, CAPEC | MITRE terms of use | about 20 MB, est. |
| Exploits | Exploit-DB (~48,000 exploits and shellcodes) | GPL-2.0, each exploit keeps its author's terms | 361 MB |
| | CVE List (every published CVE, JSON 5; looked up by ID, not embedded) | CVE Program terms of use | 3 to 6 GB, est. |
| | CISA Known Exploited Vulnerabilities | CC0 | 2 MB |
| Foundations | tldr pages | CC BY 4.0 | 39 MB |
| | Linux man-pages | free licences per page | about 50 MB, est. |
| | All IETF RFCs (text) | IETF Trust | about 0.7 GB, est. |
| | Python docs (plain text) | PSF | about 50 MB, est. |
| | *Computer Networks: A Systems Approach* (book) | CC BY 4.0 | 3 MB |
| | ArchWiki (Kiwix ZIM) | GFDL 1.3+ | about 150 MB, est. |
| Wordlists | SecLists (kept as files, **not** indexed) | MIT | about 2 GB, est. |
| Optional | Wikipedia English with images (Kiwix) | CC BY-SA 4.0 / GFDL | about 115 GB, est. |
| | Stack Exchange (Kiwix, Oct 2026 editions): Information Security 419 MB, Unix & Linux 1.2 GB, Server Fault 1.5 GB, Super User 3.7 GB, Ask Ubuntu 2.6 GB, Network Engineering 124 MB, Reverse Engineering 110 MB, Cryptography 177 MB | CC BY-SA 4.0 | about 10 GB |

Licences are written into every converted page. HackTricks is non-commercial
only, which is fine for personal study; don't republish it in a paid product.

### Disk you need

| Build | Raw | Markdown | Vector index | Total |
|---|---|---|---|---|
| Core (no `--optional`) | ~10 GB | ~3 GB | ~21 GB | **~33 GB** |
| Core + optional Kiwix archives | +~125 GB | +~1 GB (small security sites only) | +~20 GB | **~180 GB** |

The index is the surprise: ChromaDB stores each chunk's text, its metadata, a
keyword index and the vector, so it came out at **16 times the size of the
markdown** (66 MB of guides gave a 1.07 GB index when I tested it). That's why
the CVE list (~300,000 pages) is not embedded: it would add about 30 GB. When a
question names a CVE, like *"is CVE-2021-44228 still a risk?"*, the brain opens
that CVE's page directly instead, which is more exact anyway. The RFCs are
about half of the core index; leave them out with `--only guides exploits
tldr man-pages python-docs networks-systems-approach archwiki` if space is tight.

On top of that the scripts always leave 15 GB free on each disk (change with
`LIBRARY_RESERVE_GB` in `.env`). Check with `python -m library plan` first, and
ask your friend before using 100+ GB on the Mac.

### Two storage parts

The ~180 GB is split into two parts so it can live on two disks (for example
the Mac's own disk and an external drive):

| Part | Holds | Size | Setting |
|---|---|---|---|
| **Part 1** | every core source, the indexed Stack Exchange sites, the smaller search-only Stack Exchange archives, all markdown, and the whole search index | **~65 GB** (limit 120 GB) | `LIBRARY_DIR` (default `library_data/`), `LIBRARY_PART1_GB=120` |
| **Part 2** | whatever doesn't fit under part 1's limit: in practice the Wikipedia archive | **~115 GB** | `LIBRARY_DIR_2` (empty = no part 2), `LIBRARY_PART2_GB=0` (0 = no limit) |

Sources are placed in priority order (what the brain needs most first) and go
to part 1 while they still fit under its limit. A single Kiwix file can't be
split, and Wikipedia alone is ~115 GB, so it goes to part 2. Each download
checks both the part's limit and the disk's free space before it starts.

To use a second disk, set in `.env`:

```bash
LIBRARY_DIR_2=/Volumes/External/library_data     # whatever your drive is called
```

Everything works with only part 1 plugged in: the brain, the index and the
CVE lookups all live there. If part 2 is missing, its downloads are skipped
with a message, and `/zim` just serves the archives it can see. A source that's
already downloaded stays in the part it's in, even if you change the settings.

### Keep the data out of GitHub

The repo holds only the scripts. The downloads, markdown and `chroma_db` index
are far too big for git (GitHub refuses any file over 100 MB, and the
Wikipedia archive is one 115 GB file), so `.gitignore` excludes
`library_data/`, `library_data_2/`, `chroma_db/`, `*.zim` and half-finished
downloads. As a second guard, `download`, `convert` and `index` refuse to
write into a folder inside the repo that git isn't ignoring. You never need a
paid GitHub plan for this.

### Run order

```bash
# once, inside the project's venv
pip install -r requirements-library.txt

python -m library plan                 # sizes + "does it fit?" for the core
python -m library download             # core sources (resumable; just rerun if it stops)
python -m library convert              # raw -> markdown (minutes)
python -m library index                # embed with nomic-embed-text (hours, resumable)

# later, if there's room:
python -m library plan --optional
python -m library download --optional
python -m library convert --optional   # converts the small security Stack Exchange sites
python -m library index --optional

python -m library status               # what's done so far
python -m library download --update    # refresh the git sources (guides, Exploit-DB)
```

Run the long steps inside `tmux` so they survive you disconnecting from SSH.
Every step is safe to stop and run again: downloads resume from where they
stopped, conversion rebuilds one source at a time, and indexing remembers
every finished batch in `library_data/state/index.sqlite`.

You only need `git` and `rsync` (both on macOS already). Man pages convert best
with `mandoc` (built into macOS); `pandoc` is optional.

**Rough run time on the 16 GB Apple Silicon Mac:** downloads depend on the
internet there (core is a few GB; Wikipedia alone is 100+ GB, so start it
overnight). Converting takes minutes. Indexing is the slow part: the core is
roughly 900,000 chunks of text (measured: 66 MB of guides made 47,403
chunks). At 50 to 150 chunks a second with `nomic-embed-text`, which is my
guess for this Mac and not measured, that's about 2 to 5 hours. The optional
Stack Exchange sites add about the same again. The RFCs are the biggest part;
index `--only guides exploits` first if you want to start using it sooner.

### Using it

```bash
python brain.py "how do I escalate privileges with sudo find?"            # notes + library
python brain.py --library "explain CVE-2021-44228"                         # library only (CVE page opened by ID)
python brain.py --notes "what did I write about nmap?"                     # your notes only
```

The API does the same: `POST /chat {"question": "...", "scope": "library"}`.
Every answer lists its sources with the full path of the page on disk, so
you can open the full page.

Start with the reading paths in `library/start_here/` (networking, Linux, web,
privilege escalation). They are indexed too, so you can ask *"what should I
read first for web security?"*

### Why Wikipedia and Stack Exchange are searched, not indexed

English Wikipedia is about 7 million articles. Embedding all of it with
`nomic-embed-text` on this Mac would take weeks and the index would be bigger
than the archive. Kiwix ZIM files already come with their own full-text search
index, so the server reads them in place:

- `GET /zim` lists your archives
- `GET /zim/search?q=arp+spoofing` searches all of them (add `&book=` for one)
- `GET /zim/<book>/<path>` opens a page

The small, security-focused Stack Exchange sites (Information Security,
Network Engineering, Reverse Engineering, Cryptography) and the ArchWiki are
*also* converted and indexed, so the brain can quote them in answers. Unix &
Linux, Server Fault, Super User and Ask Ubuntu are large and mostly general,
so they stay search-only. You can also open any of the ZIMs with the Kiwix app.

### If the internet really is gone

Everything you need to read is in the `raw/` and `md/` folders of each part
as plain files, even if Ollama or the index breaks. SecLists wordlists are in
`library_data/raw/seclists/`. The model only knows what's in the library, and a
14B model can still get details wrong, so check commands against the source
page it cites.

Only test systems you own or have written permission to test.

---

---

## Fine-tuning the brain (optional)

Plain RAG already answers from your library. Fine-tuning adds a small **LoRA
adapter** on top of qwen so answers come out in one clean shape every time —
a short explanation, then the exact commands, then the source page — and so the
model **says when the retrieved pages don't cover a question** instead of making
commands up. It does **not** cram security facts into the weights; the facts
still come from RAG. Run order:

```bash
pip install -r requirements-finetune.txt   # only needed to actually train

python -m finetune build        # library markdown -> training examples (JSONL)
python -m finetune train-mac    # LoRA on the Mac (MLX) — prints the command
#   or a free Colab GPU:  see finetune/colab_unsloth.md
python -m finetune export --gguf <merged.gguf>   # -> an Ollama model + Modelfile
python -m finetune eval         # before-vs-after on held-out questions
```

**Switch base ⇄ fine-tuned** — nothing is duplicated, the notes and the library
index are shared:

```bash
python brain.py --library "abuse SUID on find"        # base model, plain RAG
python -m finetune.ask_ft "abuse SUID on find"        # fine-tuned model
```

### How the training data is made
`finetune build` reads the converted library markdown and makes examples of the
form *(question + retrieved pages → a grounded answer)*. The answers are built
**from the very pages shown** — the explanation from the page's prose, the
commands from the code blocks already on it, the `Source:` line from its header
— so every training answer is provably contained in its context and can't teach
the model to invent. It mixes in **negative** examples (pages that *don't*
answer the question) so the model learns to decline. Each example keeps its
source and licence (`finetune_data/LICENSES.txt`). Pass `--teacher ollama` to
have a local qwen reword the prose; off by default so a build is free and
offline.

### Which model size
Fine-tune the **7B**, not the 14B. On a 16 GB Apple-Silicon Mac a 4-bit 7B plus
a LoRA run fits in ~10–12 GB; the 14B plus training state overflows 16 GB and
starts swapping. The adapter only teaches format and grounding, which a 7B
learns fine — keep the 14B as the plain-RAG answerer if you like.

### Time, disk, limits (honest)
- **Build:** seconds to a minute; the dataset is ~20 MB for ~6k examples.
- **Train:** a couple of hours on the Mac (800 steps), faster on a free Colab T4.
- **Disk:** base 7B ~4–5 GB, adapter a few MB, a merged GGUF ~4.5 GB. All of it
  is git-ignored (`finetune_data/`, `finetune_out/`, `*.gguf`, `*.safetensors`).
- **Limits:** the adapter improves *shape and honesty*, not knowledge. Wrong or
  outdated commands in a source page stay wrong — still check against the cited
  page. A 7B is a small model; keep RAG doing the heavy lifting.

Only test systems you own or have written permission to test.

## Running it on your friend's Mac (remote)

1. **Tailscale** on both machines (free) → gives the Mac an address you can reach.
2. **SSH** into the Mac, clone/copy this folder, do steps 1–3 above.
3. Start the server with `--host 0.0.0.0`, then hit `http://<mac-tailscale-ip>:8000`
   from your own device.
4. Keep it running after you log out: `tmux new -s brain` then start uvicorn inside it.

## Growing it later
- Swap `LLM_MODEL` in `.env` for a bigger model as you go.
- Add a web chat UI (e.g. point **Open WebUI** at this, or build a small page).
- Add auto-ingest (watch the notes folder) or connect it to an Obsidian vault.
