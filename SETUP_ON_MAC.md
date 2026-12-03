# Running the Second Brain on the Mac (16GB Apple Silicon)

This runs the second brain on a friend's Mac and makes it reachable from your
own machine over Tailscale. Two ways: hand it to **Claude Code** (automated),
or follow the **manual steps**.

---

## Option A — Hand it to Claude Code (automated)

On the Mac, make sure Claude Code is installed and logged in, then open `claude`
and paste this prompt:

> **Set up a local AI "second brain" on this Mac (Apple Silicon, 16GB RAM) and make it reachable remotely. Do everything start to finish, fixing any errors you hit.**
>
> **What it is:** a RAG system — my markdown/PDF notes + a local LLM that answers from them. Code: public repo `https://github.com/jsanjayworks/selflearning_AI`. Stack: FastAPI + LlamaIndex + ChromaDB + Ollama. Keep everything in my home folder, never system directories.
>
> **1. Install prerequisites** with Homebrew (install Homebrew first if missing): `ollama`, `python`, `git`, `tmux`, `tailscale`.
>
> **2. Set up Tailscale (remote access):**
> - Start the Tailscale daemon (`sudo brew services start tailscale`).
> - Run `sudo tailscale up` and **show me the login URL it prints** — I'll open it in a browser and log in to our shared Tailscale account.
> - After I've logged in, run `tailscale ip -4` and **tell me the Mac's Tailscale IP** (looks like `100.x.x.x`).
>
> **3. Pull the models with Ollama:** `qwen2.5-coder:14b` (main), `qwen2.5-coder:7b` (fallback), `nomic-embed-text` (embeddings).
>
> **4. Clone + set up the project:**
> - `git clone https://github.com/jsanjayworks/selflearning_AI ~/selflearning_AI`, cd in.
> - Copy `.env.example` to `.env`; set `LLM_MODEL=qwen2.5-coder:14b` and `EMBED_MODEL=nomic-embed-text`.
> - Create a Python venv, activate it, `pip install -r requirements.txt`.
>
> **5. Ingest + test:** run `python brain.py ingest`, then `python brain.py "what is this second brain for?"` and confirm it answers.
>
> **6. Run the server** in a tmux session named `brain`: `uvicorn app:app --host 0.0.0.0 --port 8000`. Tell me how to reconnect to that session.
>
> **7. If 14B is too slow or runs out of memory,** switch `.env` to `qwen2.5-coder:7b` and tell me you did.
>
> **8. Final summary:** what's installed, the Tailscale IP + port to reach it (e.g. `http://100.x.x.x:8000`), how to add notes, and how to start/stop the server.

**Human steps you still do yourself:**
1. Click the Tailscale login URL on the Mac and sign in to the shared account.
2. Do the same Tailscale login on *your* machine, so you're both on the network.

---

## Option B — Manual steps

```bash
# 1. prerequisites (Homebrew first if needed)
brew install ollama python git tmux tailscale

# 2. tailscale
sudo brew services start tailscale
sudo tailscale up          # open the printed URL, log in to the shared account
tailscale ip -4            # note the 100.x.x.x address

# 3. models
ollama pull qwen2.5-coder:14b
ollama pull qwen2.5-coder:7b
ollama pull nomic-embed-text

# 4. project
git clone https://github.com/jsanjayworks/selflearning_AI ~/selflearning_AI
cd ~/selflearning_AI
cp .env.example .env
# edit .env: LLM_MODEL=qwen2.5-coder:14b , EMBED_MODEL=nomic-embed-text
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 5. ingest + test
python brain.py ingest
python brain.py "what is this second brain for?"

# 6. run the server (survives logout)
tmux new -s brain
uvicorn app:app --host 0.0.0.0 --port 8000
#   detach with Ctrl-b then d ; reattach with: tmux attach -t brain
```

---

## Using it after setup

- **Reach it from your machine** (once both are on Tailscale): open
  `http://<mac-tailscale-ip>:8000` in a browser, or:
  ```bash
  curl -X POST http://<mac-tailscale-ip>:8000/chat \
       -H "Content-Type: application/json" \
       -d '{"question": "summarize my Linux notes"}'
  ```
- **Add knowledge:** drop `.md` or `.pdf` files into `notes/`, then re-run
  `python brain.py ingest` (or `POST /ingest`).
- **If the 14B model is sluggish:** set `LLM_MODEL=qwen2.5-coder:7b` in `.env`.
