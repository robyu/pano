---
title: IP2M-842 HTTP API - CGI SDK vs implemented console client
update: 2026-11-29 20:38 PST
tags: amcrest, ip2m-842, cgi, rpc2, api, console
---

# IP2M-842 HTTP API: SDK vs coded client

Compares the vendor CGI SDK with the API the `amcrest-console` code actually
exercises against the IP2M-842, flags every material discrepancy, and records
where the undocumented RPC2 API is required.

## Scope and sources

* **SDK:** `amcrest-support/amcrest-ip2m-842b-docs/AMCREST_CGI_SDK_API.pdf`,
  "AMCREST HTTP API FOR IP CAMERAS", Version 1.51, 117 pages. It documents the
  CGI interface only; it contains **no** RPC2 documentation.
* **Camera baseline:** IP2M-842, firmware `2.212.0000.2.R` (build 2016-08-11),
  WEB `3.2.1.273284` (cam-01/03/04/05/06; cam-06 same version/build).
* **Code:** `amcrest-console/camera.py` (transport, config, RPC2),
  `cgi_config.py` (flat-key/RPC2 table helpers), `schemas.py` (allowlist and
  field metadata), `configfile.py` (read/write/verify), `discover.py` (read-only
  probe), `server.py` (snapshot, motion, config, NAS suspend), `console.py`
  (`--noui --get/--set/--config/--firmware`).
* **RPC2 protocol details** (login handshake, cookie, methods) live in
  `agent-files/amcrest-rpc2-api.md`. This document records where RPC2 is
  unavoidable, how it diverges from the SDK, and what the camera's own web UI
  (fetched from 192.168.2.121 on 2026-11-29) confirms about the wire format and
  config write paths.

## 1. Transport and authentication

| Concern | SDK 1.51 | IP2M-842 as coded | Discrepancy |
|---|---|---|---|
| Request form | `GET` (3.1) | `GET` with query params (`camera.py:506`) | none |
| Response body | `table.<key>=<value>`; `OK`/`ERROR` | `table.` stripped by `parse_kv` (`camera.py:207`); failure detected as any body containing `error` (`cgi_response_is_error`, `camera.py:83`) | SDK shows literal `OK`/`ERROR`; 842 returns `Error`; code's substring test is broader than the SDK |
| Authentication | 401 challenge, then Basic or Digest (3.2) | **Preemptive** Basic for IP2M-842 (`camera.py:343`); Digest for IP3M-943B | SDK implies challenge-first; on the 842 an unauthenticated `/cgi-bin` request counts as a failed login and can lock the client out ~300 s, so the code never probes first |
| Headers | not specified | `User-Agent: Mozilla/5.0`, `Accept: */*`, `Connection: close` (`camera.py:351`); one request at a time with a lock, throttle and backoff | SDK silent; the 842 web server is slow/single-connection |
| RPC2 | **not documented** | `POST /RPC2_Login` and `POST /RPC2`, JSON body, `X-Request: JSON`, explicit `Cookie: DhWebClientSessionID=<session>` (`camera.py:890`) | outside the SDK entirely |

## 2. Implemented endpoint inventory

Only these endpoints are exercised by the console:

| Endpoint | Code | SDK section |
|---|---|---|
| `GET /cgi-bin/configManager.cgi?action=getConfig&name=<section>` | `camera.py:598` | 3.1, per-section get |
| `GET /cgi-bin/configManager.cgi?action=setConfig&<flat key=value>` | `camera.py:646,816,882` | per-section set (`OK`/`ERROR`) |
| `GET /cgi-bin/snapshot.cgi?channel=<n>` | `camera.py:846` | 4.1.3 |
| `GET /cgi-bin/magicBox.cgi?action=getMachineName` | `camera.py:592,1302` | 9.8.6 |
| `GET /cgi-bin/magicBox.cgi?action=getDeviceType` | `camera.py:1277` | 9.8.3 |
| `GET /cgi-bin/magicBox.cgi?action=getSoftwareVersion` | `camera.py:1368` | 9.8.9, **skipped on IP2M-842** |
| `POST /RPC2_Login` (`global.login` twice) | `camera.py:992,1044` | **not in SDK** |
| `POST /RPC2` (`configManager.getConfig`, `configManager.setConfig`, `magicBox.getProductDefinition`, `magicBox.getSerialNo`, `system.multicall`) | `camera.py:1089,1120,1202,1156` | **not in SDK** |

Sections read and written (`schemas.py:18`):

```
General, Network, NAS, NTP, Encode, AutoMaintain, MotionDetect
```

