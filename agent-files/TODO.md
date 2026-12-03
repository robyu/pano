---
update: 2026-12-01
tags: [todo, amcrest, console, testing, verification]
---

# Open TODO / verification items

Consolidated actionable items pulled from the detailed docs. Each links back to
the source doc for context. Historical (obsolete) TODOs from the legacy pano log
are intentionally excluded — see `pano-log-chronology.md`.

## Live verification pending

* [ ] **Record table RPC2 write** — the `Snap` table shape is verified from
  cam-01, but the `Record` table and its RPC2 full-table write behavior have not
  been probed live. Run the Phase 0 read/write check before relying on it for
  production 24x7 schedules. (Source: `amcrest-rpc2-api.md`, "Live verification
  pending"; also `LOG.md` 2026-11-29.)
* [ ] **Storage Schedule end-to-end on camera** — verify the four 24x7 toggles
  against the camera's actual `Record`/`Snap` behavior. (Source: `LOG.md`
  2026-11-29.)

## Protocol / compatibility

* [ ] **IP3M-943B fractional FPS** — confirm the 943B accepts fractional
  `SnapFormat.Video.FPS` and uses the same Snapshot Type indices (0/1/2);
  otherwise model-gate the snapshot-interval field. (Source:
  `implement-snapshot-interval.md`, "Risks / open questions".)
* [ ] **Encode CGI writes on the 842** — confirm whether all Encode CGI writes
  fail (only SnapFormat FPS is confirmed); routing the whole section via RPC2 is
  the current safer assumption. (Source: `implement-snapshot-interval.md`.)
* [ ] **RPC2 table shapes beyond MotionDetect/NAS** — verify each remaining
  config section's JSON shape against CGI before switching it to the RPC2
  full-table envelope. (Source: `amcrest-rpc2-api.md`, "Field coverage".)
* [ ] **Firmware variance for RPC2** — handshake and error strings come from the
  IP2M-842 UI; test before relying on RPC2 on the 943B. (Source:
  `amcrest-rpc2-api.md`, "Firmware variance".)

## Open questions

* [ ] **`NAS[n].TimeOut` units/semantics** — reference doc says milliseconds and
  infers `0 = no timeout`, but the schema caps at 3600 and the 943B holds 10000.
  Run the probe in `determine-ftp-timeout-units.md` (operational; no code change).
* [ ] **Snapshot-interval precision** — six-decimal FPS cannot represent 3600 s
  exactly; document the quantization. (Source:
  `implement-snapshot-interval.md`.)

## Operational follow-ups

* [ ] **Camera connection stability** — make one request at a time with a 20-30 s
  timeout; if a request hangs, stop that camera's iOS P2P stream and retry; do
  not run mask-write tests until HTTP auth succeeds and the connection is stable.
  (Source: `amcrest-camera-contact.md`, "Next steps".)
