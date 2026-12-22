(function () {
  const accountButton = document.getElementById("account-menu-button");
  const accountPopover = document.getElementById("account-menu-popover");
  const settingsButton = document.getElementById("open-settings");
  const settingsModal = document.getElementById("settings-modal");
  const userId = accountButton?.closest("[data-user-id]")?.dataset.userId || "";
  const prefix = "signtalk:settings:";
  const defaults = { speech: false, sentence: false, halo: true };

  function readSetting(key, fallback) {
    try {
      const value = localStorage.getItem(prefix + userId + ":" + key);
      return value === null ? fallback : value === "true";
    } catch (error) {
      return fallback;
    }
  }

  function writeSetting(key, value) {
    try {
      localStorage.setItem(prefix + userId + ":" + key, String(value));
    } catch (error) {}
  }

  function setSettingsOpen(open) {
    if (!settingsModal) return;
    settingsModal.hidden = !open;
    document.body.classList.toggle("settings-open", open);
  }

  accountButton?.addEventListener("click", (event) => {
    event.stopPropagation();
    if (!accountPopover) return;
    const open = accountPopover.hidden;
    accountPopover.hidden = !open;
    accountButton.setAttribute("aria-expanded", String(open));
  });

  settingsButton?.addEventListener("click", () => {
    if (accountPopover) accountPopover.hidden = true;
    accountButton?.setAttribute("aria-expanded", "false");
    setSettingsOpen(true);
  });

  document.querySelectorAll("[data-close-settings]").forEach((element) => {
    element.addEventListener("click", () => setSettingsOpen(false));
  });

  document.addEventListener("click", (event) => {
    if (!accountPopover?.hidden && !event.target.closest(".account-menu")) {
      accountPopover.hidden = true;
      accountButton?.setAttribute("aria-expanded", "false");
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setSettingsOpen(false);
  });

  const settings = {
    speech: document.getElementById("setting-speech"),
    sentence: document.getElementById("setting-sentence"),
    halo: document.getElementById("setting-halo"),
  };

  Object.entries(settings).forEach(([key, input]) => {
    if (!input) return;
    input.checked = readSetting(key, defaults[key]);
    input.addEventListener("change", () => {
      writeSetting(key, input.checked);
      window.dispatchEvent(new CustomEvent("signtalk-settings-change", {
        detail: { key, value: input.checked },
      }));
    });
  });
})();
