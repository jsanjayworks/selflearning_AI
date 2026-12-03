---
title: "Start here: privilege escalation"
source: "Second Brain start-here paths"
source_url: ""
licence: "Your own notes"
retrieved: ""
original: "library/start_here/04-privilege-escalation.md"
topics: "privesc"
---
# Start here: privilege escalation

Do `02-linux.md` first. Folders are inside `library_data/md/`.

**Linux**
1. **The checklist.** `hacktricks/linux-hardening/main-system-information/linux-privilege-escalation-checklist.md`
2. **The full guide.** `hacktricks/linux-hardening/linux-basics/linux-privilege-escalation/README.md`
   (sudo rules, SUID, capabilities, cron, writable paths, kernel exploits, containers).
3. **Abusing allowed binaries.** `gtfobins/` has one page per binary. Ask: *"I can run `sudo find`. What can I do with it?"*
4. **Kernel and service exploits.** Search `exploitdb/exploits/linux/` and the CVE list by kernel or
   service version: *"Local privilege escalation exploits for Linux kernel 5.8"*.
5. **ATT&CK view.** `mitre-attack/enterprise/tactics/TA0004.md` (Privilege Escalation) and its techniques,
   e.g. `T1548.003` (sudo), `T1068` (exploitation for privilege escalation).
6. **Payloads and reverse shells.** `payloadsallthethings/Methodology_and_Resources/` (Linux privesc, reverse shell cheat sheet).

**Windows**
1. **The checklist.** `hacktricks/windows-hardening/checklist-windows-privilege-escalation.md`
2. **The full guide.** `hacktricks/windows-hardening/windows-local-privilege-escalation/`
3. **Built-in binaries.** `lolbas/` (one page per Windows binary).
4. **Active Directory.** `hacktricks/windows-hardening/active-directory-methodology/` and `the-hacker-recipes/`.
5. **Test it like a defender.** `atomic-red-team/` has small tests per ATT&CK technique.

Ask the brain: *"Give me a step-by-step Linux privesc enumeration routine and what each finding means."*
Practice only on machines you own or are allowed to test.
