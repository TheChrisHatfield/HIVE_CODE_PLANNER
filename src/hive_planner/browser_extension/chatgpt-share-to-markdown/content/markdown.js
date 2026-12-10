/**
 * Lightweight HTML → Markdown for ChatGPT message bodies.
 */
(function () {
  function escapeText(text) {
    return text.replace(/\\/g, "\\\\");
  }

  function nodeToMarkdown(node, context) {
    if (node.nodeType === Node.TEXT_NODE) {
      return escapeText(node.textContent);
    }
    if (node.nodeType !== Node.ELEMENT_NODE) {
      return "";
    }

    const el = /** @type {HTMLElement} */ (node);
    const tag = el.tagName.toLowerCase();

    if (tag === "br") {
      return "\n";
    }

    const children = () =>
      Array.from(el.childNodes)
        .map((child) => nodeToMarkdown(child, context))
        .join("");

    switch (tag) {
      case "p":
        return `${children().trim()}\n\n`;
      case "h1":
        return `# ${children().trim()}\n\n`;
      case "h2":
        return `## ${children().trim()}\n\n`;
      case "h3":
        return `### ${children().trim()}\n\n`;
      case "h4":
        return `#### ${children().trim()}\n\n`;
      case "h5":
        return `##### ${children().trim()}\n\n`;
      case "h6":
        return `###### ${children().trim()}\n\n`;
      case "strong":
      case "b":
        return `**${children().trim()}**`;
      case "em":
      case "i":
        return `*${children().trim()}*`;
      case "code": {
        const parent = el.parentElement;
        if (parent && parent.tagName.toLowerCase() === "pre") {
          return children();
        }
        return `\`${children()}\``;
      }
      case "pre": {
        const code = el.querySelector("code");
        let lang = "";
        if (code) {
          const m = (code.className || "").match(/language-(\w+)/);
          if (m) lang = m[1];
        }
        const raw = code ? code.textContent : el.textContent;
        return "```" + lang + "\n" + (raw || "").replace(/\n$/, "") + "\n```\n\n";
      }
      case "a": {
        const href = el.getAttribute("href") || "";
        const label = children().trim() || href;
        return `[${label}](${href})`;
      }
      case "ul":
        return (
          Array.from(el.children)
            .map((li) => listItem(li, "- "))
            .join("") + "\n"
        );
      case "ol": {
        let n = 1;
        return (
          Array.from(el.children)
            .map((li) => listItem(li, `${n++}. `))
            .join("") + "\n"
        );
      }
      case "li":
        return listItem(el, "- ");
      case "blockquote":
        return (
          children()
            .trim()
            .split("\n")
            .map((line) => `> ${line}`)
            .join("\n") + "\n\n"
        );
      case "hr":
        return "---\n\n";
      case "table":
        return tableToMarkdown(el);
      case "thead":
      case "tbody":
      case "tr":
      case "th":
      case "td":
        return children();
      case "img": {
        const alt = el.getAttribute("alt") || "";
        const src = el.getAttribute("src") || "";
        return `![${alt}](${src})\n\n`;
      }
      case "span":
      case "div":
      case "article":
      case "section":
        return children();
      default:
        return children();
    }
  }

  function listItem(li, bullet) {
    const inner = Array.from(li.childNodes)
      .map((c) => nodeToMarkdown(c, {}))
      .join("")
      .trim()
      .replace(/\n/g, "\n  ");
    return `${bullet}${inner}\n`;
  }

  function tableToMarkdown(table) {
    const rows = Array.from(table.querySelectorAll("tr"));
    if (rows.length === 0) return "";

    const mdRows = rows.map((row) =>
      Array.from(row.querySelectorAll("th, td")).map((cell) =>
        cell.textContent.trim().replace(/\|/g, "\\|")
      )
    );

    const header = mdRows[0];
    const body = mdRows.slice(1);
    const sep = header.map(() => "---");
    const lines = [
      `| ${header.join(" | ")} |`,
      `| ${sep.join(" | ")} |`,
      ...body.map((r) => `| ${r.join(" | ")} |`),
    ];
    return lines.join("\n") + "\n\n";
  }

  function htmlToMarkdown(html) {
    const doc = new DOMParser().parseFromString(html, "text/html");
    const body = doc.body;
    let md = nodeToMarkdown(body, {});
    md = md.replace(/\n{3,}/g, "\n\n").trim();
    return md;
  }

  function plainToMarkdown(text) {
    const trimmed = (text || "").trim();
    if (!trimmed) return "";
    if (!trimmed.includes("\n")) return trimmed;
    return "```\n" + trimmed + "\n```";
  }

  function buildConversationMarkdown(title, turns, meta) {
    const lines = [];
    const safeTitle = String(title ?? "")
      .replace(/\r?\n+/g, " ")
      .trim();
    lines.push(`# ${safeTitle || "ChatGPT conversation"}`);
    lines.push("");
    if (meta?.url) {
      lines.push(`> Source: ${meta.url}`);
    }
    if (meta?.exportedAt) {
      lines.push(`> Exported: ${meta.exportedAt}`);
    }
    if (meta?.source) {
      lines.push(`> Data source: ${meta.source}`);
    }
    if (meta?.note) {
      lines.push(`> Note: ${meta.note}`);
    }
    lines.push("");

    for (const turn of turns) {
      const heading =
        turn.role === "user"
          ? "**You:**"
          : turn.role === "assistant"
            ? "**ChatGPT:**"
            : "**Message:**";
      lines.push(heading);
      lines.push("");
      if (turn.content) {
        lines.push(turn.content);
        lines.push("");
      }
    }

    return lines.join("\n").trim() + "\n";
  }

  function sanitizeFilename(name) {
    return (name || "chatgpt-conversation")
      .replace(/[<>:"/\\|?*\x00-\x1f]/g, "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 120) || "chatgpt-conversation";
  }

  globalThis.ChatGPTMarkdown = {
    htmlToMarkdown,
    plainToMarkdown,
    buildConversationMarkdown,
    sanitizeFilename,
  };
})();
