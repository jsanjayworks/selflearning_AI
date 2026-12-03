"""Command line for the offline security library.

    python -m library plan [--optional]          what each source is, sizes, disk check
    python -m library download [--optional] [--only NAME ...] [--update]
    python -m library convert  [--optional] [--only NAME ...] [--force]
    python -m library index    [--optional] [--only NAME ...] [--batch N]
    python -m library status                     what's downloaded / converted / indexed

--only takes source names or group names (guides, exploits, foundations,
wordlists, optional).
"""
from __future__ import annotations

import argparse
import sys

from . import config
from .config import GB, human
from .sources import GROUPS, select

# Rough ratios measured on samples (see README): markdown text vs raw download,
# and ChromaDB index size vs markdown text.
from .parts import INDEX_RATIO   # measured, see parts.py
from .convert import est_text_gb


def cmd_plan(args) -> int:
    from . import download, parts
    sources = select(args.only, args.optional)
    placement = parts.plan()
    print(f"{'source':26} {'group':12} {'part':>4} {'raw GB':>7} {'index?':>7}  licence")
    for s in sources:
        idx = ("yes" if s.index and s.converter else "by ID" if s.options.get("lookup")
               else "serve" if s.kind == "kiwix" else "no")
        state = " (downloaded)" if download.is_done(s) else ""
        print(f"{s.name:26} {s.group:12} {placement[s.name]:>4} {s.est_gb:7.2f} {idx:>7}  {s.licence}{state}")

    fits = True
    for part in (1, 2):
        mine = [s for s in sources if placement[s.name] == part]
        if not mine:
            continue
        raw = sum(s.est_gb for s in mine)
        text = sum(est_text_gb(s) for s in mine if s.converter)
        index = sum(est_text_gb(s) for s in mine if s.index and s.converter) * INDEX_RATIO
        need = raw + text + index
        cap = parts.CAP_GB[part]
        print(f"\nPart {part}  (limit {f'{cap:.0f} GB' if cap else 'none'})")
        print(f"  Raw downloads   ~{raw:6.1f} GB")
        print(f"  Markdown copy   ~{text:6.1f} GB")
        if part == 1:
            print(f"  Vector index    ~{index:6.1f} GB  (chroma_db, always with part 1)")
        print(f"  Total           ~{need:6.1f} GB")
        try:
            where = parts.part_dir(part)
        except parts.PartMissing:
            print("  Not set up: set LIBRARY_DIR_2 to a folder on the second disk, or these are skipped.")
            fits = False
            continue
        free = config.free_bytes(where) / GB
        print(f"  Folder          {where}  ({free:.1f} GB free, {config.RESERVE_GB:.0f} GB kept free)")
        if need + config.RESERVE_GB > free:
            print("  That doesn't fit on this disk.")
            fits = False
    if not fits:
        print("\nStart with the core (no --optional), use --only, or set up part 2.")
        return 1
    return 0


def cmd_download(args) -> int:
    from . import download
    return download.run(select(args.only, args.optional), update=args.update)


def cmd_convert(args) -> int:
    from . import convert
    return convert.run(select(args.only, args.optional), force=args.force)


def cmd_index(args) -> int:
    from . import index
    return index.run(select(args.only, args.optional), batch_files=args.batch)


def cmd_status(args) -> int:
    from . import download, convert, index
    done_index = index.indexed_counts()
    from . import parts
    for p in (1, 2):
        try:
            d = parts.part_dir(p)
            print(f"Part {p}: {d}  (free disk {human(config.free_bytes(d))})")
        except parts.PartMissing as e:
            print(f"Part {p}: not available ({e})")
    print(f"{'source':26} {'part':>4} {'download':>10} {'markdown':>10} {'indexed files':>14}")
    for s in select(None, optional=True):
        d = human(download.read_marker(s).get("bytes", 0)) if download.is_done(s) else "-"
        c = human(convert.est_text_gb(s) * GB) if convert.is_converted(s) else "-"
        i = (str(done_index.get(s.name, 0)) if s.index and s.converter
             else "by ID" if s.options.get("lookup") else "n/a")
        print(f"{s.name:26} {parts.part_of(s):>4} {d:>10} {c:>10} {i:>14}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m library", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, helptext in (
        ("plan", cmd_plan, "list sources, sizes and check the disk"),
        ("download", cmd_download, "download sources (resumable)"),
        ("convert", cmd_convert, "turn raw files into markdown with headers"),
        ("index", cmd_index, "embed the markdown into ChromaDB (resumable)"),
        ("status", cmd_status, "show progress"),
    ):
        sp = sub.add_parser(name, help=helptext)
        sp.set_defaults(fn=fn)
        if name != "status":
            sp.add_argument("--optional", action="store_true",
                            help="include the big Kiwix archives (Wikipedia, Stack Exchange)")
            sp.add_argument("--only", nargs="+", metavar="NAME",
                            help=f"only these sources or groups ({', '.join(GROUPS)})")
        if name == "download":
            sp.add_argument("--update", action="store_true", help="refresh git sources to their latest version")
        if name == "convert":
            sp.add_argument("--force", action="store_true", help="convert again even if already done")
        if name == "index":
            sp.add_argument("--batch", type=int, default=50, help="files per batch (default 50)")
    args = p.parse_args(argv)
    if args.cmd in ("download", "convert", "index"):
        from .parts import check_not_tracked
        check_not_tracked()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
