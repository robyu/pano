---
update: 2026-11-29 20:38 PST
tags: [amcrest, console, snapshot, encode, fps, rpc2, plan]
---

# Implement the snapshot interval in the console

## Goal

Expose the IP2M-842 Camera ▸ Snapshot **Snapshot Frequency** field (called
"interval" in some UI renderings) in the console as an editable number of
**seconds between still images**.

**Status:** Implemented and live-verified 2026-11-29 (326 tests pass).

## Result

* `schemas.py`: snapshot `Video.FPS` is a fractional field shown as seconds;
  `fps_to_interval`/`interval_to_fps`, display metadata, and numeric equality.
* `cgi_config.py`: `diff_changes(display=True)` converts seconds; RPC tables
  write fractional FPS as floats.
* `camera.py`: `encode_writes_via_rpc()` skips the rejected CGI Encode write on
  the 842 and uses the RPC2 full-table path.
* `server.py` / `console.py`: browser and `--set` use seconds; `--get` prints
  seconds; raw mirrors/backups/`--config` keep FPS.
* `static/app.js`: number inputs honor the display step.
* Live cam-01 check: `--set ...=5` wrote FPS `0.2`, `--get` printed `5`;
  restored to `1`; the full Encode table matched the pre-test values.
## Phase 0 findings

The interval is not in the `Snap` or `MediaGlobal` tables.

- Storage key: `Encode[0].SnapFormat[n].Video.FPS`
- Semantics: `interval_seconds = 1 / Video.FPS`
- `n` is the Snapshot Type: `0` regular/General, `1` motion/Trigger,
  `2` alarm.
- Camera UI source: `js/encodeConfig.js`.
  - `_putvalueSnap` displays `round(1 / FPS)` seconds.
  - `_saveJsonSnap` writes `FPS = 1 / interval`.
  - The UI writes only the selected `SnapFormat` index, and sends the full
    `Encode` and `MediaGlobal` tables together.
- Presets 1–7 s map to FPS `1`, `0.5`, `0.333333`, `0.25`, `0.2`, `0.166667`,
  `0.142857`.
- Custom intervals use fractional FPS: 60 s → `0.016667`; 3600 s →
  `0.000278`.
- Live checks on cam-01 (192.168.2.121), all restored exactly:
  - FPS `0.2` read back as `0.200000`; `SnapFormat[1..2]` stayed `1`.
  - FPS `1/7` read back `0.142857`.
  - FPS `1/3600` read back `0.000278`.
- Flat CGI write
  `configManager.cgi?action=setConfig&Encode[0].SnapFormat[0].Video.FPS=0.25`
  returned HTTP 200 with body `Error`; the value stayed `1`.
- RPC2 full-table `configManager.setConfig("Encode", table)` works.
- `Snap` table is schedule-only: `HolidayEnable` + `TimeSection`.
- `MediaGlobal` on cam-01 has `LogEncode`, `LogRecord`, `OverWrite`,
  `PacketLength`, `PacketSize`, `PacketType`, `SnapFormatAs`; `SnapFormatAs`
  is `MainFormat` (main-vs-extra snapshot source), not a `SnapFormat` index.

**Correction to earlier docs:** `SnapFormat[0..2]` are the regular, motion, and
alarm Snapshot Types, not inert alternate saved profiles. All three are live.
The old "SnapFormat 1-3 inert" statement applies only to
`MainFormat`/`ExtraFormat` alternate profiles.

Details are recorded in `amcrest-rpc2-api.md`, `amcrest-config-reference.md`,
and `ip2m-842-api.md`.

## Design decisions

1. **Canonical storage stays raw FPS.** Mirrors, backups, and
   `--config read/write` keep `Encode[0].SnapFormat[n].Video.FPS` exactly as
   the camera returns it. This preserves fidelity and round-trips.
2. **User-facing surfaces show seconds.** The Configuration tab, `--get`, and
   `--set` present `1 / FPS` seconds. Conversion happens at the boundary.
3. **One interval field per Snapshot Type.** Expose three fields:
   * Snapshot interval — regular
   * Snapshot interval — motion
   * Snapshot interval — alarm
   This matches the camera UI's Snapshot Type selector without adding a new
   selector widget.
4. **Write Encode via RPC2 on the 842.** Flat CGI `Encode` writes are rejected.
   Add a model-gated RPC2 full-table path, analogous to `NAS`.
5. **Do not write `MediaGlobal`.** The interval only needs `Encode`; preserving
   `MediaGlobal` avoids unnecessary risk. `SnapFormatAs` remains read-only
   context.
6. **Precision caveat.** The camera stores FPS with six decimals. Display
   seconds with up to three decimals. Above roughly 1000 s the round-trip is
   quantized (3600 s stored as `0.000278` displays as `3597.122` s); document
   this rather than pretending it is exact.
7. **Range.** 1–3600 seconds, matching the 842 manual. Raw FPS range is
   `1/3600`–`1`.

## Implementation

### `amcrest-console/schemas.py`

1. Add a unit marker for snapshot intervals, for example
   `UNIT_SNAPSHOT_INTERVAL = "snapshot_interval"`.
2. `_encode_spec` for `SnapFormat[n].Video.FPS`:
   - type `number`, fractional allowed
   - label "Snapshot interval (seconds)"
   - group "Snapshot interval (regular|motion|alarm)"
   - unit marker, display min/max `1`/`3600`
   - help: "Seconds between camera-generated snapshots; not the video
     I-frame interval."
3. Keep `MainFormat`/`ExtraFormat` `Video.FPS` as the existing integer 1–60.
4. `ui_field_visible`: reveal `Video.FPS` for `SnapFormat[0..2]`; stop applying
   the IP2M-842 "index >= 1 hidden" rule to `SnapFormat`. Keep it for
   `MainFormat`/`ExtraFormat`.
