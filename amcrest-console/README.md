# Amcrest console

A small, LAN-accessible web console for one Amcrest/Dahua camera. It replaces
the old NPAPI browser plugin for the parts pano needs: viewing a snapshot and
(in later phases) editing the motion mask and config.

Phase 1 provides browser login, an in-memory session, and snapshot proxying.
Phase 2 adds the legacy motion-mask editor and a per-camera JSON configuration
mirror. Phase 3 adds the Configuration tab: sanitized raw views, schema-driven
forms, verified read-modify-write, and pre-write backups. Phase 4b adds
`--noui --config {read,write}`, a non-interactive, scriptable mode that never
writes `Network` settings.

## Requirements

- Python 3.7+ (stdlib only; no pip installs)
- A reachable camera on the local network

## Run

```bash
cd amcrest-console
python3 console.py --ip 192.168.2.121
```

The camera model is detected from the camera after login (`magicBox.cgi`).

The console binds `0.0.0.0:8765` by default and prints the URLs to open:

```text
Listening on 0.0.0.0:8765 (login required).
Open: http://192.168.2.5:8765/
Open: http://127.0.0.1:8765/
```

From any browser on the local network, open the LAN URL and sign in with the
camera username/password. No URL token or SSH tunnel is needed. Credentials are
kept in the proxy's memory only; they are never written to disk, the URL, the
cookie, or the page source.

Use `--bind 127.0.0.1` to restrict access to the local machine.

Useful options:

- `--camera-port` — camera HTTP port (default 80)
- `--port` — console port (default 8765)
- `--bind` — bind address (default `0.0.0.0`; `127.0.0.1` for local only)
- `--allow-host HOST[:PORT]` — extra accepted Host names (repeatable)
- `--auth {auto,basic,digest}` — default `auto` (supplied/detected model, then challenge)
- `--request-delay` — seconds between camera requests (default 1.0; 0 when a
  non-IP2M `--model` is supplied)
- `--timeout` — camera request timeout (default 20s)
- `--state-dir` — mirror and log directory (default `amcrest-console/cameras/`)
- `--state-file` — explicit mirror file for this camera
- `--backup-dir` — pre-write backup directory (default `amcrest-console/backups/`)
- `--no-browser` — print the URL without opening a browser
- `--no-nas-suspend` — do not temporarily disable `NAS[n].Enable` while loading
  the motion mask snapshot (enabled by default)
- `--log-level {DEBUG,INFO,WARNING,ERROR}` — protocol log verbosity (default `INFO`)
- `--log-file PATH` — override the default per-camera log file

