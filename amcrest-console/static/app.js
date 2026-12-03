(function () {
  "use strict";

  var BASE = "/";

  var COLS = 22;
  var ROWS = 18;

  var loginView = document.getElementById("login-view");
  var consoleView = document.getElementById("console-view");
  var loginForm = document.getElementById("login-form");
  var loginUser = document.getElementById("login-user");
  var loginPassword = document.getElementById("login-password");
  var loginError = document.getElementById("login-error");
  var cameraName = document.getElementById("camera-name");
  var cameraInfo = document.getElementById("camera-info");
  var snapshot = document.getElementById("snapshot");
  var snapshotWrap = document.querySelector(".snapshot-wrap");
  var status = document.getElementById("status");
  var busy = document.getElementById("busy");
  var busyText = document.getElementById("busy-text");
  var refreshButton = document.getElementById("refresh");
  var motionReload = document.getElementById("motion-refresh");
  var loginSubmit = loginForm.querySelector("button[type='submit']");

  var viewMotion = document.getElementById("view-motion");
  var viewConfig = document.getElementById("view-config");
  var motionView = document.getElementById("motion-view");
  var configView = document.getElementById("config-view");
  var configSectionsEl = document.getElementById("config-sections");
  var configTitle = document.getElementById("config-title");
  var configWarning = document.getElementById("config-warning");
  var configMeta = document.getElementById("config-meta");
  var configForm = document.getElementById("config-form");
  var configApply = document.getElementById("config-apply");
  var configDirty = document.getElementById("config-dirty");
  var configStatus = document.getElementById("config-status");
  var configError = document.getElementById("config-error");
  var configRaw = document.getElementById("config-raw");
  var configReload = document.getElementById("config-reload");

  var overlay = document.getElementById("mask-overlay");
  var motionStatus = document.getElementById("motion-status");
  var motionError = document.getElementById("motion-error");
  var mirrorInfo = document.getElementById("mirror-info");
  var tabLegacy = document.getElementById("tab-legacy");
  var tabRegions = document.getElementById("tab-regions");
  var panelLegacy = document.getElementById("panel-legacy");
  var panelRegions = document.getElementById("panel-regions");
  var regionOverlay = document.getElementById("region-overlay");
  var regionLegend = document.getElementById("region-legend");
  var regionStatus = document.getElementById("region-status");
  var regionError = document.getElementById("region-error");
  var maskCount = document.getElementById("mask-count");
  var applyButton = document.getElementById("mask-apply");
  var paintButton = document.getElementById("mode-paint");
  var eraseButton = document.getElementById("mode-erase");
  var clearButton = document.getElementById("mask-clear");
  var invertButton = document.getElementById("mask-invert");
  var revertButton = document.getElementById("mask-revert");

  var configSections = [];
  var configLoaded = false;
  var configSection = null;
  var configFields = [];
  var configInputs = {};
  var configRevision = null;
  var configStale = false;
  var configRequestId = 0;

  var maskRows = null;
  var baseRows = null;
  var maskRevision = null;
  var maskStale = false;
  var mode = "paint";
  var dragging = false;
  var cellNodes = [];
  var regionWindows = [];
  var regionHasCells = false;

  var busyCount = 0;
  var busyStarted = 0;
  var busyTimer = null;
  var busyMessage = "";
  var snapshotLoading = false;
  var snapshotUrl = null;
  var nasRestorePoll = null;

  function api(path, options) {
    options = options || {};
    var controller = new AbortController();
    var init = {};
    Object.keys(options).forEach(function (key) {
      if (key !== "timeout") { init[key] = options[key]; }
    });
    init.signal = controller.signal;
    var timer = window.setTimeout(function () {
      controller.abort();
    }, options.timeout || 60000);
    return fetch(BASE + path, init).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (body) {
        window.clearTimeout(timer);
        if (response.status === 401 && path !== "api/login") {
          showLogin();
        }
        if (!response.ok) {
          var error = new Error(body.error || ("HTTP " + response.status));
          error.status = response.status;
          error.body = body;
          throw error;
        }
        return body;
      });
    }).catch(function (error) {
      window.clearTimeout(timer);
      throw error;
    });
  }

  function busyElapsed() {
    if (!busyStarted) { return ""; }
    var seconds = Math.floor((Date.now() - busyStarted) / 1000);
    return seconds > 0 ? " " + seconds + "s" : "";
  }

  function renderBusy() {
    var active = busyCount > 0;
    busy.hidden = !active;
    busyText.textContent = active ? busyMessage + busyElapsed() : "";
    consoleView.setAttribute("aria-busy", String(active));
    if (active && !busyTimer) {
      busyTimer = window.setInterval(renderBusy, 1000);
    } else if (!active && busyTimer) {
      window.clearInterval(busyTimer);
      busyTimer = null;
    }
  }

  function beginBusy(message) {
    busyCount += 1;
    if (busyCount === 1) {
      busyStarted = Date.now();
    }
    busyMessage = message || "Working\u2026";
    renderBusy();
  }

  function endBusy() {
    if (busyCount > 0) {
      busyCount -= 1;
    }
    if (busyCount === 0) {
      busyStarted = 0;
      busyMessage = "";
    }
    renderBusy();
  }

  function showLogin() {
    loginView.hidden = false;
    consoleView.hidden = true;
    loginPassword.value = "";
    configLoaded = false;
    configSection = null;
    configSections = [];
    configFields = [];
    configInputs = {};
    configRevision = null;
    configStale = false;
    configRequestId += 1;
    configApply.disabled = true;
    configDirty.textContent = "";
    configStatus.textContent = "";
    configError.textContent = "";
    clearElement(configForm);
    configRaw.textContent = "";
    clearElement(configSectionsEl);
    maskRows = null;
    baseRows = null;
    maskRevision = null;
    maskStale = false;
    regionWindows = [];
    regionHasCells = false;
    cellNodes = [];
    clearElement(overlay);
    clearElement(regionOverlay);
    clearElement(regionLegend);
    status.textContent = "";
    motionStatus.textContent = "";
    motionError.textContent = "";
    mirrorInfo.textContent = "";
    regionStatus.textContent = "";
    regionError.textContent = "";
    maskCount.textContent = "";
    if (snapshotUrl) {
      URL.revokeObjectURL(snapshotUrl);
      snapshotUrl = null;
      snapshot.removeAttribute("src");
    }
    selectView("motion");
    loginPassword.focus();
  }

  function showConsole() {
    loginView.hidden = true;
    consoleView.hidden = false;
    loadCamera();
    refreshSnapshot();
    loadMotion();
  }

  function loadCamera() {
    api("api/camera").then(function (info) {
      cameraName.textContent = info.name || "";
      var parts = [];
      if (info.model) { parts.push(info.model); }
      if (info.firmware) { parts.push("firmware " + info.firmware); }
      if (info.auth) { parts.push("auth " + info.auth); }
      cameraInfo.textContent = parts.join(" \u00b7 ");
    }).catch(function (error) {
      status.textContent = error.message;
    });
  }

  function finishSnapshot() {
    if (!snapshotLoading) { return; }
    snapshotLoading = false;
    snapshotWrap.setAttribute("aria-busy", "false");
    refreshButton.disabled = false;
    endBusy();
  }

  function captureNasEnableState() {
    if (!configSection || configSection.name !== "NAS") { return null; }
    var values = configSection.values || {};
    var state = {};
    Object.keys(values).forEach(function (key) {
      if (/^NAS\[\d+\]\.Enable$/.test(key)) {
        state[key] = String(values[key]);
      }
    });
    return Object.keys(state).length ? state : null;
  }

  function nasEnableStateMatches(values, expected) {
    for (var key in expected) {
      if (String(values[key]) !== expected[key]) { return false; }
    }
    return true;
  }

  function scheduleNasRestorePoll(expected) {
    if (!expected) { return; }
    window.clearTimeout(nasRestorePoll);
    function check(remaining) {
      if (!configSection || configSection.name !== "NAS") { return; }
      if (Object.keys(collectConfigChanges()).length) { return; }
      api("api/config?name=NAS").then(function (data) {
        if (!configSection || configSection.name !== "NAS") { return; }
        var section = data.section || {};
        var values = section.values || {};
        if (nasEnableStateMatches(values, expected) || remaining <= 0) {
          renderConfig(section, data.mirror);
          return;
        }
        nasRestorePoll = window.setTimeout(function () {
          check(remaining - 1);
        }, 2000);
      }).catch(function () {
        if (remaining > 0) {
          nasRestorePoll = window.setTimeout(function () {
            check(remaining - 1);
          }, 2000);
        }
      });
    }
    check(12);
  }

  function refreshSnapshot() {
    if (snapshotLoading) { return; }
    status.textContent = "";
    snapshotLoading = true;
    snapshotWrap.setAttribute("aria-busy", "true");
    refreshButton.disabled = true;
    beginBusy("Suspending NAS/FTP and loading motion mask\u2026");
    var nasBefore = captureNasEnableState();
    var controller = new AbortController();
    var timer = window.setTimeout(function () { controller.abort(); }, 30000);
    fetch(BASE + "api/snapshot?t=" + Date.now(), {
      signal: controller.signal,
      cache: "no-store",
      credentials: "same-origin"
    }).then(function (response) {
      var suspended = parseInt(
        response.headers.get("X-NAS-Suspended") || "0", 10
      );
      var suspendWarning = response.headers.get("X-NAS-Suspend-Warning");
      if (!response.ok) {
        return response.json().catch(function () {
          return {};
        }).then(function (body) {
          var message = body.error || ("HTTP " + response.status);
          if (body.nas_restore_error) {
            message += " NAS restore warning: " + body.nas_restore_error;
          }
          var error = new Error(message);
          error.status = response.status;
          throw error;
        });
      }
      return response.blob().then(function (blob) {
        window.clearTimeout(timer);
        var url = URL.createObjectURL(blob);
        snapshot.src = url;
        if (snapshotUrl) { URL.revokeObjectURL(snapshotUrl); }
        snapshotUrl = url;
        if (suspendWarning) {
          status.textContent = "NAS suspend warning: " + suspendWarning;
        } else if (suspended > 0) {
          status.textContent =
            "Snapshot loaded; NAS/FTP was temporarily disabled for this refresh.";
        }
        scheduleNasRestorePoll(nasBefore);
      });
    }).catch(function (error) {
      window.clearTimeout(timer);
      if (error.name === "AbortError") {
        status.textContent =
          "Motion mask image did not load within 30 seconds.";
      } else {
        status.textContent = error.message || "Snapshot failed to load.";
      }
      finishSnapshot();
      scheduleNasRestorePoll(nasBefore);
    });
  }

  snapshot.addEventListener("load", finishSnapshot);

  snapshot.addEventListener("error", function () {
    if (snapshotLoading) {
      status.textContent = "Snapshot failed to load.";
    }
    finishSnapshot();
  });

  function clearElement(element) {
    while (element.firstChild) {
      element.removeChild(element.firstChild);
    }
  }

  function normalizeBoolean(value) {
    var text = String(value === null || value === undefined ? "" : value)
      .trim().toLowerCase();
    if (text === "1" || text === "true" || text === "yes" || text === "on") {
      return "true";
    }
    if (text === "0" || text === "false" || text === "no" || text === "off") {
      return "false";
    }
    return value;
  }

  function cloneRows(rows) {
    return rows.map(function (row) { return row.slice(); });
  }

  function rowsEqual(a, b) {
    return JSON.stringify(a) === JSON.stringify(b);
  }

  function countCells(rows) {
    var total = 0;
    rows.forEach(function (row) {
      row.forEach(function (cell) { total += cell ? 1 : 0; });
    });
    return total;
  }

  function isDirty() {
    return Boolean(maskRows && baseRows && !rowsEqual(maskRows, baseRows));
  }

  function hasUnsavedConfig() {
    return Boolean(
      configSection && Object.keys(collectConfigChanges()).length
    );
  }

  function hasUnsavedChanges() {
    return isDirty() || hasUnsavedConfig();
  }

  function setMode(next) {
    mode = next;
    paintButton.setAttribute("aria-pressed", String(next === "paint"));
    eraseButton.setAttribute("aria-pressed", String(next === "erase"));
  }

  function updateStatus() {
    var readOnly = !maskRows || maskStale;
    [paintButton, eraseButton, clearButton, invertButton, revertButton].forEach(
      function (button) { button.disabled = readOnly; }
    );
    if (!maskRows) {
      applyButton.disabled = true;
      maskCount.textContent = "";
      return;
    }
    var dirty = isDirty();
    maskCount.textContent = countCells(maskRows) + " motion-sensitive cells" +
      (dirty ? " (unsaved)" : "");
    applyButton.disabled = !dirty || maskStale;
    motionStatus.textContent = maskStale ? "stale mirror (read-only)" : "";
  }

  function cellClass(cell) {
    return "cell " + (cell ? "on" : "off");
  }

  function buildOverlay() {
    clearElement(overlay);
    cellNodes = [];
    var namespace = "http://www.w3.org/2000/svg";
    for (var row = 0; row < ROWS; row += 1) {
      var nodes = [];
      for (var col = 0; col < COLS; col += 1) {
        var rect = document.createElementNS(namespace, "rect");
        rect.setAttribute("x", String(col));
        rect.setAttribute("y", String(row));
        rect.setAttribute("width", "1");
        rect.setAttribute("height", "1");
        rect.setAttribute("class", cellClass(maskRows[row][col]));
        overlay.appendChild(rect);
        nodes.push(rect);
      }
      cellNodes.push(nodes);
    }
  }

  function renderOverlay() {
    if (!maskRows) { return; }
    for (var row = 0; row < ROWS; row += 1) {
      for (var col = 0; col < COLS; col += 1) {
        cellNodes[row][col].setAttribute(
          "class", cellClass(maskRows[row][col])
        );
      }
    }
    updateStatus();
  }

  function renderMotion(data) {
    var motion = data.motion || {};
    var legacy = motion.legacy;
    maskStale = Boolean(
      motion.stale || (data.mirror && data.mirror.stale)
    );
    regionWindows = motion.windows || [];
    motionError.textContent = "";

    if (!legacy || !legacy.rows) {
      maskRows = null;
      baseRows = null;
      maskRevision = null;
      applyButton.disabled = true;
      motionStatus.textContent = maskStale ? "stale mirror (read-only)" : "";
      motionError.textContent = "This camera did not report a legacy motion mask.";
      buildRegionOverlay();
      renderRegionLegend();
      mirrorInfo.textContent = formatMirror(data.mirror);
      syncOverlays();
      return;
    }

    maskRevision = legacy.revision;
    maskRows = cloneRows(legacy.rows);
    baseRows = cloneRows(legacy.rows);
    buildOverlay();
    renderOverlay();
    buildRegionOverlay();
    renderRegionLegend();
    mirrorInfo.textContent = formatMirror(data.mirror);
    syncOverlays();
  }

  function syncOverlays() {
    var legacyActive = tabLegacy.getAttribute("aria-selected") === "true";
    overlay.hidden = !legacyActive || !maskRows;
    regionOverlay.hidden = legacyActive || !regionHasCells;
  }

  function selectTab(name, focus) {
    var legacy = name === "legacy";
    tabLegacy.setAttribute("aria-selected", String(legacy));
    tabRegions.setAttribute("aria-selected", String(!legacy));
    tabLegacy.setAttribute("tabindex", legacy ? "0" : "-1");
    tabRegions.setAttribute("tabindex", legacy ? "-1" : "0");
    panelLegacy.hidden = !legacy;
    panelRegions.hidden = legacy;
    syncOverlays();
    if (focus) {
      (legacy ? tabLegacy : tabRegions).focus();
    }
  }

  function onRovingTabKey(
    event, firstTab, secondTab, selectFirst, selectSecond
  ) {
    if (event.key === "Home") {
      event.preventDefault();
      selectFirst(true);
    } else if (event.key === "End") {
      event.preventDefault();
      selectSecond(true);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      var firstActive = firstTab.getAttribute("aria-selected") === "true";
      (firstActive ? selectSecond : selectFirst)(true);
    }
  }

  function onTabKey(event) {
    onRovingTabKey(
      event,
      tabLegacy,
      tabRegions,
      function (focus) { selectTab("legacy", focus); },
      function (focus) { selectTab("regions", focus); }
    );
  }

  function onViewKey(event) {
    onRovingTabKey(
      event,
      viewMotion,
      viewConfig,
      function (focus) { selectView("motion", focus); },
      function (focus) { selectView("config", focus); }
    );
  }

  function flipRows(rows) {
    return rows.map(function (row) { return row.slice().reverse(); });
  }

  function clearRegionOverlay() {
    clearElement(regionOverlay);
    regionHasCells = false;
  }

  function buildRegionOverlay() {
    clearRegionOverlay();
    var namespace = "http://www.w3.org/2000/svg";
    regionWindows.forEach(function (window, index) {
      if (!window.rows) { return; }
      var rows = flipRows(window.rows);
      var group = document.createElementNS(namespace, "g");
      group.setAttribute("class", "region-group r" + index);
      for (var row = 0; row < ROWS; row += 1) {
        for (var col = 0; col < COLS; col += 1) {
          if (!rows[row][col]) { continue; }
          var rect = document.createElementNS(namespace, "rect");
          rect.setAttribute("x", String(col));
          rect.setAttribute("y", String(row));
          rect.setAttribute("width", "1");
          rect.setAttribute("height", "1");
          rect.setAttribute("class", "region r" + index + " on");
          group.appendChild(rect);
          regionHasCells = true;
        }
      }
      if (group.childNodes.length) {
        regionOverlay.appendChild(group);
      }
    });
  }

  function renderRegionLegend() {
    clearElement(regionLegend);
    regionStatus.textContent = maskStale ? "stale mirror (read-only)" : "";
    if (!regionWindows.length) {
      regionError.textContent = "This camera did not report region windows.";
      return;
    }
    regionError.textContent = "";
    regionWindows.forEach(function (window, index) {
      var item = document.createElement("li");
      var swatch = document.createElement("span");
      swatch.className = "swatch region-swatch r" + index;
      swatch.setAttribute("aria-hidden", "true");
      item.appendChild(swatch);
      var parts = [window.name || ("Region" + (index + 1))];
      if (window.sensitive) { parts.push("sensitive " + window.sensitive); }
      if (window.threshold) { parts.push("threshold " + window.threshold); }
      if (window.rows) {
        parts.push(countCells(window.rows) + " cells");
      } else {
        parts.push("region grid unavailable");
      }
      var text = document.createElement("span");
      text.textContent = parts.join(" \u00b7 ");
      item.appendChild(text);
      regionLegend.appendChild(item);
    });
  }

  function loadMotion() {
    if (isDirty() &&
        !window.confirm("Discard unsaved motion mask changes?")) {
      return;
    }
    motionError.textContent = "";
    motionReload.disabled = true;
    beginBusy("Loading motion mask\u2026");
    api("api/motion").then(renderMotion).catch(function (error) {
      motionError.textContent = error.message;
      maskRows = null;
      baseRows = null;
      maskRevision = null;
      maskStale = false;
      applyButton.disabled = true;
      regionWindows = [];
      clearRegionOverlay();
      clearElement(regionLegend);
      regionStatus.textContent = "";
      regionError.textContent = error.message;
      motionStatus.textContent = "";
      mirrorInfo.textContent = "";
      syncOverlays();
    }).then(function () {
      motionReload.disabled = false;
      endBusy();
    });
  }

  function cellAt(event) {
    var bounds = overlay.getBoundingClientRect();
    if (!bounds.width || !bounds.height) { return null; }
    var col = Math.floor((event.clientX - bounds.left) / bounds.width * COLS);
    var row = Math.floor((event.clientY - bounds.top) / bounds.height * ROWS);
    if (col < 0 || col >= COLS || row < 0 || row >= ROWS) { return null; }
    return { row: row, col: col };
  }

  function paintCell(cell, value) {
    if (!cell || !maskRows || maskStale) { return; }
    if (maskRows[cell.row][cell.col] === value) { return; }
    maskRows[cell.row][cell.col] = value;
    cellNodes[cell.row][cell.col].setAttribute("class", cellClass(value));
    updateStatus();
  }

  overlay.addEventListener("pointerdown", function (event) {
    if (event.button !== 0) { return; }
    event.preventDefault();
    dragging = true;
    paintCell(cellAt(event), mode === "paint" ? 1 : 0);
    if (overlay.setPointerCapture) {
      overlay.setPointerCapture(event.pointerId);
    }
  });

  overlay.addEventListener("pointermove", function (event) {
    if (!dragging) { return; }
    event.preventDefault();
    paintCell(cellAt(event), mode === "paint" ? 1 : 0);
  });

  overlay.addEventListener("pointerup", function () { dragging = false; });
  overlay.addEventListener("pointercancel", function () { dragging = false; });

  overlay.addEventListener("contextmenu", function (event) {
    event.preventDefault();
    paintCell(cellAt(event), 0);
  });

  paintButton.addEventListener("click", function () { setMode("paint"); });
  eraseButton.addEventListener("click", function () { setMode("erase"); });

  tabLegacy.addEventListener("click", function () { selectTab("legacy"); });
  tabRegions.addEventListener("click", function () { selectTab("regions"); });
  tabLegacy.addEventListener("keydown", onTabKey);
  tabRegions.addEventListener("keydown", onTabKey);

  motionReload.addEventListener("click", loadMotion);

  clearButton.addEventListener("click", function () {
    if (!maskRows || maskStale) { return; }
    for (var row = 0; row < ROWS; row += 1) {
      for (var col = 0; col < COLS; col += 1) {
        maskRows[row][col] = 0;
      }
    }
    renderOverlay();
  });

  invertButton.addEventListener("click", function () {
    if (!maskRows || maskStale) { return; }
    for (var row = 0; row < ROWS; row += 1) {
      for (var col = 0; col < COLS; col += 1) {
        maskRows[row][col] = maskRows[row][col] ? 0 : 1;
      }
    }
    renderOverlay();
  });

  revertButton.addEventListener("click", function () {
    if (!baseRows || maskStale) { return; }
    maskRows = cloneRows(baseRows);
    renderOverlay();
  });

  applyButton.addEventListener("click", function () {
    if (!maskRows || !maskRevision || maskStale) { return; }
    if (!window.confirm("Apply this motion mask to the camera and verify it?")) {
      return;
    }
    applyButton.disabled = true;
    motionError.textContent = "";
    beginBusy("Applying mask and verifying\u2026");
    var justApplied = false;
    api("api/motion", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        rows: maskRows,
        revision: maskRevision,
        confirm: true
      })
    }).then(function (result) {
      if (result.motion) {
        renderMotion(result);
      }
      justApplied = true;
    }).catch(function (error) {
      if (error.status === 409 && error.body && error.body.motion) {
        renderMotion(error.body);
        motionError.textContent =
          "Camera mask changed; reloaded the current mask. Review and apply again.";
        return;
      }
      var message = error.message;
      if (error.body && error.body.actual) {
        message += " (expected " + JSON.stringify(error.body.expected) +
          ", got " + JSON.stringify(error.body.actual) + ")";
      }
      motionError.textContent = message;
    }).then(function () {
      endBusy();
      updateStatus();
      if (justApplied) {
        motionStatus.textContent = "Applied and verified.";
      }
    });
  });

  function selectView(name, focus) {
    var motion = name === "motion";
    viewMotion.setAttribute("aria-selected", String(motion));
    viewConfig.setAttribute("aria-selected", String(!motion));
    viewMotion.setAttribute("tabindex", motion ? "0" : "-1");
    viewConfig.setAttribute("tabindex", motion ? "-1" : "0");
    motionView.hidden = !motion;
    configView.hidden = motion;
    if (focus) {
      (motion ? viewMotion : viewConfig).focus();
    }
    if (motion) {
      syncOverlays();
    } else if (!configLoaded) {
      loadConfigSections();
    }
  }

  function configSectionInfo(name) {
    for (var index = 0; index < configSections.length; index += 1) {
      if (configSections[index].name === name) {
        return configSections[index];
      }
    }
    return null;
  }

  function loadConfigSections() {
    configStatus.textContent = "Loading configuration sections...";
    configError.textContent = "";
    beginBusy("Loading configuration\u2026");
    api("api/config").then(function (data) {
      configSections = data.sections || [];
      configLoaded = true;
      clearElement(configSectionsEl);
      configSections.forEach(function (section) {
        var button = document.createElement("button");
        button.type = "button";
        button.className = "config-section";
        button.textContent = section.title || section.name;
        button.setAttribute("data-section", section.name);
        if (section.dangerous) {
          button.classList.add("dangerous");
        }
        button.addEventListener("click", function () {
          selectConfigSection(section.name);
        });
        configSectionsEl.appendChild(button);
      });
      var preferred = null;
      for (var index = 0; index < configSections.length; index += 1) {
        if (configSections[index].name === "Network") {
          preferred = "Network";
          break;
        }
      }
      if (!preferred && configSections.length) {
        preferred = configSections[0].name;
      }
      if (preferred) {
        selectConfigSection(preferred);
      } else {
        configStatus.textContent = "No configuration sections available.";
      }
    }).catch(function (error) {
      configStatus.textContent = "";
      configError.textContent = error.message;
    }).then(function () {
      endBusy();
    });
  }

  function markActiveSection(name) {
    var buttons = configSectionsEl.querySelectorAll(".config-section");
    for (var index = 0; index < buttons.length; index += 1) {
      var active = buttons[index].getAttribute("data-section") === name;
      buttons[index].classList.toggle("active", active);
      if (active) {
        buttons[index].setAttribute("aria-current", "true");
      } else {
        buttons[index].removeAttribute("aria-current");
      }
    }
  }

  function selectConfigSection(name) {
    if (configSection && configSection.name !== name &&
        Object.keys(collectConfigChanges()).length &&
        !window.confirm("Discard unsaved changes?")) {
      return;
    }
    configRequestId += 1;
    var requestId = configRequestId;
    configStatus.textContent = "Loading " + name + "...";
    configError.textContent = "";
    markActiveSection(name);
    beginBusy("Loading " + name + "\u2026");
    api("api/config?name=" + encodeURIComponent(name)).then(function (data) {
      if (requestId !== configRequestId) { return; }
      renderConfig(data.section, data.mirror);
    }).catch(function (error) {
      if (requestId !== configRequestId) { return; }
      configStatus.textContent = "";
      configError.textContent = error.message;
      if (configSection) { markActiveSection(configSection.name); }
    }).then(function () {
      endBusy();
    });
  }

  function formatMirror(meta) {
    if (!meta) { return ""; }
    var parts = [];
    if (meta.path) { parts.push("Mirror: " + meta.path); }
    if (meta.updated) { parts.push("updated " + meta.updated); }
    if (meta.last_apply) { parts.push("last apply " + meta.last_apply); }
    if (meta.stale) { parts.push("STALE"); }
    return parts.join(" \u00b7 ");
  }

  function rawConfigValues(section) {
    if (!section) { return {}; }
    if (section.raw_values) { return section.raw_values; }
    if (section.name === "StorageSchedule") { return {}; }
    return section.values || {};
  }

  function createConfigInput(field) {
    var input;
    if (field.type === "boolean" || field.type === "select") {
      input = document.createElement("select");
      var choices = field.type === "boolean"
        ? ["true", "false"]
        : (field.choices || []);
      choices.forEach(function (choice) {
        var option = document.createElement("option");
        option.value = choice;
        option.textContent = choice;
        input.appendChild(option);
      });
      var selected = field.type === "boolean"
        ? normalizeBoolean(field.value)
        : field.value;
      if (field.type === "select" && selected &&
          choices.indexOf(selected) === -1) {
        var extra = document.createElement("option");
        extra.value = selected;
        extra.textContent = selected;
        input.appendChild(extra);
      }
      input.value = selected || (choices.length ? choices[0] : "");
      input.addEventListener("change", updateConfigDirty);
    } else {
      input = document.createElement("input");
      if (field.type === "number") {
        input.type = "number";
        if (field.min !== null && field.min !== undefined) {
          input.min = String(field.min);
        }
        if (field.max !== null && field.max !== undefined) {
          input.max = String(field.max);
        }
        if (field.step !== null && field.step !== undefined) {
          input.step = String(field.step);
        }
      } else if (field.type === "password") {
        input.type = "password";
        input.autocomplete = "new-password";
      } else {
        input.type = "text";
      }
      if (field.secret) {
        input.value = "";
        input.placeholder = field.has_value
          ? "unchanged (current value set)"
          : "not set";
      } else {
        input.value = field.value === null || field.value === undefined
          ? "" : String(field.value);
      }
      input.addEventListener("input", updateConfigDirty);
      input.addEventListener("change", updateConfigDirty);
    }
    input.setAttribute("data-key", field.key);
    input.setAttribute("data-initial", input.value);
    if (field.controlled_by) {
      input.setAttribute("data-controller", field.controlled_by);
      input.title = "Disabled while DHCP is enabled.";
    }
    input.disabled = configStale || Boolean(field.disabled);
    return input;
  }

  function applyFieldDependencies() {
    configFields.forEach(function (field) {
      if (!field.controlled_by) { return; }
      var input = configInputs[field.key];
      var controller = configInputs[field.controlled_by];
      if (!input || !controller) { return; }
      var dhcpOn = String(controller.value).toLowerCase() === "true";
      input.disabled = configStale || dhcpOn;
    });
  }

  function renderConfig(section, mirror) {
    configSection = section;
    configFields = section.fields || [];
    configInputs = {};
    configRevision = section.revision;
    configStale = Boolean(
      section.stale || (mirror && mirror.stale)
    );
    configTitle.textContent = section.title || section.name || "Configuration";
    configWarning.hidden = !section.warning;
    configWarning.textContent = section.warning || "";
    configStatus.textContent = configStale ? "stale mirror (read-only)" : "";
    configMeta.textContent = formatMirror(mirror);
    configRaw.textContent = JSON.stringify(
      rawConfigValues(section), null, 2
    );
    clearElement(configForm);
    var groups = {};
    var groupOrder = [];
    configFields.forEach(function (field) {
      var group = field.group || "Settings";
      if (!groups[group]) {
        groups[group] = [];
        groupOrder.push(group);
      }
      groups[group].push(field);
    });
    groupOrder.forEach(function (group) {
      var fieldset = document.createElement("fieldset");
      var legend = document.createElement("legend");
      legend.textContent = group;
      fieldset.appendChild(legend);
      groups[group].forEach(function (field) {
        var label = document.createElement("label");
        label.className = "config-field";
        var name = document.createElement("span");
        name.textContent = field.label || field.key;
        label.appendChild(name);
        var input = createConfigInput(field);
        configInputs[field.key] = input;
        label.appendChild(input);
        if (field.help) {
          var help = document.createElement("small");
          help.className = "muted";
          help.textContent = field.help;
          label.appendChild(help);
        }
        fieldset.appendChild(label);
      });
      configForm.appendChild(fieldset);
    });
    if (!configFields.length) {
      var note = document.createElement("p");
      note.className = "muted";
      note.textContent = "This section is read-only. Use the raw configuration below.";
      configForm.appendChild(note);
    }
    applyFieldDependencies();
    updateConfigDirty();
  }

  function collectConfigChanges() {
    var changes = {};
    configFields.forEach(function (field) {
      var input = configInputs[field.key];
      if (!input) { return; }
      if (input.disabled) { return; }
      var value = input.value;
      if (field.secret) {
        if (value) { changes[field.key] = value; }
        return;
      }
      var original = input.getAttribute("data-initial");
      if (original === null) { original = ""; }
      if (String(value) !== original) {
        changes[field.key] = value;
      }
    });
    return changes;
  }

  function updateConfigDirty() {
    if (!configSection) {
      configApply.disabled = true;
      configDirty.textContent = "";
      return;
    }
    var changes = collectConfigChanges();
    var count = Object.keys(changes).length;
    var info = configSectionInfo(configSection.name);
    var writable = info ? info.writable : !configSection.stale;
    if (configStale) {
      configDirty.textContent = "stale mirror (read-only)";
    } else if (count) {
      configDirty.textContent = count + " unsaved change" +
        (count === 1 ? "" : "s");
    } else {
      configDirty.textContent = "";
    }
    configApply.disabled = configStale || !writable || !count;
  }

  viewMotion.addEventListener("click", function () { selectView("motion"); });
  viewConfig.addEventListener("click", function () { selectView("config"); });
  viewMotion.addEventListener("keydown", onViewKey);
  viewConfig.addEventListener("keydown", onViewKey);
  configReload.addEventListener("click", function () {
    if (!configSection) { return; }
    if (Object.keys(collectConfigChanges()).length &&
        !window.confirm("Discard unsaved changes?")) {
      return;
    }
    selectConfigSection(configSection.name);
  });

  configForm.addEventListener("change", function () {
    applyFieldDependencies();
    updateConfigDirty();
  });

  configForm.addEventListener("submit", function (event) {
    event.preventDefault();
    if (!configSection || configStale || configApply.disabled) { return; }
    var changes = collectConfigChanges();
    if (!Object.keys(changes).length) { return; }
    if (!window.confirm(
      "Apply " + Object.keys(changes).length + " change(s) to " +
      (configSection.title || configSection.name) + " and verify them?"
    )) {
      return;
    }
    var confirmText = null;
    var phrase = configSection.confirm_text;
    if (phrase) {
      confirmText = window.prompt(
        "This change can disconnect or disrupt the camera.\n" +
        "Type " + phrase + " to continue."
      );
      if (confirmText !== phrase) {
        configError.textContent = "Confirmation text did not match.";
        return;
      }
    }
    var applySectionName = configSection.name;
    var applyRequestId = configRequestId;
    configApply.disabled = true;
    configError.textContent = "";
    beginBusy("Applying configuration and verifying\u2026");
    api("api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: applySectionName,
        changes: changes,
        revision: configRevision,
        confirm: true,
        confirm_text: confirmText
      })
    }).then(function (result) {
      var current = configRequestId === applyRequestId &&
        configSection && configSection.name === applySectionName;
      if (!current) { return; }
      if (result.section) {
        renderConfig(result.section, result.mirror);
      }
      if (result.disconnected) {
        configStatus.textContent =
          "Write sent, but the camera could not be re-read. If you changed " +
          "the address, restart the console with the new --camera-ip.";
      } else {
        configStatus.textContent = "Applied and verified.";
      }
      if (result.backup) {
        configStatus.textContent += " Backup: " + result.backup;
      }
    }).catch(function (error) {
      var current = configRequestId === applyRequestId &&
        configSection && configSection.name === applySectionName;
      if (!current) { return; }
      if (error.status === 409 && error.body && error.body.section) {
        renderConfig(error.body.section, error.body.mirror);
        configError.textContent =
          "Camera config changed; reloaded the current values. Review and apply again.";
        return;
      }
      var message = error.message;
      if (error.body && error.body.mismatches) {
        message += " " + JSON.stringify(error.body.mismatches);
      }
      if (error.body && error.body.backup) {
        message += " Backup: " + error.body.backup;
      }
      configError.textContent = message;
    }).then(function () {
      endBusy();
      updateConfigDirty();
    });
  });

  loginForm.addEventListener("submit", function (event) {
    event.preventDefault();
    if (loginSubmit.disabled) { return; }
    loginError.textContent = "";
    loginSubmit.disabled = true;
    beginBusy("Signing in\u2026");
    api("api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user: loginUser.value,
        password: loginPassword.value
      })
    }).then(function () {
      showConsole();
    }).catch(function (error) {
      loginError.textContent = error.message;
    }).then(function () {
      loginSubmit.disabled = false;
      endBusy();
    });
  });

  refreshButton.addEventListener("click", refreshSnapshot);

  document.getElementById("logout").addEventListener("click", function () {
    if (hasUnsavedChanges() &&
        !window.confirm("Discard unsaved changes?")) {
      return;
    }
    api("api/logout", { method: "POST" }).then(showLogin).catch(showLogin);
  });

  window.addEventListener("beforeunload", function (event) {
    if (!hasUnsavedChanges()) { return; }
    event.preventDefault();
    event.returnValue = "";
  });

  var viewBox = "0 0 " + COLS + " " + ROWS;
  overlay.setAttribute("viewBox", viewBox);
  regionOverlay.setAttribute("viewBox", viewBox);

  selectTab("legacy");
  selectView("motion");

  api("api/session").then(function (session) {
    if (session.authenticated) {
      showConsole();
    } else {
      showLogin();
    }
  }).catch(function () {
    showLogin();
  });
})();
