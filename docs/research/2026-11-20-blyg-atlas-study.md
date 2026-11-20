# blyg-atlas as inspiration or fork base for hlidskjalf mode (task 49263, 2026-11-20)

Source: github.com/Allethrin/blyg-atlas (Ben Mayhew, shown at the Blygger hackathon kickoff open mic). Read at
commit 6a8172e (2026-11-19), v0.1.0, 4 commits, created 2026-11-10. TypeScript/Node 20, MIT licence [1].

## What it is
A reader-side map of the blygger network: it crawls the blygs you follow (plus 2 hops of citations/blogrolls), stores
items and typed citations (transclusion 1.0, stub 0.9, fork 0.8, link 0.5) in one local SQLite file, embeds each item
with nomic-embed-text (Ollama or in-process), and draws the **Field** [1, README].
Local only by design: spec §16.6d lets a reader walk the network as long as nothing derived is published, so no hosted
version, dashboard on 127.0.0.1 [1, README "Why it runs on your machine"].

## How it names and groups themes into regions
- Layout: UMAP of the 768-d vectors down to 3 meaning axes; the 4th axis is the item's rank by creation date [1, README §3].
- Regions: k-means in the layout (not in 768-d) so each region is one contiguous place. Two levels: up to 12 themes
  (k_top) on meaning only, then up to 6 scenes (k_sub, min 36 items) per theme on meaning + time. Optional third leaf
  level (src/field-core.ts CLUSTER, deepenTree).
- Names: top 4 terms by p_region * log(p_region / p_background), background = whole field for a theme, parent theme for
  a scene. Lines one source repeats across many items (bylines, boilerplate) are removed first [README §4].
- Rim labels: terms for whatever items land at each edge of the current view, because UMAP axes mean nothing in
  themselves [README §3, field-core poleTerms].
- Known weakness: the map is recomputed when items change, so regions move and get renamed between crawls [ROADMAP].

## The time window
- Time runs left to right by ORDER, not calendar, so a 20-year archive doesn't squash the last two months; date ticks
  show the unevenness. A burst import from one source still stretches the axis (roadmap idea: collapse bursts).
- The screen is a slice: a plane through the 4-D layout with time fixed horizontal. Each item weighs exp(-(d/sigma)^2)
  by its distance from the plane; region area = sum of weights; region-to-region arrow width = sum wi*wj over their
  citations. Thickness slider runs from a thin cut to a full projection ("grand tour" over UMAP) [README §5].
- **Pulse** = glow where something happened in the last 1/3/7/14 days or since 'mark all seen' [README].

## The Field interface
- Circles = regions (area = items in the slice), click to zoom theme -> scene -> dots; Esc/breadcrumb back out.
- Arrows = citations, quoted -> quoting (mostly forward in time).
- Ring on a dot = item revised later; hover unfolds its version ticks along the time axis.
- Loupe opens nearby dots into small text circles; click opens a drawer and a draggable card.
- Color = a second 2-D UMAP read in polar form (hue = angle, saturation = radius, OKLab); mixed regions come out grey.
  Can switch to source, age or read/unread.
- The view is encoded in the URL (a view is a link). Hidden extra views: citation-arranged circles, flat plane,
  4 meaning axes, citation-fitted "arrow space".
- Under the map: activation search (12 nearest seeds, spread along citations x weight x 0.6/step for 2 steps, local
  cross-encoder rerank, every hit shows the path that found it), Pulse, standing queries with keeps, read history.
- MCP server with 15 tools (blyg_search, blyg_thread, blyg_pulse...) [README "From an AI assistant"].
- Front end: one HTML + field.js (215 KB) + field.css, no build step, d3 from a CDN.

