# Code Assessment: amcrest-console organization

Assessment date: 2026-12-02

## Overall verdict

The layering is sound for a stdlib-only tool: `camera` (transport/protocol) -> `cgi_config` (key mapping/diff) -> `configfile` (read/write/verify/backup) -> `state` (persistence) -> `server`/`console`. The seams are mostly in the right places, and `configfile.write_and_verify` being shared by the CLI and the HTTP API is exactly the right instinct. The problems are not "wrong architecture" but leaky boundaries, two parallel orchestration layers, and oversized modules.

## What is working

- `schemas.py` as a declarative field/metadata table is a good choice; it keeps per-camera quirks out of handlers.
- `write_and_verify` + revision checks + pre-write backup is a clean, testable core (`configfile.py:288`).
- `state.py` owning atomic/0600/locked writes is the right isolated concern.
- The exit-code contract and `--noui` validation are deliberate and well-tested.

## Issues, prioritized

### 1. `camera.py` is a god module (1630 lines, 5 unrelated jobs)

It is transport/auth (`CameraClient`, roughly lines 450-1520), plus legacy mask decoding/encoding (226-282), plus storage-schedule translation (293-419), plus product-version formatting (127-179), plus redaction/sanitization (106-207). `configfile`, `state`, `mask`, `discover`, and `server` all reach into it. Split the pure helpers out: redact/sanitize -> `redact.py`, mask codecs -> `mask.py`, storage-schedule tables -> `schedule.py`, leaving `camera.py` as client only.

### 2. Dependency inversion in three places

- `mask.py:17` imports `COLS, ROWS` from `camera`. A pure 22x18 codec should not depend on the network client. Constants belong in `mask.py`; `camera` imports them.
- `state.py:25` imports `sanitize` from `camera`. Persistence should not pull in the HTTP stack to redact JSON. Depends on fix 1.
- `camera.py:299-416` uses `schemas.STORAGE_SCHEDULE_*`; domain translation lives in the UI metadata module. Move those constants with the schedule code.

### 3. Two independent mirror-writers

`console.py:411-434` has `save_mirror`/`mirror_configuration`/`camera_meta`; `server.ConsoleServer` re-implements the same document assembly in `camera_meta`/`save_config_section`/`save_motion` (`server.py:256-546`). Both hand-build `state.new_mirror` calls. This is the highest-value consolidation: one `MirrorStore` used by both front ends. Related: `configfile.read_document` (`configfile.py:121`) already implements "read, fall back to mirror," but `server.backup_document` (`server.py:504`) and `console.batch_config_read` re-implement it.

### 4. Duplicated config plumbing

`console.build_client` (`console.py:667`) and `server.make_client` (`server.py:213`) translate the same untyped `camera_config` dict, repeating `.get("timeout", 20.0)`, `.get("auth", "auto")`, port coercion, etc. A `CameraConfig` dataclass (or `CameraClient.from_config`) removes the drift risk. More broadly, `camera_config`, write results, and plans are all loose `Dict[str, Any]` with string keys (`"changed"`, `"verified"`, `"disconnected"`) crossing module boundaries; dataclasses would make these contracts explicit.

### 5. Oversized handlers

`server._api_config_post` (~220 lines, `server.py:1084`) and `_api_snapshot` (~105 lines, `server.py:811`) mix request validation, orchestration, persistence, and response shaping. `_api_snapshot` in particular has nested suspend/restore/error branches that are hard to follow. Extract validation and response builders; keep handlers thin.

### 6. Flat layout, data inside the source tree

No package (`import schemas`, no `__init__.py`), so it only runs from the repo dir. Defaults `cameras/` and `backups/` live under the code dir (`state.py:33-34`), mixing mutable state/output with source (and leaving stale `.lock`/`__pycache__` artifacts). Moving to `amcrest_console/` + `__main__.py` and defaulting state to `var/` (or requiring `--state-dir`) would be cleaner, at some cost in churn.

### 7. Naming is easy to confuse

`cgi_config` (CGI param serialization/diff), `configfile` (document read/write/backup), and `schemas` (field metadata + validation) do not signal their roles well. `config_codec.py` and `config_document.py` would read better.

### 8. Duplicated magic numbers across language boundary

`ROWS=18`, `COLS=22` appear in `camera.py:40`, JS `static/app.js:6-7`, and are consumed in `mask.py`. At minimum, source them from one place per language and assert consistency in a test.

### 9. Legacy surface

`discover.py` (Phase 0 tool) still ships as a second entrypoint and re-exports `credentials` symbols for compatibility (`discover.py:62-66`). If discovery is done, move it to `tools/` or retire it.

## Suggested target shape (minimal, not a rewrite)

1. `redact.py` (sanitize/redact) - imported by `camera`, `state`, `configfile`, `server`.
2. Slim `camera.py` to client transport/RPC only.
3. `schedule.py` for storage-schedule translation; `mask.py` owns its geometry.
4. `mirror_store.py` for document assembly shared by `console` and `server`.
5. `CameraConfig` dataclass + `CameraClient.from_config`.
6. Rename `cgi_config` -> `config_codec`, `configfile` -> `config_document`.

Items 1-5 remove real duplication and dependency inversions; item 6 is polish. The flat-layout and legacy-surface concerns (assessment issues 6 and 9) are separate decisions, not part of this list. Resist pulling `server.py` apart into a package unless it keeps growing.
