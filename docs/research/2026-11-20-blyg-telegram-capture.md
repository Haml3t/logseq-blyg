# Telegram quick capture for the blyg: our notes topic vs drafts-blyg and blyxt

Hermes, 2026-11-20. Task: refine Telegram quick capture for the blyg (powerfantasy.xyz/blyg, Blygger Studio 0.63.0).
Follows research/2026-11-20-blyg-notes-app-clients.md.

## Summary
- Today there is no blyg capture path. The Telegram notes topic is a life-log inbox: Hermes reads each message
  with the LLM and files it in the journal (pullups etc.). Nothing goes to Studio. Message edits are ignored
  (the gateway's handlers filter out edited updates; edits only fire a `message_edited` hook event).
- drafts-blyg [1] shows how small one-tap capture can be: plain text becomes a fragment, a blyg permalink on line
  one makes it a response (`stubOf`), a 1,000-char cap, a draft mode, and it refuses empty, over-cap and
  already-sent drafts.
- blyxt [2] is a full Telegram client: a Pub topic where a message becomes a thread (`/fragment` flags a
  fragment), an edit makes a new version that needs a change note (`/note`, or AI-written and marked generated,
  otherwise held), a reply quotes, `/withdraw` `/republish` `/pin`, and agent drafts get previewed and wait for
  `/publish`.
- Recommendation: a separate **Blyg** capture topic. Each message becomes a #BlygPost block in Logseq AND a Studio
  draft, and Hermes replies with a preview. Nothing is public until you send `/publish` (or publish in Studio).
  Copy drafts-blyg's capture rules and blyxt's change-note rule and agent-draft preview. Skip blyxt's
  edit-to-version and its own server.

## Side by side
- **Where you type.** Ours: the notes topic, mixed with life-log notes. drafts-blyg: the Drafts app, one button.
  blyxt: a dedicated Pub topic.
- **What a message becomes.** Ours: a journal block (Hermes decides what it is). drafts-blyg: a fragment.
  blyxt: a thread, or a fragment with `/fragment`.
- **Source of truth.** Ours: Logseq. drafts-blyg: Studio (the draft is trashed after sending). blyxt: its own D1;
  it IS the blyg server.
- **Publishing.** Ours: none. drafts-blyg: publish or draft mode, chosen per action. blyxt: your messages publish
  at once; agent drafts wait for `/publish`.
- **Responses and quotes.** drafts-blyg: permalink on line one -> response thread with `stubOf`. blyxt: reply to a
  post = a thread quoting it; `![[id]]` quotes inline.
- **Revisions.** drafts-blyg: none yet. blyxt: edit the Telegram message; a change note is required.
- **Guardrails.** drafts-blyg: empty, over 1,000 chars, already sent. blyxt: owner-only, fragment cap 2,000,
  held edits expire after an hour.
- **Auth.** drafts-blyg: the owner password on every run. blyxt: n/a (own server). Ours: the scoped Studio REST
  token (BLYG_TOKEN, renewal task 48956), which is better than a password.

## What to change
1. **Give blyg capture its own topic** ('Blyg drafts'). The notes topic stays the life-log inbox, so a pullup count
   never becomes a post and a post never gets filed as a mood note. Don't reuse the project topic: project chat
   would turn into drafts.
2. **Logseq first, then Studio.** Each message becomes a block on today's journal tagged #BlygPost, with hidden
   `blyg-id` + `blyg-revision` properties. Then it's sent to Studio as a draft (`POST /items`, `contentMd`). This
   is the same path the planned logseq-blyg-sync takes, so capture and sync share one sender.
3. **Kind rule.** A fragment by default (up to 1,000 chars, the spec's studio cap that drafts-blyg uses). `/thread`
   on line one, or anything longer, makes a thread. Studio fixes the kind once published, so Hermes says which kind
   in the preview.
4. **Responses.** A blyg permalink on line one makes a response thread with `stubOf` = that item at its current
   version (drafts-blyg's rule). You don't need to follow that blyg first.
5. **Preview reply.** Hermes answers each capture with the first 60 chars (that's the feed title, since items have
   no title field), the kind, the char count, the Studio draft link and the Logseq block link.
6. **Revisions without message edits.** The gateway drops edits, so v1 revises by replying to the preview with
   `/edit <new text>`, or by editing the Logseq block. A reply with plain text appends a child block (the
   'outline -> thread' task).
7. **Change notes (blyxt's rule).** A revision of a published item needs a note. Use `/note <text>`; otherwise
   Hermes drafts one and sends `noteGenerated: true`, so Studio marks it as machine-written. Drafts need no note.
8. **Publish only on your word.** Reply `/publish` to a preview: Hermes calls `POST /items/{id}/publish` with
   `expectedRevision`. Without it the post stays a draft, and you can publish in Studio instead.
9. **Refuse before sending.** Empty text, over the cap for a fragment, `[[links]]` to pages that aren't public
   (link text leaks private titles), attachments (media later), already-sent text.
10. **Cheap turns.** Like pullups: one-line replies, no research. A small deterministic script does the API calls,
    so the LLM only routes the message.

## Draft flow
```
You (Blyg drafts topic): "Thinking about outlines as threads..."
Hermes: 1) journal block 'Thinking about outlines as threads...' #BlygPost
        2) POST /items {kind: fragment, contentMd} -> id, revision 1; store blyg-id/revision on the block
        3) reply: "Draft fragment, 212 chars. Feed title: 'Thinking about outlines as threads...'
                   Studio: <link>  Logseq: <link>. /publish to post, /edit <text> to change it."
You (reply to preview): /publish
Hermes: POST /items/{id}/publish {expectedRevision} -> "Published: <permalink>"
You (reply later): /edit Outlines as threads: ...   + /note tightened the opening
Hermes: update the block, PATCH /items/{id}, publish v2 with your note (or a generated note, marked)
You: https://other.blyg/t/abc/  + commentary
Hermes: response thread with stubOf = that item@vN, as a draft, same preview
```

## Not copied
- blyxt's edit-to-version: the gateway ignores edits, and silent edits on a phone are easy to make by accident.
- Running our own blyg server like blyxt: Studio already owns ids, versions and feeds.
- drafts-blyg's password sign-in: we keep the scoped token.
- Auto-publish: publishing stays your `/publish`.

## Open question
- Is `/publish` from Telegram OK? Or should publishing stay in Studio only, with Telegram just making drafts?

## Sources
1. miguelito4/drafts-blyg README (Studio action 0.4.0, 2026-11-15), https://github.com/miguelito4/drafts-blyg
2. rpasetes/blyxt README (2026-11-05), https://github.com/rpasetes/blyxt
3. Hermes Telegram adapter (plugins/platforms/telegram/adapter.py): handlers use `~filters.UpdateType.EDITED`;
   edits only reach hooks as `message_edited` events.
4. Blygger Studio 0.63.0 OpenAPI (worker.js): `POST /items`, `PATCH /items/{id}` (expectedRevision),
   `POST /items/{id}/publish` (expectedRevision, note, noteGenerated).
