---
title: Amcrest/Dahua RPC2 API (reverse-engineered)
update: 2026-11-29 22:08 PST
tags: amcrest, dahua, rpc2, api, motion-mask, storage-schedule
---

# Amcrest/Dahua RPC2 API

RPC2 is the JSON API used by the camera's own web UI. It is **not** described
in `amcrest-support/amcrest-ip2m-842b-docs/AMCREST_CGI_SDK_API.pdf`; that PDF
documents only the CGI interface. Everything below was read from the camera's
served JavaScript and probed against cam-01 (IP2M-842, fw 2.212.0000.2.R).

Status: implemented as a fallback in `amcrest-console/camera.py`. The CGI
rejection is confirmed. RPC2 login now uses the camera's uppercase MD5 variant;
a live motion write still needs re-testing after the 2026-11-03 lockout window.

## Sources (camera web UI)

Fetched read-only from `http://192.168.2.121/`:

* `jsCore/rpcCore.js` — request wrapper, session handling, `sendRequest`
* `jsCore/rpcLogin.js` — `RPCLogin.login` handshake and error mapping
* `jsCore/md5.js` — `hex_md5` used by the handshake (returns uppercase hex)
* `js/set.js` — web UI settings pages, `ConfigManager` wrapper
* `index.html` — page shell and settings menu

The UI's own login form and settings pages drive these endpoints. No plugin or
SDK layer is involved for configuration; the NPAPI plugin is only for video.

## Transport

* Endpoints: `POST /RPC2_Login` and `POST /RPC2` on port 80.
* Body: JSON (`Content-Type: application/json`, `X-Request: JSON`).
* Session: returned as `session` in JSON and also written by the UI as the
  cookie `DhWebClientSessionID=<session>` (`path=/`, session cookie).
* The camera answers HTTP 200 even for login failures; check `result` and
  `error.code` in the body.
* Failed RPC2 logins appear to count toward the same account lockout as CGI:
  after repeated RPC2 failures on 2026-11-03, CGI Basic also returned 401.

## Login handshake

1. First request sends no password:

   ```json
   {"method":"global.login","params":{"userName":"admin","password":"","clientType":"Web3.0"},"id":10000}
   ```

   The camera replies with `result:false`, `error.code:401`, a `session` id, and
   `params.encryption`, `params.realm`, `params.random`. It may also set
   `DhWebClientSessionID`.

2. Build the password according to `params.encryption`:

   * `Default` (seen on IP2M-842):
     `h1 = MD5(user + ":" + realm + ":" + password)`
     `h2 = MD5(user + ":" + random + ":" + h1)`
     send `h2` as the password.
   * `Basic`: send `Base64(user + ":" + password)`.
   * `WatchNet`: the UI adds 3 to each character code of the username and sends
     the plain password.
   * anything else: send the plain password.

