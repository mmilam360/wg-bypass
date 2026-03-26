/* WG Bypass - Popup Script */

(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const domainList = $("#domain-list");
  const currentDomainEl = $("#current-domain");
  const bypassBtn = $("#bypass-btn");
  const applyBtn = $("#apply-btn");
  const statusEl = $("#status");
  const settingsBtn = $("#settings-btn");
  const backBtn = $("#back-btn");
  const mainView = $("#main-view");
  const settingsView = $("#settings-view");
  const saveSettingsBtn = $("#save-settings-btn");
  const settingsStatus = $("#settings-status");
  const importBtn = $("#import-btn");
  const exportBtn = $("#export-btn");
  const importFile = $("#import-file");

  let currentDomain = null;
  let bypassedDomains = [];

  // --- Init ---

  async function init() {
    await loadDomains();
    await loadCurrentTab();
    renderDomainList();
    updateBypassButton();
    await loadSettings();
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
    currentDomainEl.textContent = "—";
    bypassBtn.disabled = true;
  }

  // --- Bypass Button ---

  function updateBypassButton() {
    if (!currentDomain) {
      bypassBtn.disabled = true;
      bypassBtn.textContent = "Bypass This Site";
      bypassBtn.classList.remove("remove-mode");
      return;
    }

    const isBypassed = bypassedDomains.includes(currentDomain);
    if (isBypassed) {
      bypassBtn.textContent = "Remove Bypass";
      bypassBtn.classList.add("remove-mode");
    } else {
      bypassBtn.textContent = "Bypass This Site";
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
    domainList.innerHTML = "";

    if (bypassedDomains.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No domains bypassed yet.";
      domainList.appendChild(empty);
      return;
    }

    for (const domain of bypassedDomains) {
      const item = document.createElement("div");
      item.className = "domain-item";

      const name = document.createElement("span");
      name.className = "name";
      name.textContent = domain;

      const removeBtn = document.createElement("button");
      removeBtn.className = "remove-btn";
      removeBtn.textContent = "\u00d7";
      removeBtn.title = "Remove " + domain;
      removeBtn.addEventListener("click", async () => {
        bypassedDomains = bypassedDomains.filter((d) => d !== domain);
        await saveDomains();
        renderDomainList();
        updateBypassButton();
        showStatus("Removed " + domain, "info");
      });

      item.appendChild(name);
      item.appendChild(removeBtn);
      domainList.appendChild(item);
    }
  }

  // --- Apply Changes ---

  applyBtn.addEventListener("click", async () => {
    if (bypassedDomains.length === 0) {
      showStatus("No domains to bypass.", "info");
      return;
    }

    showStatus("Applying changes...", "info");
    applyBtn.disabled = true;

    try {
      const response = await browser.runtime.sendMessage({
        action: "applyBypass",
        domains: bypassedDomains,
      });

      if (response && response.success) {
        showStatus("Changes applied successfully!", "success");
      } else {
        const msg = (response && response.error) || "Unknown error";
        showStatus("Error: " + msg, "error");
      }
    } catch (e) {
      showStatus("Companion not found. Is it installed?", "error");
    } finally {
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

      // Merge without duplicates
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
    mainView.classList.add("hidden");
    settingsView.classList.remove("hidden");
  });

  backBtn.addEventListener("click", () => {
    settingsView.classList.add("hidden");
    mainView.classList.remove("hidden");
  });

  async function loadSettings() {
    try {
      const result = await browser.storage.local.get("settings");
      const settings = result.settings || {};
      $("#config-path").value = settings.configPath || "";
      $("#tunnel-name").value = settings.tunnelName || "";
      $("#refresh-interval").value = settings.refreshInterval || "";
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

  // --- Status ---

  function showStatus(msg, type) {
    statusEl.textContent = msg;
    statusEl.className = "status " + type;
    setTimeout(() => {
      statusEl.textContent = "";
      statusEl.className = "status";
    }, 5000);
  }

  function showSettingsStatus(msg, type) {
    settingsStatus.textContent = msg;
    settingsStatus.className = "status " + type;
    setTimeout(() => {
      settingsStatus.textContent = "";
      settingsStatus.className = "status";
    }, 3000);
  }

  // --- Start ---
  init();
})();
