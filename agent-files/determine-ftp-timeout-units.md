---
update: 2026-11-29
tags: [amcrest, ftp, nas, timeout, ip2m-842, testing]
---

# Determine NAS/FTP TimeOut units and semantics

Open question: what does `NAS[n].TimeOut` mean on the IP2M-842, and is `0`
really "no timeout"? `amcrest-config-reference.md` currently says milliseconds
and infers `0 = no timeout`, but the console schema caps the value at 3600 and
the 943B holds 10000, so the units are inconsistent. The 842 web UI has no
control for this field; it exists only in the CGI config.

This is an operational probe. It does not change source code.

## Scope and risk

- Target: cam-01, `192.168.2.121`, IP2M-842, firmware `2.212.0000.2.R`.
- Only `NAS[0].Address`, `NAS[0].Port`, and `NAS[0].TimeOut` change.
- While the test runs, cam-01 uploads go to the probe server instead of the
  real FTP host, so pano misses that camera's clips. Run in a low-traffic
  window and keep the test short.
- The camera stays reachable because `Network` is never modified.
- Password handling: `--set` writes only the key it names, so the stored FTP
  password is never re-sent or reset.

## Preflight

No `.conda_env` exists in this repo; use system `python3` (3.14.6 at the time
of writing).

```bash
cd /Users/ryu/fromgit/pano/amcrest-console
export TESTDIR=/tmp/amcrest-timeout-121
export PROBE_HOST=192.168.2.8
export PROBE_PORT=2121
mkdir -p "$TESTDIR/backups"
```

Use a probe host/port the camera can reach. Best choice is the real FTP host
(`192.168.2.8`) on a high port such as `2121`, so port 21 and vsftpd stay
untouched. Fallback: the Mac's LAN IP plus a free port; check the macOS
firewall allows the Python listener.

Read the three values to record the baseline:

```bash
for KEY in 'NAS[0].Address' 'NAS[0].Port' 'NAS[0].TimeOut'; do
  python3 console.py --ip 192.168.2.121 \
    --pano-config ../pano/pano-docker.json --state-dir "$TESTDIR" --noui \
    --get "$KEY"
done
```

Expect `192.168.2.8`, `21`, `0`, but record whatever it prints as the baseline
and do not assume those values. No baseline file is needed: each `--set` creates
its own pre-write backup under `$TESTDIR/backups` because NAS is a dangerous
section. If you still want a full-config safety copy, add one `--config read`
with `--config-file "$TESTDIR/baseline.json"`.

## Probe server

Create `probe_ftp.py` on the probe host. It must:

- Bind `0.0.0.0:<PROBE_PORT>`, be threaded, and log one line per event with a
  monotonic timestamp and peer address.
- Speak enough plain FTP to reach the data transfer:
  - `220` on connect
  - `331` for `USER`, `230` for `PASS`
  - `200` for `TYPE`, `OPTS`, `CWD`, `PWD`, unknown commands
  - `227` for `PASV` (open an ephemeral listener and advertise it)
  - `229` for `EPSV`
  - `150` for `STOR`/`APPE`
  - `221` for `QUIT`
  - `500`/`534` for `AUTH TLS`, to keep the session plain FTP
- On `STOR`: accept the data connection, then **never read it and never send
  `226`**. Hold the session until the control connection closes or a 600 s
  ceiling expires.
- Log these events: `accept`, `login_ok`, `stor`, `data_accept`, `data_eof`,
  `abor`, `ctrl_eof`, `ceiling`.
- Optionally support a control-stall mode that accepts TCP but never sends
  `220`, to test whether `TimeOut` governs connection setup instead of the
  transfer.

Measurement per upload:

```text
latency = ctrl_eof - stor
```

Use the median of at least two uploads per value. If `stor` never appears, the
run is invalid: motion did not trigger an upload.

Run it:

```bash
python3 probe_ftp.py --bind 0.0.0.0 --port "$PROBE_PORT" \
  --log "$TESTDIR/probe.log"
```

## Test matrix

Two nonzero points are required to distinguish units.

| TimeOut | Purpose |
|---|---|
| `0` | Current value; does it ever abort? |
| `30` | Seconds → ≈30 s; milliseconds → ≈0.03 s |
| `120` | Confirms linear scaling and units |

Optional fourth point: `300`, if the first two are ambiguous.

## Per-value procedure

Only three keys change, so use `--set` per key instead of building and writing a
whole config file. Each `--set` reads the live NAS section, changes one key,
writes, and verifies it; every other NAS key (including the password) is left
untouched. Because `--set` can only touch the key it names, the "confirm nothing
else changed" check the old file method needed is automatic.

Set Address and Port before TimeOut so the camera never measures a timeout while
the probe target is half-configured, and trigger motion only after all three are
applied.

