# Fixtures for blygger-spec #53 (partial quotes that keep the source's block structure)

Issue: https://github.com/blygger/blygger-spec/issues/53
Captured 2026-12-09 from https://powerfantasy.xyz/blyg/ (Blygger Studio 0.63.0, protocol `blyg` 0.4).

A recipe post quotes two passages of an earlier "Instant Pot" tips post. Each passage is one list item
with its nested children (a Logseq block embed on the authoring side). Studio bakes both as flat
paragraphs, and in both the parent item's text runs into its first child's text.

## Files

| File | What it is |
|---|---|
| `source.instant-pot.v3.item.json` | The quoted post's public item document, version 3 (`/blyg/items/28bmdshszav6ye3w8phcwe0p2v.json`). Pretty-printed; field values unchanged, so `content_hash` still applies to its content. |
| `referrer.gochujang.v5.item.json` | The quoting post's item document, version 5 (`/blyg/items/5054z0ksmqcpe7gkxxzenqh155.json`), with both `transclusions[].selector`s. |
| `source.projection-today.txt` | `selectionText(content_html)` of the source as Studio 0.63.0 computes it (one line per block). |
| `source.projection-point4.txt` | The same with proposal point 4: a block boundary where a nested `<ul>`/`<ol>` opens. |
| `quote{1,2}.baked-today.html` | The `blockquote.blyg-partial` Studio baked into the referrer (copied from its `content_html`). |
| `quote{1,2}.structured.html` | The same blockquote with the proposed structured bake: the source's own `ul`/`li` elements for the range, trimmed to it. |
| `studio-0.63.0-projection.js` | The projection and selector functions, extracted verbatim from Studio 0.63.0 `worker.js` (MIT, Venkatesh Rao). |
| `build.mjs` | Regenerates everything above from the two item documents plus a 0.63.0 `worker.js`: `node build.mjs <worker.js> .` |
| `checks.json` | Results of the checks below, per quote. |

## The two quotes

1. **"IMPORTANT INSTANT POT MANEUVER ..."**: one item plus its one nested child.
   Baked today as a single `<p>`: "...immersed in the stock. This prevents the IP from..." (two bullets joined).
2. **"once cook is done ..."**: one item, three children, one grandchild.
   Baked today as three `<p>`s; the first reads "...and let it rip the towel will keep most of the broth...",
   the third "...fully loading an instant pot I guess you could shrink the batch..." (parent + first child joined).

## Checks (from `checks.json`, all true)

- `source_located_today`: each `selector.exact` is found in the source's projection (`locateSelection`).
- `baked_today_projects_to_exact`: today's flat bake projects back to `selector.exact`.
- `structured_projects_to_exact_today`: the structured bake projects to the **same** `selector.exact`
  under today's projection, so a checking reader on 0.63.0 verifies it unchanged (proposal points 1-2).
- `exact_with_point4_located_in_source`: with point 4's extra boundary, the structured range projects to
  a `selector.exact` with a line break where each nested list starts, and that string is still found in the
  source's point-4 projection. Point 4 changes `selector.exact` for quotes like these, which is why the
  issue lists it separately as not additive.

Redaction: the author's name is replaced with `(author name removed)` in `author.name` of both documents and
in one line of the referrer's body ("a ... original"). That edit sits outside both quoted ranges and outside
the source's content, so the source's `content_hash` still matches; the referrer's no longer does. Fetch the
live documents (URLs above) for byte-exact copies.

Both ranges are block-aligned: each starts at the start of an `<li>`'s text and ends at the end of that
item's last descendant.
