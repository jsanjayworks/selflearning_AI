---
title: "Start here: web application security"
source: "Second Brain start-here paths"
source_url: ""
licence: "Your own notes"
retrieved: ""
original: "library/start_here/03-web.md"
topics: "web"
---
# Start here: web application security

Folders are inside `library_data/md/`.

1. **How HTTP works.** `rfcs/rfc9110.md` (HTTP semantics), `rfcs/rfc6265.md` (cookies),
   OWASP cheat sheets on sessions: `owasp-cheatsheets/Session_Management_Cheat_Sheet.md`.
2. **The testing method.** OWASP WSTG from the start: `owasp-wstg/` (introduction, then
   information gathering, configuration, authentication, authorization, session management, input validation).
3. **The big bug classes, one at a time.** For each: read the WSTG test, then the
   PayloadsAllTheThings folder, then the HackTricks page, then the matching CWE:
   - SQL injection: `payloadsallthethings/SQL_Injection/`, `hacktricks/pentesting-web/sql-injection/`, `mitre-cwe/CWE-89.md`
   - XSS: `payloadsallthethings/XSS_Injection/`, `hacktricks/pentesting-web/xss-cross-site-scripting/`, `mitre-cwe/CWE-79.md`
   - Command injection: `payloadsallthethings/Command_Injection/`, `mitre-cwe/CWE-78.md`
   - File inclusion / path traversal: `payloadsallthethings/File_Inclusion/`, `Directory_Traversal/`, `mitre-cwe/CWE-22.md`
   - SSRF: `payloadsallthethings/Server_Side_Request_Forgery/`, `mitre-cwe/CWE-918.md`
   - Broken access control / IDOR: `payloadsallthethings/Insecure_Direct_Object_References/`, `mitre-cwe/CWE-639.md`
   - Auth and JWT: `payloadsallthethings/JSON_Web_Token/`, `owasp-cheatsheets/Authentication_Cheat_Sheet.md`
4. **Fixing it (the defender's side).** The OWASP cheat sheet for each class, e.g.
   `owasp-cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.md`.
5. **Real bugs.** Search the CVE list and Exploit-DB for a product you know: *"Show me SQL injection CVEs in WordPress plugins from 2024."*

Ask the brain: *"Explain blind SQL injection with an example request and how to prevent it."*
Practice: an intentionally vulnerable web app (DVWA, Juice Shop) on your own machine, downloaded in advance.
