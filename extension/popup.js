/* WG Bypass v2 — Popup Script */

(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const domainListEl = $("#domain-list");
  const currentDomainEl = $("#current-domain");
  const bypassBtn = $("#bypass-btn");
  const bypassBtnLabel = bypassBtn.querySelector(".bypass-btn-label");
  const applyBtn = $("#apply-btn");
  const statusEl = $("#status");
  const statusDot = $("#status-dot");
  const settingsBtn = $("#settings-btn");
  const backBtn = $("#back-btn");
  const settingsView = $("#settings-view");
  const saveSettingsBtn = $("#save-settings-btn");
  const settingsStatus = $("#settings-status");
  const importBtn = $("#import-btn");
  const exportBtn = $("#export-btn");
  const importFile = $("#import-file");
  const domainCountEl = $("#domain-count");

  const tunnelStatusEl = $("#tunnel-status");
  const tunnelNameDisplay = $("#tunnel-name-display");

  let currentDomain = null;
  let bypassedDomains = [];

  // --- Init ---

  async function init() {
    // Hide settings fields by default
    settingsView.classList.remove("open");

    await loadDomains();
    await loadCurrentTab();
    renderDomainList();
    updateBypassButton();
    await loadSettings();
    checkCompanionStatus();
    await fetchAutoConfig();
  }

  // --- Companion Status ---

  function checkCompanionStatus() {
    // Try a ping to the companion
    browser.runtime.sendMessage({ action: "ping" }).then((response) => {
      if (response && response.pong) {
        statusDot.classList.remove("disconnected");
        statusDot.classList.add("connected");
        statusDot.title = "Companion connected";
      }
    }).catch(() => {
      // Stay disconnected
    });
  }

  // --- Auto Config ---

  async function fetchAutoConfig() {
    try {
      const response = await browser.runtime.sendMessage({ action: "get_config" });
      if (response && response.success) {
        // Show tunnel name in UI
        const tunnel = response.tunnel_name || "Unknown";
        tunnelNameDisplay.textContent = "Tunnel: " + tunnel;
        tunnelStatusEl.classList.add("active");

        // Auto-populate settings fields with config values
        if (response.wireguard_config) {
          $("#config-path").value = response.wireguard_config;
        }
        if (response.tunnel_name) {
          $("#tunnel-name").value = response.tunnel_name;
        }
        if (response.refresh_interval_hours) {
          $("#refresh-interval").value = String(response.refresh_interval_hours);
        }

        // Save to local storage so settings persist
        const settings = {
          configPath: response.wireguard_config || "",
          tunnelName: response.tunnel_name || "",
          refreshInterval: response.refresh_interval_hours || 6,
        };
        await browser.storage.local.set({ settings });
      } else {
        tunnelNameDisplay.textContent = "Companion not installed";
        tunnelStatusEl.classList.add("error");
      }
    } catch (e) {
      tunnelNameDisplay.textContent = "Companion not installed";
      tunnelStatusEl.classList.add("error");
    }
  }

  // --- Storage ---

  async function loadDomains() {
    try {
      const result = await browser.storage.local.get("bypassedDomains");
      bypassedDomains = result.bypassedDomains || [];
    } catch (e) {
      bypassedDomains = [];
    }
  }

  async function saveDomains() {
    await browser.storage.local.set({ bypassedDomains });
  }

  // --- Current Tab ---

  async function loadCurrentTab() {
    try {
      const tabs = await browser.tabs.query({ active: true, currentWindow: true });
      if (tabs.length > 0 && tabs[0].url) {
        const domain = DomainUtils.extractRootDomain(tabs[0].url);
        if (domain && DomainUtils.validateDomain(domain)) {
          currentDomain = domain;
          currentDomainEl.textContent = domain;
          bypassBtn.disabled = false;
          return;
        }
      }
    } catch (e) {
      // fall through
    }
    currentDomainEl.textContent = "\u2014";
    bypassBtn.disabled = true;
  }

  // --- Bypass Button ---

  function updateBypassButton() {
    if (!currentDomain) {
      bypassBtn.disabled = true;
      bypassBtnLabel.textContent = "Bypass This Site";
      bypassBtn.classList.remove("remove-mode");
      return;
    }

    const isBypassed = bypassedDomains.includes(currentDomain);
    if (isBypassed) {
      bypassBtnLabel.textContent = "Remove Bypass";
      bypassBtn.classList.add("remove-mode");
    } else {
      bypassBtnLabel.textContent = "Bypass This Site";
      bypassBtn.classList.remove("remove-mode");
    }
    bypassBtn.disabled = false;
  }

  bypassBtn.addEventListener("click", async () => {
    if (!currentDomain) return;

    const idx = bypassedDomains.indexOf(currentDomain);
    if (idx > -1) {
      bypassedDomains.splice(idx, 1);
    } else {
      bypassedDomains.push(currentDomain);
    }

    bypassedDomains = DomainUtils.sortDomains(bypassedDomains);
    await saveDomains();
    renderDomainList();
    updateBypassButton();
    showStatus("Domain list updated. Click Apply Changes to activate.", "info");
  });

  // --- Domain List ---

  function renderDomainList() {
    domainListEl.innerHTML = "";
    domainCountEl.textContent = bypassedDomains.length;

    if (bypassedDomains.length === 0) {
      domainListEl.innerHTML = `
        <div class="empty-state">
          <svg viewBox="0 0 24 24" width="20" height="20" class="empty-icon"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>
          <span>No bypassed sites yet</span>
          <span class="empty-hint">Click "Bypass This Site" on any page to exclude it from VPN routing.</span>
        </div>`;
      return;
    }

    for (const domain of bypassedDomains) {
      const item = document.createElement("div");
      item.className = "domain-item";

      const name = document.createElement("span");
      name.className = "domain-name";
      name.textContent = domain;

      const removeBtn = document.createElement("button");
      removeBtn.className = "domain-remove";
      removeBtn.textContent = "\u00d7";
      removeBtn.title = "Remove " + domain;
      removeBtn.setAttribute("aria-label", "Remove " + domain);
      removeBtn.addEventListener("click", async () => {
        bypassedDomains = bypassedDomains.filter((d) => d !== domain);
        await saveDomains();
        renderDomainList();
        updateBypassButton();
        showStatus("Removed " + domain, "info");
      });

      item.appendChild(name);
      item.appendChild(removeBtn);
      domainListEl.appendChild(item);
    }
  }

  // --- Apply Changes ---

  applyBtn.addEventListener("click", async () => {
    if (bypassedDomains.length === 0) {
      showStatus("No domains to bypass.", "info");
      return;
    }

    showStatus("Applying changes\u2026", "info");
    applyBtn.classList.add("loading");
    applyBtn.disabled = true;

    try {
      const response = await browser.runtime.sendMessage({
        action: "applyBypass",
        domains: bypassedDomains,
      });

      if (response && response.success) {
        showStatus("Changes applied successfully!", "success");
        statusDot.classList.remove("disconnected");
        statusDot.classList.add("connected");
      } else {
        const msg = (response && response.error) || "Unknown error";
        showStatus("Error: " + msg, "error");
      }
    } catch (e) {
      showStatus("Companion not found. Is it installed?", "error");
      statusDot.classList.remove("connected");
      statusDot.classList.add("disconnected");
    } finally {
      applyBtn.classList.remove("loading");
      applyBtn.disabled = false;
    }
  });

  // --- Import / Export ---

  exportBtn.addEventListener("click", () => {
    const data = JSON.stringify({ bypassedDomains }, null, 2);
    const blob = new Blob([data], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "wg-bypass-domains.json";
    a.click();
    URL.revokeObjectURL(url);
    showStatus("Exported " + bypassedDomains.length + " domains.", "success");
  });

  importBtn.addEventListener("click", () => {
    importFile.click();
  });

  importFile.addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    try {
      const text = await file.text();
      const data = JSON.parse(text);

      let domains = [];
      if (Array.isArray(data)) {
        domains = data;
      } else if (data.bypassedDomains && Array.isArray(data.bypassedDomains)) {
        domains = data.bypassedDomains;
      } else {
        showStatus("Invalid import file format.", "error");
        return;
      }

      const valid = domains.filter((d) => DomainUtils.validateDomain(d));
      if (valid.length === 0) {
        showStatus("No valid domains found in file.", "error");
        return;
      }

      const merged = new Set([...bypassedDomains, ...valid]);
      bypassedDomains = DomainUtils.sortDomains([...merged]);
      await saveDomains();
      renderDomainList();
      updateBypassButton();
      showStatus("Imported " + valid.length + " domains.", "success");
    } catch (err) {
      showStatus("Failed to read import file.", "error");
    }

    importFile.value = "";
  });

  // --- Settings ---

  settingsBtn.addEventListener("click", () => {
    settingsView.classList.add("open");
  });

  backBtn.addEventListener("click", () => {
    settingsView.classList.remove("open");
  });

  async function loadSettings() {
    try {
      const result = await browser.storage.local.get("settings");
      const settings = result.settings || {};
      $("#config-path").value = settings.configPath || "";
      $("#tunnel-name").value = settings.tunnelName || "";
      $("#refresh-interval").value = String(settings.refreshInterval || 6);
    } catch (e) {
      // defaults
    }
  }

  saveSettingsBtn.addEventListener("click", async () => {
    const settings = {
      configPath: $("#config-path").value.trim(),
      tunnelName: $("#tunnel-name").value.trim(),
      refreshInterval: parseInt($("#refresh-interval").value, 10) || 6,
    };

    await browser.storage.local.set({ settings });
    showSettingsStatus("Settings saved.", "success");
  });

  // --- Status / Toast ---

  let statusTimer = null;
  function showStatus(msg, type) {
    clearTimeout(statusTimer);
    statusEl.textContent = msg;
    statusEl.className = "toast visible " + type;
    statusTimer = setTimeout(() => {
      statusEl.classList.remove("visible");
    }, 4000);
  }

  let settingsTimer = null;
  function showSettingsStatus(msg, type) {
    clearTimeout(settingsTimer);
    settingsStatus.textContent = msg;
    settingsStatus.className = "toast visible " + type;
    settingsTimer = setTimeout(() => {
      settingsStatus.classList.remove("visible");
    }, 3000);
  }

  // --- Start ---
  init();
})();
