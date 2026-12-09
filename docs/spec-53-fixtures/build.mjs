// Loads the projection/selector functions verbatim from the deployed Blygger Studio 0.63.0 worker.js
// and builds the spec-53 fixture outputs.
import fs from "node:fs";
const W = process.argv[2]; // path to a Blygger Studio 0.63.0 worker.js
const D = process.argv[3] || ".";
const src = fs.readFileSync(W, "utf8").split("\n");
const find = (re) => { const i = src.findIndex((l) => re.test(l)); if (i < 0) throw new Error("missing " + re); return i; };
const a = find(/^function mathAsTex\(/), b = find(/^function plainText\(/);
const c = find(/^var BLOCK_BOUNDARY = /), d = find(/^function selectionTouchesMath\(/);
const e = find(/^var SELECTOR_CONTEXT = /), f = find(/^var LINK_SENTINEL = /);
const code = [...src.slice(a, b), ...src.slice(c, d), ...src.slice(e, f)].join("\n");
const mod = new Function(code + "\nreturn {selectionText, locateSelection, plainTextFromHtml, BLOCK_BOUNDARY, decodeEntities, withoutScripts, normalizeBlocks};")();
fs.writeFileSync(`${D}/studio-0.63.0-projection.js`, `// Extracted verbatim from Blygger Studio 0.63.0 worker.js (lines ${a + 1}-${b}, ${c + 1}-${d}, ${e + 1}-${f})\n` + code + "\n");

const src_item = JSON.parse(fs.readFileSync(`${D}/source.instant-pot.v3.item.json`, "utf8"));
const ref_item = JSON.parse(fs.readFileSync(`${D}/referrer.gochujang.v5.item.json`, "utf8"));
const html = src_item.content_html;
const proj = mod.selectionText(html);

// Proposed point 4: a block boundary also where a nested list opens.
const BB2 = /<\/(?:p|h[1-6]|li|blockquote|pre|div|tr|section|article)>|<br\s*\/?>|<(?:ul|ol)(?:\s[^>]*)?>/gi;
const SEP = "\0";
const selectionTextFixed = (h) => mod.normalizeBlocks(mod.decodeEntities(mod.withoutScripts(h).replace(BB2, SEP).replace(/<[^>]+>/g, "")).split(SEP));
const projFixed = selectionTextFixed(html);

// Structured bakes: the source's own elements for each block-aligned range, trimmed to the range.
const q1 = `<ul>
<li>IMPORTANT INSTANT POT MANEUVER: dig your spoon/spatula/whatever down the side of the pot to the bottom and stir everything around. You need to make sure that there's no onion/gochujang directly against the bottom of the pot--you want it to be immersed in the stock.
<ul>
<li>This prevents the IP from detecting stuck ingredients and giving you a burn warning, in which case it refuses to heat up and come to pressure. Then you will have to reopen the pot, probably remove the chicken to access the bottom, and do this, possibly after you came back 45 minutes later expecting dinner to be ready.</li>
</ul>
</li>
</ul>`;
const q2 = `<ul>
<li>once cook is done, either let pressure release naturally as the pot cools down, or position the vent next to the sink, put a paper towel (even better, a dishtowel) over the steam vent and let it rip
<ul>
<li>the towel will keep most of the broth (potentially a cool color depending on what you made) spray off of your ceiling/walls/cabinets</li>
<li>you will have to wipe down your counter for sure</li>
<li>this is what you get for fully loading an instant pot
<ul>
<li>I guess you could shrink the batch a bit and not have to deal with this. shooter's choice</li>
</ul>
</li>
</ul>
</li>
</ul>`;
const out = { source: { id: src_item.id, version: src_item.version, content_hash: src_item.content_hash }, quotes: [] };
const tr = ref_item.transclusions;
const baked = [...ref_item.content_html.matchAll(/<blockquote class="blyg-transclusion blyg-partial"[\s\S]*?<\/blockquote>/g)].map((m) => m[0]);
[q1, q2].forEach((q, i) => {
  const t = tr[i];
  const ex = t.selector.exact;
  const inner = baked[i].replace(/^<blockquote[^>]*>\n?/, "").replace(/\n?<\/blockquote>$/, "");
  const r = {
    n: i + 1,
    selector: t.selector,
    source_located_today: !!mod.locateSelection(html, ex),
    baked_today_inner_html: inner,
    baked_today_projects_to_exact: mod.selectionText(inner) === ex,
    structured_inner_html: q,
    structured_projects_to_exact_today: mod.selectionText(q) === ex,
    structured_projection_today: mod.selectionText(q),
    // with point 4 (boundary at a nested list) the same range projects with line breaks where the bullets were
    exact_with_point4: selectionTextFixed(q),
    exact_with_point4_located_in_source: projFixed.includes(selectionTextFixed(q)),
  };
  out.quotes.push(r);
  fs.writeFileSync(`${D}/quote${i + 1}.baked-today.html`, baked[i] + "\n");
  fs.writeFileSync(`${D}/quote${i + 1}.structured.html`, baked[i].replace(inner, q) + "\n");
});
fs.writeFileSync(`${D}/source.projection-today.txt`, proj + "\n");
fs.writeFileSync(`${D}/source.projection-point4.txt`, projFixed + "\n");
fs.writeFileSync(`${D}/checks.json`, JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify(out.quotes.map((q) => ({ n: q.n, located: q.source_located_today, bakedOK: q.baked_today_projects_to_exact, structOK: q.structured_projects_to_exact_today, p4located: q.exact_with_point4_located_in_source })), null, 1));
