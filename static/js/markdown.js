/**
 * Safe lightweight Markdown renderer with HTML escaping and sanitized URLs.
 */
const MarkdownRenderer = (() => {
  function escapeHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function sanitizeUrl(url) {
    const trimmed = String(url || "").trim();
    if (/^(https?:\/\/|mailto:)/i.test(trimmed)) {
      return trimmed;
    }
    return "#";
  }

  function renderInline(escapedText) {
    const inlineCodes = [];
    let working = escapedText.replace(/`([^`]+)`/g, (_m, code) => {
      inlineCodes.push(`<code>${code}</code>`);
      return `@@INLINECODE_${inlineCodes.length - 1}@@`;
    });

    working = working.replace(
      /\[([^\]]+)\]\(([^)]+)\)/g,
      (_m, label, rawUrl) => {
        const safeHref = escapeHtml(sanitizeUrl(rawUrl));
        return `<a href="${safeHref}" target="_blank" rel="noopener noreferrer">${label}</a>`;
      }
    );

    working = working.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    working = working.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    working = working.replace(/~~([^~]+)~~/g, "<del>$1</del>");

    inlineCodes.forEach((html, idx) => {
      working = working.replace(`@@INLINECODE_${idx}@@`, html);
    });
    return working;
  }

  function render(rawMarkdown) {
    if (!rawMarkdown || !String(rawMarkdown).trim()) {
      return '<p class="muted">Önizlenecek içerik yok.</p>';
    }

    const codeBlocks = [];
    let src = String(rawMarkdown).replace(/\r\n/g, "\n");
    src = src.replace(/```([\w-]*)\n([\s\S]*?)```/g, (_m, lang, code) => {
      const safeLang = escapeHtml(lang || "");
      const safeCode = escapeHtml(code.replace(/\n$/, ""));
      codeBlocks.push(
        `<pre><code class="lang-${safeLang}">${safeCode}</code></pre>`
      );
      return `@@CODEBLOCK_${codeBlocks.length - 1}@@`;
    });

    const lines = src.split("\n");
    const out = [];
    let listType = null; // "ul" | "ol"
    let inTable = false;

    const closeList = () => {
      if (listType) {
        out.push(`</${listType}>`);
        listType = null;
      }
    };

    const closeTable = () => {
      if (inTable) {
        out.push("</tbody></table>");
        inTable = false;
      }
    };

    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i];
      const trimmed = line.trim();

      if (!trimmed) {
        closeList();
        closeTable();
        continue;
      }

      if (/^@@CODEBLOCK_\d+@@$/.test(trimmed)) {
        closeList();
        closeTable();
        const idx = Number(trimmed.match(/\d+/)[0]);
        out.push(codeBlocks[idx]);
        continue;
      }

      // Horizontal rule
      if (/^(?:---|\*\*\*|___)$/.test(trimmed)) {
        closeList();
        closeTable();
        out.push("<hr />");
        continue;
      }

      // Headings
      const hMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
      if (hMatch) {
        closeList();
        closeTable();
        const level = hMatch[1].length;
        out.push(`<h${level}>${renderInline(escapeHtml(hMatch[2]))}</h${level}>`);
        continue;
      }

      // Blockquote
      if (trimmed.startsWith("> ")) {
        closeList();
        closeTable();
        out.push(
          `<blockquote>${renderInline(escapeHtml(trimmed.slice(2)))}</blockquote>`
        );
        continue;
      }

      // Simple Markdown pipe table
      if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
        closeList();
        const cells = trimmed
          .slice(1, -1)
          .split("|")
          .map((c) => c.trim());
        const nextLine = (lines[i + 1] || "").trim();
        if (!inTable && /^\|[\s:-]+\|/.test(nextLine)) {
          out.push("<table><thead><tr>");
          cells.forEach((c) => out.push(`<th>${renderInline(escapeHtml(c))}</th>`));
          out.push("</tr></thead><tbody>");
          inTable = true;
          i += 1; // skip separator row
          continue;
        }
        if (inTable) {
          out.push("<tr>");
          cells.forEach((c) => out.push(`<td>${renderInline(escapeHtml(c))}</td>`));
          out.push("</tr>");
          continue;
        }
      } else {
        closeTable();
      }

      // Task checkbox list item
      const taskMatch = trimmed.match(/^[-*+]\s+\[([ xX])\]\s+(.+)$/);
      if (taskMatch) {
        if (listType !== "ul") {
          closeList();
          out.push("<ul>");
          listType = "ul";
        }
        const checked = taskMatch[1].toLowerCase() === "x" ? "checked" : "";
        out.push(
          `<li class="task-item"><input type="checkbox" disabled ${checked} /><span>${renderInline(
            escapeHtml(taskMatch[2])
          )}</span></li>`
        );
        continue;
      }

      // Unordered list item
      const ulMatch = trimmed.match(/^[-*+]\s+(.+)$/);
      if (ulMatch) {
        if (listType !== "ul") {
          closeList();
          out.push("<ul>");
          listType = "ul";
        }
        out.push(`<li>${renderInline(escapeHtml(ulMatch[1]))}</li>`);
        continue;
      }

      // Ordered list item
      const olMatch = trimmed.match(/^\d+\.\s+(.+)$/);
      if (olMatch) {
        if (listType !== "ol") {
          closeList();
          out.push("<ol>");
          listType = "ol";
        }
        out.push(`<li>${renderInline(escapeHtml(olMatch[1]))}</li>`);
        continue;
      }

      closeList();
      out.push(`<p>${renderInline(escapeHtml(trimmed))}</p>`);
    }

    closeList();
    closeTable();
    return out.join("\n");
  }

  return { escapeHtml, render };
})();