3. Second request reuses the returned session:

   ```json
   {"method":"global.login","session":<session>,"params":{"userName":"admin","password":"<h2>","clientType":"Web3.0"},"id":10000}
   ```

   Success is `result:true` and a new session id. Failure returns
   `params.error`: `PasswordNotValid`, `UserNotValid`, `HasBeenLocked`,
   `InBlackList`, or `HasBeedUsed` (the UI's spelling).

## Calls

Generic envelope:

```json
{"method":"<name>","params":{...},"session":<session>,"id":<n>}
```

Responses are `{"result":true,"params":{...},"id":<n>,"session":<session>}` or
`{"result":false,"error":{"code":...,"message":"..."},"id":<n>}`.

Configuration methods used by the UI:

* `configManager.getConfig` — params `{"name":"MotionDetect"}`; returns
  `params.table`.
* `configManager.setConfig` — params
  `{"name":"MotionDetect","table":<table>,"options":""}`. The table uses the
  same nested structure as CGI keys: `table.MotionDetect[0].Region[0..17]`,
  `table.MotionDetect[0].Enable`, etc. Send the whole table.
* `system.multicall` — params is an array of request strings; the UI batches
  multiple `getConfig`/`setConfig` calls this way. Not needed for one config.
* `system.listMethod` — returns supported method names (useful for discovery).

The camera's UI also uses `configManager.getDefault`, `system.listService`,
`global.getCurrentTime`, etc. (`jsCore/rpcCore.js`, `js/set.js`).

### `NAS` (FTP) write path — verified 2026-11-29

The `recordStorageConfig` FTP tab (`js/recordStorageConfig.js`) writes:

```js
configManager.setConfig("NAS", <full 4-row NAS array>, callback)
```

The config name is `NAS` (not `recordStorageConfig`), and the write only works
when it carries the **complete** NAS table. `getConfig("NAS")` returns a list of
rows (`Protocol` FTP/NFS/ISCSI/SMB) with every field, including the plaintext
FTP `Password`.

Verified on cam-01 (IP2M-842, fw 2.212.0000.2.R): read the table over RPC2, set
`table[0].Enable=false`, then `configManager.setConfig` with
`{"name":"NAS","table":<full table>,"options":""}`. The change was confirmed by
CGI and RPC2 re-read; `Address`, `Directory`, `Port`, `TimeOut`, `UserName` and
the password was preserved. The flat CGI write
(`action=setConfig&NAS[0].Enable=false`) is always rejected with body `Error`
and can restart the web server, so the console skips it for the 842 and writes
NAS via RPC2 only (`CameraClient.set_nas_changes`).

### `magicBox.getProductDefinition`

Reads one field of the product definition. The built-in "Edition Info" page
(`/html/versionConfig.htm`, filled by `js/versionConfig.js`) uses this and **not**
`getSoftwareVersion`, so it is the safe way to read firmware on the IP2M-842 — whose
web server the `getSoftwareVersion` CGI crashes/restarts (see 2026-11-01 entry in
`amcrest-camera-contact.md`).

| Param | Type | Required | Description |
|---|---|---|---|
| name | string | yes | `MajorVersion`, `MinorVersion`, `OEMVersion`, `Revision`, `BuildDate`, `WebVersion`, `TypeVersion` or `VendorAbbr` |

Response — the value is in the **inner** `params.definition`:

```json
{"id": 100, "params": {"name": "MinorVersion", "definition": 212}, "result": true}
```

`camera.rpc_product_version` batches all eight fields plus `magicBox.getSerialNo`
into one `system.multicall` and reassembles them with
``camera.format_product_version``:

```text
MajorVersion + "." + pad3(MinorVersion) + "." + VendorAbbr + pad2(OEMVersion)
  + "." + Revision + "." + TypeVersion      (BuildDate reported separately)
```

Verified 2026-11-08 against two independent sources (cam-01's web page capture from
2026-11-01, and the cam-07/08/09 CGI fixtures from 2026-11-01).

### `magicBox.getSerialNo`

Returns `params.sn` **and** `params.no` (same value). `magicBox.getMachineName` returns
the same base serial with some characters masked (`AMC002A3_K2G7HH` on cam-01), so
prefer `getSerialNo` for inventory.

## CGI vs RPC2 on the IP2M-842

* CGI reads work: `GET /cgi-bin/configManager.cgi?action=getConfig&name=MotionDetect`.
* CGI writes fail for MotionDetect: `action=setConfig` with all 18 legacy
  `Region` rows returns the body `Error` (HTTP 200), even when unchanged; the
  same parameters sent as a POST return HTTP 500. Window `MotionDetectWindow`
  writes also return `Error`.
* The web UI uses RPC2 for settings, so RPC2 is the plausible write path. The
  fallback sends the full MotionDetect table through
  `configManager.setConfig`, then verifies by re-reading via CGI.

## Manual record and snapshot probes (2026-11-29)

Live RPC2 probes on IP2M-842 fw 2.212.0000.2.R (cam-01, cam-03). All config
was restored.

### `RecordMode` — working manual FTP trigger

`configManager.setConfig` with `name=RecordMode`, table `[{"Mode":1}]` starts
manual recording; `[{"Mode":0}]` restores automatic mode. This is the same
write the built-in Recording Control page makes (`recordCtrlConfig.js`,
`rc_mode_1`/`rc_mode_0`/`rc_mode_2`). With `RecordStoragePoint.ManualRecord.FTP
= true` and `NAS[0]` enabled, the clip uploads as `[F]` DAV:

* cam-01: `12.12.48-12.13.02[F][0@0][0].dav` after ~15 s in Mode 1.
* cam-03: `12.13.17-12.13.17[F][0@0][0].dav_` after ~6 s in Mode 1.

Motion clips carry `[M]`; manual clips carry `[F]`.

### `snapManager.snapshot` — not usable on this firmware

Returns `{"result":false,"params":null,"error":null}` for `{}`,
`{"channel":0}`, `{"channel":99}`, `channel`+`type` 0/1/2, `snapType` 0/1/2,
`picType`, `mode`, and `name:"ManualSnapShot"`. `snapManager.factory.instance`
returns 405 Method not allowed; `getCaps` only reports
`SupportSnapSchedule:true`. No on-demand still upload was produced.

### `recordManager.getState` — crashes the camera web server

`{}` returns 400 Bad request. `{"channel":0}` closes the connection and takes
down ports 80/554/37777; ICMP still answers. Recovery took ~3.5 min (recovered
by 12:12 local). Do not call `recordManager.getState` or other
`recordManager.*` methods on the 842. `recordManager.getCaps` is safe.

### Snapshot interval (Camera / Snapshot) — verified 2026-11-29

The built-in Camera ▸ Snapshot page's **Snapshot Frequency** field (shown as
"interval" in some UI renderings) is **not** in the `Snap` or `MediaGlobal`
tables. It is `Encode[0].SnapFormat[n].Video.FPS`, stored as frames per second:

