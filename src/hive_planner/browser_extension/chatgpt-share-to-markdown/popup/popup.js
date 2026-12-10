const exportBtn = document.getElementById("export");
const statusEl = document.getElementById("status");

function setStatus(text, kind) {
  statusEl.textContent = text;
  statusEl.className = "status" + (kind ? ` ${kind}` : "");
}

async function activeChatTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) throw new Error("No active tab.");
  const url = tab.url || "";
  const supported =
    /^https:\/\/(chatgpt\.com|chat\.openai\.com)\/(?:g\/[^/]+\/)?(share|c)\//.test(
      url
    );
  if (!supported) {
    throw new Error("Open a ChatGPT share or conversation page first.");
  }
  return tab;
}

async function pingContentScript(tabId) {
  return chrome.tabs.sendMessage(tabId, { type: "PING" });
}

async function ensureContentScripts(tabId) {
  try {
    await pingContentScript(tabId);
    return;
  } catch (_err) {
    if (!chrome.scripting?.executeScript) {
      throw new Error(
        "Content script is not loaded. Refresh the ChatGPT tab and try again."
      );
    }
    await chrome.scripting.executeScript({
      target: { tabId },
      files: [
        "content/markdown.js",
        "content/scroll.js",
        "content/api.js",
        "content/content.js",
      ],
    });
    await chrome.scripting.insertCSS({
      target: { tabId },
      files: ["content/styles.css"],
    });

    let lastError;
    for (let attempt = 0; attempt < 8; attempt++) {
      try {
        await pingContentScript(tabId);
        return;
      } catch (err) {
        lastError = err;
        await new Promise((resolve) => setTimeout(resolve, 75));
      }
    }
    throw lastError || new Error("Content script did not start.");
  }
}

exportBtn.addEventListener("click", async () => {
  exportBtn.disabled = true;
  setStatus("Exporting…");

  try {
    const tab = await activeChatTab();
    await ensureContentScripts(tab.id);
    const result = await chrome.tabs.sendMessage(tab.id, {
      type: "EXPORT_MARKDOWN",
    });

    if (!result?.ok) {
      if (result?.reason === "cancelled") {
        setStatus("Cancelled.", "error");
        return;
      }
      if (result?.reason === "busy") {
        setStatus("Export already in progress…", "error");
        return;
      }
      if (result?.reason && result.reason !== "empty") {
        setStatus(`Export failed: ${result.reason}`, "error");
        return;
      }
      setStatus("Nothing exported.", "error");
      return;
    }

    const via =
      result.source === "backend-api" ? "full API export" : "partial DOM fallback";
    setStatus(`Saved ${result.filename} (${result.turns} messages, ${via}).`, "ok");
  } catch (err) {
    const msg = err?.message || String(err);
    if (/Receiving end does not exist|Could not establish connection/i.test(msg)) {
      setStatus("Refresh the ChatGPT tab, then try again.", "error");
      return;
    }
    setStatus(msg, "error");
  } finally {
    exportBtn.disabled = false;
  }
});
