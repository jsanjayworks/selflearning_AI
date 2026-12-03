"""Offline security library for the Second Brain.

Run it in four steps (see the README section "Offline security library"):

    python -m library plan              # sizes, disk you need, what's done
    python -m library download          # fetch the core sources
    python -m library download --optional   # + Wikipedia / Stack Exchange ZIMs
    python -m library convert           # raw files -> markdown with headers
    python -m library index             # markdown -> ChromaDB "library" collection
"""
