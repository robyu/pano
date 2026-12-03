---
update: 2026-12-02
tags: [amcrest-console, javascript, assessment, frontend, review]
---

# JavaScript Assessment: amcrest-console frontend

Assessment date: 2026-12-02. Scope: `amcrest-console/static/app.js`
(1104 lines), `static/index.html`, and `static/style.css`, reviewed with the
same criteria as `code-assessment.md` (layering, duplication, dependency
direction, dead code, oversized units, naming, tests).

## Overall verdict

The wire contract matches the current server. The UI calls only
`/api/session`, `/api/camera`, `/api/snapshot`, `/api/motion`, `/api/config`,
`/api/backup`, `/api/login`, and `/api/logout`, and it reads the response fields
the server actually sends (`sections`, `section`, `fields`, `motion`,
`windows`, `mirror`). Server-supplied strings are written with `textContent`
or `setAttribute`, so the XSS surface is low.

The problems are the same classes as the Python review: one oversized module
with several unrelated jobs, duplicated helpers, dead state, missing tests, and
a few correctness/race issues. No HTTP/JSON behavior changes are required.

## What is working

- Central `api()` wrapper normalizes JSON errors and exposes `status`/`body`.
- Snapshot fetching uses `AbortController`, `cache: "no-store"`, and
  `credentials: "same-origin"`; NAS suspend/restore is surfaced to the UI.
- Busy indicator is reference-counted and elapsed-time aware.
- Stale mirrors and null masks consistently disable writes.
- Server strings are rendered as text, not HTML.
- `tests/test_geometry.py` already guards `COLS`/`ROWS` between `app.js` and
  `mask.py`.

## Issues, prioritized

### 1. `app.js` is a god module

The single IIFE owns DOM lookup, fetch plumbing, the busy indicator, auth,
snapshot lifecycle, legacy mask editing, region-window display, and the
configuration editor. This mirrors the pre-refactor `camera.py` problem. Split
into ES modules (or at least clearly separated sections): `api.js`, `busy.js`,
`auth.js`, `motion.js`, `regions.js`, `config.js`.

### 2. Duplicated helpers

- `countCells` (`app.js:312`) and `countRows` (`app.js:464`) are identical.
- `updateMirrorInfo` (`app.js:420`) and `formatMirror` (`app.js:787`) are
  identical.
- The `while (el.firstChild) removeChild(...)` DOM-clear loop appears at
  `app.js:352`, `476`, `511`, `552`, `719`, and `893`.
- Roving-tab state is duplicated in `selectTab` (`app.js:436`) and
  `selectView` (`app.js:685`).
- SVG rect creation is duplicated in `buildOverlay` (`app.js:351`) and
  `buildRegionOverlay` (`app.js:483`).
- The fetch/busy/error/`endBusy` pattern is repeated across loaders and
  submitters.

### 3. Dead code and unused contract

- `mirrorPath` (`app.js:73`) is assigned in `renderMotion` (`app.js:388`) and
  never read.
- `GET /api/state` is implemented in `server.py` but never called by the UI.
- `clearButton`, `invertButton`, and `revertButton` are cached for state
  updates, but their click listeners re-query the DOM by id
  (`app.js:615`, `625`, `635`).

### 4. Data-loss paths without confirmation

- Switching config sections silently discards unsaved edits
  (`selectConfigSection`, `app.js:772`).
- `configReload` discards edits (`app.js:983`).
- `loadMotion` replaces a dirty mask (`app.js:541`).
- Logout or closing the tab loses mask/config edits; there is no
  `beforeunload` guard.

### 5. Async races

- There is no request generation/cancellation for section loads. A slow
  `selectConfigSection` response can overwrite a newer section selection
  (`app.js:772-785`).
- The NAS restore poll can render NAS after the user has selected another
  section (`app.js:214-219`).
- A config-apply response can render over a section selected while the write
  was in flight (`app.js:1028-1031`).
- `api()` has no timeout/abort except snapshot fetches, so one stalled request
  can leave the busy indicator active indefinitely (`app.js:89-103`).

### 6. Geometry is still duplicated outside the guard

`COLS`/`ROWS` live in `app.js:6-7`, and `index.html` hardcodes
`viewBox="0 0 22 18"` twice (`index.html:50,53`) plus the text "18" at
`index.html:90`. `tests/test_geometry.py` only checks `app.js`. Either set both
`viewBox` attributes from JS at startup or extend the test to parse
`index.html`.

### 7. Boolean/select inputs can report spurious changes

`createConfigInput` (`app.js:804-825`) falls back to the first choice when the
server value is empty, and does not map `1`/`0` to `true`/`false`.
`collectConfigChanges` (`app.js:940-958`) then compares that default against
the original value and can report an unsaved change the user did not make.
Prefer server-side normalization, or normalize choices in the UI.

### 8. Snapshot busy state ends early

`finishSnapshot()` is called immediately after `snapshot.src = url`
(`app.js:279`), before the image decodes, and again from the `load` listener
(`app.js:295`). The busy overlay clears before the image is visible.

### 9. Error-state drift

- `loadMotion` failure leaves the previous `mirrorInfo` and `maskRevision` in
  place (`app.js:541-561`).
- A failed `selectConfigSection` leaves the nav highlighting the failed
  section while the previous form remains displayed (`app.js:772-785`).
- A global `401` is shown as an ordinary error instead of returning to the
  login view.

### 10. Accessibility gap

Motion-mask tabs implement Home/End/Arrow keys (`onTabKey`, `app.js:450`), but
the top-level Motion/Configuration tabs are `role="tablist"` with no keyboard
handler (`selectView`, `app.js:685`). Focus-visible styling only targets tab
roles.

### 11. Undocumented orientation transform

`flipRows` (`app.js:472`) horizontally mirrors region windows before display.
Nothing explains why this differs from the legacy-mask path. Confirm the
orientation against the camera; this is a latent correctness risk.

### 12. No JS test/lint setup

Only the geometry contract is tested. There is no ESLint/Prettier config and no
test for DOM-id drift, request sequencing, or the pure helpers
(`cloneRows`, `rowsEqual`, `flipRows`, `countCells`).

## Suggested low-risk fixes

1. Add `tests/test_static.py` (same style as `test_geometry.py`):
   - extract every `document.getElementById("…")` id from `app.js` and assert
     it exists in `index.html`;
   - assert both `viewBox` values match `mask.COLS`/`mask.ROWS`.
2. Unify duplicate helpers and add one `clearElement(el)` helper; delete
   `mirrorPath`.
3. Add a request-generation counter or `AbortController` for section loads and
   ignore superseded responses.
4. Add dirty-change confirmation before section switch, reload, logout, and
   page unload.
5. Add a global `401` handler in `api()` that calls `showLogin()`.
6. Share keyboard/tab handling between the view tabs and mask tabs.
7. Normalize boolean/select values in the UI or in `schemas.fields_for`.
8. Optionally split `app.js` into ES modules; `index.html` already has no inline
   script, so `type="module"` is straightforward.

See the `## JS fix plan` section appended to `amcrest-console/refactor.md` for
the phased execution order.
