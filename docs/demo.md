# logseq-blyg live demo (Zoom, ~8 min)

## Before you share your screen
Open these tabs/windows:
1. Telegram, the **Blyg drafts** topic (Hermes DM)
2. Logseq, **today's journal**
3. Studio: https://powerfantasy.xyz/blyg/studio (logged in)
4. The public blyg: https://powerfantasy.xyz/blyg/
5. The repo: https://github.com/Haml3t/logseq-blyg

Have the demo post text ready to paste (harmless, fine to publish):
`post: Live from the Blygger hackathon review: this post started as a Telegram message`

Sync runs every 5 min. To skip the wait, type `sync now` in the Blyg drafts topic and Hermes runs it right away.

## 1. The pitch (30 s)
"I keep my whole life in a private Logseq graph. Blygger is a good format for sharing small, versioned,
linked notes. logseq-blyg sits between them: I tag a block, it becomes a blyg draft, and edits sync both
ways. Nothing goes public until I say so. I capture from my phone through Telegram, using my agent, Hermes."

## 2. Write it from Telegram (1 min)
- Paste the `post:` message into **Blyg drafts**.
- Hermes runs `blyg-publish.py capture`. That writes a `#BlygPost` block on today's journal and creates a
  Studio **draft**. The topic then gets a preview with the feed title, the blyg-id and "Reply /publish to post it".
- Show **Logseq**: the new block on the journal, tagged `#BlygPost`, with `blyg-id` filled and a
  "Draft (Hermes, …)" note under it. That note is `#AI-GENERATED`, so it is never sent to the blyg.
- Show **Studio**: the same text, as a draft fragment.

## 3. Edit in Logseq (1–2 min)
- In Logseq, add a **child block** under the post: `Each child block becomes one more paragraph.`
- Say "the cron picks this up within 5 minutes", then type `sync now` in Telegram.
- Refresh **Studio**: it now has two paragraphs and a higher revision. It became a thread because it has children.
  - The update is silent (no Telegram message). Studio is where you see it.

## 4. Edit in Studio, it comes back (1–2 min)
- In **Studio**, change a word in the draft and save.
- `sync now` again. Telegram says "Studio edit synced into Logseq block …".
- Show **Logseq**: the block now has the Studio wording.
- Point: if both sides change between syncs, nothing gets overwritten. It posts one conflict notice and asks
  which side wins.

## 5. The privacy guard (30 s, optional)
- In Logseq, add `[[Some private page]]` to the post and run `sync now`.
- Telegram: "Not sending Logseq block … it has [[links]] or ((refs)) (they would leak private page titles)".
- Remove the link again. The next sync clears the refusal.
- Point: this is the bridge to the roadmap. Links will become blyg links or transclusions when the target is shared.

## 6. Publish, on my word only (1 min)
- **Reply `/publish`** to the preview in Telegram (or tick the `publish` checkbox on the block).
- Telegram: "Published: https://powerfantasy.xyz/blyg/t/<id>/"
- Show **Logseq**: `blyg-url` is filled, `publish` is ticked, and a "Published (Hermes, …)" note is under the block.
- Open the **public URL** in the browser.

## 7. After publishing (30 s)
- Edit the block in Logseq once more and run `sync now`.
- Telegram: "Block … changed after it was published … a revision needs a change note". Published posts are
  never revised silently.

## 8. Where it's going (1 min, show the repo README)
- Links between shared notes become blyg links. Embeds and block refs become transclusions (`![[blyg-id]]`).
- A whole page becomes a thread that quotes its blocks.
- Living pages: each meaningful change becomes a new version with a change note that Hermes drafts and I approve.
- Stable block UUID <-> blyg-id mapping across renames and moves.
- The sync script itself has no LLM: it's a cron job plus the Logseq CLI. Hermes is the Telegram and agent layer.

## If something stalls
- No preview after `post:`: say "check the blyg sync" and switch to a post that is already live, e.g.
  https://powerfantasy.xyz/blyg/f/101nwxp0q7zjjc4v27kmgxhm9t/ (written in Studio, pulled into Logseq, published).
- If Logseq is mid-edit, the wrapper holds writes to the block you're typing in. Click out of the block, then sync again.
- Afterwards: the demo post can stay up, or Hermes can withdraw it.
