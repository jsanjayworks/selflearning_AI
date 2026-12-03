---
title: "Start here: networking"
source: "Second Brain start-here paths"
source_url: ""
licence: "Your own notes"
retrieved: ""
original: "library/start_here/01-networking.md"
topics: "networking"
---
# Start here: networking

Read in this order. Folders are inside `library_data/md/`. Every step has a
question you can ask the brain once the library is indexed.

1. **How the internet is layered.** `networks-systems-approach/foundation.md`,
   then `foundation/`. Ask: *"Explain the layers of the network stack with one example packet."*
2. **IP, addressing, subnets, routing.** `networks-systems-approach/internetworking/`,
   then `rfcs/rfc0791.md` (IPv4) and `rfcs/rfc4632.md` (CIDR).
   Ask: *"How do I work out the subnet for 192.168.10.37/27?"*
3. **TCP and UDP.** `networks-systems-approach/e2e/`, `rfcs/rfc9293.md` (TCP),
   `rfcs/rfc0768.md` (UDP). Ask: *"Walk me through the TCP three-way handshake and what a SYN scan does with it."*
4. **The everyday protocols.** DNS `rfcs/rfc1034.md` + `rfc1035.md`, HTTP `rfcs/rfc9110.md`,
   TLS `rfcs/rfc8446.md`, DHCP `rfcs/rfc2131.md`, ARP `rfcs/rfc0826.md`.
5. **Tools.** `tldr/common/` and `tldr/linux/` pages for `ip`, `ss`, `ping`, `traceroute`,
   `dig`, `curl`, `tcpdump`, `nmap`, `nc`; full detail in `man-pages/`.
6. **Attacking networks (on your own lab only).** `hacktricks/generic-methodologies-and-resources/pentesting-network/`,
   then one page per service in `hacktricks/network-services-pentesting/` (start with 21 FTP, 22 SSH,
   80/443 web, 139/445 SMB). Ask: *"What should I check first on an open SMB port?"*
7. **Network security answers from real people.** Network Engineering and Information Security
   Stack Exchange (if you downloaded the optional archives): `se-networkengineering/`, `se-security/`.

Practice: two VMs on a host-only network (e.g. Kali + an intentionally vulnerable VM you
downloaded beforehand). Capture your own traffic with tcpdump and match it to what you read.