```text
interval_seconds = 1 / Video.FPS
```

`SnapFormat` index `n` matches the Snapshot Type: `0` = General/regular,
`1` = Trigger/motion, `2` = alarm. The camera UI
(`js/encodeConfig.js`) writes only the selected index, and sends the full
`Encode` and `MediaGlobal` tables together.

The UI presets 1–7 s map to FPS `1`, `0.5`, `0.333333`, `0.25`, `0.2`,
`0.166667`, `0.142857`. Custom intervals use fractional FPS (60 s →
`0.016667`; 3600 s → `0.000278`). The 842 accepts and preserves these
fractions; CGI reports six decimals.

Verified live on cam-01 (192.168.2.121) with RPC2 full-table `Encode` writes:

* `SnapFormat[0].Video.FPS` 1 → `0.2` read back as `0.200000`; indices 1–2
  stayed `1`.
* FPS `1/7` read back `0.142857`; FPS `1/3600` read back `0.000278`.
* Original table restored exactly (FPS `1` on all three indices).

The `Snap` table holds only `HolidayEnable` and `TimeSection`; `MediaGlobal`
holds `SnapFormatAs` (`MainFormat` here) plus `LogEncode`/`LogRecord`/
`OverWrite`/`PacketLength`/`PacketSize`/`PacketType`.

Read with `configManager.getConfig("Encode")`; write with a full-table
`configManager.setConfig("Encode", table)`.

The flat CGI write is rejected: `configManager.cgi?action=setConfig&
Encode[0].SnapFormat[0].Video.FPS=0.25` returned HTTP 200 with body `Error`,
and the value stayed `1`. The camera's own Encode page also uses RPC2. On the
842, write snapshot intervals (and preferably all `Encode` changes) through the
RPC2 full-table path.

Implemented in the console 2026-11-29: `schemas.py` presents the interval in
seconds and converts to `Video.FPS`; `cgi_config.diff_changes(display=True)`
handles browser/`--set` seconds; `camera.encode_writes_via_rpc()` routes Encode
through the RPC2 full-table writer on the 842. Mirrors, backups, and
`--config read/write` keep raw FPS.

**Correction to the earlier "SnapFormat 1-3 inert" note:** that applies to
`MainFormat`/`ExtraFormat` alternate saved profiles, not snapshots.
`SnapFormat[0..2]` are the regular, motion, and alarm Snapshot Types and are
all live; the built-in UI exposes them through one Snapshot Type selector and
writes only the selected index's `Video.FPS`.

### `MediaGlobal` and `Snap` table contents (cam-01, verified 2026-11-29)