`Network` is interactive-only for writes (CLI `--set` requires
`--allow-network`); `MotionDetect` mask writes and all `NAS` writes use the
special paths described below.

## 3. Where RPC2 is required

RPC2 is not a convenience on this firmware; these operations cannot be done over
CGI at all.

| Operation | CGI behavior on 842 | RPC2 path in code | Probe evidence |
|---|---|---|---|
| Write `MotionDetect` legacy mask | `action=setConfig` returns body `Error` (HTTP 200) with all 18 rows; `POST` returns HTTP 500; `MotionDetectWindow` writes also `Error` | `set_motion_via_rpc` -> `configManager.setConfig` name `MotionDetect`, full table (`camera.py:1209,1232`) | 2026-11-03 |
| Write `NAS` (enable toggle, form edit, snapshot suspend) | flat `NAS[0].Enable=false` returns `Error`; the rejected write can restart the web server | `set_nas_changes` -> RPC2 full-table read-modify-write, retry once after a drop, re-read/verify (`camera.py:689,700`) | 2026-11-29 |
| Read firmware/serial | `magicBox.cgi?action=getSoftwareVersion` crashes/restarts the web server | `rpc_product_version` -> `magicBox.getProductDefinition` (8 fields) + `magicBox.getSerialNo`, batched via `system.multicall` (`camera.py:1129`) | 2026-11-01 |
| Any section whose CGI write is rejected | response body contains `error` | `set_section_changes` falls back to `set_section_via_rpc` (`camera.py:652,659`) | general safety net |
| Manual record trigger | n/a (no CGI equivalent) | `configManager.setConfig` name `RecordMode`, table `[{"Mode":1|0}]` | 2026-11-29 probe only; not in console |
| Snapshot/on-demand still | n/a | **not usable**: `snapManager.snapshot` returns `result:false`; `snapManager.factory.instance` 405 | 2026-11-29 |

**RPC2 do-not-call on the 842:** `recordManager.getState` (and other
`recordManager.*` except `getCaps`) closes the connection and takes down ports
80/554/37777 for ~3.5 min. RPC2 sessions also count toward the same login
lockout as CGI.

The camera's own web UI confirms these write paths independently: it sends
full-table `configManager.setConfig` calls for `MotionDetect` and for `NAS`
(together with `RecordStoragePoint`), and reads firmware with
`magicBox.getProductDefinition` rather than `getSoftwareVersion`. See section 7.

## 4. Configuration sections

### 4.1 General

SDK 9.1 documents `MachineName`, `LocalNo`, `MachineAddress`, `MachineGroup`,
`LockLoginEnable`, `LockLoginTimes`, `LoginFailLockTime`.

Actual 842 keys: `General.MachineName`, `General.LocalNo`,
`General.LockLoginEnable`, `General.LockLoginTimes`, `General.LoginFailLockTime`,
`General.LoginFailLoginTime`.

| Discrepancy | Detail |
|---|---|
| Missing on 842 | `MachineAddress`, `MachineGroup` (SDK-only) |
| Not in SDK | `LoginFailLoginTime` (failure-counting window); the 842 returns and the console exposes it |
| Not in SDK | `MaxOnlineTime` is not documented; the 842 does not return it either (943-only) |
| Spelling | SDK response shows `General. LocalNo` with a stray space; the real key is `General.LocalNo` |
| Write path | CGI `setConfig` works on the 842 for these keys; no RPC2 needed |

Console: `General.LocalNo` read-only; the lockout fields and `MachineName`
writable, requiring `APPLY GENERAL` (`schemas.py:399`).

### 4.2 Network

SDK 5.2 documents `Network.DefaultInterface`, `Network.Domain`,
`Network.Hostname`, and per-interface `DefaultGateway`, `DhcpEnable`,
`DnsServers[0..1]`, `IPAddress`, `MTU`, `PhysicalAddress`, `SubnetMask`.

Actual 842 adds keys the SDK never mentions:

* `Network.bond0.*` - inert bonding pseudo-interface, present on all 842 units,
  read-only in the console (`schemas.py:165`).
* `Network.<if>.Enable`, `DnsAutoGet`, `NetMode`, `Type` - cam-04/cam-06 only.
* `Network.<if>.EnableDhcpReservedIP` - present on both models, not in SDK.

| Discrepancy | Detail |
|---|---|
| Interface set | SDK implies a flat interface list; 842 exposes `eth0` (wired) and `eth2` (wireless) plus `bond0` |
| SDK casing | SDK's setConfig table writes `NetWork.DefaultInterface`; the real key is `Network.DefaultInterface` |
| Missing from SDK | `bond0`, `Enable`, `DnsAutoGet`, `NetMode`, `Type`, `EnableDhcpReservedIP` |
| Write path | CGI works; the console only writes `Network` interactively and guards IP/mask/gateway while DHCP is on (`configfile.py`, `schemas.field_disabled`) |

