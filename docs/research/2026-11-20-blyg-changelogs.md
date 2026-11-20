# Blyg change notes from Logseq (Hermes draft, 2026-11-20, task 49351)

Task: set up Hermes to write changelogs for the blyg. How change notes get written when a #BlygPost is
edited, where they live in Logseq, and what the operator approves.

## What Studio already does (read from Blygger Studio 0.63.0 worker.js)
- Every item has versions. `PATCH /items/{id}` edits the working copy (needs `expectedRevision`); nothing is
  public until `POST /items/{id}/publish` with body `{expectedRevision, note, noteGenerated, changeCategory}`.
- Version 1 needs no note. From version 2 on the note is optional in Studio; feeds title a version as
  `<note> — <first 60 chars>`, so a missing note makes an edit look like a new post.
- `noteGenerated: true` shows a "generated" badge in the version history ("a note published exactly as drafted
  is marked as generated").
- `changeCategory` = refresh | typo | minor | major. It is kept privately with the version (never sent on the
  wire); the "Your own minor changes" Background rule uses it to drop typo/minor/refresh versions into readers'
  Background instead of their main feed. Optional setting `changeCategoryInNote` prefixes the note with the label.
- Studio's own change-notes model (`aiModelChangelog`, `autoChangeNotes`, `/items/{id}/note-draft`) stays OFF:
  it needs an API key stored in Cloudflare, and subscription creds in a Worker would break the Claude ToS.
  Hermes writes the note outside Studio and sends it with the publish call.
- blyxt (Telegram blyg) holds every edit until it has a note: from `/note`, else written by Haiku.

## Proposed flow
1. You edit a #BlygPost block in Logseq (or in Telegram, once capture exists).
2. logseq-blyg-sync (task 49082, not built yet) sees the content hash differ from the last published version
   and PATCHes the Studio working copy. No publish yet.
3. Note source, first match wins:
   a. Your note: a child block under the post starting `note:` (Logseq), or `/note <text>` in the blyg drafts
      topic (Telegram). Published with `noteGenerated: false`.
   b. Otherwise Hermes drafts one from the diff (old published `contentMd` vs the new text): one short line
      saying what changed and why if your edit shows it, plus a category guess (typo/minor/major/refresh).
      It goes in as a child 'Change note draft (Hermes): ...' tagged #AI-GENERATED.
4. You approve by ticking a `publish` checkbox on the #BlygPost block. The sync publishes with the note.
   If you edited Hermes's draft, `noteGenerated` = false; unedited = true (Studio's own rule).
5. After publishing, the sync appends a line under a 'Changelog' child of the post:
   `v3 (2026-11-21, minor): <note>` (+ `generated` when Hermes wrote it), and stores blyg-id, blyg-version,
   blyg-hash on the post block. Logseq keeps the full history next to the text; Studio keeps its own copy.

## What you approve
- Hermes never publishes on its own: every version goes out only when you tick `publish` (or publish in Studio).
- Hermes may draft notes and set the category guess; you can overwrite either.
- Code and the cron for steps 2-5 still need your OK (same gate as logseq-blyg-sync).

## Open questions
1. Approve by ticking `publish` on the Logseq block (needs the sync to call the publish API), or publish in
   Studio yourself and paste the note there?
2. Send `changeCategory` so typo/minor edits go to readers' Background? (Default proposed: yes, Hermes guesses,
   you can change it before ticking publish.)
3. Did "changelogs" also mean posting hlidskjalf/Hermes changes (Bot changes) to the blyg? Default: no, only
   change notes on your posts.
