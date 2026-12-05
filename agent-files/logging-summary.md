---
update: 2026-12-05
tags: logging, logrotate, vsftpd, lighttpd, docker
---

# Logging and logrotation in vsftpd / lighttpd

A reference for where each service writes logs and why logrotation in these
containers was hard to get right.

## Shared host log directory

`docker-compose-setup.sh` sets `PANO_LOG=/mnt/HD2/pano/logs`. All three
containers bind-mount pieces of it:

- **lighttpd** mounts `${PANO_LOG}:/var/log` (the whole dir)
- **vsftpd** mounts `${PANO_LOG}:/var/log/vsftpd` (the same host dir, at a
  nested path — so vsftpd's `/var/log/vsftpd/*` *is* lighttpd's `/var/log/*`)
- **pano** mounts `${PANO_LOG}:/home/pano/logs`

So every service's log, rotated file, and logrotate state file lands in the
**same host directory**, which is world-writable (`0777`). The host dir
currently holds (among others) `lighttpd-access.log`, `lighttpd-error.log`,
`pano.log`, `pano.log.N`, `vsftpd.log`, `vsftpd-connection.log`, and several
`.status` files.

## vsftpd

| What | Container path | Written by |
|---|---|---|
| transfer log (xferlog, wu-ftpd format) | `/var/log/vsftpd/vsftpd.log` | `xferlog_file` |
| connection/diagnostic log | `/var/log/vsftpd/vsftpd-connection.log` | `vsftpd_log_file` |

- `xferlog_std_format=YES` alone means **only** the transfer log is written;
  vsftpd's own connection log (`CONNECT`, `FAIL LOGIN`, timeouts, "kicked")
  is suppressed. Fixed 2026-12-05 by adding `dual_log_enable=YES` +
  `vsftpd_log_file=/var/log/vsftpd/vsftpd-connection.log` to all four configs
  (plain + the three FTPS variants). `dual_log_enable` writes both formats in
  parallel.
- vsftpd has **no syslog dependency** either way; the diagnostic stream would
  have gone to syslog (and nowhere, since no syslog daemon runs) before
  `vsftpd_log_file` was set.
- Log files are created `0600 root` by vsftpd.
- The container's `start.sh` runs `/usr/sbin/vsftpd` with `background=NO` but
  still `&`-backgrounds it, then `tail -n 0 -F` **both** log files to stdout
  (so `docker logs` shows them interleaved), then `wait`s on the daemon.

## lighttpd

| What | Container path | Config key |
|---|---|---|
| error log | `/var/log/lighttpd-error.log` | `server.errorlog` |
| access log | `/var/log/lighttpd-access.log` | `accesslog.filename` |

- `var.logdir = "/var/log"` in `lighttpd.conf`; both paths are built from it.
- lighttpd runs as user `www`, so rotated replacement files must stay
  `www`-writable (`create 0644 www www` in the logrotate drop-in).
- The four `debug.*` directives (`debug.log-request-header`,
  `debug.log-response-header`, `debug.log-request-handling`,
  `debug.log-file-not-found`) were disabled — they inflated
  `lighttpd-error.log` to 2.2 GB for no operational value.
- `start.sh` backgrounds `lighttpd -D`, tails both logs to stdout, and `wait`s.

## How rotation is driven

Neither image runs cron. Each `start.sh` runs its own hourly loop:

```
while :; do sleep 3600; logrotate -s <state-file> /etc/logrotate.d/<svc>; done &
```

- vsftpd: state file `/var/log/vsftpd/logrotate-vsftpd.status`
- lighttpd: state file `/var/log/logrotate-lighttpd.status`

Both drop-ins rotate at `size 10M`, keep 10, `compress`, `missingok`,
`notifempty`. Both use **rename + postrotate SIGHUP** (not `copytruncate`) —
see below. SIGHUP makes the daemon reopen the rotated-away file; vsftpd gets it
via `/var/run/vsftpd/vsftpd.pid`, lighttpd via `/run/lighttpd.pid`.

## Why logrotation was so complicated

The pain came from five independent problems stacking:

1. **No cron / no logrotate in the image.** `logrotate` had to be added to the
   Dockerfiles, and the hourly loop hand-rolled into each `start.sh`. Because
   the daemon is the foreground/PID-1 process, `start.sh` had to background it,
   `tail` the logs, run the loop, and `wait` on the daemon so signals still
   reach it.

2. **World-writable drop-in files are ignored.** The `logrotate-*` drop-ins
   were copied into `/etc/logrotate.d/` with mode `0664` (host umask), and
   logrotate silently ignores group/world-writable files there ("Handling 0
   logs"). Fixed with `RUN chmod 0644` in the Dockerfiles.

3. **Insecure parent directory (`0777`) makes logrotate skip every file**
   ("parent directory has insecure permissions"). The shared host log dir is
   `0777`, so logrotate needed `su root root` to be willing to rotate.

4. **`copytruncate` doesn't scale.** The first rotation approach copied the
   whole file while cameras kept appending. With a multi-GB accumulated
   `vsftpd.log` that copy took 10+ minutes and never caught up, so the log
   never shrank and compression never ran. Switched to rename-based rotation +
   `postrotate` SIGHUP, which is instant (the old 6.3 GB file was gzip'd once
   to 428 MB).

5. **State-file collision.** vsftpd and lighttpd logrotate state both
   defaulted to `logrotate.status` in a directory both containers see as the
   same host dir, so they clobbered each other. Fixed with distinct
   `logrotate-<svc>.status` files.

A related caveat: vsftpd's connection diagnostics were **never captured in the
first place** (nothing but the transfer log was configured), which is why the
whole logging effort started — see LOG.md 117 / 120 and
`agent-files/vsftpd-throughput.md`.