### 4.3 NAS / FTP

SDK 10.5 documents `Name`, `Enable`, `Protocol`, `Address`, `Port`, `UserName`,
`Password`, `Directory`; `Protocol` range `{FTP, SMB}`.

Actual 842 returns 4 slots (`FTP`, `NFS`, `ISCSI`, `SMB`) with:
`Address`, `CharacterEncoding`, `Directory`, `Enable`, `Name` (absent),
`Password`, `Port`, `Protocol`, `TimeOut`, `UserName`.

| Discrepancy | Detail |
|---|---|
| Protocol range | SDK `{FTP, SMB}`; 842 has `{FTP, NFS, ISCSI, SMB}`; console select matches the 842 (`schemas.py:246`) |
| `Name` | SDK lists it; 842 has no `Name` (943B does) |
| Missing from SDK | `TimeOut` and `CharacterEncoding` are returned by the 842 and exposed by the console |
| Write path | SDK says flat CGI `setConfig`; on the 842 it is rejected with `Error` and may restart the web server -> RPC2 full-table RMW only (`camera.py:689`) |
| Slot count | SDK example shows one slot; actual is 4 (842) / 3 (943B) |

Console semantics: one group per slot; blank password means "keep current";
`Enable` changes are the snapshot-suspend mechanism (`server.py:370`).

### 4.4 NTP

SDK 5.8 and the 842 agree on all five keys:
`NTP.Enable`, `NTP.Address`, `NTP.Port`, `NTP.TimeZone`, `NTP.UpdatePeriod`.

| Discrepancy | Detail |
|---|---|
| `UpdatePeriod` range | SDK `[0-65535]` minutes; the console validates `0-1440` (`schemas.py:291`) |
| `TimeZone` range | SDK `[0-32]`; console `0-32` (matches; 28 = GMT-08:00 on these units) |
| Write path | CGI works |

### 4.5 Encode

SDK splits the area into `Encode` (`4.4`), `AudioEncode` (`4.5`) and
`SnapEncode` (`4.6`), with `headMain` / `headExtra` / `headSnap`
abbreviations. The real flat keys are
`Encode[0].MainFormat[n].Video.*`, `Encode[0].ExtraFormat[n].Video.*`,
`Encode[0].SnapFormat[n].Video.*`, plus matching `Audio.*` and `VideoEnable` /
`AudioEnable`. The console reads the whole `Encode` table as one section.

| Discrepancy | Detail |
|---|---|
| `Video.GOP` range | SDK `[1-100]`; console `1-600` (`schemas.py:369`) |
| `Video.FPS` range | SDK `[0.2-30]`; console `1-60` |
| `Video.Profile` | SDK enumerates `Baseline/Main/Extended/High`; console accepts free text |
| Resolution | SDK documents named presets (`1080`, `D1`, `CIF`, ...) and `WxH`; console validates only `WxH` (`RESOLUTION_RE`, `schemas.py:67`). These units report `WxH`, so writes work, but this is narrower than the SDK |
| `Audio.Mode` | SDK `{0..7}`; console allows `0-100000` |
| Not in SDK | `Video.Priority`, `Video.MaxBitrate`, `Audio.Pack`, `SVCTLayer`, `CustomResolutionName`; console exposes some (mostly 943-only) and keeps others read-only |
| Snapshot profiles | SDK has a separate 4.6 section; the 842 returns them inside `Encode[0].SnapFormat[n]`, which the console reads as part of `Encode` |
| Write path | CGI works for `Encode` |

* **Mobile app live view needs the sub stream.** The Amcrest mobile app's live
  view pulls the sub stream, so `Encode[0].ExtraFormat[0].VideoEnable` must be
  `true`. Disabling it breaks app live view but not snapshots or main-stream
  RTSP (`subtype=0`).
* **The console form hides Encode fields.** For the 842, the Configuration form
  omits `MainFormat`/`ExtraFormat` indices 1+ and hides all `Audio.*` fields
  (audio is hidden for every model). `SnapFormat[0..2]` are the regular/motion/
  alarm Snapshot Types, not inert alternate profiles; the console shows Image
  size, Quality, and the Snapshot-page interval (seconds ↔ `Video.FPS`). Other
  snapshot keys stay raw-only. The raw viewer, mirror, `--config read`, and
  backups keep the full table; `POST /api/config` rejects writes to hidden keys.