## Architecture fact that matters most for us
src/field-core.ts is "the source-agnostic half of the field": it takes plain arrays (unit vectors, creation time and a
bag of words per item, plus items and directed edges) and returns the sidecar and the view payload that public/field.js
draws. It was split out of field.ts on 2026-10-23 "so another source can use the same page". src/field.ts is only the
atlas adapter ("what the SQL says"). FieldMeta lets an adapter rename the words (origin/item/edge), pick the accent edge
type, turn off reads/pulse overlays and set item_href [field-core.ts header, FieldMeta, BaseItem, BaseEdge].
So a Logseq adapter is a supported shape, not a hack.

## Fit with the Logseq graph
Mapping (graph now ~3,500 pages, ~32,700 titled blocks):
- item = a page, or a block with real text (skip property-value blocks, query blocks, empty template headings).
- origin = tag class (#Project, #Article, #Excerpt, Journal...) or theme; this gives the "color by source" mode.
- created = :block/created-at; journal blocks could use the journal day instead (backfilled imports would otherwise pile
  on the import date: the same burst problem the roadmap names).
- edges = :block/refs (typed: tag, [[link]], property refs like supports/related/blocked-by as their own edge types,
  e.g. accent = supports). Parent/child nesting as a weak 'link' type.
- text = title + child text, bag of words for naming. hermes-ack / status could feed the "read" overlay
  (open vs done) instead of reads.
- Embeddings: nomic-embed-text on the Ollama 3070 box, or the in-process model on the box that serves it.
- Pulse maps cleanly to "what changed in the graph in the last N days" (updated-at), which is close to daily review.

## Borrow vs fork
Borrow (ideas, no code needed):
1. Naming regions by KL-weighted distinctive terms against the parent, after stripping repeated boilerplate lines. Usable
   now for auto-labelling clusters of journal notes or Kindle excerpts, even without the map.
2. Time by order, not calendar, with uneven date ticks.
3. Search that walks refs after the vector hits and shows the path ("seed, cosine 0.71" / "linked from").
4. Pulse windows (1/3/7/14 days, since last seen) as a review lens.
5. Standing queries with keeps = an LLM-free "watch this topic" over the graph.
6. View-in-URL so a saved view is a link you can put in a block.

Fork (code):
- Take field-core.ts + public/field.js/css/index.html (MIT: keep the copyright + licence notice), write a
  ~300-line logseq adapter that exports items/edges from the CLI (`logseq query` over the graph, JSON) and serves the
  Field on loopback. Skip crawl/pulse/query/rerank/publisher modules at first.
- Or simpler first step: run blyg-atlas unmodified on the blyg network (seeds = the powerfantasy.xyz blyg + who you
  follow) to feel the interface on real data before writing an adapter.

## Concerns
- Young code: v0.1.0, 4 commits, 1 star, tested only on macOS + Chrome. Linux untried. Expect to fix things.
- Region drift between rebuilds would make "my map" unstable; a graph that grows daily rebuilds often. Pin the layout
  (aligned or parametric UMAP is only a roadmap idea) or rebuild weekly.
- ~500 MB node_modules + 550 MB embed model + 280 MB reranker; field.js is a 215 KB single file (hard to modify).
- d3 from a CDN on every load (planned fix: serve locally).
- Privacy: the graph is private; the loopback-only design fits, but the server must not be exposed beyond the tailnet.
- Not a Logseq plugin: a separate local web app, so it's a lens next to the app, not inside it.

## Recommendation
Treat blyg-atlas as the reference design for the "map of my thinking" part of hlidskjalf mode. Step 1: run it as-is
on the blyg network (cheap, read-only, no code). Step 2: if the Field earns its place, fork field-core + the page and
write a Logseq adapter (refs as typed edges, tags as origins), served on loopback. Borrow the region-naming and pulse
ideas for daily review regardless.

## Sources
[1] https://github.com/Allethrin/blyg-atlas (README.md, ROADMAP.md, AGENTS.md, LICENSE, src/field-core.ts, src/field.ts,
src/config.ts, src/serve.ts, package.json), read via the GitHub API 2026-11-20.
[2] Blygger spec 0.3, https://blygger.org/spec/0.3/ (§16.6d as quoted in [1]; not read directly).
