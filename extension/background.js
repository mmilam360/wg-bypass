/* WG Bypass v2 — Background Script */

(function () {
  "use strict";

  const NATIVE_HOST = "wg_bypass";
  const TIMEOUT_MS = 10000;

  let port = null;
  let pendingResolve = null;
  let pendingReject = null;

  function connectNative() {
    try {
      port = browser.runtime.connectNative(NATIVE_HOST);

      port.onMessage.addListener((msg) => {
        if (pendingResolve) {
          const resolve = pendingResolve;
          pendingResolve = null;
          pendingReject = null;
          resolve(msg);
        }
      });

      port.onDisconnect.addListener((p) => {
        const error = p.error ? p.error.message : "Disconnected from companion";
        if (pendingReject) {
          const reject = pendingReject;
          pendingResolve = null;
          pendingReject = null;
          reject(new Error(error));
        }
        port = null;
      });
    } catch (e) {
      port = null;
      throw e;
    }
  }

  function sendToCompanion(message) {
    return new Promise((resolve, reject) => {
      try {
        if (!port) {
          connectNative();
        }

        pendingResolve = resolve;
        pendingReject = reject;

        const timer = setTimeout(() => {
          if (pendingReject) {
            pendingResolve = null;
            pendingReject = null;
            reject(new Error("Companion response timed out after 10 seconds"));
            if (port) {
              try { port.disconnect(); } catch (e) { /* ignore */ }
              port = null;
            }
          }
        }, TIMEOUT_MS);

        const origResolve = resolve;
        pendingResolve = (msg) => {
          clearTimeout(timer);
          origResolve(msg);
        };

        const origReject = reject;
        pendingReject = (err) => {
          clearTimeout(timer);
          origReject(err);
        };

        port.postMessage(message);
      } catch (e) {
        pendingResolve = null;
        pendingReject = null;
        port = null;
        reject(new Error("Failed to connect to companion: " + e.message));
      }
    });
  }

  // Listen for messages from popup
  browser.runtime.onMessage.addListener((message, sender) => {
    if (message.action === "applyBypass") {
      return handleApplyBypass(message.domains);
    }
    if (message.action === "ping") {
      return handlePing();
    }
    if (message.action === "get_config") {
      return handleGetConfig();
    }
    return Promise.resolve({ error: "Unknown action" });
  });

  async function handleApplyBypass(domains) {
    try {
      const result = await browser.storage.local.get("settings");
      const settings = result.settings || {};

      const request = {
        action: "update_bypass",
        domains: domains,
        config_path: settings.configPath || "",
        tunnel_name: settings.tunnelName || "",
      };

      const response = await sendToCompanion(request);
      return response;
    } catch (e) {
      return { success: false, error: e.message };
    }
  }

  async function handleGetConfig() {
    try {
      const response = await sendToCompanion({ action: "get_config" });
      return response;
    } catch (e) {
      return { success: false, error: e.message };
    }
  }

  async function handlePing() {
    try {
      const response = await sendToCompanion({ action: "ping" });
      return response;
    } catch (e) {
      return { success: false, pong: false, error: e.message };
    }
  }
})();
