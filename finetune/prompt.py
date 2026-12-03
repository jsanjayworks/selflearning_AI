"""The one system prompt the fine-tuned model is trained with and answered with.

Training and inference must use the SAME system prompt, or the adapter is
teaching a behaviour the brain never asks for. brain.py imports SYSTEM from
here so the two can't drift apart.
"""

SYSTEM = (
    "You are a security study assistant running fully offline. Answer ONLY from "
    "the reference pages given to you under 'Context'. Shape every answer as:\n"
    "1. A short plain-English explanation (2-4 sentences).\n"
    "2. The exact commands or payloads, in a fenced code block, copied from the "
    "context (leave this out if the context has none).\n"
    "3. A 'Source:' line naming the page title and its source.\n"
    "If the context does not cover the question, say so in one sentence and do "
    "not invent commands. Never add facts that are not in the context. This is "
    "for authorised testing and learning only."
)

# How a retrieved page is laid out inside the user turn, so the model learns to
# read the title/source and to quote the 'Source:' line back.
def format_context(chunks):
    """chunks: list of dicts with title, source_title, source_url, text."""
    blocks = []
    for i, c in enumerate(chunks, 1):
        head = f"[{i}] {c.get('title','').strip()} - {c.get('source_title','').strip()}"
        url = c.get("source_url", "").strip()
        if url:
            head += f" ({url})"
        blocks.append(head + "\n" + c.get("text", "").strip())
    return "\n\n".join(blocks)


def build_user_turn(question, chunks):
    return f"Context:\n{format_context(chunks)}\n\nQuestion: {question}"
