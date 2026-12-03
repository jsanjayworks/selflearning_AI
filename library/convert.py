"""Convert step: raw downloads -> markdown under library_data/md/<source>/.

Every markdown file starts with a small header so you always know where a page
came from, even when you read it in a plain text editor:

    ---
    title: "Linux Privilege Escalation"
    source: "HackTricks"
    source_url: "https://book.hacktricks.wiki"
    licence: "CC BY-NC 4.0 ..."
    retrieved: "2026-12-03"
    original: "src/linux-hardening/privilege-escalation/README.md"
    topics: "privesc, linux"
    ---

The raw files stay untouched under raw/, so the library is still readable if
the model or the index ever breaks.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Tuple

from . import config, download
from .config import GB, NotEnoughSpace, ensure_space, human
from .sources import Source

# (relative output path, title, markdown body, original path)
Page = Tuple[str, str, str, str]

# Rough "markdown size / raw size" per converter, only for disk planning
# before a source has been converted.
TEXT_RATIO = {
    "markdown": 1.0, "gtfobins": 1.2, "lolbas": 1.0, "attack": 0.5, "cwe": 0.8, "capec": 0.8,
    "kev": 1.5, "exploitdb": 1.0, "cve": 0.3, "manpages": 1.2, "rfc": 1.0, "plaintext": 1.0,
    "rst": 1.0, "zim": 1.5,
}

MAX_CODE = 60_000          # characters of exploit code kept per page


def est_text_gb(src: Source) -> float:
    if is_converted(src):
        return config.dir_size(config.MD_DIR / src.name) / GB
    return src.est_gb * TEXT_RATIO.get(src.converter or "", 1.0)


def marker(src_name: str) -> Path:
    return config.STATE_DIR / "converted" / f"{src_name}.done"


def is_converted(src: Source) -> bool:
    return marker(src.name).exists()


# ------------------------------------------------------------ small helpers
def q(s: str) -> str:
    """Quote a value for the YAML header (JSON strings are valid YAML)."""
    return json.dumps(str(s), ensure_ascii=False)


def header(src: Source, title: str, original: str, retrieved: str) -> str:
    lines = [
        "---",
        f"title: {q(title)}",
        f"source: {q(src.title)}",
        f"source_url: {q(src.homepage)}",
        f"licence: {q(src.licence)}",
        f"retrieved: {q(retrieved)}",
        f"original: {q(original)}",
        f"topics: {q(', '.join(src.topics))}",
        "---",
        "",
    ]
    return "\n".join(lines)


def parse_header(text: str) -> Tuple[Dict[str, str], str]:
    """Split a converted file into (header fields, body)."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    meta = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            v = v.strip()
            try:
                v = json.loads(v)
            except ValueError:
                pass
            meta[k.strip()] = str(v)
    return meta, text[end + 5:]


def safe_rel(path: str, max_len: int = 150) -> str:
    """Make a path safe for any filesystem (and short enough for macOS)."""
    parts = []
    for part in path.replace("\\", "/").split("/"):
        part = re.sub(r"[^\w.\-]+", "_", part).strip("._") or "_"
        parts.append(part[:max_len])
    return "/".join(parts)


def first_heading(text: str) -> Optional[str]:
    m = re.search(r"^#{1,2}\s+(.+?)\s*#*\s*$", text, re.M)
    return m.group(1).strip() if m else None


