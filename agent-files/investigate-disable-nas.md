---
update: 2026-11-29 16:53
tags: [amcrest, console, nas, ftp, rpc2, cgi, snapshot]
---

# Reliable NAS[0].Enable disable (RESOLVED)

## Goal

Make `NAS[0].Enable=false` reliable on the IP2M-842 so that both the
Configuration tab and the console's snapshot NAS-suspend flow can disable FTP
without corrupting or restarting the camera web server. **Status: implemented
and live-verified 2026-11-29.**

## Observed failure

Manual `NAS[0].Enable=false` attempts in the console failed. From
`amcrest-console/cameras/log-192.168.2.121.log`:

- `2026-11-29 16:21:11` CGI
  `configManager.cgi?action=setConfig&NAS[0].Enable=false` returns HTTP 200 with
  body `Error`.
- `2026-11-29 16:21:11` the console falls back to RPC2.
- `2026-11-29 16:21:12` RPC2 sends
  `configManager.getConfig` with `{"name":"NAS"}`.
- `2026-11-29 16:21:13` `/RPC2` closes the connection without a response.

Earlier attempts at 16:13 and 16:20 show the same sequence.

## Root cause (corrected)

The RPC2 config name `NAS` is correct; the hypothesis that it was unsupported
was wrong. The camera's own `js/recordStorageConfig.js` FTP tab writes exactly
`configManager.setConfig("NAS", <full table>, cb)`, and `getConfig`/`setConfig`
with name `NAS` work live.

The failure was the order and shape of the write:

- The flat CGI NAS write (`action=setConfig&NAS[0].Enable=false`) is always
  rejected with the body `Error`, and the rejected write can perturb or restart
  the single-connection web server.
- The console then immediately fell back to RPC2, which was still in that
  restart window, so `/RPC2` dropped the connection.
- A correct NAS write is an RPC2 **full-table** read-modify-write. Sending only
  `Enable`, or building the table from redacted values, risks clobbering fields
  such as `Password`.

Live-verified 2026-11-29 against cam-01: RPC2 `getConfig("NAS")` returns the
4-row table (including the plaintext FTP `Password`); flipping
`table[0].Enable`, then `setConfig("NAS", <full table>, "options":"")`, changes
`NAS[0].Enable` (confirmed via CGI and RPC2), preserves
`Address=192.168.2.8`, `Directory=cam-01`, `Port=21`, `TimeOut=0`,
`UserName=ftpupload`, and the 6-character password, and reduces the
snapshot-fetch time from a 16.6 s / HTTP 500 FTP stall to 0.55 s.

## Implementation (done)

1. `camera.CameraClient.set_nas_changes()` — RPC2 full-table RMW. Each RPC2
   call uses a short `NAS_RPC_TIMEOUT` (5 s) because NAS writes block while the
   camera's FTP/storage service is busy. On a timeout it drops the cached
   session, waits for the web server to answer again (`_wait_for_camera`), then
   **re-reads the NAS table first**: if the first write already landed it
   returns success without a second `setConfig` (duplicate reconfigurations can
   destabilize the camera); only an unapplied change is written once more. The
   whole operation is bounded by `NAS_WRITE_DEADLINE` (20 s).
2. `camera.CameraClient.set_section_changes()` — for `NAS` on IP2M-842
   (`nas_writes_via_rpc()`), skip the rejected CGI write and use
   `set_nas_changes()`. Other models keep CGI-first.
3. `configfile.write_and_verify()` — for `NAS`, re-reads once after
   `NAS_VERIFY_RETRY_DELAY` (0.5 s) before reporting a verification mismatch, to
   absorb CGI-vs-RPC2 lag.
4. `server.py` — manual Configuration-tab NAS apply now holds `nas_lock`, the
   same lock the snapshot suspend/restore flow uses, so a manual apply cannot
   interleave with a snapshot.
5. Suspend/restore (`server.suspend_nas`/`restore_nas`) kept their flat
   change-set interface: they still pass `{"NAS[n].Enable": "false"}` /
   original-value strings to `write_and_verify`, which now routes through the
   verified writer. `X-NAS-Suspended` / `X-NAS-Suspend-Warning` and
   `--no-nas-suspend` are unchanged.
6. Restore bug found 2026-11-29 and fixed: `restore_nas` used to diff the whole
   NAS section, which validated unused rows. The camera reports empty
   `NAS[1..3].Address`/`Directory`, so `schemas.normalize_value` rejected them
   and restore aborted, leaving `NAS[0].Enable=false` after the mask image
   loaded. Restore now diffs only the originally changed keys
   (`diff_changes("NAS", live, target)`), so empty unused slots are ignored.
7. Second failure found 2026-11-29: the first NAS RPC2 `setConfig` after a
   console restart hung for the full 20 s, so suspend + snapshot exceeded the
   browser's 30 s abort (the image never displayed) and `Enable` stayed false
   through the equally slow restore; the camera then rebooted. Fixed by the
   5 s per-attempt timeout, recovery wait, and read-before-rewrite above.
8. `_api_snapshot` now skips the snapshot and returns HTTP 502 with
   `nas_suspend_error` when NAS cannot be disabled within the deadline, instead
   of making the browser wait for the 30 s abort. `static/app.js` re-reads the
   NAS section after a snapshot (polling until the pre-snapshot Enable values
   are back) so the Configuration tab does not keep showing the mid-suspend
   `false`.

## Tests

`amcrest-console` tests cover: IP2M NAS routing skips CGI; full-table field and
password preservation; read drop and write-response drop with read-before-
rewrite (no duplicate write when already applied); explicit failure after two
attempts; non-842 CGI-first; NAS verification re-read; suspend/restore
fail/warn paths; suspend failure skipping the snapshot; empty unused NAS slots
during restore; and `--no-nas-suspend` making no NAS writes. Full suite: 299
tests pass.

## Workaround (no longer required)

`--no-nas-suspend` remains available as an escape hatch, and FTP can still be
disabled through the camera's built-in web UI, but neither is needed for the
842 now.

