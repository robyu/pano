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
- Password handling: read without `--include-secrets`; the password is stored
  as `<redacted>` and `--config write` skips it, so the camera keeps its
  current password.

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

Read and save the baseline:

```bash
python3 console.py --ip 192.168.2.121 \
  --pano-config ../pano/pano-docker.json \
  --state-dir "$TESTDIR" --backup-dir "$TESTDIR/backups" --noui \
  --config read --config-file "$TESTDIR/baseline.json"
```

Confirm the baseline has `NAS[0].Address=192.168.2.8`,
`NAS[0].Port=21`, `NAS[0].TimeOut=0`. Do not proceed if it does not.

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

1. Build a variant file that changes only the three NAS keys:

   ```bash
   python3 - "$TESTDIR/baseline.json" "$TESTDIR/timeout-$V.json" \
     "$V" "$PROBE_HOST" "$PROBE_PORT" <<'PY'
   import json, sys
   base, out, timeout, host, port = sys.argv[1:6]
   with open(base, encoding="utf-8") as handle:
       doc = json.load(handle)
   values = doc["sections"]["NAS"]["values"]
   values["NAS[0].Address"] = host
   values["NAS[0].Port"] = port
   values["NAS[0].TimeOut"] = timeout
   with open(out, "w", encoding="utf-8") as handle:
       json.dump(doc, handle, indent=2)
   PY
   ```

2. Dry-run and confirm only `NAS[0].Address`, `NAS[0].Port`, and
   `NAS[0].TimeOut` are planned. Stop if any other key appears:

   ```bash
   python3 console.py --ip 192.168.2.121 \
     --pano-config ../pano/pano-docker.json \
     --state-dir "$TESTDIR" --backup-dir "$TESTDIR/backups" --noui \
     --config write --config-file "$TESTDIR/timeout-$V.json" --dry-run
   ```

3. Apply the variant:

   ```bash
   python3 console.py --ip 192.168.2.121 \
     --pano-config ../pano/pano-docker.json \
     --state-dir "$TESTDIR" --backup-dir "$TESTDIR/backups" --noui \
     --config write --config-file "$TESTDIR/timeout-$V.json"
   ```

   Exit 0 means the camera re-read and verified the values. Exit 8 with a
   `TimeOut` mismatch is a finding: the firmware may clamp or ignore it.

4. Start the probe if it is not already running.

5. Trigger an upload by creating motion in front of cam-01. Do not use the
   camera's FTP "Test" button; it is a known firmware bug on these units.

6. Wait with this ceiling:

   - `0`: 600 s.
   - Nonzero: `max(300, 3 × value)` seconds.

7. Stop the probe, save the log, and repeat for the next value.

## Restore

1. Stop the probe so no sessions linger.

2. Write the baseline back:

   ```bash
   python3 console.py --ip 192.168.2.121 \
     --pano-config ../pano/pano-docker.json \
     --state-dir "$TESTDIR" --backup-dir "$TESTDIR/backups" --noui \
     --config write --config-file "$TESTDIR/baseline.json"
   ```

3. Verify no drift. The dry-run should report no changes:

   ```bash
   python3 console.py --ip 192.168.2.121 \
     --pano-config ../pano/pano-docker.json \
     --state-dir "$TESTDIR" --backup-dir "$TESTDIR/backups" --noui \
     --config write --config-file "$TESTDIR/baseline.json" --dry-run
   ```

4. Re-read and compare `NAS[0].Address`, `NAS[0].Port`, and
   `NAS[0].TimeOut` against the baseline.

5. Trigger motion again and confirm a new file lands in the real FTP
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
