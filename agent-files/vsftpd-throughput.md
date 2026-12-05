---
update: 2026-12-05 11:16
tags: vsftpd, throughput, cameras, ftp, logging
---

# Camera-to-vsftpd throughput analysis

Investigation of whether camera image/video transfers to pano's vsftpd are
throughput-limited. Data source: the live xferlog
(`/mnt/HD2/pano/logs/vsftpd.log`, xferlog format) and the vsftpd config.

## Conclusion

vsftpd is **not** the bottleneck. The slow cameras are the IP3M-943B models,
and that is a camera-side (FTP client) limitation, not the network or vsftpd.

## vsftpd config

`docker-vsftpd/vsftp.conf` sets **no** rate-limiting directives: no
`local_max_rate`, `anon_max_rate`, `max_per_ip`, or `max_clients`. PASV range is
21100-21110 (11 ports), ample for 9 cameras. So vsftpd itself throttles nothing.

## Measured transfer rates

From the last 200k xferlog entries, `file-size / transfer-time`:

| camera | model     | link  | video rate (dav/mp4) |
|--------|-----------|-------|----------------------|
| cam-01 | IP2M-842  | wifi  | ~518 KB/s            |
| cam-03 | IP2M-842  | wifi  | ~570 KB/s            |
| cam-04 | IP2M-842  | wired | ~561 KB/s            |
| cam-05 | IP2M-842  | wifi  | ~597 KB/s            |
| cam-06 | IP2M-842  | wifi  | ~496 KB/s            |
| cam-07 | IP3M-943B | wifi  | ~147 KB/s            |
| cam-08 | IP3M-943B | wired | ~110 KB/s            |
| cam-09 | IP3M-943B | wifi  | ~161 KB/s            |

Overall video average ~263 KB/s. The split is clean: every IP2M-842 runs
~500-600 KB/s, every IP3M-943B runs ~110-160 KB/s. cam-08 is on **wired**
ethernet and is still the slowest, which points at the IP3M-943B's own FTP
client rather than the link or vsftpd.

## Transfer failures

115 of 200,000 entries (0.06%) are "incomplete" (`i`), but all are 0-byte
`o` (outgoing) entries — the cameras' `SIZE`/`REST` resume checks before
uploading a `.dav_` temp file. Normal FTP behavior, not lost data.

Some large `.dav` uploads show long transfer times (e.g. 600 s for a 60 MB
file ≈ 100 KB/s, and 487 s for a 239 MB file ≈ 490 KB/s); the 600 s cases are
the slow IP3M-943B / manual-record probes, not vsftpd stalls.

## Related logging findings (see LOG.md 112-116)

- The xferlog grew to 6.8 GB because `copytruncate` rotation was too slow to
  keep up (copying gigabytes while cameras kept appending), and the first
  logrotate ran synchronously in the foreground, blocking the hourly loop.
- ~~Connection errors/timeouts are **not** logged at all: only `xferlog_file` is
  set (transfer log); there is no `vsftpd_log_file`, so failed logins,
  timeouts, and aborted connections are invisible.~~ **Closed 2026-12-05:**
  all four configs now set `dual_log_enable=YES` and
  `vsftpd_log_file=/var/log/vsftpd/vsftpd-connection.log`, so `CONNECT` /
  `FAIL LOGIN` / timeouts land in a separate rotated file and are tailed to
  stdout (see LOG.md).