def fence(code: str, lang: str = "") -> str:
    ticks = "```"
    while ticks in code:
        ticks += "`"
    return f"{ticks}{lang}\n{code.rstrip()}\n{ticks}"


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def render_value(value, depth: int = 0) -> str:
    """Render YAML/JSON data as readable markdown (used for GTFOBins and LOLBAS)."""
    pad = "  " * depth
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if k == "code" and isinstance(v, str):
                out.append(fence(v, "sh"))
            elif isinstance(v, (dict, list)):
                if v:
                    out.append(f"{pad}- **{k}:**\n{render_value(v, depth + 1)}")
                else:
                    out.append(f"{pad}- **{k}**")
            elif v is None:
                out.append(f"{pad}- **{k}**")
            else:
                sv = str(v)
                if "\n" in sv or k.lower() in ("command", "code"):
                    out.append(f"{pad}- **{k}:**\n\n{fence(sv, 'sh')}\n")
                else:
                    out.append(f"{pad}- **{k}:** {sv}")
        return "\n".join(out)
    if isinstance(value, list):
        return "\n".join(
            render_value(v, depth) if isinstance(v, (dict, list)) else f"{pad}- {v}" for v in value
        )
    return f"{pad}{value}"


# --------------------------------------------------------------- converters
def conv_markdown(src: Source, raw: Path) -> Iterator[Page]:
    root = raw / src.options.get("root", "")
    for f in sorted(root.rglob("*.md")):
        rel = f.relative_to(raw).as_posix()
        if "/.git/" in f"/{rel}" or f.name.upper().startswith("LICENSE"):
            continue
        text = f.read_text("utf-8", "replace")
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        text = re.sub(r"\{\{#include [^}]*\}\}", "", text)
        text = re.sub(r"\{\{#ref\}\}\s*(.*?)\s*\{\{#endref\}\}", r"(see \1)", text, flags=re.S)
        text = re.sub(r"\{\{#tabs?[^}]*\}\}|\{\{#endtabs?\}\}", "", text)
        text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"[image: \1]", text)
        text = re.sub(r"<img[^>]*>|</?figure[^>]*>|</?figcaption>", "", text)
        if len(text.strip()) < 40:
            continue
        title = first_heading(text) or f.stem.replace("-", " ").replace("_", " ")
        if f.stem.lower() == "readme" and not first_heading(text):
            title = f.parent.name
        out = f.relative_to(root).as_posix()
        yield safe_rel(out), title, text, rel


def _front_matter(text: str):
    import yaml
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            return yaml.safe_load(parts[1]) or {}, parts[2]
    return yaml.safe_load(text) or {}, ""


def conv_gtfobins(src: Source, raw: Path) -> Iterator[Page]:
    for f in sorted((raw / "_gtfobins").iterdir()):
        if not f.is_file():
            continue
        data, rest = _front_matter(f.read_text("utf-8", "replace"))
        name = f.stem if f.suffix == ".md" else f.name
        parts = [f"# {name}", "", f"GTFOBins entry for the `{name}` binary: ways it can be abused "
                 "to break out of restricted shells, escalate privileges, read or write files, "
                 "or transfer data.", ""]
        if isinstance(data, dict) and data.get("description"):
            parts += [str(data["description"]), ""]
        functions = data.get("functions", {}) if isinstance(data, dict) else {}
        for func, entries in functions.items():
            parts.append(f"## {func}")
            parts.append(render_value(entries))
            parts.append("")
        if rest.strip():
            parts.append(rest.strip())
        yield safe_rel(name) + ".md", f"GTFOBins: {name}", "\n".join(parts), f.relative_to(raw).as_posix()


def conv_lolbas(src: Source, raw: Path) -> Iterator[Page]:
    import yaml
    for f in sorted((raw / "yml").rglob("*.yml")):
        try:
            data = yaml.safe_load(f.read_text("utf-8", "replace")) or {}
        except yaml.YAMLError:
            continue
        name = data.get("Name", f.stem)
        parts = [f"# {name}", "", str(data.get("Description", "")), ""]
        for key in ("Commands", "Full_Path", "Code_Sample", "Detection", "Resources", "Acknowledgement"):
            if data.get(key):
                parts += [f"## {key.replace('_', ' ')}", render_value(data[key]), ""]
        rel = f.relative_to(raw / "yml").with_suffix(".md").as_posix()
        yield safe_rel(rel), f"LOLBAS: {name}", "\n".join(parts), f.relative_to(raw).as_posix()