See [Non-interactive mode](#non-interactive-mode) for `--noui` and its
`--config` / `--config-file` options.

`--model` is optional. After a successful login the console asks the camera for
its device type, stores it in the mirror, and uses it for the IP2M-842 safety
rules (skip `getSoftwareVersion`, conservative request delay). Supplying
`--model` only pre-seeds those heuristics before login.

## Motion mask and JSON mirror

The console loads the camera's legacy `MotionDetect[0].Region[0..17]` mask,
draws it over the snapshot, and lets you paint or erase cells. Painted cells are
motion-sensitive (motion there triggers detection); unpainted cells are ignored.
Apply sends all 18 rows in one `setConfig` call, re-reads the mask, and only
reports success if
the camera returns exactly what was written. If the camera rejects the CGI
write (the IP2M-842 does), the console falls back to the camera's RPC2 web API
(`configManager.setConfig` with the full MotionDetect table) and still verifies
through CGI. The newer `MotionDetectWindow` model is displayed read-only and is
never written directly.

Before each snapshot load (initial display and **refresh snapshot**), the console
reads every live `NAS[n].Enable`, caches the original values, and sets enabled
slots to `false`. This avoids an enabled NAS/FTP upload stalling the snapshot.
On the IP2M-842 the NAS write uses the camera's RPC2 full-table
read-modify-write (the flat CGI NAS write is rejected); other fields, including
the FTP password, are preserved. NAS RPC2 writes use a short per-call timeout
and, after a timeout, re-read the table and only re-write if the change did not
land. The snapshot request is limited to 30 seconds regardless of `--timeout`.
The cached `NAS[n].Enable` values are restored afterwards, including when the
snapshot fails or times out. A timeout is reported in the UI. If NAS cannot be
disabled in time, the snapshot is skipped and the UI reports the suspend error
rather than waiting for the browser abort. Use `--no-nas-suspend` to disable
this behavior.

The UI has two tabs. **Legacy mask** is the editable view above. The **Region
masks** tab overlays all four `MotionDetectWindow` regions on the snapshot in
distinct colors and is read-only (no paint or apply controls). On the current
cameras only the first window has cells; the other three are empty, so their
legend entries show `0 cells`. Window rows are flipped horizontally for display
so the first region aligns with the legacy mask. A window whose grid cannot be
decoded (for example cam-05's 12-row variant) is listed as
`region grid unavailable`.

One JSON file per camera is kept in `cameras/<ip>.json`, where `<ip>` is the
address given to `--ip` (IPv6 addresses are slugified, for example
`fe80::1` becomes `fe80-1.json`). `--state-file` overrides the path. Logs,
configuration exports, and pre-write backups are also named from the IP. The
camera is the source of truth: the file is updated after every successful read
and every verified write. If the camera is unreachable, the last mirror is
shown marked stale and Apply is disabled. Secret-looking keys are redacted
before anything is written, and mirrors are mode 0600. `cameras/` is
gitignored. Mirrors created by older builds under a label (for example
`cam-01.json`) are not read; rename them to `<ip>.json` or delete them.

## Configuration

The **Configuration** view lists the allowlisted sections (`General`,
`Network`, `NAS`, `NTP`, `Encode`, `AutoMaintain`, `MotionDetect`,
`StorageSchedule`) and shows sanitized raw JSON for each. Every section has a
schema-driven form; only fields declared in `schemas.py` are writable. In
`General`, `LocalNo` remains read-only; the machine name and login-lockout
fields can be edited. Unknown firmware keys remain visible in the raw viewer
but cannot be changed.
`Network.bond0.*` (the inert bonding pseudo-interface) is read-only and appears
only in the raw JSON. On the Network form, `IPAddress`, `SubnetMask`, and
`DefaultGateway` stay populated but are disabled while that interface's
`DhcpEnable` is `true`; the server also rejects such writes unless the same
request disables DHCP.

The Encode form exposes the Camera / Snapshot interval for all three snapshot
types (regular, motion, alarm) in **seconds**, grouped with each type's image
size and quality as *Snapshot (regular)*, *Snapshot (motion detection)*, and
*Snapshot (alarm)*. The camera stores the interval as
`Encode[0].SnapFormat[n].Video.FPS = 1 / seconds`, so custom intervals are
fractional FPS. The form converts seconds to raw FPS; the raw JSON viewer,
mirror, backups, and `--config read/write` keep the raw FPS value. On the
IP2M-842 the flat CGI Encode write is rejected, so the console uses the RPC2
full-table read-modify-write for Encode as well.

The **Storage schedule** form has four 24x7 toggles: recording general,
recording motion, snapshot general, and snapshot motion. The console reads the
camera's `Record[0].TimeSection` and `Snap[0].TimeSection` tables, derives the
four toggles from period 0 of every day, and writes back a canonical week:
period 0 is `00:00:00-23:59:59` for all seven days and periods 1-5 are cleared.
This intentionally collapses any existing per-day or per-hour schedule; it does
not expose those periods. The leading `TimeSection` value is a bitmask
(`1` general, `2` motion); alarm bits are not preserved. Both tables are written
through the RPC2 full-table API, so other fields and channels are retained.
The raw configuration pane for this section shows the actual flattened camera
keys (`Record[n].TimeSection[day][period]`, `Snap[n].TimeSection[day][period]`,
and other `Record`/`Snap` fields); the four `StorageSchedule.*` toggles are
synthetic and form-only. Pre-write backups include the original raw `Record`
and `Snap` tables under the section's `raw_tables` key.

Apply re-reads the live section, checks the section revision, sends only changed
keys, then re-reads and verifies every key. A stale revision returns 409; a
verification mismatch returns 502 with expected/actual values and does not
update the mirror. `MotionDetect` in the Configuration view edits only `Enable`
and `Level`; the 18x22 mask is still edited in the Legacy mask tab, and window
models remain read-only.

`General`, `Network`, `NAS`, and `StorageSchedule` are marked dangerous and
require the typed confirmation phrase shown in the UI (`APPLY GENERAL`,
`APPLY NETWORK`, `APPLY NAS`, `APPLY STORAGE SCHEDULE`). Before any of those
writes, the console reads all allowlisted sections and writes a complete
sanitized backup under `amcrest-console/backups/` (mode 0600, gitignored). Network address changes can disconnect the camera; the
console reports the write as unverified and marks the mirror stale. Restart it
with the new `--ip` if needed.

**Download backup** writes a sanitized full JSON snapshot with
`Content-Disposition: attachment`. If a section cannot be read live, the
download is marked `complete: false` and may use the last mirror for that
section. Passwords are stored as `<redacted>` in mirrors and backups; restore
must re-enter them.

## Non-interactive mode (`--noui`)

`--noui` runs one action and exits. It never binds a port, never opens a
browser, and never serves HTTP, so it is safe to call from cron or a shell
script:

```bash
# camera -> file (edit it offline)
python3 console.py --ip 192.168.2.129 --noui --config read

# file -> camera
python3 console.py --ip 192.168.2.129 --noui --config write

# firmware version (safe on every model)
python3 console.py --ip 192.168.2.121 \
  --model amcrest-ip2m-842 --noui --firmware
```

Either `--config {read,write}` or `--firmware` is required with `--noui`; bare
`--noui` is a usage error, as is `--config` or `--firmware` without `--noui`,
or combining the two. `--port`, `--bind`, `--allow-host`, `--no-browser`, and
`--no-nas-suspend` are rejected in this mode.

- `--config read` — reads every allowlisted section and writes one JSON file
  (`<state-dir>/config-<ip>.json` by default, or `--config-file`). This export
  is separate from the `<ip>.json` mirror. The format
  is the same backup document produced by **Download backup**, so the two are
  interchangeable. The per-camera mirror is refreshed too.
- `--config write` — reads the file, compares its `Network` section against the
  camera's, and, only if they match, applies the rest of the file.
- `--config-file PATH` — default `<state-dir>/config-<ip>.json`.
- `--dry-run` (`write` only) — print the planned changes without writing.
- `--include-secrets` (`read` only) — store real secret values (for example
  `NAS[0].Password`) instead of `<redacted>`. The file stays mode 0600.
- `--get KEY` / `--set KEY=VALUE` — read or write one item without the browser.
  Snapshot interval keys (`Encode[0].SnapFormat[n].Video.FPS`) are expressed in
  seconds here too; `--config read/write` keeps their raw FPS values.

Secrets are redacted unless `--include-secrets` is given. A redacted key is
skipped by `--config write`, so the camera keeps its current password.

**Network changes are interactive only.** Compare-and-abort is deliberate: a
wrong address, mask, gateway, or DHCP flag can make the camera unreachable. If
the file's `Network` section differs from the camera's in any key, the run
prints the differing keys and exits with status 7 *before* any write is sent.
Change network settings through the browser console (Configuration tab) instead.

`MotionDetect` is applied through the mask-safe writer: only `Enable` and
`Level` are changed, and all 18 legacy `Region` rows are re-sent so the mask is
preserved. A complete sanitized pre-write backup is written to `--backup-dir`
before the first write, because there is no typed confirmation in this mode.

Exit codes: `0` success, `2` usage, `3` camera unreachable, `4` bind failure,
`5` credentials, `6` unusable config file, `7` Network differs, `8` write
rejected or unverified.

Credentials for `--noui` come from `--pano-config` (look up the camera by IP in
a pano JSON config), then `$AMCREST_PASSWORD` (or `--password-env NAME`), then
an interactive prompt when stdin is a terminal. There is no `--password` flag.

```bash
python3 console.py --ip 192.168.2.129 --noui --config read \
  --pano-config ../pano/pano-docker.json

AMCREST_PASSWORD=... python3 console.py --ip 192.168.2.129 --noui --config write \
  --dry-run
```

### Firmware version (`--noui --firmware`)

Prints the camera's firmware version, build date, WEB version and serial:

```bash
AMCREST_PASSWORD=... python3 console.py --ip 192.168.2.121 \
  --model amcrest-ip2m-842 --noui --firmware
```

```text
Camera: 192.168.2.121
Model: amcrest-ip2m-842
Firmware: 2.212.0000.2.R
Build: 2016-08-11
WEB: 3.2.1.273284
Serial: AMC002A34HATK2G7HH
Source: RPC2 magicBox.getProductDefinition
```

This deliberately avoids the ``getSoftwareVersion`` CGI, which crashes/restarts
the IP2M-842 web server. Instead it logs in over RPC2 and reads
``magicBox.getProductDefinition`` for `MajorVersion`, `MinorVersion`,
`OEMVersion`, `Revision`, `BuildDate`, `WebVersion`, `TypeVersion` and
`VendorAbbr` plus ``magicBox.getSerialNo`` -- batched into a single
``system.multicall`` (falling back to individual calls if the firmware does not
support it). The version is assembled the same way the camera's own "Edition
Info" page does; see `camera.format_product_version`.

The console's interactive `identity()` path also refuses `getSoftwareVersion` on
IP2M units (`camera.skip_software_version`), so the browser UI shows
`(unknown)` firmware for those cameras. Use `--noui --firmware` to read it.

## Logging and diagnostics

Logs are written at `INFO` by default to `cameras/log-<ip>.log`, inside
`--state-dir` if one is given. The file is appended to and mode 0600.
`--log-file` overrides the destination. For protocol debugging, raise the level:

```bash
python3 console.py --ip 192.168.2.121 \
  --no-browser --log-level DEBUG
```

`INFO` logs request/response summaries (URL, HTTP status, bytes, duration),
configuration key counts, RPC2 login steps, CGI motion-write responses, and
verification results. `DEBUG` also includes sanitized request parameters and
payload previews. Passwords, session IDs, and cookies are redacted before
logging. Server-side request logs include the API route but never credentials.

Useful checks when a write fails:

```bash
rg -n "RPC2 login|CGI motion write|motion write verification|backoff|auth" \
  cameras/log-192.168.2.121.log
```

## Network access

The console is reachable from the LAN by default. For off-LAN access, either
keep the LAN bind and forward the port over SSH:

```bash
ssh -L 8765:127.0.0.1:8765 ryu@chuyu-server.local
# then browse http://127.0.0.1:8765/
```

or run with `--bind 127.0.0.1` and tunnel to it. If the console is unreachable
from another host, allow TCP 8765 in the server firewall.

## Security model

- LAN bind (`0.0.0.0`) with camera login as the only access gate. Only one
  browser may be signed in at a time; a new login replaces the previous session.
- `Host` must be a local IP literal, `localhost`, or an explicit `--allow-host`
  name; private/link-local IP literals are accepted on the console port. This
  blocks DNS rebinding. `Origin` must match `Host` for writes, blocking
  cross-origin requests.
- Session cookie is random, `HttpOnly`, `SameSite=Strict`, and scoped to `Path=/`.
- Failed logins are delayed per source address to reduce camera lockout churn.
- The console speaks plain HTTP. The camera password crosses the LAN in clear
  text, so use a trusted network/VLAN. There is no TLS yet.
- Only allowlisted camera CGI endpoints are proxied; the camera host is fixed by
  `--ip`.
- Camera requests are serialized and throttled; the IP2M-842 is slow and
  single-connection, and `getSoftwareVersion` crashes its web server.
- Motion writes require the browser session, a matching stale-check revision,
  explicit confirmation, and a successful re-read.
- Mirrors and pre-write backups are written atomically, mode 0600, with
  secret-looking keys redacted. Backups are sanitized, so restore must re-enter
  passwords.
- In `--noui` mode no port is bound and no session exists; credentials come from
  `--pano-config` or the environment and are used only for the one run.
  `--config write` refuses to touch `Network`, and every run writes a pre-write
  backup before its first write.

## Troubleshooting

- `camera rejected motion write: error`: the IP2M-842 rejects CGI
  `MotionDetect` writes. The console retries through RPC2 automatically.
- `invalid RPC2 JSON ... <!DOCTYPE html>`: the camera redirected `/RPC2` to its
  login page. RPC2 requires a `DhWebClientSessionID=<session>` cookie, which
  this firmware never sends via `Set-Cookie`; the client sets it from the login
  session. If it recurs, the camera may have invalidated the session.
- `RPC2 login failed: PasswordNotValid`: the camera's RPC2/web password may
  differ from the CGI password, or the account is in a login lockout. cam-01's
  `General.LoginFailLockTime` is 1800 seconds (30 minutes). Stop retrying until
  it expires; each failed attempt can extend it.
- The camera config `General` section has `LockLoginEnable`, `LockLoginTimes`,
  `LoginFailLockTime`, and `LoginFailLoginTime` if you need to adjust this.
  Edit them in the Configuration view (the write requires the `APPLY GENERAL`
  confirmation phrase), or through the config API (`configManager.setConfig`).
  Disabling the lockout or lowering the threshold weakens protection; the
  console writes a full backup before applying.

## Tests

```bash
cd amcrest-console
python3 -m unittest discover -s tests
```

The suite is mock-only: every test binds an ephemeral `127.0.0.1` server. No
test reads `--ip`/`AMCREST_*` or contacts a real camera. Live writes are
manual acceptance steps and need explicit approval.

`tests/test_configfile.py` covers the `--noui` read/write flows against a
duck-typed fake client; `tests/test_console.py` covers the flag contract
(`--noui` requires `--config`, network mismatch aborts before any write) with
`credentials.resolve_credentials` patched.

## Phase 0 discovery

`discover.py` is the read-only discovery tool used to learn the camera CGI
behavior. See `../agent-files/amcrest-console-plan.md` for findings and the
remaining phases.