### 4.6 AutoMaintain

SDK 9.6 documents `AutoRebootDay/Hour/Minute`, `AutoShutdownDay/Hour/Minute`,
`AutoStartUpDay/Hour/Minute`, all Day/Hour/Minute.

Actual 842 keys: `AutoMaintain.AutoRebootEnable`, `AutoRebootDay/Hour/Minute`,
`AutoOpenDay/Hour/Minute`, `AutoShutDay/Hour/Minute`
(**spelling `Shut`, not `Shutdown`**).

| Discrepancy | Detail |
|---|---|
| Naming split | 842 uses `AutoShut*`; SDK and 943B use `AutoShutdown*`; console accepts both (`schemas.py:300`) |
| `AutoRebootEnable` | Not in the SDK; the 842 returns it and the console writes it |
| No enable flags | SDK implies none; neither model returns `AutoOpenEnable`, `AutoShutEnable`, `AutoShutdownEnable`, or `AutoStartUpEnable` |
| Not in SDK | `AutoOpen*` schedules exist on the 842 (inert, day `-1`) |
| Write path | CGI works |

### 4.7 MotionDetect

SDK 6.3 documents one channel table with `Enable`, `Level`,
`Region[0..17]` (18 lines x 22 blocks, LSB-first) and
`MotionDetectWindow[0..3]` (`Id`, `Name`, `Sensitive`, `Threshold`,
`Region[0..17]`), the window model "available with firmware 2.212 and above".
The SDK also references `EventHandler` (6.1).

The 842 returns both models plus many undocumented keys
(`PirMotionEnable`, `PirMotionLevel`, ~40 `EventHandler.*` fields, etc.).

| Discrepancy | Detail |
|---|---|
| Write path | SDK documents `setConfig` for `Region` and `MotionDetectWindow`; on the 842 **both** are rejected (`Error`/HTTP 500) -> RPC2 required |
| Window persistence | Probe: window `Region` writes return `OK` but do not persist and can reset the legacy mask. The console therefore **writes only the legacy `Region` rows**; the firmware mirrors them into `MotionDetectWindow[0]` |
| Row count | SDK says 18 rows. cam-05 returns only 12 legacy/`Window[0]` rows; `parse_mask` requires all 18 and reports `legacy=None`, so the console cannot read or edit cam-05 |
| Window model | Only `Window[0]` is populated on all online units; windows 1-3 are all-zero/inert and read-only in the Region masks tab |
| EventHandler | SDK documents set/get; the console never writes `EventHandler` and shows it read-only in the raw viewer |
| `Level` | SDK `[1-6]`; console `1-6` (matches) |

## 5. Identity, firmware and snapshot

### 5.1 magicBox identity

| Call | SDK | 842 / code |
|---|---|---|
| `getDeviceType` | `type=IPC-HF3300` (9.8.3) | Works. Code accepts `type`, `deviceType`, or `DeviceType` (`camera.py:1281`) |
| `getMachineName` | `name=<serial>` (9.8.6) | Works. `verify_credentials` only checks `MachineName` for logging, so the parsed key name is not asserted |
| `getSoftwareVersion` | `version=...,build:...` (9.8.9) | **Crashes/restarts the 842 web server.** Code skips it for IP2M-842 (`skip_software_version`, `camera.py:119`) |
| `getProductDefinition` | CGI form documented for `MaxExtraStream` (4.1.2) | The console uses the **RPC2** method of the same name for firmware fields; that RPC2 method is not in the SDK |

Firmware provenance: `console.py --noui --firmware` builds the version string as
`Major.pad3(Minor).VendorAbbr+pad2(OEM).Revision.TypeVersion`, from
`magicBox.getProductDefinition`, plus `getSerialNo` (`camera.py:148,1129`).

The camera's version page uses the same eight product-definition fields plus
`getSerialNo`, `getSubModules`, and `getDeviceType`. Its other pages use
`getProductDefinition` for capability discovery (`MaxExtraStream`,
`MaxPreRecordTime`, `MaxStreamSendBitrate`, `MotionDetectWindow`, `Languages`,
`VideoStandards`, ...), and `magicBox.getProcessInfo` to identify the SoC
(`params.info` contains `A5S` or `dm8127`). None of those additional methods are
in the SDK.

Implementation gap: `server.py:_api_camera` and `console.camera_meta` still
source firmware from the CGI `getSoftwareVersion` identity call, which is
skipped on the 842. The 842's firmware only appears once a `--firmware` RPC2 run
has populated the mirror.

### 5.2 Snapshot