def _ext_id(obj: dict) -> Tuple[str, str]:
    for ref in obj.get("external_references", []):
        if ref.get("source_name") in ("mitre-attack", "mitre-mobile-attack", "mitre-ics-attack") and ref.get("external_id"):
            return ref["external_id"], ref.get("url", "")
    return "", ""


def conv_attack(src: Source, raw: Path) -> Iterator[Page]:
    kinds = {"attack-pattern": "techniques", "intrusion-set": "groups", "malware": "software",
             "tool": "software", "course-of-action": "mitigations", "x-mitre-tactic": "tactics",
             "campaign": "campaigns"}
    for bundle in sorted(raw.rglob("*-attack.json")):
        domain = bundle.stem.replace("-attack", "")
        objs = json.loads(bundle.read_text("utf-8"))["objects"]
        live = {o["id"]: o for o in objs
                if not o.get("revoked") and not o.get("x_mitre_deprecated")}
        tactics = {o.get("x_mitre_shortname"): o.get("name") for o in live.values()
                   if o.get("type") == "x-mitre-tactic"}
        rels: Dict[str, List[Tuple[str, str]]] = {}
        for o in live.values():
            if o.get("type") == "relationship":
                s, t = live.get(o.get("source_ref")), live.get(o.get("target_ref"))
                if s and t:
                    rels.setdefault(t["id"], []).append((o["relationship_type"], s["id"]))
                    rels.setdefault(s["id"], []).append((o["relationship_type"] + "-out", t["id"]))
        for o in live.values():
            folder = kinds.get(o.get("type"))
            if not folder:
                continue
            eid, url = _ext_id(o)
            name = o.get("name", "")
            label = f"{eid} {name}".strip()
            parts = [f"# {label}", "", f"- **Type:** {folder[:-1]} ({domain} ATT&CK)"]
            if url:
                parts.append(f"- **Online:** {url}")
            phases = [tactics.get(p["phase_name"], p["phase_name"]) for p in o.get("kill_chain_phases", [])]
            if phases:
                parts.append(f"- **Tactics:** {', '.join(phases)}")
            for key, lab in (("x_mitre_platforms", "Platforms"), ("x_mitre_data_sources", "Data sources"),
                             ("aliases", "Aliases"), ("x_mitre_permissions_required", "Permissions required")):
                if o.get(key):
                    parts.append(f"- **{lab}:** {', '.join(o[key])}")
            parts += ["", o.get("description", "")]
            if o.get("x_mitre_detection"):
                parts += ["", "## Detection", o["x_mitre_detection"]]

            def linked(kind: str, heading: str):
                rows = []
                for rtype, other_id in rels.get(o["id"], []):
                    if rtype != kind:
                        continue
                    other = live[other_id]
                    oid, _ = _ext_id(other)
                    rows.append(f"- {oid} {other.get('name', '')}".rstrip())
                if rows:
                    parts.extend(["", f"## {heading}"] + sorted(set(rows))[:200])

            linked("mitigates", "Mitigations")
            linked("uses", "Used by")
            linked("uses-out", "Uses")
            linked("mitigates-out", "Mitigates")
            linked("subtechnique-of", "Sub-techniques")
            refs = [r.get("url") for r in o.get("external_references", []) if r.get("url")][:15]
            if refs:
                parts += ["", "## References"] + [f"- {u}" for u in refs]
            body = re.sub(r"\(Citation: [^)]*\)", "", "\n".join(parts))
            body = re.sub(r"</?code>", "`", body).replace("\\'", "'")
            fname = safe_rel(eid or o["id"])
            yield f"{domain}/{folder}/{fname}.md", label or name, body, f"{bundle.name}#{o['id']}"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_section(el) -> str:
    """Generic readable rendering of one CWE/CAPEC XML element."""
    children = list(el)
    if children and all(len(list(c)) or c.text for c in children) and len({_local(c.tag) for c in children}) == 1:
        return "\n".join(f"- {norm(' '.join(c.itertext()))}" for c in children if norm(' '.join(c.itertext())))
    return norm(" ".join(el.itertext()))