5. `normalize_value`: support fractional numbers for this field only
   (e.g. accept `0.2`, `0.142857`, `0.000278`); reject non-numeric, 0,
   negative, and out-of-range values.
6. Add helpers:
   - `fps_to_interval(value) -> str`
   - `interval_to_fps(value) -> str` (six decimals)
   - `display_value(name, key, raw)` and `parse_display_value(...)`.
7. `fields_for`: for snapshot-interval fields, return the display value
   (seconds), display min/max, unit, and step metadata.

### `amcrest-console/cgi_config.py`

1. Extend `diff_changes(..., display=False)`:
   - when `display=True`, convert snapshot-interval seconds to raw FPS before
     comparison/validation.
   - when `display=False` (config file, raw CLI path), treat values as raw FPS.
2. Keep `normalize_value` and `set_table_value` on raw FPS.
3. Add tests for both display and raw paths.

### `amcrest-console/camera.py`

1. Add `encode_writes_via_rpc()`: true for IP2M-842.
2. In `set_section_changes`, when `name == "Encode"` and
   `encode_writes_via_rpc()`, skip CGI and call `set_section_via_rpc`.
3. `set_section_via_rpc` already does full-table read-modify-write; confirm it
   preserves all other `Encode` fields and does not touch `MediaGlobal`.
4. Consider a short retry/verify for Encode, mirroring the NAS caution, only if
   live testing shows a lag. Do not add NAS-style suspend.

### `amcrest-console/configfile.py`

1. No format change: `--config read/write` remains raw FPS.
2. `plan_writes`/`write_and_verify` continue to use raw values; Encode writes
   now route through RPC2 on the 842.
3. Confirm `writable_values` includes the FPS key for all three snapshot types.

### `amcrest-console/server.py`

1. `POST /api/config` calls `cgi_config.diff_changes(..., display=True)` for
   browser changes.
2. Keep the hidden-key rejection; after `ui_field_visible` changes, the three
   FPS keys are allowed.
3. Revision, stale check, verification, mirror update, and backup behavior stay
   unchanged.

### `amcrest-console/console.py`

1. `--get` for a snapshot-interval key prints seconds.
2. `--set` for a snapshot-interval key accepts seconds and converts to raw FPS.
3. `--config read/write` stays raw; document the difference.
4. `--dry-run` must show the raw FPS value that will be sent.

### `amcrest-console/static/app.js`

1. No new widget type is needed if the server returns display values in
   `field.value`.
2. Ensure number inputs accept fractional seconds where allowed and show the
   unit/help.
3. Label headings so regular, motion, and alarm are distinguishable.
4. Keep the existing busy/dirty/apply flow.

## Tests

1. `tests/test_schemas.py`
   - every `SnapFormat[0..2].Video.FPS` is visible on the 842
   - label, group, unit, display min/max, fractional acceptance
   - `MainFormat`/`ExtraFormat` FPS remains integer 1–60
   - out-of-range rejection (0, negative, >3600 s, >1 FPS)
   - conversion helpers: 1, 5, 7, 60, 3600 seconds.
2. `tests/test_cgi_config.py`
   - `diff_changes(display=True)` converts seconds → FPS
   - `diff_changes(display=False)` keeps raw FPS
   - unchanged detection for equal values (`5` vs `0.2`)
3. `tests/test_camera.py`
   - IP2M-842 Encode writes skip CGI and use RPC2 full-table RMW
   - non-842 keeps CGI-first behavior
   - other Encode fields are preserved
   - CGI `Error` no longer emitted for Encode on the 842
4. `tests/test_configfile.py`
   - raw config-file write of `0.2` works
   - display-mode write of `5` produces `0.2`
   - verification and mismatches use raw FPS
5. `tests/test_server.py`
   - `POST /api/config` accepts interval seconds and writes raw FPS
   - stale revision and hidden-key rejection still work
   - mirror stores raw FPS
6. `tests/test_console.py`
   - `--get` prints seconds
   - `--set 5` writes `0.2`
   - `--config read` keeps raw `0.2`
7. Run `python3 -m unittest discover -s tests` from `amcrest-console/`.

## Live acceptance (cam-01, then one non-critical camera)

1. Record the full Encode table and all three FPS values.
2. Set regular = 5 s, motion = 3 s, alarm = 7 s through the console.
3. Re-read via CGI and RPC2; expect FPS `0.2`, `0.333333`, `0.142857`.
4. Confirm other Encode fields and `MediaGlobal` are unchanged.
5. Reload the Configuration tab; confirm the three values show in seconds.
6. Restore the original FPS values and confirm the table matches the snapshot.
7. Re-run on an IP3M-943B if one accepts the same fractional FPS; otherwise
   model-gate the field.

## Risks / open questions

- **Pano impact:** motion/alarm snapshot interval controls how often the camera
  produces event JPEGs, which pano receives over FTP. Shortening it increases
  files and disk use; test on a non-critical camera first.
- **CGI rejection:** confirmed for SnapFormat FPS. Confirm whether all Encode
  CGI writes fail on the 842; routing the whole section via RPC2 is the safer
  assumption.
- **Precision:** six-decimal FPS cannot represent 3600 s exactly. Document the
  quantization.
- **Firmware variance:** the 943B may not accept fractional FPS or may not use
  the same Snapshot Type indices.
- **No MediaGlobal/Snap read needed for this feature.** The earlier read-only
  plan for those tables is separate; only `MediaGlobal.SnapFormatAs` is useful
  as context.
