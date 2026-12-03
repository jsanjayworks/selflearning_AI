"""Offline tests for the library pipeline. No internet and no Ollama needed.

    LIBRARY_FAKE_EMBED=1 python -m unittest tests.test_library -v

They cover: resumable HTTP download, the disk-space refusal, archive
extraction, the converters for each data format, ZIM reading/search, and a
resumable index run with a fake embedding model.
"""
from __future__ import annotations

import http.server
import io
import json
import os
import shutil
import tempfile
import threading
import unittest
import zipfile
from functools import partial
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="library-test-"))
os.environ["LIBRARY_DIR"] = str(TMP / "data")
os.environ["DB_DIR"] = str(TMP / "chroma")
os.environ["LIBRARY_RESERVE_GB"] = "0"
os.environ.setdefault("LIBRARY_FAKE_EMBED", "1")

from library import config, convert, download, index  # noqa: E402
from library.sources import Source, by_name  # noqa: E402


class _RangeHandler(http.server.SimpleHTTPRequestHandler):
    """Static server that honours Range and can cut a transfer short once."""
    cut_once = {"done": False}

    def log_message(self, *a):
        pass

    def do_GET(self):
        path = Path(self.translate_path(self.path))
        data = path.read_bytes()
        start = 0
        rng = self.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            self.send_response(206)
        else:
            self.send_response(200)
        body = data[start:]
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not self.cut_once["done"] and not rng:
            self.cut_once["done"] = True
            self.wfile.write(body[: len(body) // 3])   # simulate a dropped connection
            self.wfile.flush()
            self.connection.close()
            return
        self.wfile.write(body)


def serve(folder: Path):
    handler = partial(_RangeHandler, directory=str(folder))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def src(name, converter, **kw) -> Source:
    defaults = dict(group="guides", kind="http", url="", licence="test licence",
                    homepage="https://example.org", est_gb=0.001)
    defaults.update(kw)
    return Source(name, name.title(), converter=converter, **defaults)


class DownloadTests(unittest.TestCase):
    def test_resume_after_dropped_connection(self):
        web = TMP / "web"
        web.mkdir(exist_ok=True)
        payload = os.urandom(3 * 1024 * 1024)
        (web / "big.bin").write_bytes(payload)
        srv, base = serve(web)
        try:
            out = TMP / "dl" / "big.bin"
            with mock.patch.object(download.time, "sleep"):
                download.http_download(f"{base}/big.bin", out, retries=3)
            self.assertEqual(out.read_bytes(), payload)
            self.assertFalse(out.with_name("big.bin.part").exists())
        finally:
            srv.shutdown()

    def test_refuses_when_disk_too_small(self):
        with mock.patch.object(config, "free_bytes", return_value=5 * config.GB), \
                mock.patch.object(config, "RESERVE_GB", 15):
            with self.assertRaises(config.NotEnoughSpace) as ctx:
                config.ensure_space(TMP, 1 * config.GB, "a test")
        self.assertIn("Not enough disk", str(ctx.exception))

    def test_extract_nested_zip_and_blocks_path_escape(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            z.writestr("cves/2024/1xxx/CVE-2024-1234.json", "{}")
        outer = TMP / "outer.zip"
        with zipfile.ZipFile(outer, "w") as z:
            z.writestr("cves.zip", inner.getvalue())
        dest = TMP / "unz"
        download.extract(outer, dest)
        self.assertTrue((dest / "cves/2024/1xxx/CVE-2024-1234.json").exists())

        evil = TMP / "evil.zip"
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("../../escape.txt", "x")
        with self.assertRaises(RuntimeError):
            download.extract(evil, TMP / "evil_out")

    def test_latest_zim_picks_newest(self):
        listing = ('<a href="security.stackexchange.com_en_all_2026-04.zim">x</a>'
                   '<a href="security.stackexchange.com_en_all_2026-10.zim">x</a>'
                   '<a href="security.stackexchange.com_en_all_2026-10.zim.sha256">x</a>')
        with mock.patch.object(download, "fetch_text", return_value=listing):
            url, name = download.latest_zim("stack_exchange", "security.stackexchange.com_en_all")
        self.assertEqual(name, "security.stackexchange.com_en_all_2026-10.zim")
        self.assertTrue(url.endswith("/stack_exchange/security.stackexchange.com_en_all_2026-10.zim"))


class ConverterTests(unittest.TestCase):
    def pages(self, s, raw):
        return list(convert.CONVERTERS[s.converter](s, raw))

    def test_cve(self):
        raw = TMP / "cve"
        (raw / "cves/2021/44xxx").mkdir(parents=True, exist_ok=True)
        rec = {"cveMetadata": {"cveId": "CVE-2021-44228", "state": "PUBLISHED", "datePublished": "2021-12-10T00:00"},
               "containers": {"cna": {"title": "Log4Shell",
                                      "descriptions": [{"lang": "en", "value": "JNDI lookup RCE in Log4j2."}],
                                      "affected": [{"vendor": "Apache", "product": "Log4j2",
                                                    "versions": [{"version": "2.0", "lessThan": "2.15.0",
                                                                  "status": "affected"}]}],
                                      "metrics": [{"cvssV3_1": {"baseScore": 10.0, "baseSeverity": "CRITICAL",
                                                                "vectorString": "CVSS:3.1/AV:N"}}],
                                      "references": [{"url": "https://logging.apache.org/log4j/2.x/security.html"}]}}}
        (raw / "cves/2021/44xxx/CVE-2021-44228.json").write_text(json.dumps(rec))
        rejected = {"cveMetadata": {"cveId": "CVE-2021-0001", "state": "REJECTED"}}
        (raw / "cves/2021/44xxx/CVE-2021-0001.json").write_text(json.dumps(rejected))
        pages = self.pages(src("cve-list", "cve"), raw)
        self.assertEqual(len(pages), 1)
        rel, title, body, _ = pages[0]
        self.assertEqual(rel, "2021/CVE-2021-44228.md")
        self.assertIn("Log4Shell", title)
        self.assertIn("10.0 CRITICAL", body)
        self.assertIn("Apache Log4j2 (2.0 < 2.15.0)", body)

        # The brain opens a CVE's page by ID instead of searching the index.
        from library import lookup
        page = config.MD_DIR / "cve-list" / rel
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(convert.header(src("cve-list", "cve"), title, "x.json", "2026-12-03") + body)
        found = lookup.cve_pages("is cve-2021-44228 still a risk? and CVE-1999-0001?")
        self.assertEqual([f[0] for f in found], ["cve-list/2021/CVE-2021-44228.md"])
        self.assertIn("Log4Shell", found[0][1]["title"])

    def test_cwe_and_capec_xml(self):
        raw = TMP / "cwe"
        raw.mkdir(exist_ok=True)
        (raw / "cwec.xml").write_text(
            '<Weakness_Catalog xmlns="http://cwe.mitre.org/cwe-7"><Weaknesses>'
            '<Weakness ID="79" Name="Cross-site Scripting" Abstraction="Base" Status="Stable">'
            '<Description>Improper neutralization of input during web page generation.</Description>'
            '<Potential_Mitigations><Mitigation><Phase>Implementation</Phase>'
            '<Description>Encode output.</Description></Mitigation></Potential_Mitigations>'
            '</Weakness><Weakness ID="1" Name="Old" Status="Deprecated"/></Weaknesses></Weakness_Catalog>')
        pages = self.pages(src("mitre-cwe", "cwe"), raw)
        self.assertEqual([p[0] for p in pages], ["CWE-79.md"])
        self.assertIn("Encode output.", pages[0][2])
        self.assertIn("## Potential Mitigations", pages[0][2])

    def test_rfc_uses_index_titles(self):
        raw = TMP / "rfc"
        raw.mkdir(exist_ok=True)
        (raw / "rfc-index.txt").write_text("0791 Internet Protocol. J. Postel. September 1981.\n   (Format: TXT)\n\n")
        (raw / "rfc791.txt").write_text("INTERNET PROTOCOL\f\nversion 4")
        pages = self.pages(src("rfcs", "rfc"), raw)
        self.assertEqual(pages[0][0], "rfc0791.md")
        self.assertEqual(pages[0][1], "RFC 791: Internet Protocol")
        self.assertNotIn("\f", pages[0][2])

    def test_gtfobins_and_header_roundtrip(self):
        raw = TMP / "gtfo"
        (raw / "_gtfobins").mkdir(parents=True, exist_ok=True)
        (raw / "_gtfobins" / "find").write_text(
            "---\nfunctions:\n  shell:\n  - code: find . -exec /bin/sh \\; -quit\n  sudo:\n"
            "  - code: sudo find . -exec /bin/sh \\; -quit\n---\n")
        s = src("gtfobins", "gtfobins", kind="git")
        rel, title, body, orig = self.pages(s, raw)[0]
        self.assertIn("## sudo", body)
        self.assertIn("```sh\nsudo find", body)
        text = convert.header(s, title, orig, "2026-12-03") + body
        meta, rest = convert.parse_header(text)
        self.assertEqual(meta["title"], "GTFOBins: find")
        self.assertEqual(meta["licence"], "test licence")
        self.assertTrue(rest.startswith("# find"))

    def test_markdown_cleans_mdbook_syntax(self):
        raw = TMP / "md"
        (raw / "src" / "web").mkdir(parents=True, exist_ok=True)
        (raw / "src" / "web" / "sqli.md").write_text(
            "# SQL Injection\n\n{{#include ../banners/hacktricks-training.md}}\n"
            "Use `' OR 1=1--`.\n![diagram](../images/x.png)\n<!-- hidden -->\n{{#ref}}\nother.md\n{{#endref}}\n")
        s = src("hacktricks", "markdown", kind="git", options={"root": "src"})
        rel, title, body, orig = self.pages(s, raw)[0]
        self.assertEqual((rel, title, orig), ("web/sqli.md", "SQL Injection", "src/web/sqli.md"))
        self.assertNotIn("{{#include", body)
        self.assertNotIn("hidden", body)
        self.assertIn("[image: diagram]", body)
        self.assertIn("(see other.md)", body)


def make_zim(path: Path):
    from libzim.writer import Creator, Hint, Item, StringProvider

    class Page(Item):
        def __init__(self, p, title, html):
            super().__init__()
            self.p, self.t, self.h = p, title, html

        def get_path(self):
            return self.p

        def get_title(self):
            return self.t

        def get_mimetype(self):
            return "text/html"

        def get_contentprovider(self):
            return StringProvider(self.h)

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: True}

    with Creator(str(path)).config_indexing(True, "eng") as c:
        c.set_mainpath("questions/1/sudo-nmap")
        c.add_metadata("Title", "Test SE")
        c.add_metadata("Language", "eng")
        c.add_item(Page("questions/1/sudo-nmap", "How does sudo nmap give a root shell?",
                        "<html><body><nav>menu</nav><main><h1>sudo nmap</h1><p>Old nmap versions had "
                        "<code>--interactive</code> mode, so <b>sudo nmap</b> could run !sh as root."
                        "</p></main><script>x()</script></body></html>"))
        c.add_item(Page("users/7/alice", "alice", "<html><body><p>user profile page text "
                        "that is long enough to be kept if it were not filtered out</p></body></html>"))


class ZimTests(unittest.TestCase):
    def test_convert_and_search_zim(self):
        zim_dir = config.ZIM_DIR / "se-security"
        zim_dir.mkdir(parents=True, exist_ok=True)
        zim = zim_dir / "security.stackexchange.com_en_all_2026-10.zim"
        make_zim(zim)
        s = src("se-security", "zim", kind="kiwix", options={"zim_paths": "questions/"})
        pages = list(convert.conv_zim(s, zim_dir))
        self.assertEqual(len(pages), 1)
        rel, title, body, _ = pages[0]
        self.assertEqual(rel, "questions/1/sudo-nmap.md")
        self.assertIn("**sudo nmap**", body)
        self.assertNotIn("menu", body)
        self.assertNotIn("x()", body)

        from library import zimserve
        self.assertIn("security.stackexchange.com_en_all", zimserve.books())
        hits = zimserve.search("interactive nmap")
        self.assertTrue(hits and hits[0]["path"].endswith("questions/1/sudo-nmap"))
        content, mimetype = zimserve.read("security.stackexchange.com_en_all", "questions/1/sudo-nmap")
        self.assertIn(b"--interactive", content)


class IndexTests(unittest.TestCase):
    def test_index_is_resumable_and_incremental(self):
        s = src("tiny", "markdown", kind="git")
        folder = config.MD_DIR / "tiny"
        folder.mkdir(parents=True, exist_ok=True)
        for i in range(7):
            (folder / f"p{i}.md").write_text(convert.header(s, f"Page {i}", f"p{i}.md", "2026-12-03")
                                             + f"# Page {i}\n\n" + ("privilege escalation notes " * 80))
        convert.marker("tiny").parent.mkdir(parents=True, exist_ok=True)
        convert.marker("tiny").write_text("{}")

        # Crash after the first batch: the second batch must stay "pending" and be redone.
        real_add = None
        calls = {"n": 0}

        def flaky_add(self_store, nodes, **kw):
            calls["n"] += 1
            if calls["n"] == 2:
                raise KeyboardInterrupt
            return real_add(self_store, nodes, **kw)

        from llama_index.vector_stores.chroma import ChromaVectorStore
        real_add = ChromaVectorStore.add
        with mock.patch.object(ChromaVectorStore, "add", flaky_add):
            with self.assertRaises(KeyboardInterrupt):
                index.run([s], batch_files=3)
        # (the four start-here pages are indexed too, so count across all sources)
        self.assertEqual(sum(index.indexed_counts().values()), 3)

        self.assertEqual(index.run([s], batch_files=3), 0)
        self.assertEqual(index.indexed_counts().get("tiny"), 7)
        self.assertEqual(index.indexed_counts().get("start-here"), 4)
        collection, _ = index.vector_store()
        paths = {m["lib_path"] for m in collection.get(include=["metadatas"])["metadatas"]}
        self.assertIn("tiny/p6.md", paths)
        per_file = collection.get(where={"lib_path": "tiny/p0.md"})["ids"]
        before = len(collection.get()["ids"])

        # Nothing changed -> nothing re-embedded; a changed file is replaced, not duplicated.
        self.assertEqual(index.run([s], batch_files=3), 0)
        self.assertEqual(len(collection.get()["ids"]), before)
        (folder / "p0.md").write_text((folder / "p0.md").read_text() + "\nnew line about sudo\n")
        index.run([s], batch_files=3)
        self.assertEqual(len(collection.get(where={"lib_path": "tiny/p0.md"})["ids"]), len(per_file))


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class PartsTests(unittest.TestCase):
    """The two storage parts: part 1 capped (120 GB default), part 2 the rest."""

    def test_split_puts_core_in_part1_and_wikipedia_in_part2(self):
        from library import parts
        from library.sources import SOURCES
        placement = parts.plan()
        part1 = sum(parts.footprint_gb(s) for s in SOURCES if placement[s.name] == 1)
        self.assertLessEqual(part1, 120)
        self.assertEqual(placement["wikipedia"], 2)
        for s in SOURCES:
            if s.group != "optional":
                self.assertEqual(placement[s.name], 1, s.name)
        self.assertEqual(placement["se-security"], 1)

    def test_part2_missing_is_skipped_not_crashed(self):
        from library import parts
        wiki = by_name("wikipedia")
        with mock.patch.object(parts, "PART2_DIR", None):
            with self.assertRaises(parts.PartMissing):
                parts.raw_dir(wiki)
            self.assertEqual(parts.available_parts(), [1])
            with self.assertRaises(parts.PartMissing):
                download.download(wiki)

    def test_part2_folder_and_cap(self):
        from library import parts
        p2 = TMP / "part2"
        with mock.patch.object(parts, "PART2_DIR", p2):
            self.assertEqual(parts.raw_dir(by_name("wikipedia")), p2 / "zim" / "wikipedia")
            self.assertEqual(parts.md_dir(by_name("hacktricks")), config.LIBRARY_DIR / "md" / "hacktricks")
            with mock.patch.dict(parts.CAP_GB, {2: 1}):
                with self.assertRaises(config.NotEnoughSpace):
                    parts.ensure_room(2, p2, 2 * config.GB, "a test download")

    def test_data_inside_repo_must_be_gitignored(self):
        from library import parts
        if not (config.REPO_ROOT / ".git").exists():
            self.skipTest("not a git checkout")
        with mock.patch.object(parts, "PART1_DIR", config.REPO_ROOT / "library_data"), \
                mock.patch.object(config, "DB_DIR", config.REPO_ROOT / "chroma_db"), \
                mock.patch.object(parts, "PART2_DIR", None):
            parts.check_not_tracked()                       # ignored by .gitignore: fine
        with mock.patch.object(parts, "PART1_DIR", config.REPO_ROOT / "library"), \
                mock.patch.object(parts, "PART2_DIR", None):
            with self.assertRaises(SystemExit):
                parts.check_not_tracked()                   # tracked code folder: refused


if __name__ == "__main__":
    unittest.main()