def conv_mitre_xml(src: Source, raw: Path, entry_tag: str, prefix: str) -> Iterator[Page]:
    for xml_file in sorted(raw.rglob("*.xml")):
        tree = ET.parse(xml_file)
        for el in tree.iter():
            if _local(el.tag) != entry_tag:
                continue
            if el.get("Status") == "Deprecated":
                continue
            eid = f"{prefix}-{el.get('ID')}"
            name = el.get("Name", "")
            parts = [f"# {eid}: {name}", ""]
            for k in ("Abstraction", "Structure", "Status", "Likelihood_Of_Attack", "Typical_Severity"):
                if el.get(k):
                    parts.append(f"- **{k.replace('_', ' ')}:** {el.get(k)}")
            for child in el:
                tag = _local(child.tag)
                if tag in ("Content_History", "References", "Notes"):
                    continue
                text = _xml_section(child)
                if text:
                    parts += ["", f"## {tag.replace('_', ' ')}", text]
            yield f"{eid}.md", f"{eid}: {name}", "\n".join(parts), f"{xml_file.name}#{eid}"


def conv_cwe(src: Source, raw: Path) -> Iterator[Page]:
    yield from conv_mitre_xml(src, raw, "Weakness", "CWE")


def conv_capec(src: Source, raw: Path) -> Iterator[Page]:
    yield from conv_mitre_xml(src, raw, "Attack_Pattern", "CAPEC")


def conv_kev(src: Source, raw: Path) -> Iterator[Page]:
    for f in raw.glob("*.json"):
        data = json.loads(f.read_text("utf-8"))
        for v in data.get("vulnerabilities", []):
            cve = v.get("cveID", "")
            title = f"{cve}: {v.get('vulnerabilityName', '')}"
            parts = [f"# {title}", "", "Listed by CISA as **actively exploited in the wild**.", ""]
            for k, lab in (("vendorProject", "Vendor"), ("product", "Product"), ("dateAdded", "Added"),
                           ("knownRansomwareCampaignUse", "Used in ransomware"), ("cwes", "CWEs")):
                if v.get(k):
                    val = ", ".join(v[k]) if isinstance(v[k], list) else v[k]
                    parts.append(f"- **{lab}:** {val}")
            parts += ["", v.get("shortDescription", ""), "", f"**Required action:** {v.get('requiredAction', '')}"]
            if v.get("notes"):
                parts += ["", f"Notes: {v['notes']}"]
            yield f"{safe_rel(cve)}.md", title, "\n".join(parts), f"{f.name}#{cve}"


LANGS = {".py": "python", ".rb": "ruby", ".c": "c", ".cpp": "cpp", ".pl": "perl", ".php": "php",
         ".sh": "sh", ".js": "javascript", ".java": "java", ".go": "go", ".ps1": "powershell",
         ".html": "html", ".txt": "text", ".asm": "asm", ".cs": "csharp"}


def conv_exploitdb(src: Source, raw: Path) -> Iterator[Page]:
    csv.field_size_limit(sys.maxsize)
    for table in ("files_exploits.csv", "files_shellcodes.csv"):
        path = raw / table
        if not path.exists():
            continue
        with open(path, newline="", encoding="utf-8", errors="replace") as fh:
            for row in csv.DictReader(fh):
                code_path = raw / row.get("file", "")
                code = ""
                if code_path.is_file():
                    data = code_path.read_bytes()[: MAX_CODE * 2]
                    if b"\x00" not in data[:4096]:
                        code = data.decode("utf-8", "replace")[:MAX_CODE]
                edb = row.get("id", "")
                title = f"EDB-{edb}: {row.get('description', '')}"
                parts = [f"# {title}", ""]
                for k in ("date_published", "author", "type", "platform", "port", "verified", "codes", "tags",
                          "application_url", "source_url"):
                    if row.get(k):
                        parts.append(f"- **{k.replace('_', ' ')}:** {row[k]}")
                parts.append(f"- **Exploit file:** raw/exploitdb/{row.get('file', '')}")
                if code:
                    lang = LANGS.get(code_path.suffix.lower(), "")
                    parts += ["", "## Code", fence(code, lang)]
                kind = "shellcodes" if "shellcode" in table else "exploits"
                yield (f"{kind}/{safe_rel(row.get('platform', 'other') or 'other')}/{edb}.md", title,
                       "\n".join(parts), row.get("file", ""))


