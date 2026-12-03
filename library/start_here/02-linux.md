---
title: "Start here: Linux"
source: "Second Brain start-here paths"
source_url: ""
licence: "Your own notes"
retrieved: ""
original: "library/start_here/02-linux.md"
topics: "linux"
---
# Start here: Linux

Folders are inside `library_data/md/`.

1. **The shell and everyday commands.** `hacktricks/linux-hardening/linux-basics/useful-linux-commands.md`,
   then `tldr/common/` and `tldr/linux/` (one short page per command). Ask: *"Give me the 20 commands I need first and what each does."*
2. **Files, users and permissions.** `man-pages/man7/` (`credentials.7`, `capabilities.7`, `path_resolution.7`),
   `man-pages/man2/chmod.2.md`, ArchWiki *File permissions and attributes* and *Users and groups* (`archwiki/`).
3. **Processes, services, logs.** ArchWiki *systemd*, *Systemd/Journal*, *cron*; `man-pages/man5/proc.5.md`.
4. **Networking on Linux.** ArchWiki *Network configuration*, *iptables*/*nftables*; `tldr/linux/ip.md`, `ss.md`.
5. **Hardening.** ArchWiki *Security*; `hacktricks/linux-hardening/` overview.
6. **Bash scripting.** `man-pages` doesn't include bash itself; use `tldr`, Unix & Linux Stack Exchange
   (`/zim` search if downloaded) and Python docs `python-docs/` for scripting in Python instead.
7. **Then go on to privilege escalation** (`04-privilege-escalation.md`).

Ask the brain: *"Explain what setuid does and why it matters for security."*
Practice: a throwaway Linux VM; break and fix it on purpose.
