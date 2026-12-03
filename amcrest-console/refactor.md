# Refactor Plan: amcrest-console organization (items 1-5, 7-8; item 6 deferred)

Goal: reduce duplication and dependency inversions without changing behavior. Each phase is independently shippable and must keep the mock-only test suite green. Item 9 (retire `discover.py`) is out of scope and will be deleted by the user. Item 6 (package layout / data-dir move) is deferred: mutable state stays in `cameras/` and `backups/` and there is no `-m` entrypoint for now.

## Ordering rationale

Do functional refactors first (A-E), then the import-rewrite sweep (F rename) last to avoid churning every file twice.

| Phase | Items | Risk | Touches |
|---|---|---|---|
| A split `camera.py` | 1, 2 | med | `camera`, new `redact`/`schedule`, `mask`, `schemas`, `state`, `discover` |
| B geometry guard | 2, 8 | low | `mask`, `camera`, `static/app.js`, new test |
| C `MirrorStore` | 3 | med | new `mirror_store`, `console`, `server`, `configfile` |
| D `CameraConfig` | 4 | med | new `config`/`models`, `console`, `server`, tests |
| E thin handlers | 5 | med | `server`, `configfile` |
| F renames | 7 | low | all imports, README, loggers |

## Phase A - Split `camera.py` (items 1, 2)

Create pure modules and leave `camera.py` as client/transport only. Keep temporary re-exports in `camera` so this phase does not have to rewrite every call site at once.

A1. New `redact.py`: move `SENSITIVE_KEY_RE`, `SENSITIVE_LINE_RE`, `SENSITIVE_PARAM_RE`, `USERINFO_RE`, `redact_text`, `sanitize`, `loggable` (`camera.py:55-207`). `camera` imports them; `state.py:25`, `configfile`, `server` switch to `redact` (item 2: persistence no longer depends on transport).
A2. Extend `mask.py`: define `ROWS = 18`, `COLS = 22` there; move `mirror_region_values`, `decode_region_rows`, `ascii_mask` from `camera.py:88-282`. Delete `mask.py:17`'s `from camera import COLS, ROWS`; `camera` now imports from `mask` (item 2: no inversion). Update `discover.py` imports.
A3. New `schedule.py`: move `STORAGE_SCHEDULE_*` constants out of `schemas.py:128-160` and the storage-schedule functions out of `camera.py:282-419` (`time_section_mask`, `_storage_time_section`, `_storage_schedule_masks`, `storage_schedule_values`, `_flatten_config_node`, `flatten_storage_table`, `storage_schedule_raw_values`, `build_storage_time_section`, `set_storage_schedule_mask`, `_storage_schedule_mask`). `camera`, `schemas`, and tests import from `schedule`. `camera.py` should no longer reference `schemas.STORAGE_SCHEDULE_*`.
A4. Keep product-version formatting in `camera.py` (client-adjacent) or, optionally, move to `versions.py`.

Exit checks:

```
grep -n 'from camera' mask.py state.py      # must be empty
grep -n 'schemas\.' camera.py               # must be empty
wc -l camera.py                              # expect substantial drop
python3 -m unittest discover -s tests
```

## Phase B - Single source for geometry (items 2, 8)

B1. `mask.py` is the only Python source of `ROWS`/`COLS`; `camera` and `server` import from it.
B2. Add `tests/test_geometry.py` that reads `static/app.js`, extracts `var COLS = ...` / `var ROWS = ...`, and asserts they equal `mask.COLS`/`mask.ROWS`. JS cannot import Python, so the test is the contract guard. Do not add an API endpoint for this; overkill.

Exit check: `python3 -m unittest discover -s tests`.

## Phase C - One `MirrorStore` (item 3)

C1. New `mirror_store.py` with `MirrorStore(state_path, camera_config, backup_dir=None)` owning all document assembly:
- `camera_meta()`
- `load_mirror()`
- `save_section(name, values, duplicates, verified, last_apply, stale, raw_tables, raw_values)` -> doc
- `save_configuration(configuration, verified, stale, last_apply)` -> doc (for batch flows)
- `save_motion(motion, verified, last_apply, stale)` -> doc (move `build_motion`/`save_motion` out of `server.py:268-329`)
- `backup_document(client, use_mirror=True)` -> (doc, errors)
- `write_backup(client)` -> (path, doc)
- `mirror_meta(doc, stale=False)`

C2. `console.py`: delete `save_mirror`, `mirror_configuration`, `camera_meta` (`console.py:378-436`); route `batch_config_read`, `batch_config_write`, `set_config_item`, `run_set`, `run_batch` through a `MirrorStore`.