def _cvss(metrics: list) -> List[str]:
    out = []
    for m in metrics or []:
        for key in ("cvssV4_0", "cvssV3_1", "cvssV3_0", "cvssV2_0"):
            if key in m:
                c = m[key]
                out.append(f"{key.replace('cvssV', 'CVSS ').replace('_', '.')}: {c.get('baseScore')} "
                           f"{c.get('baseSeverity', '')} {c.get('vectorString', '')}".strip())
    return out


def conv_cve(src: Source, raw: Path) -> Iterator[Page]:
    for f in sorted(raw.rglob("CVE-*.json")):
        try:
            d = json.loads(f.read_text("utf-8"))
        except ValueError:
            continue
        meta = d.get("cveMetadata", {})
        if meta.get("state") != "PUBLISHED":
            continue
        cve = meta.get("cveId", f.stem)
        cna = d.get("containers", {}).get("cna", {})
        desc = next((x.get("value", "") for x in cna.get("descriptions", [])
                     if x.get("lang", "").startswith("en")), "")
        title = f"{cve}: {cna.get('title') or norm(desc)[:100]}"
        parts = [f"# {title}", ""]
        if meta.get("datePublished"):
            parts.append(f"- **Published:** {meta['datePublished'][:10]}")
        affected = []
        for a in cna.get("affected", [])[:20]:
            vers = [v.get("version", "") + (f" < {v['lessThan']}" if v.get("lessThan") else "")
                    + (f" <= {v['lessThanOrEqual']}" if v.get("lessThanOrEqual") else "")
                    for v in a.get("versions", [])[:10] if v.get("status") == "affected"]
            affected.append(f"{a.get('vendor', '?')} {a.get('product', '?')}"
                            + (f" ({', '.join(vers)})" if vers else ""))
        if affected:
            parts.append(f"- **Affected:** {'; '.join(affected)}")
        cwes = [x.get("description") or x.get("cweId") for p in cna.get("problemTypes", [])
                for x in p.get("descriptions", [])]
        if cwes:
            parts.append(f"- **Weakness:** {', '.join(filter(None, cwes))}")
        scores = _cvss(cna.get("metrics")) + [s for adp in d.get("containers", {}).get("adp", [])
                                              for s in _cvss(adp.get("metrics"))]
        if scores:
            parts.append(f"- **Severity:** {'; '.join(scores[:3])}")
        parts += ["", desc]
        refs = [r.get("url") for r in cna.get("references", []) if r.get("url")][:15]
        if refs:
            parts += ["", "## References"] + [f"- {u}" for u in refs]
        year = cve.split("-")[1] if cve.count("-") >= 2 else "other"
        yield f"{year}/{safe_rel(cve)}.md", title, "\n".join(parts), f.relative_to(raw).as_posix()


