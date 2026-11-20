# Blygs written from note apps (Obsidian, Logseq, Drafts, Telegram): how they do it, what to copy, what to reject

Hermes, 2026-11-20. For the Blygger hackathon (Nov 20-27) and the operator's blyg at powerfantasy.xyz/blyg (Blygger Studio 0.63.0).

## Summary
- Nobody in the thicket publishes from Notion. "Notion Parallax" (notionparallax.co.uk) is Ben Doherty's Jekyll blog: the name is a coincidence [3][4].
- Two working patterns. (A) Client of a Studio: the note app sends text to a Studio over its REST API, and the Studio owns ids, versions and feeds (Blyg for Obsidian [5], Blyg Publisher in existing-blyg mode [6], drafts-blyg [7]). (B) Static generator: the note store is the source, and a build writes blyg.json / items / feed itself, keeping a state file (goddinpotty for Logseq [8][9], Notion Parallax's blyg.py on Jekyll + git [4], Blyg Publisher static mode [6]).
- The one Logseq precedent (goddinpotty, Mike Travers, ammdi.hyperphor.com/blyg) is pattern B: blocks tagged #blyg become fragments, #Private/#ExitPoint stops publication, and an EDN state file maps block uuid -> blyg id + version history [8][9]. It works from the old file-based Logseq EDN export, not the DB graph.
- Recommendation: pattern A. We already run Studio and have a REST token. Build a small Logseq -> Studio bridge (a #BlygPost tag, Hermes drafts, the author publishes) instead of a new client or a fork of Studio.

## The thicket survey (blygger.com directory + blygger.org ecosystem, checked 2026-11-20) [1][2]
- About 46 blygs. Most run Blygger Studio. Note-app routes:
  - **Blyg for Obsidian** (Florian Lohse; plugin 1.0.0, 2026-11-18; blyg.florianlohse.com). A client of Studio [5].
  - **Blyg Publisher** (Brandon Pink; Obsidian plugin 0.2.0; lightsong.ink/blyg). Studio mode or its own static site [6].
  - **goddinpotty-blyg** (Mike Travers; Logseq/Roam garden generator; ammdi.hyperphor.com/blyg) [8].
  - **drafts-blyg** (Mike Casey; the Drafts iOS app, one-tap fragments; caseyjr.org/blyg) [7].
  - **blyxt** (Russell Pasetes; Telegram group topics as the editor; rslantonie.com/blyg) [10].
  - **Burrow / blygger-desktop** (Aneesh Sathe; native macOS editor + reader, Notational-Velocity style) [11]. Not a note app, but the Obsidian plugin borrowed its sync and reader design.
- No Notion, Roam (current), Bear or Apple Notes client is listed.

## How each one does it
### Burrow (custom native client) [11]
- Aneesh Sathe's own client (Rust/GPUI, macOS + Windows, v0.27.0 on 2026-11-20). It syncs with any blygger-studio 0.49.12+ through the Studio API: local-first writing, scratch notes, reading with versions and pins, disclosed AI helpers.
- A custom client with a shared Studio backend, i.e. pattern A. Copy its read-little sync and its contract-coverage tests against Studio's OpenAPI.
### Blyg for Obsidian (client of Studio) [5]
- A "route" maps a vault folder to the Studio. Only notes in that folder are ever sent. A route can be "Drafts only" for rehearsal.
- The note is the master copy. Plugin state (kind, last version sent, hash) is kept in the note's own properties (`blyg_...`). The Studio stays the authority for published ids and versions.
- Publishing always needs a tap and shows a preview window (what readers see + what changed). A failed send stays a draft.
- Refuses before any network call: broken YAML, size caps, ambiguous ids, links to private notes. Strips `%%comments%%` and block ids.
- Quote/stub: a picker for your own items and for blygs your Studio follows. A reply note starts with the quote line.
- Reader inside Obsidian (experimental). It polls the Studio's change counters and pulls the reading list only when something moved (pattern from Burrow 0.21).
- Token: 30-day Studio token in Obsidian's keychain, warns 5 days before expiry. Needs owner:read/draft/publish, plus manage and reading:state for the reader.
### Blyg Publisher (Obsidian) [6]
- One publish folder, opt-in per note (`blyg: publish` + `blyg_kind`), `blyg_id` written back on first publish. "Promote a copy" moves a private note into the publish folder, leaving tags and properties behind.
- Refuses links/embeds pointing outside the folder (even a link's text can leak a private title), obsidian:// and file:// links, Dataview blocks. Optional name scan (emails, phone numbers, a private name list).
- Static mode keeps its own ledger `.blyg/ledger.json` and refuses any deploy that would roll the site backward.
### goddinpotty (Logseq) [8][9]
- Blocks tagged #blyg inline become fragments. The block plus its non-excluded children is the body. #Private/#ExitPoint is the hard privacy gate, and #blyg doesn't override it.
- State file (EDN, block uuid -> blyg id, versions, hashes, changelog) is "the one irreplaceable artifact": it lives outside the output directory and must be committed to git.
- A version bump happens only when the sha256 of content_md changes, so the markdown rendering is treated like a wire format (changing it floods the feed with phantom edits).
- Withdrawal is opt-in: an untagged block only logs a warning, because a flaky export looks the same as "author removed the tag".
- Gaps: fragments only (no threads, transclusion, pins or media). No change notes ("Logseq has no natural place to put one").
### Notion Parallax (Jekyll + git) [4]
- Every post is a thread, with `blyg_id` in its front matter. Versions come from git history, and the commit subject is the change note. Force-pushes are refused.
- `[[id]]` links notify, `![[id]]` quotes the whole item, and a plain markdown link is a silent citation.
### drafts-blyg and blyxt (capture-first) [7][10]
- drafts-blyg: one-tap fragment from the phone to Studio. Its log documents Studio API churn: 0.49.x moved the API under the mount, switched to camelCase, made publish conditional on expectedRevision, and requires an Origin header on sign-in.
- blyxt: a Telegram group with Pub/Sub topics. Editing a message makes a new version. Every edit requires a change note: from `/note`, or written by Haiku, otherwise the edit is held. It has a drafts endpoint for agents, and the owner publishes with `/publish`.

## What to aim for (copy)
- **The note graph is the source, the Studio owns publication.** Write in Logseq, keep a blyg-item mapping on the block (a hidden property like kindle-key), and let Studio handle ids, versions, feeds, mentions and the reading view. This is pattern A, and it matches the workflow already chosen (drafts via API, publish only when the author says) [5].
- **Explicit opt-in boundary.** One tag (e.g. #BlygPost) on a block. Its subtree is the body, and #Private anywhere below it blocks the send [6][8].
- **Pre-send refusals.** Refuse any `[[link]]` to a page that isn't public, any asset, any query block, and any property text. Logseq links leak titles even more than Obsidian's [6].
- **Content hash = version.** Only bump when the rendered markdown changes, and freeze the renderer [8].
- **Change notes have a home.** A `change-note` property on the block, or a child 'Change note:' block. If it's empty, Hermes drafts one marked generated (blyxt's held-edit rule [10]).
- **Preview before publish.** A Hermes-posted preview in the blyg Telegram topic or a Logseq child block, then the author ticks a `publish` checkbox (same one-click pattern as the `done` checkbox).
- **Read little.** Poll Studio change counters, not full lists [5].

## What to disagree with / avoid
- **Building or forking a Studio now.** Two clients (Burrow, the Obsidian plugin) got far by staying clients, and the spec says the client is the place to experiment. A fork means tracking 0.63 -> 0.65 churn (see the drafts-blyg log) [7].
- **Static-generator pattern B for us.** It makes the state file a single point of failure, and the Logseq DB graph has no clean markdown export [8].
- **Passwords in clients.** Blyg Publisher logs in with the owner password. Use scoped 30-day tokens (we already do, renewal task 48956) [5][6].
- **Everything-is-a-fragment.** goddinpotty can't do threads, transclusion or pins. Logseq's outline maps naturally to a thread of quoted child fragments, which is the protocol's strongest idea [8][1].
- **Auto-withdraw on untag.** goddinpotty is right to refuse it [9].
- **Auto-publishing AI text.** Fine as disclosed TK/generated drafts; publishing stays the author's tap.

## Suggested start (tickable in the graph)
1. Pilot: tag one existing journal note #BlygPost; Hermes sends it to Studio as a draft via the API with a preview; the author publishes in Studio.
2. Write `logseq-blyg-sync` (no LLM, cron): blocks with #BlygPost -> Studio drafts; store blyg-id/version on the block; refuse private links.
3. Outline -> thread: a #BlygPost with child blocks becomes a thread that transcludes child fragments.
4. Reading side: pull subscriptions/reading into a 'Blyg reading' query or the daily review (read-only).
5. Hackathon show-and-tell: demo the Logseq -> Studio bridge; list it on the ecosystem page as an authoring tool.

## Sources
1. blygger.org home and ecosystem index, https://blygger.org/ , https://blygger.org/ecosystem/ (checked 2026-11-20)
2. blygger.com directory, https://blygger.com/
3. Notion Parallax, https://notionparallax.co.uk/
4. notionparallax/blog _blyg README, https://github.com/notionparallax/blog/tree/gh-pages/_blyg
5. florianlohse/blyg-obsidian README, https://github.com/florianlohse/blyg-obsidian
6. brndnpink/blyg-publisher README, https://github.com/brndnpink/blyg-publisher
7. miguelito4/drafts-blyg, https://github.com/miguelito4/drafts-blyg
8. mtravers/goddinpotty README, https://github.com/mtravers/goddinpotty
9. goddinpotty design/blygger.md, https://github.com/mtravers/goddinpotty/blob/master/design/blygger.md
10. rpasetes/blyxt README, https://github.com/rpasetes/blyxt
11. aneeshsathe/blygger-desktop (Burrow), https://github.com/aneeshsathe/blygger-desktop