C3. `server.ConsoleServer`: hold `self.mirror = MirrorStore(...)`; replace `camera_meta`/`save_config_section`/`save_motion`/`backup_document`/`write_backup`/`mirror_meta` bodies with delegation; update handlers to call `self.server.mirror`.

C4. Replace the duplicated read/fallback logic in `server.backup_document` (`server.py:504-524`) and `console.batch_config_read` with `configfile.read_document(client, meta, mirror=store.load_mirror())`.

Exit checks:

```
grep -rn 'state.new_mirror\|state.new_backup' *.py   # only mirror_store.py (and configfile.read_document)
python3 -m unittest discover -s tests
```

## Phase D - `CameraConfig` dataclass (item 4)

D1. New `models.py` (or `config.py`): `@dataclass(frozen=True) CameraConfig(host, port=80, auth="auto", model=None, timeout=20.0, request_delay=0.0)` with `from_mapping`, `from_args`, and `to_client(user, password)`.

D2. `console.main` builds one `CameraConfig`; `console.build_client` (`console.py:667`) and `server.make_client` (`server.py:213`) become one-liners via `to_client`. Keep a `from_mapping` shim so existing tests passing dicts keep working; note where to update fixtures later.

D3. Optional/recommended: `@dataclass WriteResult` for `configfile.write_and_verify` (`changed/verified/disconnected/error/mismatches/values/...`) and update `configfile`, `server`, `console` consumers. Defer if it inflates the phase; the stringly-typed keys are the current cross-module contract.

Exit check: no duplicated `.get("timeout"/"auth"/...)` defaults outside `CameraConfig`; tests green.

## Phase E - Thin HTTP handlers (item 5)

E1. Add `configfile.apply_section(client, name, changes, revision, backup_dir, log)` that performs: current read, duplicate check, revision check, display-mode diff, no-op path, dangerous-section backup, `write_and_verify`, and returns a structured result. The handler only maps result -> HTTP status/body.

E2. Extract `_validate_section_request(body)` (unknown fields, name, changes type, hidden fields, confirm/confirm_text, revision) into a pure helper returning either an error payload or a parsed tuple.

E3. Extract `_api_snapshot`'s NAS suspend/restore/snapshot/error branch (`server.py:811-916`) into `ConsoleServer.snapshot_with_nas(client)` returning `(status, headers, body_or_payload)`; handler sends it.

E4. Keep wire behavior identical; `tests/test_server.py` is the oracle.

Exit target: `_api_config_post` and `_api_snapshot` bodies roughly <= 40 lines each.

## Phase F - Rename modules (item 7)

F1. `git mv cgi_config.py config_codec.py`; `git mv configfile.py config_document.py`.

F2. Update imports in `camera`, `console`, `server`, `mirror_store`, tests; update logger names (`amcrest.cgi_config` -> `amcrest.config_codec`, `amcrest.configfile` -> `amcrest.config_document`); update README references and docstrings.

F3. No compatibility aliases; one sweep.

## Deferred - Phase G (item 6)

Skipped. The package-layout half (importable `amcrest_console/`, `__main__.py`) and the data-dir half (move `cameras/`/`backups/` to `var/`) are not done. Accepted risk: mutable mirrors, logs, and pre-write backups remain inside the source tree, so a deploy/`git clean` can remove them, and the tool still runs only as `cd amcrest-console && python3 console.py`. Keep the existing `.gitignore` rules for `amcrest-console/cameras/` and `amcrest-console/backups/`. Revisit only if the tool ships or runs unattended.

## Testing and verification (every phase)

- Suite: `python3 -m unittest discover -s tests` (run from `amcrest-console/`). Mock-only, no camera needed.
- Compile: `python3 -m compileall -q .`.
- Import hygiene greps from the phase exit checks.
- Add characterization tests before moving logic that is thinly covered: storage-schedule translation (`tests/test_camera.py`), sanitize/redact edge cases, and both mirror-assembly paths (CLI vs server) in `tests/test_configfile.py`/`tests/test_server.py`.

## Risks and mitigations

- Large `camera.py` move breaks imports: use temporary re-exports in `camera` during Phase A, remove in F.
- Mirror behavior drift between CLI and server: consolidation in C is the mitigation; keep both paths under tests.
- Rename sweep conflicts with in-flight edits: do F last, in one commit-sized change.
- Deferred G leaves state inside the source tree (deploy/`git clean` risk) and keeps the flat, cwd-bound entrypoint; accepted for now.
- No behavior changes are intended in A-E; any observed change is a bug, not an improvement.

## Commit shape (you commit; nothing is committed by me)

One commit per phase A-F, message like `refactor: extract redact/schedule from camera`. Run the full suite before each commit.