def _man_to_text(path: Path) -> str:
    for cmd in (["mandoc", "-T", "markdown", str(path)],
                ["pandoc", "-f", "man", "-t", "gfm", str(path)],
                ["groff", "-man", "-Tutf8", "-P", "-c", str(path)]):
        if shutil.which(cmd[0]):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                if r.returncode == 0 and r.stdout.strip():
                    return re.sub(r".\x08", "", r.stdout)
            except (subprocess.TimeoutExpired, OSError):
                pass
    # Last resort: strip roff requests so the text is at least readable.
    text = path.read_text("utf-8", "replace")
    text = re.sub(r"^\.\\\".*$", "", text, flags=re.M)
    text = re.sub(r"^\.(SH|SS)\s+(.*)$", r"\n## \2", text, flags=re.M)
    text = re.sub(r"^\.[A-Za-z]{1,3}\b ?", "", text, flags=re.M)
    return re.sub(r"\\f[BIRP]|\\-|\\\(..|\\&", "", text)


def conv_manpages(src: Source, raw: Path) -> Iterator[Page]:
    for f in sorted(raw.rglob("*")):
        if not f.is_file() or not re.fullmatch(r"man\d\w*", f.parent.name):
            continue
        if not re.search(r"\.\d\w*$", f.name):
            continue
        head = f.read_text("utf-8", "replace")[:200]
        if head.lstrip().startswith(".so "):          # alias page pointing to another page
            continue
        text = _man_to_text(f)
        name, section = f.name.rsplit(".", 1)
        yield f"{f.parent.name}/{safe_rel(f.name)}.md", f"{name}({section}) man page", text, \
            f.relative_to(raw).as_posix()


def _rfc_titles(raw: Path) -> Dict[str, str]:
    idx = next(iter(raw.rglob("rfc-index.txt")), None)
    titles = {}
    if idx:
        for block in re.split(r"\n\s*\n", idx.read_text("utf-8", "replace")):
            m = re.match(r"\s*(\d{4})\s+(.+?)\.\s", norm(block) + " ")
            if m:
                titles[str(int(m.group(1)))] = m.group(2)
    return titles


def conv_rfc(src: Source, raw: Path) -> Iterator[Page]:
    titles = _rfc_titles(raw)
    for f in sorted(raw.glob("rfc*.txt"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0)):
        num = re.sub(r"\D", "", f.stem)
        if not num:
            continue
        text = f.read_text("utf-8", "replace").replace("\f", "\n")
        if "Not Issued" in text[:300]:
            continue
        title = f"RFC {num}: {titles.get(str(int(num)), '')}".rstrip(": ")
        yield f"rfc{int(num):04d}.md", title, f"# {title}\n\n{text}", f.name


def conv_plaintext(src: Source, raw: Path) -> Iterator[Page]:
    for f in sorted(raw.rglob("*.txt")):
        text = f.read_text("utf-8", "replace")
        first = next((ln.strip() for ln in text.splitlines() if ln.strip() and not set(ln.strip()) <= set("*=-#")),
                     f.stem)
        rel = f.relative_to(raw)
        yield safe_rel(rel.with_suffix(".md").as_posix()), first[:120], text, rel.as_posix()


