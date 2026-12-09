# logseq-blyg

> **Work in progress.** Hackathon project, [Blygger Hackathon 2026](https://protocol-institute.org/events/blygger-hackathon-2026/) (Nov 20-27).
> It runs every day against one real graph and one real blyg ([powerfantasy.xyz/blyg](https://powerfantasy.xyz/blyg/)),
> but it's still a single-user script: expect hard edges, schema changes and rough setup.

**Goal:** use the [Blygger protocol](https://blygger.org/) to share parts of a Logseq graph *selectively*. You
keep the whole graph private and publish only the blocks and pages you choose. Those then become blyg posts that
stay current as your notes change, and they link, quote and transclude one another the way the notes do.

Logseq and Blygger fit together well. A Logseq outline is already a set of small, linked, revised notes.
Blygger has fragments and threads, versions with change notes, pins, and quoting by reference (transclusion).
logseq-blyg is the layer between the two. It's a client of a [Blygger Studio](https://github.com/blygger/blygger-studio)
(pattern A in [the survey](docs/research/2026-11-20-blyg-notes-app-clients.md)): Logseq holds the source text, and
Studio owns ids, versions, feeds and mentions.

## What works today

- **Opt-in by tag.** Any block tagged `#BlygPost` becomes a Studio **draft** within 5 minutes (cron, no LLM).
  The block is the first paragraph and each child block adds one more. A short block with no children becomes a
  fragment; anything else becomes a thread. Notes the agent writes (`#AI-GENERATED` children) are never sent.
- **Edits flow while it's a draft.** If you edit the block in Logseq, the Studio draft is updated
  (`PATCH /items/{id}` with `expectedRevision`).
- **Publish on your say-so only.** You can tick the block's `publish` checkbox, or reply `/publish` to the
  Telegram preview. The script then calls `POST /items/{id}/publish` and writes `blyg-url` back onto the block.
  Nothing goes public for the first time on its own (after that, see publish modes and backlinks).
- **Studio -> Logseq pull (two-way).** If you write or edit a post in Studio, it shows up as a `#BlygPost` block on
  the journal day it was created, with its `blyg-id`, its URL and a note naming what it replies to or quotes.
  Studio edits rewrite the Logseq copy as long as you haven't also edited it there. An edit on both sides produces
  one conflict notice and nothing gets overwritten.
- **Round trip, byte for byte.** Things Logseq would turn into tags or refs (`#1`, `#Recipe`, a literal `[[`)
  get a zero-width space on the way in, removed again on the way out. Studio links `[[<id> | label]]` show in
  Logseq as markdown links to the item's page and go back as the same Studio link. A quote (`![[<id>]]`) shows
  as a readable 'Quoted from ...' line; its original markdown is kept in the hidden `blyg-src` property and sent
  back verbatim (edit a quote in Studio: if you edit the readable line in Logseq you get one notice and the
  quote stays as it was). So a post written in Studio stays two-way; it only turns one-way (`lossy`) when a
  paragraph really can't make the trip, e.g. a link whose URL can't be found.
- **Structured posts take Studio edits, structure included.** A post built from a Logseq tree (links, embeds,
  nested lists, page posts) takes word edits inside paragraphs or list items directly. Bigger edits go through a
  structural pull: the post's rendered paragraphs and list items (each tied to one block) are aligned with Studio's;
  changed text updates that block (links are anchors: same target, a new label becomes a labeled ref
  `[label]([[x]])`), a new paragraph becomes a new block at that spot, a changed nesting moves blocks, and a removed
  paragraph is a *soft* delete: the block and its subtree move under a `Removed in Studio (<date>)` block at the end
  of the post (tagged `#NoBlyg` and `#AI-GENERATED`, so it's never published), never deleted. The plan is applied
  only if the simulated tree renders exactly to Studio's text. Edits inside inlined or quoted text, new quotes,
  links to items whose address is unknown, and a page post's title get one notice instead; both sides edited gets
  one conflict notice and nothing is written.
- **Telegram capture.** `blyg-publish.py capture <text>` creates a new `#BlygPost` journal block and a draft, and
  posts a preview. This is used from a Telegram "Blyg drafts" topic.
- **Nested outlines.** Children of a child block become a nested markdown list under it; a `## Heading` child
  is a heading and its children are its list.
- **Post links.** A `[[ref]]` / `((ref))` to another `#BlygPost` block becomes a blyg link
  `[[<blyg-id> | <post title>]]`. Until the target is public its title is plain text; when it goes public the
  referrer is republished with the note `Linked: <title>`.
- **Transclusions (quotes).** A native Logseq embed (`{{embed ((uuid))}}`) of another `#BlygPost` becomes a
  Blygger quote on its own line. Rule of thumb: ref = link, embed = quote. Once the target is public it is a
  *passage* quote of the target's body without its generated `## Linked from` section: `![[<blyg-id> | <title>]]`
  followed by `> ` lines (title line included). Studio matches a passage by plain text (one line per HTML block of
  the target's live version) and publishes it as plain paragraphs, so lists, headings and link anchors inside it
  show as plain text. If the target's text has a formula or quotes other posts (a passage would flatten those), the
  embed stays a whole-post quote `![[<blyg-id> | <title>]]`, which shows the target's `Linked from` too; you get one
  notice saying so. Inside a list the quote ends the list at that point
  (Studio needs the directive alone on a line) and the list resumes after it. Until the target is public the
  embed renders exactly like a pending link (plain title, same place); when it goes public the referrer is
  republished with `Quoted: <title>` (drafts just get the new text). Studio facts: quotes resolve in threads only
  (a post with child blocks is always a thread), a draft target can't be quoted (so the sync waits), the quote
  is a snapshot of the target's version at the referrer's publish (a newer target version needs a republish of
  the referrer), and nesting works: if A quotes B and B quotes C and D, A's page shows C and D inside B inside A.
- **Inline embeds (publish a block's subtree).** A native embed of a block that is *not* a `#BlygPost` puts that
  block and its whole subtree into the post at that spot, rendered exactly as if those blocks were written there
  (same headings, lists and nesting; the embed block's own children follow). Embedding is your opt-in to publish
  that content, so it skips the link review gate; refs (`[[uuid]]` / `((uuid))`) to non-post blocks still go
  through it. Embeds inside the embedded subtree resolve the same way (post = quote, other block = inline);
  agent notes and property blocks in it are skipped; a cycle, or more than `embed_depth` (config, default 8)
  nested inline embeds, refuses the post. A `heading` property on the embed block makes the inlined block a heading
  (style a section for the post without touching the source). Edits to the source blocks update the post like any
  other edit (drafts, staged, living), because the inlined text is part of the content hash. A Studio edit inside
  inlined text can't be mapped back: you get one notice. Example: a recipe post is one `#BlygPost` on the recipe's
  page whose children embed the page's sections (Summary, Ingredients, Method, ...), so the post is the page text,
  word for word, and follows every edit.
- **Embeds of a block inside another post = passage quotes.** If the embedded block lives inside another post (a
  descendant of a `#BlygPost` block, or any block of a page post) and that post is public, the embed becomes a
  passage quote of that post holding exactly the block's text and subtree as that post renders it (found through
  Studio's own renderer, `POST /preview`, in the post's live version). While that post is a draft, or when the
  passage can't be found (unpublished edits, a formula, a quote inside), the block is inlined as above, with one
  notice. The content hash is the same either way; on a public referrer the switch goes through its publish mode
  like an edit (staged: pending changes + review), never live on its own. Note Studio's plain-text projection
  merges a list item's text with its first nested item's text into one paragraph. Example: Instant Pot tips live on
  an 'Instant Pot' page post and the recipe embeds them; once the Instant Pot post is public the recipe quotes them.
- **Temporary hold on the new rendering.** A state record with `whole_quotes: true` keeps that post's embeds as
  before (whole-post quotes, inlining), so a public post's text doesn't change until its owner agrees.
- **Page posts.** A *page* tagged `#BlygPost` is a post: the title line is the page title, the body is the page's
  top-level blocks with their subtrees, in page order, rendered like a block post's children. Its post state
  (`blyg-id`, `publish`, `publish-mode`, ...) is stored as page properties, and the agent's notes go at the end of
  the page as `#AI-GENERATED` blocks. A ref to the page links the post. Page posts always count as structured for the
  pull: word edits come back, anything else gets one notice. After the first publish an unset `publish-mode` on a
  page post means **staged**: Logseq edits become Studio pending changes with a review diff, and nothing goes live
  without `/publish` or the `publish-changes` tick. Block posts keep `manual` as the default. Example: a recipe page
  (tagged `#Recipe` and `#BlygPost`) is published as written.
- **Visible exclusions (`#NoBlyg`).** A block tagged `#NoBlyg` is left out with its whole subtree, in any post and
  inside embedded subtrees. On page posts whose page is tagged with a class in `auto_noblyg.tags` (or one extending
  it; default `Playbook`, so `#Recipe` too), the sync tags the `Execution log` heading `#NoBlyg` itself, so you can
  see the exclusion in Logseq (it re-sends the text if tagging dropped a ref). Agent notes are `#AI-GENERATED` and
  left out. As a **backstop**, a block whose text starts with `Draft (Hermes`, `Ingested (Hermes`, `Reviewed (Hermes`,
  `Result (Hermes`, `Built (Hermes` or `Question (Hermes` (also after a status word) is left out even without that
  tag. You get one warning naming the block, and the tag is added when that can't drop the block's refs.
- **Exclusion report.** The draft preview, the staged review message and the post's `Draft (Hermes ...)` note list
  the rendered block count and every excluded block (id, first 50 characters, reason: AI note / #NoBlyg /
  backstop). The note is edited in place when the exclusions change.
- **Labeled refs.** `[label]([[uuid]])`, `[label](((uuid)))` and `[label]([[Page title]])` render with your label
  (`[[<id> | label]]`; plain label while the target is pending). Unlabeled refs use the target's title as before.
  A ref to a page that holds exactly one `#BlygPost` block titled like the page (a stub post) links that post.
- **Link review gate (privacy guard).** A `[[ref]]` (or a page embed) of anything that is *not* a `#BlygPost` holds the post. You get
  one question (in the graph and in Telegram) per post + target, with three answers that stick:
  `placeholder` (a small placeholder post is created, linked, and published with the referrer), `text` (the
  target's title as plain text) or `remove` (drop the link text). Answer in a reply block under the question or
  with `blyg-publish.py link <post> <target> placeholder|text|remove`. Unresolvable `[[...]]` is refused.
- **Backlinks.** Each post ends with a generated `## Linked from` section listing the public posts that link to
  it. It is added at push time only: stripped on pull and left out of content hashes. A backlink-only change on a
  public post is published automatically with the note `Linked from: <title>`, starting from the live text so
  unpublished edits never ride along.
- **Publish modes** (`publish-mode` on the block, plus a `hold` checkbox), for edits after a post is public:
  - `manual` (default): one notice, nothing revised.
  - `staged`: the edit is PATCHed onto the public item, which Studio keeps as unpublished changes. You get a review
    message with a word diff against the live version and a proposed change note. Release with `/publish`
    (`blyg-publish.py publish <id> [--note '...']`) or by ticking `publish-changes` on the block.
  - `living`: once the text has been stable for 10 minutes it is republished with a deterministic note
    (`Added: <new linked posts>`, `Edited: <sections>`, or `Updated`). `hold` turns a living post into staged.
- **Series hubs.** A post with `series` = a hub post block and `post-kind` (`Dev log` / `Module`) is, once public,
  added under the hub's matching heading (`series_headings` in config) as a ref block `[[uuid]]` (a link), added
  to a hopper (`series_hoppers`), and the heading's `Coming soon.` line is dropped. A living hub then republishes
  itself. Per hub, `series_hubs` overrides that: `{"<hub block>": {"headings": {"Module": ""}, "transclude": true}}`
  puts the new post directly under the hub block (`""`) as a native embed (a quote) instead. Example: a
  'Modules' post whose module posts quote themselves into it as they go public, and a hub that quotes the
  whole Modules post under its `## Module docs` heading.

## What we're building next (the point of the project)

Done (2026-12): links between shared notes become blyg links (refs) or transclusions (embeds), embeds of other
blocks publish their subtree inline, pages can be posts, #NoBlyg/backstop exclusions with a visible report, links
to private notes go through a review gate, generated backlinks, and living posts with change notes (manual/staged/living modes).
Still open:

1. **Quote refresh.** Embeds quote a passage of the target's live version (see above); republishing referrers
   when a quoted post gets a new version is not automated.
2. **Pages as posts.** A whole page (tagged or listed) becomes a thread, and its child blocks become fragments
   that the thread quotes in order. This is the "outline = thread of quoted fragments" mapping.
3. **Agent-drafted change notes.** Today's notes are deterministic (`Added:` / `Edited:` / `Updated`). An agent
   could draft better ones (`noteGenerated: true`) for you to approve, and pin the versions that settle
   ([change-note design](docs/research/2026-11-20-blyg-changelogs.md)).
4. **Keeping the mapping intact.** Block UUID <-> blyg id is stored on the block (`blyg-id`) and in the state
   file. Renames, moves and deletions in Logseq must not break links that are already published (no automatic
   withdrawal, following goddinpotty's rule).
5. **Studio edits inside embedded content.** The structural pull maps Studio edits back onto the post's own
   blocks; edits inside inlined or quoted text still need a human (one notice).
6. **Native backlinks.** Studio 0.63 lists same-blyg *quotes* (not plain links) under 'Local mentions' on the quoted
   item's page, so the generated `Linked from` section duplicates those; plain links still need it.

The design notes and prior-art survey are in [`docs/research/`](docs/research/).

## Files

- `blyg-publish.py`: the sync. `sync` (the default, run by cron), `pull`, `publish <blyg-id|block-id> [--note ..]`,
  `link <post> <target> placeholder|text|remove`, `capture <text>`, `--dry-run`. Env `BLYG_QUIET=1` (print only),
  `BLYG_ONLY=<block,...>` (limit a run to some posts, for testing).
- `tests/test_sync.py`: offline unit tests (render, transclusions, passage quotes, inline embeds, page posts, exclusions, labeled refs, structural pull, backlinks, modes, link gate, series) against a
  fake Studio.
- `blyg_api.py`: a tiny Studio REST client (`python3 blyg_api.py GET /items`).
- `config.example.json`: copy it to `config.json` and fill it in.
- `docs/research/`: the survey of note-app blyg clients, Telegram capture, change notes, blyg-atlas, and the
  Studio-on-Cloudflare runbook.

## Setup (rough, WIP)

Requirements:
- A **Logseq DB graph** and the official `logseq` CLI (queries via `logseq query`, writes via `logseq upsert`).
  It runs locally or over ssh (`logseq_ssh_host`). We run it through a small wrapper (`lsq`) that holds back
  writes while you're editing the same block. It returns a `frozen` error, which the script retries on the next
  run. The plain `logseq` binary works too.
- A **Blygger Studio** (0.63+) and a Studio manual token in `BLYG_TOKEN`, either in the environment or in
  `env_file`. The token needs draft read/write, plus publish if you want `/publish`. Never use the owner password.
- Optional: a Telegram bot token (`TELEGRAM_BOT_TOKEN`) and chat id for previews. If `chat_id` is empty, the
  script only prints.

Steps:
1. Create the tag `BlygPost` and the properties `publish` (checkbox), `blyg-id`, `blyg-url` and an ack
   property in your graph. For links and modes also: `publish-mode` (choice manual/staged/living), `hold` and
   `publish-changes` (checkboxes), `series` (node), `post-kind` (choice Dev log/Module/Hub), `related` (node, many),
   `blyg-src` (text, hidden: `logseq upsert property --name blyg-src --type default --hide true`).
   Put the tag's db id and the full property idents (`user.property/<name>-<suffix>`) into `config.json`
   (`questions.parent` = the block that collects link questions). Config is read from `$BLYG_CONFIG`, then
   `config.json` next to the script, then `~/.config/logseq-blyg/config.json`.
2. Run `python3 blyg-publish.py --dry-run` and check what it would do.
3. Add it to cron: `*/5 * * * * python3 /path/to/blyg-publish.py >> ~/logseq-blyg.log 2>&1`.

The ids are graph-specific db ids for now. Looking them up by name is on the list.

## Status / honesty notes

- Blocks only so far. Page posts are not built yet (see above).
- The script is single-file and talks to one graph and one blyg.
- The agent layer (drafting change notes, routing `/publish` from Telegram) is
  [Hermes Agent](https://github.com/NousResearch/hermes-agent). The sync script itself uses no LLM.

## License

MIT
