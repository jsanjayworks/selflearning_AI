"""Every source in the offline security library, in one list.

Each entry says where it comes from, its licence, how to download it, how to
turn it into markdown, and whether it goes into the vector index.

Sizes (`est_gb`) are what the raw download takes on disk, measured on
3 Dec 2026 where possible (see the README for how each was found). They are
only used for the disk-space check when the real size can't be known before
downloading (git clones and rsync); HTTP downloads are checked against their
real Content-Length.

Groups:
  guides       - hacking guides and attack knowledge bases
  exploits     - Exploit-DB, the CVE list, CISA KEV
  foundations  - Linux, networking, Python
  wordlists    - SecLists (kept as plain files, never indexed)
  optional     - big Kiwix archives; only fetched with --optional
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class Source:
    name: str                 # folder name under raw/ and md/
    title: str                # human name, written into every markdown header
    group: str                # guides | exploits | foundations | wordlists | optional
    kind: str                 # git | http | github_release | python_docs | rsync | kiwix
    url: str                  # repo / file / rsync module / kiwix category
    licence: str
    homepage: str
    est_gb: float             # raw size on disk (estimate used for the space check)
    converter: Optional[str] = None   # name in convert.CONVERTERS; None = keep raw only
    index: bool = True        # embed into the ChromaDB library collection?
    topics: Tuple[str, ...] = ()
    sparse: Tuple[str, ...] = ()      # git: only check out these paths (keeps clones small)
    options: Dict[str, str] = field(default_factory=dict)


SOURCES: List[Source] = [
    # ---------------------------------------------------------------- guides
    Source(
        "hacktricks", "HackTricks", "guides", "git",
        "https://github.com/HackTricks-wiki/hacktricks",
        "CC BY-NC 4.0 (original text; third-party parts keep their own terms)",
        "https://book.hacktricks.wiki", 0.03, "markdown",
        topics=("web", "privesc", "networking", "linux", "windows"),
        sparse=("/src/**/*.md", "/LICENSE.md", "/README.md"),
        options={"root": "src"},
    ),
    Source(
        "hacktricks-cloud", "HackTricks Cloud", "guides", "git",
        "https://github.com/HackTricks-wiki/hacktricks-cloud",
        "CC BY-NC 4.0 (original text; third-party parts keep their own terms)",
        "https://cloud.hacktricks.wiki", 0.035, "markdown",
        topics=("cloud",),
        sparse=("/src/**/*.md", "/LICENSE.md", "/README.md"),
        options={"root": "src"},
    ),
    Source(
        "payloadsallthethings", "PayloadsAllTheThings", "guides", "git",
        "https://github.com/swisskyrepo/PayloadsAllTheThings",
        "MIT", "https://swisskyrepo.github.io/PayloadsAllTheThings/", 0.005, "markdown",
        topics=("web", "privesc"),
        sparse=("/**/*.md", "/LICENSE"),
    ),
    Source(
        "the-hacker-recipes", "The Hacker Recipes", "guides", "git",
        "https://github.com/The-Hacker-Recipes/The-Hacker-Recipes",
        "GPL-3.0", "https://www.thehacker.recipes", 0.005, "markdown",
        topics=("windows", "web", "networking"),
        sparse=("/**/*.md", "/LICENSE"),
    ),
    Source(
        "owasp-wstg", "OWASP Web Security Testing Guide", "guides", "git",
        "https://github.com/OWASP/wstg",
        "CC BY-SA 4.0", "https://owasp.org/www-project-web-security-testing-guide/", 0.005, "markdown",
        topics=("web",),
        sparse=("/document/**/*.md", "/LICENSE.md"),
        options={"root": "document"},
    ),
    Source(
        "owasp-cheatsheets", "OWASP Cheat Sheet Series", "guides", "git",
        "https://github.com/OWASP/CheatSheetSeries",
        "CC BY-SA 4.0", "https://cheatsheetseries.owasp.org", 0.005, "markdown",
        topics=("web",),
        sparse=("/cheatsheets/*.md", "/LICENSE.md"),
        options={"root": "cheatsheets"},
    ),
    Source(
        "owasp-mastg", "OWASP Mobile Application Security Testing Guide", "guides", "git",
        "https://github.com/OWASP/mastg",
        "CC BY-SA 4.0", "https://mas.owasp.org/MASTG/", 0.01, "markdown",
        topics=("mobile",),
        sparse=("/**/*.md", "/LICENSE.md", "/License.md"),
    ),
    Source(
        "gtfobins", "GTFOBins", "guides", "git",
        "https://github.com/GTFOBins/GTFOBins.github.io",
        "GPL-3.0", "https://gtfobins.github.io", 0.005, "gtfobins",
        topics=("linux", "privesc"),
        sparse=("/_gtfobins/*", "/LICENSE"),
    ),
    Source(
        "lolbas", "LOLBAS (Living Off The Land Binaries and Scripts)", "guides", "git",
        "https://github.com/LOLBAS-Project/LOLBAS",
        "GPL-3.0", "https://lolbas-project.github.io", 0.005, "lolbas",
        topics=("windows", "privesc"),
        sparse=("/yml/**/*.yml", "/LICENSE"),
    ),
    Source(
        "mitre-attack", "MITRE ATT&CK", "guides", "git",
        "https://github.com/mitre-attack/attack-stix-data",
        "MITRE ATT&CK terms of use (royalty-free; keep MITRE's copyright notice)",
        "https://attack.mitre.org", 0.08, "attack",
        topics=("tactics",),
        sparse=("/enterprise-attack/enterprise-attack.json", "/mobile-attack/mobile-attack.json",
                "/ics-attack/ics-attack.json", "/LICENSE.txt"),
    ),
    Source(
        "atomic-red-team", "Atomic Red Team", "guides", "git",
        "https://github.com/redcanaryco/atomic-red-team",
        "MIT", "https://atomicredteam.io", 0.01, "markdown",
        topics=("tactics", "windows", "linux"),
        sparse=("/atomics/**/*.md", "/LICENSE.txt"),
        options={"root": "atomics"},
    ),
    Source(
        "mitre-cwe", "MITRE CWE (Common Weakness Enumeration)", "guides", "http",
        "https://cwe.mitre.org/data/xml/cwec_latest.xml.zip",
        "CWE terms of use (free to use and copy; keep MITRE's copyright notice)",
        "https://cwe.mitre.org", 0.02, "cwe",
        topics=("web",),
    ),
    Source(
        "mitre-capec", "MITRE CAPEC (attack patterns)", "guides", "http",
        "https://capec.mitre.org/data/xml/capec_latest.xml",
        "CAPEC terms of use (free to use and copy; keep MITRE's copyright notice)",
        "https://capec.mitre.org", 0.01, "capec",
        topics=("tactics",),
    ),

    # -------------------------------------------------------------- exploits
    Source(
        "exploitdb", "Exploit Database", "exploits", "git",
        "https://gitlab.com/exploit-database/exploitdb",
        "GPL-2.0 for the collection; each exploit keeps its author's terms",
        "https://www.exploit-db.com", 0.4, "exploitdb",
        topics=("exploits",),
    ),
    Source(
        "cve-list", "CVE List (CVE Program, JSON 5)", "exploits", "github_release",
        "CVEProject/cvelistV5",
        "CVE Program terms of use (free to use, copy and distribute)",
        "https://www.cve.org", 6.0, "cve",
        # ~300,000 short pages: embedding them would add ~30 GB of index for
        # little gain, so the brain opens a CVE's page directly when a question
        # names its ID (library/lookup.py). Set index=True to embed them anyway.
        index=False,
        topics=("exploits",),
        options={"asset_regex": r"_all_CVEs_at_midnight\.zip$", "lookup": "cve"},
    ),
    Source(
        "cisa-kev", "CISA Known Exploited Vulnerabilities", "exploits", "git",
        "https://github.com/cisagov/kev-data",
        "CC0 1.0 (public domain)", "https://www.cisa.gov/kev", 0.005, "kev",
        topics=("exploits",),
        sparse=("/known_exploited_vulnerabilities.json", "/LICENSE"),
    ),

    # ----------------------------------------------------------- foundations
    Source(
        "tldr", "tldr pages", "foundations", "git",
        "https://github.com/tldr-pages/tldr",
        "CC BY 4.0", "https://tldr.sh", 0.04, "markdown",
        topics=("linux",),
        sparse=("/pages/**/*.md", "/LICENSE.md"),
        options={"root": "pages"},
    ),
    Source(
        "man-pages", "Linux man-pages project", "foundations", "git",
        "https://git.kernel.org/pub/scm/docs/man-pages/man-pages.git",
        "Free licences, set per page (see LICENSES/ in the raw folder)",
        "https://www.kernel.org/doc/man-pages/", 0.05, "manpages",
        topics=("linux",),
    ),
    Source(
        "rfcs", "IETF RFCs (text)", "foundations", "rsync",
        "rsync.rfc-editor.org::rfcs-text-only",
        "IETF Trust Legal Provisions (RFCs may be copied in full)",
        "https://www.rfc-editor.org", 0.7, "rfc",
        topics=("networking",),
    ),
    Source(
        "python-docs", "Python documentation (plain text)", "foundations", "python_docs",
        "https://docs.python.org/3/download.html",
        "PSF Documentation Licence (Python Software Foundation)",
        "https://docs.python.org/3/", 0.05, "plaintext",
        topics=("python",),
    ),
    Source(
        "networks-systems-approach", "Computer Networks: A Systems Approach", "foundations", "git",
        "https://github.com/SystemsApproach/book",
        "CC BY 4.0", "https://book.systemsapproach.org", 0.005, "rst",
        topics=("networking",),
        sparse=("/*.rst", "/**/*.rst", "/LICENSE"),
    ),
    Source(
        "archwiki", "ArchWiki (Kiwix ZIM)", "foundations", "kiwix",
        "other", "GNU FDL 1.3 or later", "https://wiki.archlinux.org", 0.15, "zim",
        topics=("linux",),
        options={"zim": "archlinux_en_all_maxi", "zim_paths": "*"},
    ),

    # ------------------------------------------------------------- wordlists
    Source(
        "seclists", "SecLists", "wordlists", "git",
        "https://github.com/danielmiessler/SecLists",
        "MIT", "https://github.com/danielmiessler/SecLists", 2.0, None, index=False,
        topics=("wordlists",),
    ),

    # -------------------------------------------------- optional (--optional)
    Source(
        "wikipedia", "Wikipedia (English, with images, Kiwix ZIM)", "optional", "kiwix",
        "wikipedia", "CC BY-SA 4.0 and GFDL", "https://en.wikipedia.org", 115.0, None,
        index=False, options={"zim": "wikipedia_en_all_maxi"},
    ),
    Source(
        "se-security", "Information Security Stack Exchange (Kiwix ZIM)", "optional", "kiwix",
        "stack_exchange", "CC BY-SA 4.0", "https://security.stackexchange.com", 0.42, "zim",
        topics=("web", "privesc", "networking"),
        options={"zim": "security.stackexchange.com_en_all", "zim_paths": "questions/"},
    ),
    Source(
        "se-unix", "Unix & Linux Stack Exchange (Kiwix ZIM)", "optional", "kiwix",
        "stack_exchange", "CC BY-SA 4.0", "https://unix.stackexchange.com", 1.2, None,
        index=False, options={"zim": "unix.stackexchange.com_en_all"},
    ),
    Source(
        "se-serverfault", "Server Fault (Kiwix ZIM)", "optional", "kiwix",
        "stack_exchange", "CC BY-SA 4.0", "https://serverfault.com", 1.5, None,
        index=False, options={"zim": "serverfault.com_en_all"},
    ),
    Source(
        "se-superuser", "Super User (Kiwix ZIM)", "optional", "kiwix",
        "stack_exchange", "CC BY-SA 4.0", "https://superuser.com", 3.7, None,
        index=False, options={"zim": "superuser.com_en_all"},
    ),
    Source(
        "se-askubuntu", "Ask Ubuntu (Kiwix ZIM)", "optional", "kiwix",
        "stack_exchange", "CC BY-SA 4.0", "https://askubuntu.com", 2.6, None,
        index=False, options={"zim": "askubuntu.com_en_all"},
    ),
    Source(
        "se-networkengineering", "Network Engineering Stack Exchange (Kiwix ZIM)", "optional", "kiwix",
        "stack_exchange", "CC BY-SA 4.0", "https://networkengineering.stackexchange.com", 0.13, "zim",
        topics=("networking",),
        options={"zim": "networkengineering.stackexchange.com_en_all", "zim_paths": "questions/"},
    ),
    Source(
        "se-reverseengineering", "Reverse Engineering Stack Exchange (Kiwix ZIM)", "optional", "kiwix",
        "stack_exchange", "CC BY-SA 4.0", "https://reverseengineering.stackexchange.com", 0.11, "zim",
        topics=("exploits",),
        options={"zim": "reverseengineering.stackexchange.com_en_all", "zim_paths": "questions/"},
    ),
    Source(
        "se-crypto", "Cryptography Stack Exchange (Kiwix ZIM)", "optional", "kiwix",
        "stack_exchange", "CC BY-SA 4.0", "https://crypto.stackexchange.com", 0.18, "zim",
        topics=("crypto",),
        options={"zim": "crypto.stackexchange.com_en_all", "zim_paths": "questions/"},
    ),
]

GROUPS = ("guides", "exploits", "foundations", "wordlists", "optional")


def select(only: Optional[List[str]] = None, optional: bool = False) -> List[Source]:
    """Pick sources: everything but `optional` by default, or exactly `only`."""
    if only:
        wanted = set(only)
        unknown = wanted - {s.name for s in SOURCES} - set(GROUPS)
        if unknown:
            raise SystemExit(f"Unknown source(s): {', '.join(sorted(unknown))}. "
                             f"Run `python -m library plan` to see the names.")
        return [s for s in SOURCES if s.name in wanted or s.group in wanted]
    return [s for s in SOURCES if optional or s.group != "optional"]


def by_name(name: str) -> Source:
    for s in SOURCES:
        if s.name == name:
            return s
    raise KeyError(name)