`configManager.getConfig("MediaGlobal")` returns a dict:

```json
{
  "LogEncode": false,
  "LogRecord": false,
  "OverWrite": true,
  "PacketLength": 8,
  "PacketSize": 1024,
  "PacketType": 0,
  "SnapFormatAs": "MainFormat"
}
```

`SnapFormatAs` is the SDK's main-vs-extra-stream snapshot source selector, not
a `SnapFormat` profile index.

`configManager.getConfig("Snap")` returns one row per video channel. On cam-01
the row is schedule-only:

```json
{
  "HolidayEnable": false,
  "TimeSection": [
    ["6 00:00:00-23:59:59", "0 00:00:00-23:59:59", "... four more ..."],
    "... eight weekday rows total ..."
  ]
}
```

`TimeSection[weekday][0]` is the active period; mask `6` means bits 1+2, i.e.
motion and alarm snapshots (bit 0, regular snapshots, is off). There is **no
interval/frequency key** in `Snap`.

### Storage schedule: `Record` and `Snap` TimeSection (implemented 2026-11-29)

The console's **Storage schedule** section reads `configManager.getConfig`
for `Record` and `Snap`, derives four 24x7 toggles from period 0 of each day,
and writes only the weekly `TimeSection` rows back through the RPC2 full-table
path.

* `Record`: expect a per-channel list with `TimeSection[0..6][0..5]` plus
  other keys (`PreRecord`, `Redundancy`, ...); those other keys are preserved.
* `Snap`: verified shape as above (`HolidayEnable` + `TimeSection`).
* `TimeSection` leading value is a bitmask: `1` general/regular, `2` motion,
  `4` alarm. The console writes `1·general + 2·motion` and therefore clears
  the alarm bit.
* Canonical week: period 0 is `00:00:00-23:59:59` for all seven days; periods
  1-5 are `0 00:00:00-23:59:59`. The implementation accepts at least seven day
  rows and preserves any extra rows unchanged (the Snap sample's prose says
  "eight weekday rows").
* Read semantics: a toggle is `true` only when period 0 of all seven days has
  that bit. Periods 1-5 are ignored for the form; applying collapses them.
* The Configuration tab's raw pane shows actual flattened camera keys from
  `raw_values` (`Record[n].TimeSection[d][p]`, `Snap[n]...`, and the other
  Record/Snap fields). The four `StorageSchedule.*` toggles are synthetic and
  appear only in the form, diff, and revision.
* Pre-write backups include the untouched `Record` and `Snap` tables under the
  `StorageSchedule` section's `raw_tables` key.

**Live verification pending:** the `Snap` table shape above is from cam-01.
The `Record` table and the write behavior have not yet been probed live; do the
Phase 0 read/write check before relying on this for production schedules.

### Still images

Camera-generated JPEGs are event-driven (`VideoDetectSnapShot.FTP=true`; motion
files `[M].jpg`). No proven on-demand still trigger. `/cgi-bin/snapshot.cgi`
only returns the JPEG to the HTTP caller. A console-side snapshot upload
(fetch `snapshot.cgi`, FTP the JPEG) is the deterministic one-shot alternative,
but it is not the camera's FTP path.

## Open questions / risks

* **Login hash case (resolved 2026-11-03).** RPC2 login returned
  `PasswordNotValid` for credentials that worked with CGI Basic. Root cause:
  the camera's `jsCore/md5.js` returns **uppercase** hex
  (`.toUpperCase()`), and the firmware compares it exactly. `camera.py` now
  uppercases both `h1` and `h2` via `rpc_default_password`. Repeated failures
  before the fix may have started the 1800 s lockout; wait it out if
  `PasswordNotValid` persists.
* **`LockLogin*` settings not in UI.** The web interface does not expose
  `LockLoginEnable`, `LockLoginTimes`, `LoginFailLockTime`, or
  `LoginFailLoginTime`. They exist in the `General` config and must be set via
  `configManager.setConfig` (RPC2) or the CGI `setConfig` call. The console's
  Configuration form now writes them through the same CGI `setConfig` path
  (verified `LockLoginTimes` 5→6→5 on 192.168.2.121).