def conv_rst(src: Source, raw: Path) -> Iterator[Page]:
    pandoc = shutil.which("pandoc")
    for f in sorted(raw.rglob("*.rst")):
        text = f.read_text("utf-8", "replace")
        if pandoc:
            r = subprocess.run([pandoc, "-f", "rst", "-t", "gfm", str(f)], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                text = r.stdout
        m = re.search(r"^(.+)\n[=\-~^*#]{3,}\s*$", f.read_text("utf-8", "replace"), re.M)
        title = m.group(1).strip() if m else f.stem
        rel = f.relative_to(raw)
        yield safe_rel(rel.with_suffix(".md").as_posix()), title, text, rel.as_posix()


def html_to_md(raw_html: str) -> str:
    from bs4 import BeautifulSoup
    from markdownify import markdownify
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript", "form", "img", "svg"]):
        tag.decompose()
    main = soup.find("main") or soup.find(id="content") or soup.body or soup
    text = markdownify(str(main), heading_style="ATX")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def conv_zim(src: Source, raw: Path) -> Iterator[Page]:
    try:
        from libzim.reader import Archive
    except ImportError as e:
        raise RuntimeError("the `libzim` package is needed to read ZIM files: "
                           "pip install -r requirements-library.txt") from e
    prefix = src.options.get("zim_paths", "*")
    for zim in sorted(raw.glob("*.zim")):
        archive = Archive(str(zim))
        by_id = getattr(archive, "get_entry_by_id", None) or archive._get_entry_by_id  # libzim 4 / 3
        for i in range(archive.all_entry_count):
            entry = by_id(i)
            if entry.is_redirect:
                continue
            path = entry.path[2:] if entry.path.startswith("A/") else entry.path
            if prefix != "*" and not path.startswith(prefix):
                continue
            item = entry.get_item()
            if not item.mimetype.startswith("text/html"):
                continue
            body = html_to_md(bytes(item.content).decode("utf-8", "replace"))
            if len(body) < 80:
                continue
            title = entry.title or path
            yield safe_rel(path) + ".md", title, f"# {title}\n\n{body}", f"{zim.name}#{path}"


CONVERTERS: Dict[str, Callable[[Source, Path], Iterator[Page]]] = {
    "markdown": conv_markdown, "gtfobins": conv_gtfobins, "lolbas": conv_lolbas,
    "attack": conv_attack, "cwe": conv_cwe, "capec": conv_capec, "kev": conv_kev,
    "exploitdb": conv_exploitdb, "cve": conv_cve, "manpages": conv_manpages, "rfc": conv_rfc,
    "plaintext": conv_plaintext, "rst": conv_rst, "zim": conv_zim,
}


# --------------------------------------------------------------------- run
def convert(src: Source, force: bool = False) -> str:
    if not src.converter:
        return "kept as raw files (not converted)"
    if not download.is_done(src):
        return "not downloaded yet"
    if is_converted(src) and not force:
        return "already converted"
    raw = download.dest_for(src)
    ensure_space(config.MD_DIR, int(est_text_gb(src) * GB), f"converting {src.title}")
    retrieved = download.read_marker(src).get("downloaded") or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # Build into a temporary folder and swap it in at the end, so an interrupted
    # run never leaves a half-converted source looking finished.
    tmp = config.MD_DIR / f".{src.name}.partial"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    count = 0
    seen = set()
    for rel, title, body, original in CONVERTERS[src.converter](src, raw):
        rel = rel if rel.endswith(".md") else rel + ".md"
        while rel in seen:                       # two pages mapping to one file name
            rel = rel[:-3] + "_.md"
        seen.add(rel)
        out = tmp / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(header(src, title, original, retrieved) + body.strip() + "\n", "utf-8")
        count += 1
        if count % 5000 == 0:
            print(f"    {count} pages ...", flush=True)
            ensure_space(config.MD_DIR, 0, f"converting {src.title}")
    final = config.MD_DIR / src.name
    if final.exists():
        shutil.rmtree(final)
    tmp.rename(final)
    size = config.dir_size(final)
    m = marker(src.name)
    m.parent.mkdir(parents=True, exist_ok=True)
    m.write_text(json.dumps({"pages": count, "bytes": size, "retrieved": retrieved}))
    return f"{count} pages, {human(size)}"


def copy_start_here() -> None:
    dest = config.MD_DIR / "start-here"
    dest.mkdir(parents=True, exist_ok=True)
    for f in sorted(config.START_HERE_SRC.glob("*.md")):
        shutil.copy2(f, dest / f.name)


def run(sources: List[Source], force: bool = False) -> int:
    failed = 0
    copy_start_here()
    for src in sources:
        print(f"[{src.group}] {src.title} ...", flush=True)
        try:
            print(f"    {convert(src, force)}")
        except NotEnoughSpace as e:
            failed += 1
            print(f"    SKIPPED: {e}")
        except Exception as e:  # keep going with the other sources
            failed += 1
            print(f"    FAILED: {type(e).__name__}: {e}")
    return 1 if failed else 0
