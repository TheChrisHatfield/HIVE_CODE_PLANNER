/**
 * Fetch full conversations from ChatGPT backend APIs (not DOM — avoids truncation).
 */
(function () {
  function getConversationTargetFromLocation() {
    const pathMatch = location.pathname.match(
      /^\/(?:g\/[^/]+\/)?(c|share)\/([^/?#]+)\/?$/i
    );
    if (!pathMatch) return null;
    return {
      type: pathMatch[1].toLowerCase(),
      id: decodeURIComponent(pathMatch[2]),
    };
  }

  async function getAccessToken() {
    try {
      const bootstrap = document.getElementById("client-bootstrap");
      if (bootstrap?.textContent) {
        const data = JSON.parse(bootstrap.textContent);
        const token = data?.session?.accessToken || data?.session?.access_token;
        if (token) return token;
      }
    } catch (_e) {
      /* ignore */
    }

    try {
      const response = await fetch(`${location.origin}/api/auth/session`, {
        method: "GET",
        credentials: "include",
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (!response.ok) return "";
      const session = await response.json();
      return session?.accessToken || session?.access_token || "";
    } catch (_e) {
      return "";
    }
  }

  function conversationEndpoints(conversationId) {
    const encodedId = encodeURIComponent(conversationId);
    const origin = location.origin;
    return [
      `${origin}/backend-api/conversation/${encodedId}`,
      `${origin}/backend-api/conversation/${encodedId}?rendering_mode=messages`,
      `${origin}/backend-api/conversation/${encodedId}?include_messages=true`,
    ];
  }

  async function fetchJson(url, headers) {
    const response = await fetch(url, {
      method: "GET",
      credentials: "include",
      cache: "no-store",
      headers: { Accept: "application/json", ...headers },
    });
    if (!response.ok) {
      throw new Error(`${response.status} ${response.statusText}`);
    }
    return response.json();
  }

  async function fetchSharedConversationPayload(shareId) {
    const endpoint = `${location.origin}/backend-api/share/${encodeURIComponent(shareId)}`;
    return fetchJsonWithPageFallback(endpoint);
  }

  async function fetchConversationPayload(conversationId) {
    const token = await getAccessToken();
    const headers = token ? { Authorization: `Bearer ${token}` } : {};
    const failures = [];

    for (const endpoint of conversationEndpoints(conversationId)) {
      try {
        return await fetchJsonWithPageFallback(endpoint, headers);
      } catch (err) {
        failures.push(`${endpoint}: ${err?.message || err}`);
      }
    }

    throw new Error(
      failures.join("; ") || "Could not load conversation from backend."
    );
  }

  async function fetchConversationPayloadForPage(target) {
    if (target.type === "share") {
      return fetchSharedConversationPayload(target.id);
    }
    return fetchConversationPayload(target.id);
  }

  function orderedConversationNodes(payload) {
    const mapping = payload?.mapping || payload?.conversation?.mapping;
    if (!mapping || typeof mapping !== "object") return [];

    const currentNode =
      payload?.current_node || payload?.conversation?.current_node;
    if (currentNode && mapping[currentNode]) {
      const reversed = [];
      const seen = new Set();
      let cursor = currentNode;
      while (cursor && mapping[cursor] && !seen.has(cursor)) {
        seen.add(cursor);
        reversed.push(mapping[cursor]);
        cursor = mapping[cursor].parent;
      }
      return reversed.reverse();
    }

    return Object.values(mapping).sort((a, b) => {
      const at = a?.message?.create_time || 0;
      const bt = b?.message?.create_time || 0;
      return at - bt;
    });
  }

  function isVisibleApiMessage(message) {
    if (!message || typeof message !== "object") return false;

    const role = String(message.author?.role || "").toLowerCase();
    if (role !== "user" && role !== "assistant") return false;

    const metadata = message.metadata || {};
    if (
      metadata.is_visually_hidden_from_conversation ||
      metadata.hidden_from_ui ||
      metadata.exclude_from_conversation ||
      metadata.is_redacted
    ) {
      return false;
    }
    if (message.status === "in_progress") return false;

    if (role === "assistant") {
      const channel = String(message.channel || "").toLowerCase();
      const recipient = String(message.recipient || "").toLowerCase();
      if (channel && channel !== "final") return false;
      if (recipient && recipient !== "all") return false;
    }

    return true;
  }

  function isAudioOnlyParts(parts) {
    return (
      Array.isArray(parts) &&
      parts.length > 0 &&
      parts.every(
        (p) =>
          typeof p !== "string" &&
          String(p?.content_type || "").toLowerCase() === "audio_transcription"
      )
    );
  }

  function normalizeCompareText(text) {
    return String(text ?? "")
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
  }

  function buildAssistantTextIndex(nodes) {
    const index = [];
    for (const node of nodes) {
      const message = node?.message;
      if (!isVisibleApiMessage(message)) continue;
      if (String(message.author?.role || "").toLowerCase() !== "assistant") {
        continue;
      }
      const parts = message.content?.parts;
      if (!Array.isArray(parts) || isAudioOnlyParts(parts)) continue;
      const content = normalizeCompareText(apiContentToMarkdown(message));
      if (!content) continue;
      const time = message.create_time;
      if (typeof time !== "number") continue;
      index.push({ time, content });
    }
    return index;
  }

  function isRedundantAssistantVoice(message, assistantTextIndex) {
    const parts = message?.content?.parts;
    if (!isAudioOnlyParts(parts)) return false;
    if (String(message.author?.role || "").toLowerCase() !== "assistant") {
      return false;
    }
    const time = message.create_time;
    if (typeof time !== "number") return false;

    const audioText = normalizeCompareText(apiContentToMarkdown(message));
    if (!audioText) return false;

    const windowSec = 180;
    for (const peer of assistantTextIndex) {
      if (Math.abs(peer.time - time) >= windowSec) continue;

      if (audioText.length < 25) return true;

      if (peer.content.includes(audioText)) return true;

      const peerHead = peer.content.slice(0, Math.min(120, peer.content.length));
      if (peerHead && audioText.includes(peerHead)) return true;
    }
    return false;
  }

  function apiPartToMarkdown(part) {
    if (part == null) return "";
    if (typeof part === "string") return part;
    if (typeof part !== "object") return String(part);

    if (typeof part.text === "string") return part.text;
    if (typeof part.content === "string") return part.content;

    const mime = String(
      part.mime_type || part.content_type || part.type || ""
    ).toLowerCase();
    const label =
      part.name ||
      part.filename ||
      part.title ||
      part.file_name ||
      part.asset_pointer ||
      part.file_id ||
      part.uploaded_file_id ||
      "";

    if (mime.includes("image") || part.asset_pointer || part.image_url) {
      return label ? `[Image: ${label}]` : "[Image]";
    }

    if (part.file_id || part.uploaded_file_id || label) {
      return `[File: ${label || "attachment"}]`;
    }

    return "";
  }

  function stripInternalAnnotations(text) {
    let out = String(text ?? "");
    out = out.replace(/[\u{E0000}-\u{E007F}]+/gu, "");
    out = out.replace(/[ \t]*\uE200[^\uE201]*\uE201/g, "");
    // Take the space before a citation with it. Never tidy spaces elsewhere: that rewrites code.
    out = out.replace(/[ \t]*citeturn\d+\w*/g, "");
    return out.replace(/\u00a0/g, " ").trim();
  }

  function apiContentToMarkdown(message) {
    const content = message?.content;
    if (!content) return "";

    let raw = "";
    if (typeof content === "string") {
      raw = content;
    } else if (Array.isArray(content.parts)) {
      const parts = content.parts.map(apiPartToMarkdown).filter(Boolean);
      if (parts.length === 0) return "";
      const allStrings = content.parts.every((p) => typeof p === "string");
      raw = parts.join(allStrings ? "" : "\n\n");
    } else if (typeof content.text === "string") {
      raw = content.text;
    } else if (typeof content.result === "string") {
      raw = content.result;
    }

    return stripInternalAnnotations(raw);
  }

  function conversationTitleFromPayload(payload) {
    const title = payload?.title || payload?.conversation?.title;
    if (title && String(title).trim()) return String(title).trim();
    const t = document.title || "";
    return (
      t
        .replace(/\s*-\s*ChatGPT\s*$/i, "")
        .replace(/^ChatGPT\s*-\s*/i, "")
        .trim() || "ChatGPT conversation"
    );
  }

  async function pageWorldFetch(url, headers) {
    return new Promise((resolve, reject) => {
      const requestId = `cgpt-md-${Date.now()}-${Math.random().toString(16).slice(2)}`;
      const timeout = setTimeout(() => {
        window.removeEventListener("message", handler);
        reject(new Error("Timed out fetching conversation from page context."));
      }, 60000);

      function handler(event) {
        if (event.source !== window) return;
        if (event.data?.source !== "chatgpt-md-export-page-fetch") return;
        if (event.data?.requestId !== requestId) return;
        clearTimeout(timeout);
        window.removeEventListener("message", handler);
        if (event.data.error) reject(new Error(event.data.error));
        else resolve(event.data.data);
      }

      window.addEventListener("message", handler);

      const script = document.createElement("script");
      script.textContent = `(() => {
        document.documentElement.setAttribute("data-cgpt-md-ran", ${JSON.stringify(requestId)});
        const requestId = ${JSON.stringify(requestId)};
        const url = ${JSON.stringify(url)};
        const headers = ${JSON.stringify(headers || {})};
        const targetOrigin = ${JSON.stringify(location.origin)};
        (async () => {
          try {
            const res = await fetch(url, {
              method: "GET",
              credentials: "include",
              cache: "no-store",
              headers: Object.assign({ Accept: "application/json" }, headers)
            });
            if (!res.ok) {
              throw new Error(res.status + " " + res.statusText);
            }
            const data = await res.json();
            window.postMessage(
              { source: "chatgpt-md-export-page-fetch", requestId, data },
              targetOrigin
            );
          } catch (error) {
            window.postMessage(
              {
                source: "chatgpt-md-export-page-fetch",
                requestId,
                error: error && error.message ? error.message : String(error)
              },
              targetOrigin
            );
          }
        })();
      })();`;
      (document.documentElement || document.head || document.body).appendChild(
        script
      );
      script.remove();

      // An inline script runs as it is appended. No mark means the page's security policy
      // blocked it, and no reply will ever come.
      const ran =
        document.documentElement.getAttribute("data-cgpt-md-ran") === requestId;
      document.documentElement.removeAttribute("data-cgpt-md-ran");
      if (!ran) {
        clearTimeout(timeout);
        window.removeEventListener("message", handler);
        reject(new Error("The page blocked the helper script."));
      }
    });
  }

  async function fetchJsonWithPageFallback(url, headers) {
    try {
      return await fetchJson(url, headers);
    } catch (directError) {
      try {
        return await pageWorldFetch(url, headers);
      } catch (pageError) {
        throw new Error(
          `${directError?.message || directError}; page context: ${
            pageError?.message || pageError
          }`
        );
      }
    }
  }

  function turnsFromPayload(payload) {
    const nodes = orderedConversationNodes(payload);
    if (nodes.length === 0) {
      throw new Error("Backend returned no conversation nodes.");
    }

    const assistantTextIndex = buildAssistantTextIndex(nodes);
    const turns = [];
    const seenMessageIds = new Set();
    let skippedRedundantVoice = 0;

    for (const node of nodes) {
      const message = node?.message;
      if (!isVisibleApiMessage(message)) continue;
      if (message.id && seenMessageIds.has(message.id)) continue;
      if (isRedundantAssistantVoice(message, assistantTextIndex)) {
        skippedRedundantVoice += 1;
        continue;
      }

      const content = apiContentToMarkdown(message);
      if (!content) continue;

      if (message.id) seenMessageIds.add(message.id);
      const role = String(message.author?.role || "").toLowerCase();
      turns.push({ role, content });
    }

    if (turns.length === 0) {
      throw new Error("Backend returned no user/assistant messages.");
    }

    return { turns, skippedRedundantVoice };
  }

  async function extractConversationFromApi() {
    const target = getConversationTargetFromLocation();
    if (!target) {
      throw new Error("Open a /c/ or /share/ ChatGPT page first.");
    }

    const payload = await fetchConversationPayloadForPage(target);
    const { turns, skippedRedundantVoice } = turnsFromPayload(payload);

    return {
      title: conversationTitleFromPayload(payload),
      turns,
      source: "backend-api",
      nodeCount: Object.keys(
        payload?.mapping || payload?.conversation?.mapping || {}
      ).length,
      skippedRedundantVoice,
    };
  }

  globalThis.ChatGPTApi = {
    extractConversationFromApi,
    getConversationTargetFromLocation,
  };
})();
