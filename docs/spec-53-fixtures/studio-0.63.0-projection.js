// Extracted verbatim from Blygger Studio 0.63.0 worker.js (lines 93436-93487, 93496-93515, 100322-100337)
function mathAsTex(html2) {
  if (!html2.includes("<math")) return html2;
  return replaceElements(html2, ["math"], true, (_, open3, inner2, whole) => {
    const at = inner2.indexOf('<annotation encoding="application/x-tex">');
    const end = at < 0 ? -1 : inner2.indexOf("</annotation>", at);
    if (end < 0) return whole;
    const tex = inner2.slice(at + '<annotation encoding="application/x-tex">'.length, end);
    const mark = /display="block"/.test(open3) ? "$$" : "$";
    return ` ${mark}${tex.trim()}${mark} `;
  });
}
function replaceElements(html2, names, bounded, replace2) {
  const lower = html2.replace(/[A-Z]+/g, (s) => s.toLowerCase());
  const opener = (name, from2) => {
    let i = lower.indexOf(`<${name}`, from2);
    while (bounded && i >= 0 && /[a-z0-9_]/.test(lower[i + name.length + 1] ?? "")) i = lower.indexOf(`<${name}`, i + 1);
    return i;
  };
  const next = /* @__PURE__ */ new Map();
  for (const name of names) {
    const i = opener(name, 0);
    if (i >= 0) next.set(name, i);
  }
  let out = "";
  let from = 0;
  while (next.size) {
    let at = -1;
    let name = "";
    for (const [candidate, i] of next) if (at < 0 || i < at) {
      at = i;
      name = candidate;
    }
    const openEnd = lower.indexOf(">", at);
    if (openEnd < 0) break;
    const close2 = lower.indexOf(`</${name}>`, openEnd + 1);
    if (close2 < 0) {
      next.delete(name);
      continue;
    }
    const end = close2 + name.length + 3;
    out += html2.slice(from, at) + replace2(name, html2.slice(at, openEnd + 1), html2.slice(openEnd + 1, close2), html2.slice(at, end));
    from = end;
    for (const [candidate, i] of next) {
      if (i >= end) continue;
      const j = opener(candidate, end);
      if (j < 0) next.delete(candidate);
      else next.set(candidate, j);
    }
  }
  return out + html2.slice(from);
}
var withoutScripts = (html2) => replaceElements(html2, ["script", "style"], false, () => " ");
var BLOCK_BOUNDARY = /<\/(?:p|h[1-6]|li|blockquote|pre|div|tr|section|article)>|<br\s*\/?>/gi;
function decodeEntities(s) {
  return s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&nbsp;/g, " ").replace(/&hellip;/g, "\u2026").replace(/&mdash;/g, "\u2014").replace(/&ndash;/g, "\u2013").replace(/&ldquo;|&rdquo;/g, '"').replace(/&lsquo;|&rsquo;/g, "'").replace(/&amp;/g, "&");
}
function plainTextFromHtml(html2) {
  return decodeEntities(
    withoutScripts(mathAsTex(html2)).replace(BLOCK_BOUNDARY, " ").replace(/<[^>]+>/g, "")
  ).replace(/\s+/g, " ").trim();
}
var BLOCK_SEP = "\0";
function normalizeBlocks(segments) {
  return segments.map((seg) => seg.replace(/\s+/g, " ").trim()).filter((seg) => seg !== "").join("\n");
}
function selectionText(html2) {
  return normalizeBlocks(
    decodeEntities(
      withoutScripts(html2).replace(BLOCK_BOUNDARY, BLOCK_SEP).replace(/<[^>]+>/g, "")
    ).split(BLOCK_SEP)
  );
}
var SELECTOR_CONTEXT = 32;
function selectionFromQuote(quoteMd) {
  return selectionText(renderMarkdown(quoteMd));
}
function locateSelection(targetHtml, selection) {
  const hay = selectionText(targetHtml);
  const at = hay.indexOf(selection);
  if (at < 0) return null;
  const prefix = hay.slice(Math.max(0, at - SELECTOR_CONTEXT), at);
  const suffix = hay.slice(at + selection.length, at + selection.length + SELECTOR_CONTEXT);
  return {
    exact: selection,
    ...prefix ? { prefix } : {},
    ...suffix ? { suffix } : {}
  };
}