SDK 4.1.3: `GET /cgi-bin/snapshot.cgi?[channel=<n>]` returns a JPEG, channel
default 0. The console matches (`camera.py:846`), but adds two things the SDK
does not describe:

* **NAS/FTP suspend around the fetch.** The 842's storage/FTP service can block
  `snapshot.cgi`, so `server.py` disables `NAS[n].Enable` over RPC2, fetches with
  a 30 s deadline, then restores the slots (`server.py:370,795`). This is why
  snapshot loads are slow and why they can return `nas_suspend_error` /
  `nas_restore_error`.
* **No on-demand camera still.** SDK 8.2.3 documents
  `snapManager.cgi?action=attachFileProc` (event-driven JPEG), which the console
  does not use. The RPC2 `snapManager.snapshot` alternative is nonfunctional on
  this firmware.

## 6. SDK surface the console does not implement

Documented but unused: RTSP `cam/realmonitor` (4.1.1), MJPEG `mjpg/video.cgi`
(4.1.4), playback (4.1.5/4.1.8), `RPC_Loadfile` (4.1.6), VideoColor (4.2),
VideoInOptions (4.3), ChannelTitle (4.7), VideoStandard (4.8), VideoWidget
(4.9), VideoOut (4.11), FlashLight (4.12), PPPoE/DDNS/Email/WLAN/UPnP/RTSP/Telnet
(5.3-5.10), all Events except MotionDetect (6.2, 6.4-6.10), PTZ (7), `Record`
and `Snap` schedules (8.1-8.3), holiday (8.4), SystemTime/Locales/Language/
AccessFilter/UserManager (9.2-9.7), log and storage device management
(9.9, 10.1-10.4), and `RecordStoragePoint` / `StorageGroup` (10.6).

Relevant omissions for pano, now confirmed from the camera's own UI:

* **Auto Delete Old Files** is `StorageGlobal.FileHoldTime` (days), saved
  together with `AutoMaintain`. It is **not** in the `AutoMaintain` table the
  console reads, which is why the console cannot reach it.
* **FTP record/snapshot triggers** (including `ManualRecord.FTP`) live in
  `RecordStoragePoint`, which the UI writes alongside `NAS`. The console only
  writes `NAS`.
* Other `configManager` tables the UI reads/writes but the console does not:
  `Locales` (DST/time format), `Language`, `VideoStandard`, `IPv6`,
  `ARP&Ping`, `PPPoE` (read), `VideoWaterMark`, `MediaGlobal`, `BlindDetect`,
  `Record`, `RecordMode`, `StorageGroup`, `StorageGlobal`.

## 7. Camera web UI code served at 192.168.2.121

Read-only fetch of the camera's own web application on 2026-11-29, with
preemptive Basic. The `.js` modules are served normally; the `/html/*.htm`
setup pages are session-gated fragments (a login shell is returned instead), so
the API evidence below comes from the JS modules:

`jsCore/rpcCore.js`, `jsCore/rpcLogin.js`, `jsCore/md5.js`, `jsCore/common.js`,
`js/set.js`, `js/index.js`, `js/publicFunc.js`, `js/alarm.js`,
`js/PlayBack.js`, `js/generalConfig.js`, `js/networkConfig.js`,
`js/recordStorageConfig.js` (+`_old`), `js/videoDetectConfig.js` (+`_old`),
`js/encodeConfig.js`, `js/audioConfig.js`, `js/autoMaintainConfig.js`,
`js/versionConfig.js`, `js/recordCtrlConfig.js`.

The UI is the authoritative example of how this firmware expects RPC2 to be
used, and it settles several points the SDK cannot answer.

### 7.1 Login and session

* First request: `{"method":"global.login","params":{"userName":u,
  "password":"","clientType":"Web3.0"},"id":10000}` to `/RPC2_Login`.
* A failed challenge is detected by `error.code == 401` (not by `result`), then
  the UI takes `session`, stores it with
  `Cookie.write("DhWebClientSessionID", session, {duration:0, path:"/"})`, and
  chooses the password transform from `params.encryption`:
  * `Basic` - `Base64.encode(user + ":" + password)`
  * `Default` - `hex_md5(user + ":" + realm + ":" + password)` then
    `hex_md5(user + ":" + random + ":" + h1)`; `md5.js` applies `toUpperCase`
  * `WatchNet` - shift username character codes by +3 (all chars when the name
    is <= 8 chars, otherwise only the first) and send the plain password
  * otherwise - plain password
* Second request repeats `global.login` with `session` and goes to
  `/RPC2_Login`.
* Failure strings are read from `params.error`: `PasswordNotValid`,
  `UserNotValidt` (sic), `HasBeenLocked`, `InBlackList`, `HasBeedUsed`.