1. Preview each change without writing:

   ```bash
   for KV in \
     "NAS[0].Address=$PROBE_HOST" \
     "NAS[0].Port=$PROBE_PORT" \
     "NAS[0].TimeOut=$V"; do
     python3 console.py --ip 192.168.2.121 \
       --pano-config ../pano/pano-docker.json \
       --state-dir "$TESTDIR" --backup-dir "$TESTDIR/backups" --noui \
       --set "$KV" --dry-run
   done
   ```

   Each line must report only `key: old -> new` (or `key: unchanged`) for the
   one key you named, and print its current value. Use this to confirm the
   baseline before the first run; a value that already matches prints
   `unchanged`.

2. Apply the changes in the same order:

   ```bash
   for KV in \
     "NAS[0].Address=$PROBE_HOST" \
     "NAS[0].Port=$PROBE_PORT" \
     "NAS[0].TimeOut=$V"; do
     python3 console.py --ip 192.168.2.121 \
       --pano-config ../pano/pano-docker.json \
       --state-dir "$TESTDIR" --backup-dir "$TESTDIR/backups" --noui \
       --set "$KV"
   done
   ```

   Exit 0 (or `unchanged`) means the camera re-read and verified the value.
   Exit 8 with a `TimeOut` mismatch is a finding: the firmware may clamp or
   ignore it.

3. Confirm the three values landed:

   ```bash
   for KEY in 'NAS[0].Address' 'NAS[0].Port' 'NAS[0].TimeOut'; do
     python3 console.py --ip 192.168.2.121 \
       --pano-config ../pano/pano-docker.json --state-dir "$TESTDIR" --noui \
       --get "$KEY"
   done
   ```

   Bounds note: `--set` enforces the schema, so `TimeOut` is capped at 3600
   (`schemas.py:263`). Every matrix value fits. Probing a value above 3600 (for
   example the 943B's 10000) would need a schema change.

4. Start the probe if it is not already running.

5. Trigger an upload by creating motion in front of cam-01. Do not use the
   camera's FTP "Test" button; it is a known firmware bug on these units.

6. Wait with this ceiling:

   - `0`: 600 s.
   - Nonzero: `max(300, 3 × value)` seconds.

7. Stop the probe, save the log, and repeat for the next value.

## Restore

1. Stop the probe so no sessions linger.

2. Set the three keys back to the baseline values captured in preflight, in any
   order. Substitute the recorded values; the ones below are only the expected
   defaults:

   ```bash
   for KV in \
     "NAS[0].Address=192.168.2.8" \
     "NAS[0].Port=21" \
     "NAS[0].TimeOut=0"; do
     python3 console.py --ip 192.168.2.121 \
       --pano-config ../pano/pano-docker.json \
       --state-dir "$TESTDIR" --backup-dir "$TESTDIR/backups" --noui \
       --set "$KV"
   done
   ```

3. Re-read the three keys and compare against the baseline. Any divergence is
   drift the firmware introduced:

   ```bash
   for KEY in 'NAS[0].Address' 'NAS[0].Port' 'NAS[0].TimeOut'; do
     python3 console.py --ip 192.168.2.121 \
       --pano-config ../pano/pano-docker.json --state-dir "$TESTDIR" --noui \
       --get "$KEY"
   done
   ```

4. Trigger motion again and confirm a new file lands in the real FTP
   directory `cam-01` on `192.168.2.8`, or that pano logs a new upload. If
   uploads do not resume, power-cycle the camera.

## Interpretation

| Observation | Conclusion |
|---|---|
| Abort ≈ `value` seconds | `TimeOut` is seconds |
| Abort ≈ `value × 0.001` seconds | `TimeOut` is milliseconds |
| Abort ≈ `value × 0.1` seconds | `TimeOut` is 100 ms ticks |
| No abort for any value | Firmware ignores the field |
| `0` never aborts, nonzero does | `0` means no timeout |
| `0` aborts at the same fixed latency as nonzero | `0` is a default, not infinite |
| Abort happens before login/PASV | `TimeOut` governs connection setup, not transfer |

Record the latency/value ratio for each nonzero run; it is the cleanest
unit signal.

## Results template

```text
Date:
Camera: 192.168.2.121 / IP2M-842 / 2.212.0000.2.R
Probe host:port:
Baseline: Address=  Port=  TimeOut=
Real FTP target: 192.168.2.8:21 / cam-01

TimeOut  Trial  STOR time  ctrl_eof  latency  notes
0        1
0        2
30       1
30       2
120      1
120      2

Ratio latency/value at 30:
Ratio latency/value at 120:
Control-stall latency:
Conclusion:
Restored: yes/no
Real upload after restore: yes/no
```

## Follow-up

After the probe, update `amcrest-config-reference.md` with the measured units
and semantics, add the result to `LOG.md`, and, if the units are confirmed,
update the `TimeOut` help text or bounds in `amcrest-console/schemas.py`.
