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
  Nothing ever publishes on its own.
- **Studio -> Logseq pull (two-way).** If you write or edit a post in Studio, it shows up as a `#BlygPost` block on
  the journal day it was created, with its `blyg-id`, its URL and a note naming what it replies to or quotes.
  Studio edits rewrite the Logseq copy as long as you haven't also edited it there. An edit on both sides produces
  one conflict notice and nothing gets overwritten.
- **Telegram capture.** `blyg-publish.py capture <text>` creates a new `#BlygPost` journal block and a draft, and
  posts a preview. This is used from a Telegram "Blyg drafts" topic.
- **Privacy guard.** It refuses any post whose text contains `[[page links]]` or `((block refs))`, because a link's
  text can leak private page titles. It tells you why in the preview topic.
- **Published posts are never revised silently.** A revision needs a change note, so the script posts one notice
  and waits for you.

## What we're building next (the point of the project)

At the moment links are refused. The main feature still to refine is **working *with* Logseq page and block links**:

1. **Links between shared notes become blyg links.** If a `[[page]]` or `((block))` is itself shared as a blyg
   post, the link is rewritten to that post (a Blygger link, which sends a quiet notice) and isn't refused.
   Links to private pages are still refused, or reduced to plain text if you choose.
2. **Embeds and refs become transclusions.** `{{embed ((block))}}` or a block ref to a shared block becomes
   `![[blyg-id]]`, which quotes it by reference at a specific version. The network of quotes on the blyg then
   mirrors the network in the graph.
3. **Pages as posts.** A whole page (tagged or listed) becomes a thread, and its child blocks become fragments
   that the thread quotes in order. This is the "outline = thread of quoted fragments" mapping.
4. **Living posts.** Some shared pages keep changing in Logseq. Each meaningful change becomes a new blyg version
   with a change note, which you write or the agent drafts (`noteGenerated: true`) and you approve. You can pin
   the versions that settle ([change-note design](docs/research/2026-11-20-blyg-changelogs.md)).
5. **Keeping the mapping intact.** Block UUID <-> blyg id is stored on the block (`blyg-id`) and in the state
   file. Renames, moves and deletions in Logseq must not break links that are already published (no automatic
   withdrawal, following goddinpotty's rule).

The design notes and prior-art survey are in [`docs/research/`](docs/research/).

## Files

- `blyg-publish.py`: the sync. `sync` (the default, run by cron), `pull`, `publish <blyg-id|block-id>`,
  `capture <text>`, `--dry-run`.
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
   property in your graph. Put the tag's db id and the full property idents (`user.property/<name>-<suffix>`)
   into `config.json`.
2. Run `python3 blyg-publish.py --dry-run` and check what it would do.
3. Add it to cron: `*/5 * * * * python3 /path/to/blyg-publish.py >> ~/logseq-blyg.log 2>&1`.

The ids are graph-specific db ids for now. Looking them up by name is on the list.

## Status / honesty notes

- Blocks only so far. Page posts, link rewriting and transclusion are not built yet (see above).
- The script is single-file and talks to one graph and one blyg.
- The agent layer (drafting change notes, routing `/publish` from Telegram) is
  [Hermes Agent](https://github.com/NousResearch/hermes-agent). The sync script itself uses no LLM.

## License

MIT