* The same file also contains a legacy `loginDVR` path that uses status code
  `268632079` for the challenge and `268632071`..`268632075` for failures, i.e.
  firmware/variant-dependent numeric codes. The console correctly branches on
  `result`/message.
* `global.logout` is `{"method":"global.logout","params":null,"session":...,
  "id":10001}`.
* `global.keepAlive` is `{"timeout": <seconds>}`; after repeated failures the UI
  shows "The connection is Overtime." and redirects to `/`.

### 7.2 Request envelope, multicall and cookies

* `sendRequest` posts to `/RPC2` with only `X-Request: JSON` (no explicit
  `Content-Type`) and the envelope
  `{"method":...,"params":...,"session":rpcCore.sessionID,"id":ID_REQUEST++}`.
* `RPCCall` falls back to `Cookie.read("DhWebClientSessionID")` when
  `rpcCore.sessionID == 0`. The browser attaches the cookie; the UI never sets
  a `Cookie` header in JS. This is why the console must send
  `Cookie: DhWebClientSessionID=<session>` itself.
* `system.multicall` is built and sent as an **array of request JSON strings**:
  `doMutiCall` joins individual `getRequest()` strings, then wraps them.
  The console sends an **array of request objects** instead; the camera accepted
  the object form on 2026-11-08, but the UI's string form is the canonical
  shape.
* `system.listService` is used; `system.listMethod` does not appear in this UI.
* A successful response may carry `params.options` containing `NeedReboot` or
  `NeedRestart`; the UI uses this to prompt a reboot (`isNeedReboot`).

### 7.3 Config API surface used by the UI

| Method | Params used by the UI | Notes |
|---|---|---|
| `configManager.getConfig` | `{"name": <name>}` | returns `params.table`; an array of names is batched via multicall and returns a response array (`params[i].params.table`) |
| `configManager.setConfig` | `{"name": <name>, "table": <full table>, "options": ""}` | always sends the complete table; arrays batch via multicall |
| `configManager.getDefault` | `{"name": <name>}` | backs the "Default" buttons |
| `configManager.restore` | `{"names": [<name>, ...]}` | restore-to-default |
| `configManager.restoreExcept` | `{"names": [<name>, ...]}` | restore-all-but |
| `configManager.setTemporaryConfig` | `{"name": "MotionDetect", "table": ..., "options": ""}` | live mask preview only |
| `configManager.restoreTemporaryConfig` | `{"name": "MotionDetect"}` | undo the preview |
| `system.multicall` | array of request JSON strings | see 7.2 |
| `system.listService` | - | service discovery |
| `global.getCurrentTime` / `setCurrentTime` | `set` takes `{"time":..., "tolerance": 5}` | clock page |
| `magicBox.getSerialNo` | - | `params.sn` |
| `magicBox.getProductDefinition` | `{"name": <field>}` | version/info fields |
| `magicBox.getDeviceType` | - | model string |
| `magicBox.getSubModules` | - | version page |
| `magicBox.getProcessInfo` | - | `params.info` identifies SoC (`A5S`, `dm8127`) |
| `magicBox.getSystemInfo` / `getSystemInfoNew` / `getDeviceClass` | - | discovery |

The temporary-config methods and `getDefault`/`restore` are undocumented in both
the SDK and the console.

### 7.4 CGI endpoints the UI itself uses

The UI is RPC2-first but uses three CGI endpoints directly:

* `GET /cgi-bin/eventManager.cgi?action=notifyEventStream&sessionId=<session>`
  in an iframe for alarm/event push; the iframe is reopened every 60 s.
* `GET /cgi-bin/videomotion.cgi?sessionId=<session>` for the motion-figure
  overlay image.
* `GET /cgi-bin/snapshot.cgi?<timestamp>` for the OSD background still (no
  `channel` parameter; the timestamp only defeats caching).

The event stream and motion-figure requests authenticate with `sessionId` in the
query string, a third scheme that is not in the SDK (which documents only
Basic/Digest) and that the console does not use. `snapshot.cgi` carries no
session id in the UI and relies on the browser's login session/cookie.

### 7.5 Page write batches (full-table, RPC2)

Each page reads and writes whole config tables in one (multi)call:

