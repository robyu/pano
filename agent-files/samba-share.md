---
update: 2026-12-05
tags: samba, docker, chuyu-server
---

# Plan — Dockerized Samba share on chuyu-server

## Scope / assumptions
- Clients connect by explicit IP (`smb://192.168.2.8/<share>`): SMB3 over TCP 445 only.
  No NetBIOS/nmbd, no broadcast discovery, no `network_mode: host`.
- Host: chuyu-server, Ubuntu 22.04, static `192.168.2.8`; `ryu` = uid/gid 1001,
  member of `docker` group (can run docker without sudo).
- No host `samba` package; smbd/nmbd, smb.conf, and passdb all live in the container.

## Design
- One compose service on the default bridge; publish `445:445`.
- Image: dperson/samba (or servercontainers/samba — final choice TBD).
- Persist Samba state in named volumes: `smb-config:/etc/samba` (smb.conf +
  passdb.tdb/secrets.tdb) plus a bind mount for the shared data.
- USERID=1001 / GROUPID=1001 to preserve host file ownership on the share.

## Host-side work (minimal, no packages)
1. Create/confirm the bind-mount source dir; owner `ryu:ryu` (1001:1001).
2. Verify host firewall allows 445 if ufw/iptables is enforcing (status unknown,
   needs sudo). Docker adds its own iptables rules for published ports.

## Container-side work
1. `docker-compose.yml` with an `smb` service.
2. `smb.conf` (mounted or baked) defining the share.
3. SMB user provisioned (smbpasswd) via env or init.

## Open questions (block execution)
1. Share path: all of `/mnt/HD2`, or a subdir (e.g. `/mnt/HD2/share`)?
2. SMB account: reuse `ryu` or a dedicated share user? Read-only or read-write?
3. Image: dperson/samba vs servercontainers/samba?

## Execution steps (run after DOIT)
1. Resolve open questions.
2. Write compose + smb.conf (+ .env for creds).
3. `docker compose up -d`.
4. Set SMB password; test from client (`smb://192.168.2.8/<share>`).
5. Log to LOG-chuyu-server.md, add wiki note, update INDEX.md.

## Caveats
- No passwordless sudo: firewall changes require the user.
- SMB credentials live in the passdb volume; never commit secrets.