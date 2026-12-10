(function () {
  if (globalThis.__cgptMdExportBootstrapped) {
    return;
  }

  if (
    !globalThis.ChatGPTMarkdown ||
    !globalThis.ChatGPTScroll ||
    !globalThis.ChatGPTApi
  ) {
    console.error(
      "[ChatGPT MD Export] Dependencies failed to load. Refresh the page."
    );
    return;
  }

  const { htmlToMarkdown, plainToMarkdown, buildConversationMarkdown, sanitizeFilename } =
    globalThis.ChatGPTMarkdown;
  const { scrollConversationToTop } = globalThis.ChatGPTScroll;
  const { extractConversationFromApi } = globalThis.ChatGPTApi;

  const BUTTON_ID = "cgpt-md-export-fab";
  let exportInFlight = false;

  function extractTurnContent(roleEl, role) {
    const markdownEl = roleEl.querySelector(".markdown");
    if (markdownEl) {
      return htmlToMarkdown(markdownEl.innerHTML);
    }

    const preWrap = roleEl.querySelector(".whitespace-pre-wrap");
    if (preWrap) {
      return plainToMarkdown(preWrap.textContent);
    }

    if (role === "user") {
      const userText = roleEl.querySelector(
        '[class*="whitespace-pre-wrap"], [data-message-content]'
      );
      if (userText) {
        return plainToMarkdown(userText.textContent);
      }
    }

    const text = roleEl.innerText.trim();
    return text ? plainToMarkdown(text) : "";
  }

  function extractConversationFromDom() {
    const turns = document.querySelectorAll('[data-testid^="conversation-turn-"]');
    const messages = [];

    turns.forEach((turn) => {
      const roleEl = turn.querySelector("[data-message-author-role]");
      if (!roleEl) return;

      const role = roleEl.getAttribute("data-message-author-role") || "unknown";
      const content = extractTurnContent(roleEl, role);
      if (!content && role === "unknown") return;

      messages.push({ role, content });
    });

    return messages;
  }

  function conversationTitle() {
    const t = document.title || "";
    const cleaned = t
      .replace(/\s*-\s*ChatGPT\s*$/i, "")
      .replace(/^ChatGPT\s*-\s*/i, "")
      .trim();
    return cleaned || "ChatGPT conversation";
  }

  function conversationId() {
    const parts = window.location.pathname.split("/").filter(Boolean);
    return parts[parts.length - 1] || "conversation";
  }

  function downloadMarkdown(filename, markdown) {
    const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  function setFabBusy(busy, label) {
    const fab = document.getElementById(BUTTON_ID);
    if (!fab) return;
    fab.classList.toggle("cgpt-md-export-fab--busy", busy);
    if (label) fab.textContent = label;
  }

  async function exportToMarkdown() {
    if (exportInFlight) {
      return { ok: false, reason: "busy" };
    }
    exportInFlight = true;
    setFabBusy(true, "Fetching…");

    try {
      let turns = [];
      let title = conversationTitle();
      let source = "backend-api";

      let skippedRedundantVoice = 0;

      try {
        const apiResult = await extractConversationFromApi();
        turns = apiResult.turns;
        title = apiResult.title || title;
        source = "backend-api";
        skippedRedundantVoice = apiResult.skippedRedundantVoice || 0;
      } catch (apiError) {
        console.warn("[ChatGPT MD Export] Backend API failed:", apiError);

        setFabBusy(true, "DOM fallback…");
        const scrollResult = await scrollConversationToTop();
        turns = extractConversationFromDom();
        source = "dom-fallback";

        const proceed = window.confirm(
          `Full backend export failed:\n${apiError?.message || apiError}\n\n` +
            (scrollResult.ok
              ? ""
              : `${scrollResult.message}\n\n`) +
            (turns.length > 0
              ? `Only ${turns.length} visible turn(s) are in the page.\n\n`
              : "No visible turns were found in the page.\n\n") +
            "Continue with this partial DOM export?"
        );
        if (!proceed) return { ok: false, reason: "cancelled" };
      }

      if (turns.length === 0) {
        alert("No conversation messages found.");
        return { ok: false, reason: "empty" };
      }

      const metaSource =
        source === "backend-api"
          ? "ChatGPT backend API (full conversation)"
          : "Visible page DOM (partial)";

      const markdown = buildConversationMarkdown(title, turns, {
        url: window.location.href,
        exportedAt: new Date().toISOString(),
        source: metaSource,
        note:
          skippedRedundantVoice > 0
            ? `Omitted ${skippedRedundantVoice} assistant voice transcript(s) that repeat nearby text responses (substring/filler match).`
            : "",
      });

      const filename = `${sanitizeFilename(title)}_${conversationId()}.md`;
      downloadMarkdown(filename, markdown);
      return { ok: true, turns: turns.length, filename, source };
    } finally {
      exportInFlight = false;
      setFabBusy(false, "Export MD");
    }
  }

  function injectFab() {
    if (document.getElementById(BUTTON_ID)) return;
    if (!document.body) return;

    const btn = document.createElement("button");
    btn.id = BUTTON_ID;
    btn.type = "button";
    btn.className = "cgpt-md-export-fab";
    btn.textContent = "Export MD";
    btn.title = "Download the full conversation as Markdown (via ChatGPT API)";
    btn.addEventListener("click", () => {
      exportToMarkdown()
        .then((result) => {
          if (result?.reason === "busy") {
            alert("Export already in progress. Please wait.");
          }
        })
        .catch((err) => {
          console.error("[ChatGPT MD Export]", err);
          alert("Export failed. See the browser console for details.");
        });
    });

    document.body.appendChild(btn);
  }

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message?.type === "PING") {
      sendResponse({ ok: true });
      return;
    }
    if (message?.type === "EXPORT_MARKDOWN") {
      exportToMarkdown()
        .then(sendResponse)
        .catch((err) => {
          console.error("[ChatGPT MD Export]", err);
          sendResponse({ ok: false, reason: String(err) });
        });
      return true;
    }
  });

  injectFab();
  if (!document.getElementById(BUTTON_ID)) {
    document.addEventListener("DOMContentLoaded", injectFab, { once: true });
  }

  let fabScheduled = false;
  const fabObserverRoot = document.body || document.documentElement;
  const observer = new MutationObserver(() => {
    if (fabScheduled) return;
    fabScheduled = true;
    requestAnimationFrame(() => {
      fabScheduled = false;
      if (!document.getElementById(BUTTON_ID)) injectFab();
    });
  });
  observer.observe(fabObserverRoot, { childList: true });

  globalThis.__cgptMdExportBootstrapped = true;
})();