| Page | get / set names |
|---|---|
| Local settings (General) | `General`, `Language`, `VideoStandard` |
| Date & time | `Locales`, `NTP`, plus `global.setCurrentTime` |
| Network | get `PPPoE`, `Network`, `IPv6`, `ARP&Ping`; set `IPv6`, `ARP&Ping`, `Network` |
| NAS/FTP | `NAS`, `RecordStoragePoint` (both read and written) |
| Encode (video) | `Encode`, `VideoWaterMark`, `MediaGlobal` |
| Encode (audio) | `Encode` |
| Auto maintain | `AutoMaintain`, `StorageGlobal` |
| Motion detect | `MotionDetect`; separate `BlindDetect` tab |
| Recording control | `MediaGlobal`, `Record`, `RecordMode`, `StorageGroup` |

New findings from this map:

* **`RecordStoragePoint` is part of the NAS write.** The FTP page reads and
  writes the full `NAS` table and the full `RecordStoragePoint` table together,
  after filtering the storage row with `Protocol === "FTP"`. The console writes
  only `NAS`, so it never touches the record/snapshot FTP trigger flags
  (`TimingRecord.FTP`, `VideoDetectSnapShot.FTP`, `ManualRecord.FTP`, ...).
* **Auto Delete Old Files lives in `StorageGlobal`, not `AutoMaintain`.**
  The auto-maintain page edits `StorageGlobal.FileHoldTime` (days) alongside
  `AutoMaintain`. The console does not read `StorageGlobal`, which explains why
  this setting is unreachable from the console.
* **DST/time format live in `Locales`.** The date/time page saves `Locales`
  (DST and format) with `NTP`. The console only reads/writes `NTP`.
* **General writes `Language` and `VideoStandard` too.** The local-settings page
  saves `General`, `Language`, `VideoStandard`; the console only reads/writes
  `General`.
* **Network reads/writes `IPv6` and `ARP&Ping` (and reads `PPPoE`).** The
  console's Network section is just `Network`.
* **Encode writes `VideoWaterMark` and `MediaGlobal`.** `MediaGlobal` carries
  `SnapFormatAs`, which selects whether snapshots use the main or extra stream
  (`MainFormat`/`ExtraFormat`, SDK 8.3). The Snapshot page's interval is
  `Encode[0].SnapFormat[n].Video.FPS` = `1 / seconds` (n = Snapshot Type); see
  `amcrest-rpc2-api.md`.

### 7.6 Motion mask model in the UI vs the console

* `videoDetectConfig` asks `devVideoDetect.getCaps` for `MotionColumns=22`,
  `MotionRows=18`, `MotionDetectWindow=4`, `DetectVersion` (V1.0/V3.0), and uses
  `magicBox.getProductDefinition("MotionDetectWindow")` for the window count.
* The built-in mask editor works on **`MotionDetectWindow[n].Region`**, fed to
  the drawing plugin as `Id@row-bits` strings (`SetFuntionInfo` /
  `OutPutStringInfo`), and previews via `configManager.setTemporaryConfig`.
  Saving sends the whole `MotionDetect` table, window rows included.
* The console writes the **legacy `MotionDetect[0].Region`** rows only and relies
  on this firmware mirroring window 0 from the legacy mask (verified live
  2026-11-06). Both paths end up with the same window-0 mask on these units, but
  they edit different fields.

### 7.7 Product-definition fields the UI asks for

`getProductDef` is called for: `MajorVersion`, `MinorVersion`, `OEMVersion`,
`Revision`, `BuildDate`, `WebVersion`, `TypeVersion`, `VendorAbbr` (version
page, same eight as the console), plus `MaxExtraStream`, `MaxPreRecordTime`,
`MaxStreamSendBitrate`, `MotionDetectWindow`, `Languages`, `VideoStandards`,
`HasPtz`, `AutofocusPeak`, `IsLocalStore`, `VideoAnalyse`, `IntelliTracker`,
`PtzFunctionMenu`, `3G`, `CameraAttribute`, `CifPFrameSize`, `IEEE802_1X`,
`IsPtzAlarm`, `LightingControl`, `RainBrushControl`, `SupportedWPS`, `VPN`,
`VSP`.

## 8. Discrepancy register (condensed)

1. SDK is CGI-only; the 842 needs RPC2 for MotionDetect writes, NAS writes and
   firmware reads.
2. SDK challenge-first auth; the 842 needs preemptive Basic to avoid lockout.
3. `getSoftwareVersion` CGI is unsafe on the 842 (crashes the web server).
4. `MotionDetect` legacy and window CGI writes are rejected; legacy is written
   via RPC2 and mirrored by firmware. The camera UI instead edits
   `MotionDetectWindow[n].Region` and previews with `setTemporaryConfig`.
5. `NAS` flat CGI writes are rejected/reboot-risky; full-table RPC2 RMW only.
   The camera UI writes `NAS` **and** `RecordStoragePoint` together.