* **Cookie requirement (resolved 2026-11-03).** `/RPC2` requires a
  `DhWebClientSessionID` cookie whose value is the login `session`, but the
  camera **never sends `Set-Cookie`**. Its web UI sets the cookie client-side in
  `jsCore/rpcLogin.js` after the 401 challenge:
  `Cookie.write("DhWebClientSessionID", session, {path:"/"})`. The JSON `session`
  field alone is not enough: without the cookie `POST /RPC2` returns
  `301 Location: /` and the client follows the redirect to the web-UI HTML
  page, surfacing as `invalid RPC2 JSON ... <!DOCTYPE html>` (and
  `PUT /api/motion` -> 502). `camera.py` now sends
  `Cookie: DhWebClientSessionID=<session>` explicitly on non-login `/RPC2`
  calls (a cookie jar alone does not help). Verified against cam-03:
  `configManager.getConfig` and `configManager.setConfig` both succeed.
  Regression symptom: login succeeds, first `/RPC2` call returns HTML, 502.
* **Field coverage.** `MotionDetect` and `NAS` are exercised. `NAS` uses an
  RPC2 full-table read-modify-write (verified 2026-11-29); other config sections
  should use the same envelope, but verify each table's JSON shape against CGI
  before switching.
* **Firmware variance.** The handshake and error strings come from the IP2M-842
  UI; IP3M-943B may differ. Test before relying on RPC2 there.

## Cross-check against H3xano/dahua-rpc-api

Compared 2026-11-03 with <https://github.com/H3xano/dahua-rpc-api> (README and
`reference/dahua_rpc_client.py`).

Matches:

* Endpoints `/RPC2_Login` and `/RPC2`; POST with `Content-Type: application/json`.
* Payload envelope `method`, `params`, `id`, `session`.
* Two-step login: empty password first, then `realm`/`random` challenge and
  `MD5(user:realm:pass)` -> `MD5(user:random:hash1)`.
* `Default` encryption formula and the `Basic` base64 alternative.
* `system.multicall` batching and `system.listMethod` discovery.

Differences / additions from our IP2M-842 firmware:

* Challenge error code: the repo says `268632079`; our camera returns
  `error.code: 401`. Treat the numeric code as firmware-dependent and branch on
  `result`/message instead.
* Hash case: the repo/reference client uses lowercase MD5 hex; this IP2M-842
  web UI's `hex_md5` returns uppercase and the firmware rejects the lowercase
  form with `PasswordNotValid`.
* The camera's `rpcLogin.js` also has a `WatchNet` mode (username characters
  shifted by +3, plain password); the repo's README lists only Basic/Default.
* The repo's sample Python client always uses the doubled-MD5 formula and
  ignores `params.encryption`; the camera UI branches on it. Our implementation
  branches (Basic/Default/WatchNet).
* The repo documents session keepalive (`global.keepAlive` ~60s), secure calls
  (`system.multiSec`, RSA/AES for PPPoE/DDNS/VPN/Email), and unauthenticated
  `/OutsideCmd`. We have not observed or tested these on the IP2M-842.
* The repo calls it "JSON-RPC 2.0", but the payloads shown (and ours) omit a
  `jsonrpc` field. It is Dahua's JSON-RPC-like variant.
* The repo's session handling relies on `requests.Session` cookies; our Python
  client sends the session in JSON only. Add `DhWebClientSessionID` if `/RPC2`
  rejects a valid login session.
* Method count (repo claims 275+) is unknown for this 2016 firmware; run
  `system.listMethod` after the lockout clears.

## Implementation pointers

* `amcrest-console/camera.py`: `rpc_default_password` (uppercase doubled MD5),
  `rpc_login`, `rpc_call`, `rpc_get_config`,
  `rpc_set_config`, `set_motion_via_rpc`, `write_motion_mask`,
  `encode_writes_via_rpc`.
* `amcrest-console/server.py`: motion apply calls `write_motion_mask`, which
  uses CGI first and falls back to RPC2 when the CGI body contains `error`.
* Tests mock both CGI and RPC2; they do not prove live camera behavior.