6. `General`: SDK-only `MachineAddress`/`MachineGroup`; unlisted
   `LoginFailLoginTime`; `MaxOnlineTime` absent. The web UI also writes
   `Language` and `VideoStandard` with it.
7. `Network`: undocumented `bond0` and per-variant `Enable`/`DnsAutoGet`/
   `NetMode`/`Type`/`EnableDhcpReservedIP`; SDK casing `NetWork.*`. The web UI
   also reads/writes `IPv6` and `ARP&Ping` and reads `PPPoE`.
8. `NAS`: Protocol set is `{FTP,NFS,ISCSI,SMB}`, `Name` absent, `TimeOut` and
   `CharacterEncoding` unlisted in SDK.
9. `NTP.UpdatePeriod` SDK range vs console cap 1440. The web UI saves `NTP`
   together with `Locales` (DST/time format).
10. `Encode`: GOP/FPS/Profile/resolution/audio-Mode ranges differ; several
    actual fields are undocumented. The web UI also writes `VideoWaterMark` and
    `MediaGlobal` (`MediaGlobal.SnapFormatAs`). The Snapshot page interval is
    `Encode[0].SnapFormat[n].Video.FPS` = `1 / seconds`, not a `Snap` field;
    custom intervals are fractional FPS. Flat CGI `Encode` writes are rejected
    (`Error`), so use RPC2 full-table writes.
11. `AutoMaintain`: `AutoShut*` vs `AutoShutdown*`; `AutoRebootEnable`
    undocumented; no per-action enable flags. **Auto Delete Old Files is
    `StorageGlobal.FileHoldTime`, not `AutoMaintain`**; the console does not read
    `StorageGlobal`.
12. `MotionDetect`: cam-05 12-row anomaly; windows 1-3 inert; `EventHandler`
    read-only; UI edits windows, console edits legacy.
13. `getMachineName` response-key ambiguity (`name` vs `MachineName`).
14. Console metadata firmware for the 842 depends on a prior RPC2
    `--firmware` run, not the identity path.
15. `snapshot.cgi` needs NAS suspension on the 842; SDK describes none.
16. `system.multicall` params: UI uses an array of request JSON strings; the
    console uses an array of request objects. Both were accepted, but the UI
    form is canonical.
17. `configManager.getDefault`, `configManager.restore`,
    `configManager.restoreExcept`, `setTemporaryConfig` and
    `restoreTemporaryConfig` are used by the UI but are in neither the SDK nor
    the console.
18. The UI authenticates `eventManager.cgi` (notifyEventStream) and
    `videomotion.cgi` with `sessionId` in the query string, a scheme absent from
    the SDK's Basic/Digest-only model.
19. `RecordStoragePoint` (FTP record/snapshot triggers, including
    `ManualRecord.FTP`) is written alongside `NAS` by the UI and is not exposed
    by the console.
20. `global.keepAlive`, `magicBox.getProcessInfo`, `getSubModules`,
    `getSystemInfoNew`, `getDeviceClass`, `system.listService`, and the
    `NeedReboot`/`NeedRestart` response options are used by the UI but
    undocumented in the SDK.

## 9. Open items

* `getMachineName` real response key on the 842 (`name` expected from SDK; code
  logs `MachineName`).
* Whether any section other than MotionDetect/NAS is rejected by CGI on some 842
  firmware variant (the code's RPC2 fallback would cover it, but that is
  untested).
* cam-05's 12-row mask: parser support is still missing.
* `MotionDetectWindow` write persistence on firmware other than 2.212.0000.2.R.
* Whether the console should write the window model (like the camera UI) instead
  of the legacy `Region` rows, and whether to use
  `setTemporaryConfig`/`restoreTemporaryConfig` for preview.
* Whether `system.multicall` should switch to the UI's array-of-strings form.
* Whether to expose `StorageGlobal` (Auto Delete Old Files) and
  `RecordStoragePoint` (FTP triggers) in the Configuration tab.

## 10. Implementation pointers

* CGI client, auth, throttle, config: `amcrest-console/camera.py`.
* Flat-key -> RPC2 table mapping: `amcrest-console/cgi_config.py`
  (`set_table_value`).
* Allowlist, ranges, writability: `amcrest-console/schemas.py`.
* Write/verify/backup and Network guard: `amcrest-console/configfile.py`.
* Snapshot NAS suspend/restore: `amcrest-console/server.py` (`suspend_nas`,
  `restore_nas`, `_api_snapshot`).
* RPC2 protocol and probes: `agent-files/amcrest-rpc2-api.md`.
* Per-item console/UI reference: `agent-files/amcrest-config-reference.md`.
