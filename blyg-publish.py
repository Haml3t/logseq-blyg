#!/usr/bin/env python3
"""logseq-blyg: two-way sync between a Logseq DB graph and a Blygger Studio blyg. WIP. No LLM.

Logseq side: a block tagged #BlygPost becomes a Studio DRAFT. Rendering (v2, 2026-12-09):
- root title = first paragraph; each direct child = one more paragraph (`## X` children are headings, as is a
  child with the `heading` property); the children of a direct child render under it as a nested markdown list.
  The agent's own #AI-GENERATED blocks and property-value blocks are skipped at every level.
- a [[ref]] / ((ref)) to another #BlygPost becomes a blyg link `[[<blyg-id> | <post title>]]` once that post is
  public; until then its title is plain text and the link is 'pending' (it turns into a link, and the referrer is
  republished, when the target goes public).
- a native EMBED ({{embed ((uuid))}}) of another #BlygPost becomes a QUOTE on its own paragraph (inside a list it
  ends the list there; the list resumes after it) once that post is public: a PASSAGE quote of the post's live body
  without its generated 'Linked from' section (title line included): `![[<blyg-id> | <title>]]` followed by `> `
  lines, one per block of Studio's plain-text projection of the live version (Studio matches a passage by that
  plain text and publishes it as plain paragraphs, so lists/headings/link anchors inside show as plain text). If the
  live body has a formula or itself quotes other posts (a passage would flatten them), it stays a whole-post
  transclusion `![[<blyg-id> | <title>]]` (with that post's 'Linked from'), with one notice. Until the target is
  public it renders exactly like a pending link (plain title, same place); the referrer is republished
  ('Quoted: <title>') when the target goes public. Studio resolves quotes in threads only and pins the target's
  version at the referrer's publish.
  A native EMBED of a NON-post block INLINES that block and its whole subtree at that spot, rendered exactly as if
  those blocks were the post's own children there (same headings/lists/nesting; the embed block's own children
  follow the embedded ones; a `heading` property on the embed block makes the inlined block a heading, so a section
  can be styled for the post without touching the source). Embedding into a post is the author's opt-in to publish
  that content. Embeds inside
  the inlined subtree resolve the same way (post -> transclusion, non-post -> inline); #AI-GENERATED and
  property-value blocks in it are skipped; a cycle or more than `embed_depth` (config, default 8) nested inline
  embeds refuses the post. The inlined text is part of the canon, so editing the source blocks updates the post
  (drafts, staged, living). A Studio edit inside an inlined region can't be mapped back: one notice (structured).
  EXCEPT when the embedded block lives inside ANOTHER post (a descendant of a #BlygPost block, or any block of a
  page post) that is PUBLIC: then it renders as a passage quote of that post holding exactly the block's text and
  subtree as that post renders it (computed with Studio's own renderer, POST /preview, and found in the post's live
  version; else it stays inlined, with one notice). The canon is the same either way; on a public referrer the
  switch inline <-> passage goes through its publish-mode like an edit (staged -> staged + review), never live
  on its own. State flag `whole_quotes: true` on a record = temporary hold: that post keeps the pre-passage
  rendering (whole-post quotes, inlining), e.g. a public post whose text must not change until its owner agrees.
  Embeds of pages (and refs [[...]]/((...)) to non-post blocks) still go through the link review gate. A state record with
  `legacy_embeds: true` keeps rendering its embeds as links (escape hatch for a public post whose text must not
  change; no record needed it at the switch, since the only post embeds were the hub's, migrated to ref blocks).
- a [[ref]] / ((ref)) / #[[tag]] to anything that is NOT a #BlygPost holds the whole post (LINK REVIEW GATE):
  one #Question per (post, target) under the inbox block + one Telegram message. Answer with a reply block under
  the question containing `placeholder`, `text` or `remove`, or `blyg-publish.py link <post> <target> <choice>`.
  placeholder = a new #BlygPost 'Placeholder: more about this soon.' on today's journal (related = target),
  linked instead and published together with the referrer (at once if the referrer is already public);
  text = the target's title as plain text; remove = drop the link text. Decisions stick (state `gate`).
- BACKLINKS: every post gets a final `## Linked from` section listing the PUBLIC posts that link to it. It is
  generated at push time only: stripped on pull (never lands in Logseq) and excluded from content hashes.
  A backlink-only change on a public post is published automatically with the note 'Linked from: <title>' (any
  mode); a link that turns live (target published) likewise with 'Linked: <title>'. A backlink republish starts
  from the LIVE text, so unpublished Logseq/staged edits never leak with it.

- PAGE POSTS: a PAGE tagged #BlygPost is a post too: title line = page title, body = the page's top-level blocks
  and their subtrees in page order, rendered like a block post's children. On pages tagged with a config
  `page_skip.tags` class (or one extending it; default Playbook) the heading blocks named in `page_skip.headings`
  (default 'Execution log') are skipped with their subtree. Post state (blyg-id, publish, publish-mode, ...) lives
  as page properties; the agent's notes go as #AI-GENERATED top-level blocks at the end of the page. A ref to the
  page links the post. Page posts are always structured for the pull (word edits, otherwise one notice). After the
  first publish an unset publish-mode on a PAGE post means `staged` (block posts keep `manual`).
- EXCLUSIONS: a block tagged #NoBlyg (config tags.no_blyg) is left out with its subtree, in any post and inside
  embedded subtrees. On page posts tagged with a config `auto_noblyg.tags` class (or one extending it; default
  Playbook, so #Recipe too) the sync tags the 'Execution log' heading #NoBlyg itself (visible in Logseq). Agent notes
  are #AI-GENERATED; as a BACKSTOP a block whose text starts with 'Draft (Hermes', 'Ingested (Hermes', 'Reviewed
  (Hermes', 'Result (Hermes', 'Built (Hermes' or 'Question (Hermes' (optionally after a status word) is left out
  even without the tag, with one warning (and the tag is added when that can't drop the block's refs).
  The draft preview, the staged review message and the post's 'Draft (Hermes ...)' note list every excluded block
  (id, first 50 chars, reason) and the rendered block count; the note is edited in place when that changes.
- LABELED REFS: `[label]([[uuid]])`, `[label](((uuid)))`, `[label]([[Page title]])` render with the author's label
  (`[[<id> | label]]`, plain label while pending / gated). A ref to a page that holds exactly one #BlygPost block
  titled like the page (a stub post) counts as a ref to that post.

After publish, per-post `publish-mode` (choice manual (default) | staged | living) + checkbox `hold`:
- manual: Logseq edits to a published post -> one notice, nothing revised (a revision needs a change note).
- staged (or living + hold): Logseq edits PATCH the public item (Studio 'dirty' = staged, not live) and a review
  message (word diff vs the live version + proposed change note) goes to the drafts topic, at most one new
  message per post per 30 min (newer changes edit it). Release with `/publish` (-> `blyg-publish.py publish
  <id> [--note '...']`) or tick the block's `publish-changes` checkbox (uses the proposed note).
- living: once the Logseq text has been stable for 10 min -> PATCH + publish with a deterministic note:
  'Added: <new linked posts>' / 'Edited: <section headings touched>' / 'Updated'.
Series: a #BlygPost with `series` = hub block and `post-kind` (Dev log | Module) is, once public, added under the
hub's matching heading (config series_headings) as a REF block `[[uuid]]` (= a link), added to the series hopper
(config series_hoppers), and the 'Coming soon.' child of that heading is removed. A living hub then republishes
itself ('Added: <title>'). Per hub, config series_hubs {"<hub>": {"headings": {"Module": ""}, "transclude": true}}
overrides the heading per kind ("" = directly under the hub block) and adds a native EMBED instead (= transclusion).
Structured posts (links/embeds/nesting, page posts): a Studio edit that only changes words inside paragraphs/list
items that map 1:1 to plain Logseq leaf blocks is applied to those blocks. Anything bigger goes to the STRUCTURAL
PULL: the render's paragraphs/list items (units, each tied to one block) are aligned with Studio's (exact runs, then
the most similar pairs); changed text -> that block is updated (links are anchors: same target required, a new label
-> labeled ref `[label]([[x]])`, a pending link's plain title must stay); a new paragraph/item -> a new block at that
spot; a removed one -> SOFT delete: the block (with its subtree) moves under 'Removed in Studio (<date>)' (tagged
#NoBlyg + #AI-GENERATED) at the end of the post, never deleted; a changed nesting -> blocks move. The plan is applied
only if the simulated tree renders exactly to Studio's text. Edits inside inlined or quoted text, new quotes, links
to unknown items, a page post's title -> one notice. Both sides edited -> one conflict notice, nothing written.
Round trip (2026-12-09): the pull's escapes (`#word`, `[[`, `((` get a zero-width space) are undone on push; Studio
links `[[id | label]]` live in Logseq as `[label](<item url>)` and go back as `[[id | label]]`; a quote paragraph
keeps its Studio markdown in the hidden `blyg-src` property and goes back verbatim unless its Logseq text was edited
(then one notice; the rest of the post still syncs). A post is `lossy` (one-way) only when a paragraph can't make the
trip (e.g. a link whose URL can't be found).

Also: Telegram previews in a 'Blyg drafts' topic, `/publish` replies, `capture <text>`, and the Studio -> Logseq
pull (posts written in Studio land on their journal day). Refuses empty text and unresolvable [[...]].

Usage: blyg-publish.py [sync]            (cron, every 5 min; prints nothing when idle)
       blyg-publish.py publish <blyg-id|block-id> [--note '...']   (draft -> public, or release staged changes)
       blyg-publish.py link <post-block> <target-id> placeholder|text|remove
       blyg-publish.py capture <text>     (new #BlygPost on today's journal + draft + preview)
       blyg-publish.py pull | --dry-run
Env: BLYG_QUIET=1 (no Telegram, print only), BLYG_ONLY=<block,block> (sync only these posts; no new pulls).
Config: $BLYG_CONFIG, else config.json next to this script, else ~/.config/logseq-blyg/config.json.
State: config "state" (default ~/.local/state/logseq-blyg/state.json), flock on <state>.lock."""
import datetime, difflib, hashlib, json, os, re, shlex, subprocess, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from blyg_api import call, CFG  # noqa: E402

G = CFG["graph"]
DRY = "--dry-run" in sys.argv
_argv = [a for a in sys.argv[1:] if a != "--dry-run"]
NOTE_ARG = None
if "--note" in _argv:
    _i = _argv.index("--note")
    NOTE_ARG = _argv[_i + 1] if _i + 1 < len(_argv) else ""
    del _argv[_i:_i + 2]
ARGS = _argv
QUIET = os.environ.get("BLYG_QUIET") == "1"
ONLY = {int(x) for x in os.environ.get("BLYG_ONLY", "").split(",") if x.strip()}
STATE = os.path.expanduser(CFG.get("state", "~/.local/state/logseq-blyg/state.json"))
TAG = CFG["tags"]["post"]            # db id of the #BlygPost tag
AI = CFG["tags"]["ai_generated"]     # db id of the #AI-GENERATED tag (agent notes, never sent)
P = CFG["properties"]                # user.property/<name>-<suffix> idents in your graph
ACK, PUB, BID, BURL = P["ack"], P["publish"], P["blyg_id"], P["blyg_url"]
MODE, HOLD, PCH = P.get("publish_mode"), P.get("hold"), P.get("publish_changes")
SERIES, KIND, RELATED = P.get("series"), P.get("post_kind"), P.get("related")
BSRC = P.get("blyg_src")             # hidden text property: original Studio markdown of a quote paragraph
QCFG = CFG.get("questions", {})      # {"parent": block id, "tags": [tag ids]}
SERIES_HEADINGS = CFG.get("series_headings", {"Dev log": "Dev logs", "Module": "Module docs"})
SERIES_HOPPERS = {str(k): v for k, v in CFG.get("series_hoppers", {}).items()}
SERIES_HUBS = {str(k): v for k, v in CFG.get("series_hubs", {}).items()}   # per hub: {"headings": {kind: h}, "transclude"}
EMBED_CMD = CFG.get("embed_cmd")     # e.g. "python3 ~/bin/hl_embed.py" (args: graph parent linked)
CHAT = str(CFG.get("telegram", {}).get("chat_id", ""))   # empty = no Telegram, print only
SITE = CFG["site"].rstrip("/")
TZ = datetime.timezone(datetime.timedelta(hours=CFG.get("utc_offset_hours", 0)))
LSQ = CFG.get("logseq_cmd", "logseq")                  # e.g. "lsq" or "logseq"
LSQ_SSH = CFG.get("logseq_ssh_host")                   # run the CLI over ssh on this host, or locally if unset
AGENT = CFG.get("agent_name", "the agent")              # who runs /publish replies, named in messages
UA = CFG.get("user_agent", "logseq-blyg/0.1 (+https://github.com/Haml3t/logseq-blyg)")
FRAGMENT_CAP = 1000
EMBED_DEPTH = int(CFG.get("embed_depth", 8))           # max nested inline embeds of non-post blocks
AUTO_NOBLYG = CFG.get("auto_noblyg", {"tags": ["Playbook"], "headings": ["Execution log"]})
NOBLYG_CFG = CFG["tags"].get("no_blyg")                 # db id or ident (e.g. "user.class/NoBlyg-xxxx") of #NoBlyg
NOBLYG = [None]                                        # resolved db id (posts() fills it each run)
BACKSTOP = re.compile(r"^(?:(?:TODO|DOING|DONE|NOW|LATER|WAITING|NEXT|CANCEL(?:L)?ED|IN-PROGRESS|Todo|Doing|Done|Next)"
                      r"\s+)?(?:Draft|Ingested|Reviewed|Result|Built|Question) \(Hermes")
PAGE_POSTS = set()                                     # post ids that are pages (filled by posts())
SETTLE = int(CFG.get("living_settle_s", 600))          # living: publish after the text is stable this long
REVIEW_EVERY = int(CFG.get("review_every_s", 1800))    # staged: at most one new review message per post per 30 min
PLACEHOLDER_TEXT = "Placeholder: more about this soon."
BACKLINK_HEAD = "## Linked from"


def sh(cmd):
    argv = ["ssh", LSQ_SSH, cmd] if LSQ_SSH else ["bash", "-c", cmd]
    return subprocess.run(argv, capture_output=True, text=True, timeout=300)


def L(*a):
    cmd = "HL_JOB=blyg-publish %s " % LSQ + " ".join(shlex.quote(x) for x in a) + " --graph %s -o json" % shlex.quote(G)
    d = {}
    for i in range(3):
        r = sh(cmd)
        try:
            d = json.loads(r.stdout or r.stderr)
        except Exception:
            d = {"status": "raw", "out": (r.stdout + r.stderr)[:300]}
        if d.get("status") == "ok":
            dd = d["data"]
            return dd.get("result", dd) if isinstance(dd, dict) else dd
        if "frozen" in json.dumps(d):      # the author is editing this block: next tick
            raise RuntimeError("frozen")
        time.sleep(3 * (i + 1))
    raise RuntimeError("logseq error: %s" % str(d)[:300])


def q(s, i=None):
    return L("query", "--query", s, *(["--inputs", i] if i else []))


def tok():
    t = os.environ.get("TELEGRAM_BOT_TOKEN")
    if t:
        return t
    envf = os.path.expanduser(CFG.get("env_file", "~/.env"))
    try:
        return next((l.split("=", 1)[1].strip().strip('"') for l in open(envf) if l.startswith("TELEGRAM_BOT_TOKEN=")), None)
    except OSError:
        return None


def tg(method, **p):
    data = urllib.parse.urlencode({"chat_id": CHAT, **p}).encode()
    return json.loads(urllib.request.urlopen("https://api.telegram.org/bot%s/%s" % (tok(), method), data, timeout=20).read())


def load():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"posts": {}}


def save(s):
    if DRY:
        return
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    json.dump(s, open(tmp, "w"), indent=1, sort_keys=True)
    os.replace(tmp, STATE)


def topic(st):
    if not st.get("topic"):
        r = tg("createForumTopic", name="Blyg drafts")
        st["topic"] = r["result"]["message_thread_id"]
        save(st)
        tg("sendMessage", message_thread_id=st["topic"], text=(
            "Blyg drafts. Each #BlygPost block in Logseq (or a message here starting with 'post:') becomes a Studio "
            "draft, and I post a preview here. Reply /publish to a preview to publish it, or tick 'publish' on the "
            "block. Nothing goes public without that."))
    return st["topic"]


def say(st, text):
    """Print + post to the drafts topic. Returns the Telegram message id (or None)."""
    print(text)
    if DRY or QUIET or not CHAT:
        return None
    try:
        r = tg("sendMessage", message_thread_id=topic(st), text=text, disable_web_page_preview="true")
        return r.get("result", {}).get("message_id")
    except Exception as e:
        print("telegram send failed: %s" % e, file=sys.stderr)
        return None


def tg_edit(mid, text):
    if DRY or QUIET or not CHAT or not mid:
        return False
    try:
        tg("editMessageText", message_id=mid, text=text, disable_web_page_preview="true")
        return True
    except Exception:
        return False


def tg_delete(mid):
    if DRY or QUIET or not CHAT or not mid:
        return
    try:
        tg("deleteMessage", message_id=mid)
    except Exception:
        pass


def today():
    return datetime.datetime.now(TZ).date()


def stamp():
    """'Wed Dec 9, 14:05 ET'-style local time for notes."""
    n = datetime.datetime.now(TZ)
    return n.strftime("%a %b ") + str(n.day) + n.strftime(", %H:%M") + " " + CFG.get("tz_label", "ET")


def shash(md):
    return hashlib.sha256((md or "").encode()).hexdigest()[:16]


def url(item):
    return "%s/%s/%s/" % (SITE, "f" if item.get("kind") == "fragment" else "t", item["id"])


# ---------------------------------------------------------------------------------------------------------------
# BACKLINK SECTION helpers (pure)
_BL = re.compile(r"\n\n" + re.escape(BACKLINK_HEAD) + r"\n\n((?:- [^\n]*\n?)+)\s*$")


def split_backlinks(md):
    """-> (body, section). body keeps its trailing newline; section is '' when absent (md returned unchanged)."""
    md = md or ""
    m = _BL.search(md)
    if not m:
        return md, ""
    return md[:m.start()].rstrip("\n") + "\n", md[m.start():].strip("\n")


def strip_backlinks(md):
    return split_backlinks(md)[0]


def sshash(md):
    """Studio-content hash with the generated backlink section excluded."""
    return shash(strip_backlinks(md))


def backlink_section(refs):
    """refs = [(blyg_id, title)] -> markdown section ('' when none)."""
    if not refs:
        return ""
    return BACKLINK_HEAD + "\n\n" + "\n".join("- [[%s | %s]]" % (i, label(t)) for i, t in refs)


def join_section(body, section):
    if not section:
        return body if (body or "").endswith("\n") else (body or "") + "\n"
    return (body or "").rstrip("\n") + "\n\n" + section + "\n"


# ---------------------------------------------------------------------------------------------------------------
# RENDER (pure; unit-tested in tests/test_sync.py)
REF = re.compile(r"(#?)\[\[([^\[\]]+?)\]\]|\(\(([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\)\)")
_UU = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# Logseq labeled link: [label]([[uuid or Page title]]) / [label](((uuid))); groups 1-3, then REF's groups 4-6
LREF = re.compile(r"(?<!!)\[([^\[\]\n]+)\]\((?:\[\[([^\[\]]+?)\]\]|\(\((" + _UU + r")\)\))\)|" +
                  REF.pattern.replace("(#?)", "(#?)", 1))
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
LINK = re.compile(r"\[\[\s*([0-9a-z]{20,32})\s*\|\s*([^\]]*?)\s*\]\]")
ZW = "\u200b"
# a markdown link to a blyg item page (any blyg: <origin>/t/<id>/ or /f/<id>/) <-> Studio's `[[<id> | label]]`
ITEM_URL = r"https?://[^\s()\[\]]+?/[tf]/([0-9a-z]{20,32})/"
MDLINK = re.compile(r"(?<!!)\[([^\[\]\n]+)\]\((" + ITEM_URL + r")\)")


def escape_ls(t):
    """Studio text -> Logseq-safe text: `#word` / `[[` / `((` would become tags/refs, so a zero-width space goes in."""
    t = t.replace("[[", "[" + ZW + "[").replace("((", "(" + ZW + "(")
    return re.sub(r"(^|\s)#(?=\w)", "\\1#" + ZW, t)


def unescape_ls(t):
    """Inverse of escape_ls: drops exactly the zero-width spaces it inserted, no others."""
    t = t.replace("[" + ZW + "[", "[[").replace("(" + ZW + "(", "((")
    return re.sub(r"(^|\s)#" + ZW + r"(?=\w)", r"\1#", t)


def studio_text(t, links=True):
    """Author text from a Logseq block -> Studio markdown: item-page markdown links become blyg links (unless
    links=False: the post's Studio text uses such markdown links literally), the pull's zero-width escapes come
    out. Pure inverse of the pull's link/escape rewrites (round trip is byte-identical)."""
    if links:
        t = MDLINK.sub(lambda m: "[[%s | %s]]" % (m.group(3), m.group(1)), t)
    return unescape_ls(t)


def literal_md_links(studio_md):
    """True if Studio's text itself writes markdown links to item pages: then Logseq markdown links in that post
    are kept as markdown links on push (not turned into blyg links)."""
    return bool(MDLINK.search(strip_backlinks(studio_md or "")))


def label(title):
    """Link label for a post: its first line, zero-width spaces dropped, <= 60 chars at a word boundary."""
    t = (title or "").replace("\u200b", "").split("\n")[0].strip()
    t = re.sub(r"\s*#\[\[[^\]]*\]\]", "", t).replace("|", "-").replace("[", "(").replace("]", ")").strip()
    if len(t) > 60:
        cut = t[:60].rsplit(" ", 1)[0]
        t = (cut if len(cut) > 20 else t[:60]).rstrip(" ,;:-") + "..."
    return t


# ---------------------------------------------------------------------------------------------------------------
# PASSAGE QUOTES (pure). Studio (worker.js src/transclusion.ts) matches a passage quote by PLAIN TEXT: the quoted
# `>` lines are rendered to HTML, cut into blocks at </p>, </li>, </h1-6>, </blockquote>, <br>..., tags dropped,
# entities decoded, whitespace collapsed, empty blocks dropped, blocks joined by '\n'; that string must occur in the
# same projection of the target version's stored HTML. It is published as plain text, one <p> per block (so lists,
# headings and link anchors inside a passage show as plain paragraphs). A passage can't touch a formula.
_BLOCK_BOUNDARY = re.compile(r"</(?:p|h[1-6]|li|blockquote|pre|div|tr|section|article)>|<br\s*/?>", re.I)
_SCRIPTS = re.compile(r"<(script|style)\b[^>]*>[\s\S]*?</\1\s*>", re.I)


def _decode_entities(s):
    for a, b in (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'"), ("&apos;", "'"), ("&nbsp;", " "),
                 ("&hellip;", "\u2026"), ("&mdash;", "\u2014"), ("&ndash;", "\u2013"), ("&ldquo;", '"'),
                 ("&rdquo;", '"'), ("&lsquo;", "'"), ("&rsquo;", "'"), ("&amp;", "&")):
        s = s.replace(a, b)
    return s


def selection_text(html):
    """Port of Studio's selectionText(): the plain-text projection passages are matched against."""
    t = _decode_entities(re.sub(r"<[^>]+>", "", _BLOCK_BOUNDARY.sub("\0", _SCRIPTS.sub(" ", html or ""))))
    return "\n".join(x for x in (re.sub(r"\s+", " ", seg).strip() for seg in t.split("\0")) if x)


def body_html(html):
    """A post's stored HTML without the generated '## Linked from' section (always last)."""
    i = (html or "").rfind("<h2>%s</h2>" % BACKLINK_HEAD[3:])
    return html[:i] if i >= 0 else (html or "")


_QESC = re.compile(r"([\\`*_\[\]<>!~|$&{}])")


def quote_md(sel):
    """Selection text -> the `>` lines of a passage quote (one block per line, blank `>` lines between, like
    Studio's own quoteLines()). Markdown-active characters are backslash-escaped so the lines render back to
    exactly `sel` (the sync checks that through Studio's /preview in e2e)."""
    out = []
    for ln in sel.split("\n"):
        t = _QESC.sub(r"\\\1", ln)
        t = re.sub(r"^(#|[-+=])", r"\\\1", t)                 # heading / list / thematic-break / setext starts
        t = re.sub(r"^(\d+)([.)])", r"\1\\\2", t)               # ordered-list start
        out.append("> " + t)
    return "\n>\n".join(out)


def passage_body(bid, title, sel):
    return "![[%s | %s]]\n%s" % (bid, label(title), quote_md(sel))


class Ctx:
    """What the renderer needs to know about the graph + Studio.
    posts: {block: {"title", "bid"}}; status: {blyg-id: 'public'|'draft'|...}; ents: {uuid or lowercased title:
    (db id, title)} for refs; titles: {db id: title}; decisions: {(post, target): {"decision", "placeholder"}};
    tag_ids: inline #tags to drop (the post tag itself); blocks: {db id: node} for every non-post block an embed may
    inline (node = {id, title, heading, link, skip, children}).
    contain: {block id: post} for every block inside a post's tree (a page post's blocks too); passages:
    {(post, None|block): selection text} for public targets whose embed renders as a passage quote (None = the
    post's whole body minus 'Linked from'); why: {(post, None|block): reason} when it can't; whole_quotes: posts
    (state `whole_quotes`, a temporary hold) that keep the pre-passage rendering (whole-post quotes, inlining)."""

    def __init__(self, posts=None, status=None, ents=None, titles=None, decisions=None, tag_ids=(), keep_md=(),
                 quotes=None, legacy_embeds=(), blocks=None, page_posts=None, contain=None, passages=None, why=None,
                 whole_quotes=()):
        self.posts, self.status = posts or {}, status or {}
        self.ents, self.titles = ents or {}, titles or {}
        self.decisions, self.tag_ids = decisions or {}, set(tag_ids)
        self.keep_md = set(keep_md)     # posts whose item-page markdown links stay markdown (literal_md_links)
        self.quotes = quotes or {}      # {post: {shash(src): shash(text shown at pull)}} (state posts[].quotes)
        self.legacy_embeds = set(legacy_embeds)   # posts (state `legacy_embeds`) whose embeds still render as links
        self.blocks = blocks or {}      # non-post blocks by db id (with children): native embeds of these inline
        self.page_posts = page_posts or {}   # {page id: [post blocks on it]}: a ref to a stub post's page = that post
        self.contain = contain or {}
        self.passages = passages or {}
        self.why = why or {}
        self.whole_quotes = set(whole_quotes)

    def public(self, post):
        bid = (self.posts.get(post) or {}).get("bid")
        return bool(bid) and self.status.get(bid) == "public"


class Render:
    def __init__(self):
        self.canon = self.body = ""
        self.links, self.live, self.pending, self.gate, self.problems = [], [], [], [], []
        self.nested, self.nkids = False, 0
        self.quote_edits = []           # blocks holding a Studio quote whose Logseq text was edited since the pull
        self.inlined = []               # non-post blocks whose subtree was inlined by a native embed
        self.excluded = []              # [(block id, first 50 chars, reason)] left out (AI note / #NoBlyg / backstop)
        self.nblocks = 0                # blocks rendered (root + every non-excluded block, inlined ones included)
        self.passages = []              # posts quoted by passage because a block inside them is embedded (A2)
        self.notes = []                 # embeds that fell back to inlining / whole quotes, and why
        self.units = []                 # rendered paragraphs/list items in order (structural pull), see _unit()
        self.frags = {}                 # {block id: markdown of that block + subtree as rendered here, dedented}


def _post_link(r, target, ctx, canon_parts, body_parts, lab=None):
    """lab = the author's own link label ([label]([[ref]])); default label = the target post's title."""
    p = ctx.posts[target]
    bid = p.get("bid")
    canon_parts.append("[%s]([[post:%d]])" % (lab, target) if lab else "[[post:%d]]" % target)
    if target not in r.links:
        r.links.append(target)
    shown = label(lab) if lab else label(p["title"])
    if bid and ctx.status.get(bid) == "public":
        body_parts.append("[[%s | %s]]" % (bid, shown))
        if target not in r.live:
            r.live.append(target)
    else:
        body_parts.append(shown)
        if target not in r.pending:
            r.pending.append(target)


def _post_quote(r, target, ctx, canon_parts, body_parts, post=None):
    """A native embed of a post: once public, a PASSAGE quote of the target's body without its generated 'Linked
    from' section (title line included) when ctx.passages has it, else a whole-post transclusion `![[id | label]]`;
    until then the same plain title a pending link shows. -> True when it rendered as a live quote."""
    p = ctx.posts[target]
    bid = p.get("bid")
    canon_parts.append("[[quote:%d]]" % target)
    if target not in r.links:
        r.links.append(target)
    if bid and ctx.status.get(bid) == "public":
        sel = None if post in ctx.whole_quotes else ctx.passages.get((target, None))
        if sel:
            body_parts.append(passage_body(bid, p["title"], sel))
        else:
            body_parts.append("![[%s | %s]]" % (bid, label(p["title"])))
            if post not in ctx.whole_quotes and (target, None) in ctx.why:
                r.notes.append("embed of post %d quotes the whole post: %s" % (target, ctx.why[(target, None)]))
        if target not in r.live:
            r.live.append(target)
        return True
    body_parts.append(label(p["title"]))
    if target not in r.pending:
        r.pending.append(target)
    return False


def page_post(target, title, ctx):
    """A page that holds exactly one #BlygPost block whose title equals the page title (a stub post) -> that post."""
    c = ctx.page_posts.get(target) or []
    t = (title or "").strip().casefold()
    hit = [b for b in c if (ctx.posts[b]["title"] or "").strip().casefold() == t]
    return hit[0] if len(c) == 1 and hit else None


def _target(r, post, target, title, ctx, canon_parts, body_parts, lab=None):
    """A link to `target` (db id) from `post`: blyg post link (also via a stub post's page), or the review gate."""
    if target in ctx.posts:
        return _post_link(r, target, ctx, canon_parts, body_parts, lab)
    pp = page_post(target, title, ctx)
    if pp and pp != post:
        return _post_link(r, pp, ctx, canon_parts, body_parts, lab)
    canon_parts.append("[%s]([[ref:%d]])" % (lab, target) if lab else "[[ref:%d]]" % target)
    shown = label(lab) if lab else label(title)
    d = ctx.decisions.get((post, target)) or {}
    dec = d.get("decision")
    if dec == "text":
        body_parts.append(shown)
    elif dec == "remove":
        body_parts.append("")
    elif dec == "placeholder" and d.get("placeholder") in ctx.posts:
        _post_link(r, d["placeholder"], ctx, [], body_parts, lab)
    elif dec == "placeholder":
        body_parts.append(shown)             # placeholder block not created yet: plain title meanwhile
    else:
        if all(g[0] != target for g in r.gate):
            r.gate.append((target, title))
        body_parts.append(shown)


def conv(r, post, text, ctx):
    """Inline text -> (canon, body). [[uuid]] / ((uuid)) / #[[uuid]] refs resolve via ctx.ents."""
    canon, body, pos, removed = [], [], 0, False
    links = post not in ctx.keep_md
    for m in LREF.finditer(text):
        canon.append(text[pos:m.start()])
        body.append(studio_text(text[pos:m.start()], links))
        pos = m.end()
        lab = m.group(1)                             # labeled link: [label]([[x]]) / [label](((uuid)))
        key = (m.group(3) or (m.group(2) or "").strip()) if lab else (m.group(6) or (m.group(5) or "").strip())
        ent = ctx.ents.get(key) if UUID.match(key) else ctx.ents.get(key.lower())
        if not ent:
            r.problems.append("unresolved link %s" % m.group(0))
            canon.append(m.group(0))
            body.append(m.group(0))
            continue
        tid, title = ent
        if not lab and m.group(4) and tid in ctx.tag_ids:       # inline #BlygPost tag: not content
            removed = True
            continue
        n = len(body)
        _target(r, post, tid, title, ctx, canon, body, lab)
        removed = removed or body[n:] == [""]
    canon.append(text[pos:])
    body.append(studio_text(text[pos:], links))
    c, b = "".join(canon), "".join(body)
    if removed:
        b = re.sub(r"[ \t]{2,}", " ", b)
        b = re.sub(r" ([,.;:!?)])", r"\1", b)
    return c.strip(), b.strip()


def _quote(r, post, n, title, c, ctx):
    """A block carrying blyg-src (a Studio quote paragraph): Studio gets the saved original verbatim. If the shown
    text was edited in Logseq since the pull, the original still goes out and the edit is reported."""
    src = n.get("src")
    if ctx.quotes.get(post, {}).get(shash(src)) != shash((title or "").strip()):
        r.quote_edits.append(n.get("id", "root"))
    return c, src.strip()


def _excl(r, n):
    """Record an excluded block (agent note, #NoBlyg, backstop); property-value blocks aren't content: not listed."""
    if n.get("excl") and all(e[0] != n.get("id") for e in r.excluded):
        t = re.sub(r"\s+", " ", n.get("title") or "").strip()
        r.excluded.append((n.get("id"), t[:50] + ("..." if len(t) > 50 else ""), n["excl"]))


def _expand(r, post, nodes, ctx, path, depth):
    """Inline native embeds of NON-post blocks: the embed node becomes a copy of the embedded block whose children
    are the embedded block's subtree followed by the embed node's own children, exactly as if they had been written
    there (`nsub` = how many leading children came from the embedded block; `embed_id` = the embed block). Recurses
    into the inlined subtree (path = embedded ids on this chain: cycle guard; depth cap).
    A2: when the embedded block lives inside ANOTHER post that is public (ctx.contain) and ctx.passages has its
    text, the copy carries `pq` = (that post, selection) and renders as a passage quote of that post instead."""
    out = []
    for n in nodes:
        lk = n.get("link")
        if n.get("skip"):
            out.append(n)
            continue
        if not lk or lk in ctx.posts or lk not in ctx.blocks:
            out.append(dict(n, children=_expand(r, post, n.get("children", []), ctx, path, depth)) if n.get("children") else n)
            continue
        if lk in path:
            r.problems.append("embed cycle at block %d" % lk)
            continue
        if depth >= EMBED_DEPTH:
            r.problems.append("embeds nested deeper than %d at block %d" % (EMBED_DEPTH, lk))
            continue
        t = ctx.blocks[lk]
        if lk not in r.inlined:
            r.inlined.append(lk)
        own = _expand(r, post, n.get("children", []), ctx, path, depth)
        if t.get("skip"):                 # an agent note / property block: nothing to inline; the embed's children stay
            _excl(r, t)
            out.extend(own)
            continue
        # the embed block's own `heading` property styles the inlined block (the source block stays untouched)
        v = {"id": t.get("id", lk), "title": t.get("title") or "", "heading": n.get("heading") or t.get("heading"),
             "link": t.get("link"), "embed_id": n.get("id"),
             "skip": False, "inline": True, "children": list(t.get("children", []))}
        if v["link"]:                     # embed of an embed: resolve the chain one level further
            got = _expand(r, post, [v], ctx, path | {lk}, depth + 1)
            if got:
                last = got[-1]
                got[-1] = dict(last, children=last.get("children", []) + own,
                               nsub=last.get("nsub", len(last.get("children", []))) if last.get("inline") else 0)
                if not last.get("inline"):
                    got[-1]["embed_id"] = n.get("id")
            out.extend(got)
            continue
        T = ctx.contain.get(lk)
        if T is not None and T != post and T in ctx.posts and ctx.public(T) and post not in ctx.whole_quotes:
            sel = ctx.passages.get((T, lk))
            if sel:
                v["pq"] = (T, sel)
            else:
                r.notes.append("embedded block %d is inlined, not quoted from post %d: %s"
                               % (lk, T, ctx.why.get((T, lk), "passage unavailable")))
        sub = _expand(r, post, v["children"], ctx, path | {lk}, depth + 1)
        v["children"], v["nsub"] = sub + own, len(sub)
        out.append(v)
    return out


def _node_text(r, post, n, ctx):
    """-> (canon, body); body of a live transclusion starts with '![['."""
    if n.get("link"):
        canon, body = [], []
        if n["link"] in ctx.posts and post not in ctx.legacy_embeds:
            _post_quote(r, n["link"], ctx, canon, body, post)
        else:
            _target(r, post, n["link"], ctx.titles.get(n["link"], ""), ctx, canon, body)
        return "".join(canon), "".join(body)
    c, b = conv(r, post, n.get("title") or "", ctx)
    if n.get("src"):
        return _quote(r, post, n, n.get("title"), c, ctx)
    return c, b


def _pq_body(r, n, ctx):
    """A2: the passage quote replacing an inlined block (n['pq'] = (post, selection))."""
    T, sel = n["pq"]
    if T not in r.passages:
        r.passages.append(T)
    for lst in (r.links, r.live):
        if T not in lst:
            lst.append(T)
    return passage_body(ctx.posts[T]["bid"], ctx.posts[T]["title"], sel)


def _heading(n, text):
    h = n.get("heading")
    if text and isinstance(h, int) and h > 0 and not re.match(r"^#{1,6} ", text):
        return "#" * min(h, 6) + " " + text
    return text


def _unit(r, kind, n, depth, text, inl):
    """One rendered paragraph / list item, for the structural pull: kind title|para|item|quote, depth (-1 = a
    paragraph at the post's top level, else list depth), node, tid = the block that sits in the post's tree (the
    embed block for inlined/quoted content), inl = 'top' (an inlined embed's own block) | 'in' (inside it) | None."""
    r.units.append({"kind": kind, "depth": depth, "text": text, "node": n, "tid": n.get("embed_id") or n.get("id"),
                    "inl": inl})


def _split_kids(k):
    """-> (children that came from an inlined/quoted embed, the embed block's own children)."""
    kids = k.get("children", [])
    ns = k.get("nsub", len(kids)) if k.get("inline") else len(kids)
    return kids[:ns], kids[ns:]


def _list(r, post, kids, ctx, depth, cout, bout, region=False):
    for k in kids:
        if k.get("skip"):
            _excl(r, k)
            continue
        r.nblocks += 1
        c, b = _node_text(r, post, k, ctx)
        ind = "  " * depth
        start = len(bout)
        if c:
            cout.append(ind + "- " + c.replace("\n", "\n" + ind + "  "))
        pq = k.get("pq")
        if pq:
            b = _pq_body(r, k, ctx)
        inl = "in" if region else ("top" if k.get("inline") and not pq else None)
        if b and b.startswith("![[") and (pq or (k.get("link") in ctx.posts and post not in ctx.legacy_embeds)):
            bout.append(("para", b))      # a transclusion must sit on its own line: it breaks the list
            _unit(r, "quote", k, depth, b, inl)
        elif b:
            bout.append(ind + "- " + b.replace("\n", "\n" + ind + "  "))
            _unit(r, "item", k, depth, b, inl)
        sub, own = _split_kids(k)
        if pq:                            # the quoted subtree counts for the canon only
            _list(Render(), post, sub, ctx, depth + 1, cout, [], True)
        else:
            _list(r, post, sub, ctx, depth + 1, cout, bout, region or bool(k.get("inline")))
        _list(r, post, own, ctx, depth + 1, cout, bout, region)
        if k.get("id") is not None:
            r.frags[k["id"]] = _join_list([x if isinstance(x, tuple) else x[len(ind):] for x in bout[start:]])


def _join_list(lines):
    """List lines -> markdown; ('para', text) entries become their own paragraphs between list runs."""
    out, cur = [], []
    for x in lines:
        if isinstance(x, tuple):
            if cur:
                out.append("\n".join(cur))
                cur = []
            out.append(x[1])
        else:
            cur.append(x)
    if cur:
        out.append("\n".join(cur))
    return "\n\n".join(out)


def render(post, title, children, ctx, root_src=None):
    """post = block id, title = root title, children = [{title, heading, link, skip, src, children}] in order
    (src = blyg-src of a quote paragraph, root_src the same for the root block).
    -> Render: canon (status-independent text = what the author wrote; its hash is the Logseq-edit signal),
    body (markdown sent to Studio, without the backlink section), links/live/pending (post block ids),
    gate [(target id, title)], problems, units (for the structural pull), frags (per-block markdown)."""
    r = Render()
    if ctx.blocks:
        children = _expand(r, post, children, ctx, frozenset([post]), 0)
    c0, b0 = conv(r, post, title.strip(), ctx)
    if root_src:
        c0, b0 = _quote(r, post, {"src": root_src, "id": post}, title, c0, ctx)
    _unit(r, "title", {"id": post, "title": title, "src": root_src}, -1, b0, None)
    cparas, bparas = [c0], [b0]
    r.nblocks = 1
    for ch in children:
        if ch.get("skip"):
            _excl(r, ch)
            continue
        r.nkids += 1
        r.nblocks += 1
        if ch.get("link") or ch.get("inline") or any(not k.get("skip") for k in ch.get("children", [])):
            r.nested = True
        c, b = _node_text(r, post, ch, ctx)
        c = _heading(ch, c)
        pq = ch.get("pq")
        if pq:
            b = _pq_body(r, ch, ctx)
        if not b.startswith("![["):           # no heading marks on a transclusion line
            b = _heading(ch, b)
        if b:
            _unit(r, "quote" if b.startswith("![[") else "para", ch, -1, b,
                  "top" if ch.get("inline") and not pq else None)
        cl, bl = [], []
        sub, own = _split_kids(ch)
        if pq:
            _list(Render(), post, sub, ctx, 0, cl, [], True)
        else:
            _list(r, post, sub, ctx, 0, cl, bl, bool(ch.get("inline")))
        _list(r, post, own, ctx, 0, cl, bl, False)
        if c or cl:
            cparas.append("\n\n".join(x for x in [c, "\n".join(cl)] if x))
        if b or bl:
            bparas.append("\n\n".join(x for x in [b, _join_list(bl)] if x))
            if ch.get("id") is not None:
                r.frags[ch["id"]] = bparas[-1]
    if r.inlined:
        r.nested = True                   # inlined text maps to blocks outside the post: structured for the pull
    r.canon = "\n\n".join(p for p in cparas if p) + "\n"
    r.body = "\n\n".join(p for p in bparas if p) + "\n"
    if not r.body.strip():
        r.problems.append("empty text")
    return r


def problem(r):
    return "; ".join(sorted(set(r.problems))) if r.problems else None


# ---------------------------------------------------------------------------------------------------------------
# CHANGE NOTES + DIFF (pure)
def sections(md):
    """-> {heading: text} ('(intro)' for the part before the first heading)."""
    out, cur = {"(intro)": ""}, "(intro)"
    for line in (md or "").split("\n"):
        m = re.match(r"^#{1,6} (.+)$", line)
        if m:
            cur = m.group(1).strip()
            out.setdefault(cur, "")
            continue
        out[cur] = out.get(cur, "") + line + "\n"
    return {k: v.strip() for k, v in out.items()}


def link_ids(md):
    return [m.group(1) for m in LINK.finditer(md or "")]


def cap(s, n=200):
    return s if len(s) <= n else s[:n - 3].rstrip(" ,") + "..."


def auto_note(old_md, new_md):
    """Deterministic change note for living/staged posts (no LLM)."""
    old_b, new_b = strip_backlinks(old_md), strip_backlinks(new_md)
    old_ids = set(link_ids(old_b))
    added = []
    for m in LINK.finditer(new_b):
        if m.group(1) not in old_ids and m.group(2) not in added:
            added.append(m.group(2))
    if added:
        return cap("Added: " + ", ".join(added))
    so, sn = sections(old_b), sections(new_b)
    touched = [h for h in sn if so.get(h) != sn[h]] + [h for h in so if h not in sn]
    named = [h for h in touched if h != "(intro)"]
    if named:
        return cap("Edited: " + ", ".join(named))
    if touched:
        return "Edited: intro"
    return "Updated"


def live_note(old_md, new_md):
    """Note for links/transclusions that turned live: 'Linked: a, b; Quoted: c' ('' when none are new)."""
    old_ids = set(link_ids(old_md))
    linked, quoted = [], []
    for m in LINK.finditer(new_md or ""):
        if m.group(1) in old_ids:
            continue
        (quoted if m.start() > 0 and new_md[m.start() - 1] == "!" else linked).append(m.group(2))
    return "; ".join(x for x in ["Linked: " + ", ".join(linked) if linked else "",
                                 "Quoted: " + ", ".join(quoted) if quoted else ""] if x)


def backlink_note(old_section, new_section, link_note=""):
    old = dict(LINK.findall(old_section or ""))
    added = [t for i, t in LINK.findall(new_section or "") if i not in old]
    parts = [link_note] if link_note else []
    if added:
        parts.append("Linked from: " + ", ".join(added))
    elif (old_section or "") != (new_section or ""):
        parts.append("Updated links")
    return cap("; ".join(parts) or "Updated links")


def word_diff(old, new, limit=700):
    """Compact word-level diff: [-removed-] {+added+} with a few words of context."""
    a, b = (old or "").split(), (new or "").split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            seg = a[i1:i2]
            out.append(" ".join(seg) if len(seg) <= 8 else " ".join(seg[:3]) + " ... " + " ".join(seg[-3:]))
            continue
        if i2 > i1:
            out.append("[-" + " ".join(a[i1:i2]) + "-]")
        if j2 > j1:
            out.append("{+" + " ".join(b[j1:j2]) + "+}")
    s = " ".join(x for x in out if x)
    return s if len(s) <= limit else s[:limit] + " ..."


# ---------------------------------------------------------------------------------------------------------------
# GRAPH READS
def posts():
    rows = q('[:find ?b ?t ?u :in $ ?tag :where [?b :block/tags ?tag] [?b :block/title ?t] [?b :block/updated-at ?u]]',
             "[%d]" % TAG) or []

    def flag(ident):
        return set(q('[:find [?b ...] :in $ ?tag :where [?b :block/tags ?tag] [?b :%s true]]' % ident, "[%d]" % TAG) or []) if ident else set()

    def choice(ident):
        return dict(q('[:find ?b ?t :in $ ?tag :where [?b :block/tags ?tag] [?b :%s ?v] [?v :block/title ?t]]' % ident,
                      "[%d]" % TAG) or []) if ident else {}
    pub, hold, pch = flag(PUB), flag(HOLD), flag(PCH)
    mode, kind = choice(MODE), choice(KIND)
    bids = choice(BID)
    series = dict(q('[:find ?b ?s :in $ ?tag :where [?b :block/tags ?tag] [?b :%s ?s]]' % SERIES, "[%d]" % TAG) or []) if SERIES else {}
    pages = dict(q('[:find ?b ?pg :in $ ?tag :where [?b :block/tags ?tag] [?b :block/page ?pg]]', "[%d]" % TAG) or [])
    srcs = choice(BSRC)
    if isinstance(NOBLYG_CFG, int):
        NOBLYG[0] = NOBLYG_CFG
    elif NOBLYG_CFG:
        NOBLYG[0] = q('[:find ?c . :where [?c :db/ident :%s]]' % NOBLYG_CFG)
    pagep = set(q('[:find [?b ...] :in $ ?tag :where [?b :block/tags ?tag] [?b :block/name _]]', "[%d]" % TAG) or [])
    PAGE_POSTS.clear()
    PAGE_POSTS.update(pagep)
    skipp = set()
    if pagep and AUTO_NOBLYG.get("tags"):
        ext = q('[:find ?c ?e :where [?c :logseq.property.class/extends ?e]]') or []
        names = dict(q('[:find ?c ?t :where [?c :block/tags :logseq.class/Tag] [?c :block/title ?t]]') or [])
        want = {c for c, t in names.items() if t in AUTO_NOBLYG["tags"]}
        grew = True
        while grew:                      # classes extending a skip class, transitively
            new = {c for c, e in ext if e in want and c not in want}
            want |= new
            grew = bool(new)
        for b, t in q('[:find ?b ?t :in $ ?tag :where [?b :block/tags ?tag] [?b :block/name _] [?b :block/tags ?t]]',
                      "[%d]" % TAG) or []:
            if t in want:
                skipp.add(b)
    return {r[0]: {"title": r[1], "publish": r[0] in pub, "hold": r[0] in hold, "publish_changes": r[0] in pch,
                   "mode": (mode.get(r[0]) or ("staged" if r[0] in pagep else "manual")).lower(), "kind": kind.get(r[0]), "series": series.get(r[0]),
                   "bid": bids.get(r[0]), "page": pages.get(r[0], r[0]), "src": srcs.get(r[0]),
                   "is_page": r[0] in pagep, "skip_heads": r[0] in skipp} for r in rows}


def trees(ps):
    """One query for every block on the pages that hold posts (plus the pages of non-post blocks their native embeds
    point at, repeated for embeds inside those) -> ({post: children tree}, ents, titles, {db id: node})."""
    pages = sorted({p["page"] for p in ps.values()})
    if not pages:
        return {}, {}, {}, {}
    kids, ents, titles, nodes = {}, {}, {}, {}

    def fetch(pgs):
        rows = q('[:find (pull ?c [:db/id :block/title :block/order :logseq.property/heading {:block/parent [:db/id]} '
                 '{:block/link [:db/id :block/title]} {:block/tags [:db/id]} {:logseq.property/created-from-property [:db/id]} '
                 '{:block/refs [:db/id :block/uuid :block/title]}%s]) :in $ [?pg ...] :where [?c :block/page ?pg]]'
                 % (" {:%s [:block/title]}" % BSRC if BSRC else ""), json.dumps([pgs])) or []
        for (n,) in rows:
            tags = {t["db/id"] for t in n.get("block/tags") or []}
            h = n.get("logseq.property/heading")
            node = {"id": n["db/id"], "title": n.get("block/title") or "", "order": n.get("block/order") or "",
                    "heading": h if isinstance(h, int) else None, "link": (n.get("block/link") or {}).get("db/id"),
                    "skip": AI in tags or bool(n.get("logseq.property/created-from-property")), "children": [],
                    "excl": ("AI note" if AI in tags else "#NoBlyg" if NOBLYG[0] and NOBLYG[0] in tags else
                             "backstop" if BACKSTOP.match(n.get("block/title") or "") and
                             not n.get("logseq.property/created-from-property") else None),
                    "src": (n.get(BSRC) or {}).get("block/title") if BSRC and isinstance(n.get(BSRC), dict) else None}
            if node["excl"]:
                node["skip"] = True
            if node["id"] in nodes:
                continue
            nodes[node["id"]] = node
            kids.setdefault((n.get("block/parent") or {}).get("db/id"), []).append(node)
            if node["link"]:
                titles[node["link"]] = (n.get("block/link") or {}).get("block/title") or ""
            for ref in n.get("block/refs") or []:
                t = ref.get("block/title") or ""
                ents[ref["block/uuid"]] = (ref["db/id"], t)
                ents.setdefault(t.lower(), (ref["db/id"], t))
                titles[ref["db/id"]] = t
    fetch(pages)
    seen = set(pages)
    for _ in range(EMBED_DEPTH + 1):     # embedded blocks on other pages (and embeds inside those)
        want = sorted({n["link"] for n in nodes.values() if n["link"] and n["link"] not in nodes and n["link"] not in ps})
        if not want:
            break
        more = sorted({pg for _, pg in (q('[:find ?b ?pg :in $ [?b ...] :where [?b :block/page ?pg]]',
                                          json.dumps([want])) or [])} - seen)
        if not more:
            break                         # page embeds (no :block/page) stay unresolved -> link review gate
        seen |= set(more)
        fetch(more)
    for lst in kids.values():
        lst.sort(key=lambda x: x["order"])
        for x in lst:
            x["children"] = kids.get(x["id"], [])
    for b, p in ps.items():              # until auto_noblyg() has tagged it: never send it meanwhile
        if p.get("skip_heads"):
            for x in kids.get(b, []):
                if auto_head(x["title"]) and not x["skip"]:
                    x["skip"], x["excl"] = True, "#NoBlyg (being added)"
    return {b: kids.get(b, []) for b in ps}, ents, titles, {i: n for i, n in nodes.items() if i not in ps}


def auto_head(title):
    return any(re.sub(r"^#+\s*", "", title or "").strip().lower().startswith(h.lower())
               for h in AUTO_NOBLYG.get("headings", []))


def auto_noblyg(ps):
    """Page posts on Playbook-like pages: tag their 'Execution log' heading #NoBlyg (visible exclusion)."""
    if DRY or not NOBLYG[0]:
        return
    for b, p in ps.items():
        if not p.get("skip_heads") or (ONLY and b not in ONLY):
            continue
        rows = q('[:find ?c ?t :in $ ?p :where [?c :block/parent ?p] [?c :block/title ?t]]', "[%d]" % b) or []
        for c, t in rows:
            if not auto_head(t):
                continue
            have = set(q('[:find [?x ...] :in $ ?c :where [?c :block/tags ?x]]', "[%d]" % c) or [])
            if NOBLYG[0] in have:
                continue
            refs = set(q('[:find [?r ...] :in $ ?c :where [?c :block/refs ?r]]', "[%d]" % c) or [])
            try:
                L("upsert", "block", "--id", str(c), "--update-tags", json.dumps([NOBLYG[0]]))
                after = set(q('[:find [?r ...] :in $ ?c :where [?c :block/refs ?r]]', "[%d]" % c) or [])
                if not refs <= after:     # the CLI can drop refs when tagging: put the text back
                    L("upsert", "block", "--id", str(c), "--content", t)
                print("tagged block %d #NoBlyg (page post %d)" % (c, b))
            except RuntimeError as e:
                print("auto #NoBlyg on %d: %s" % (c, e), file=sys.stderr)


def backstop(st, b, r):
    """Agent-looking blocks without #AI-GENERATED: one warning per block; add the tag when that's safe."""
    warned = st.setdefault("backstop_warned", {})
    for nid, t, why in r.excluded:
        if why != "backstop" or str(nid) in warned:
            continue
        fixed = False
        if not DRY:
            full = q('[:find ?t . :in $ ?c :where [?c :block/title ?t]]', "[%d]" % nid) or ""
            if not REF.search(full):      # tagging can drop refs: only auto-fix ref-free text
                try:
                    L("upsert", "block", "--id", str(nid), "--update-tags", json.dumps([AI]))
                    fixed = True
                except RuntimeError:
                    pass
        say(st, "Block %d ('%s') looks like an agent note but has no AI-GENERATED tag, so I left it out of post %d. %s"
            % (nid, t, b, "I added the tag." if fixed else "Please add the AI-GENERATED tag."))
        if not DRY:
            warned[str(nid)] = int(time.time())


def excl_report(r, own=None):
    """One-line exclusion report: rendered block count + every excluded block (id, first 50 chars, reason).
    own = the sync's own Draft note (it carries this report, so listing it would change it on every edit)."""
    ex = [e for e in r.excluded if e[0] != own]
    if not ex:
        return "%d blocks rendered, none excluded." % r.nblocks
    return "%d blocks rendered; excluded: %s." % (r.nblocks, "; ".join(
        "block %s '%s' (%s)" % (i, escape_ls(t).replace("'", "\u2019"), why) for i, t, why in ex))


def title_of(b):
    return q('[:find ?t . :in $ ?b :where [?b :block/title ?t]]', "[%d]" % b) or ""


def by_blyg_id(bid):
    return q('[:find ?b . :in $ ?v :where [?b :%s ?x] [?x :block/title ?v]]' % BID, json.dumps([bid]))


def content_v1(b, title):
    """Legacy flat render (root + direct children); used only to migrate pre-v2 state hashes."""
    kids = q('[:find ?c ?o ?t :in $ ?p ?ai :where [?c :block/parent ?p] [?c :block/order ?o] [?c :block/title ?t] '
             '(not [?c :logseq.property/created-from-property _]) (not [?c :block/tags ?ai])]', "[%d %d]" % (b, AI)) or []
    paras = [title.strip()] + [t.strip() for _, _, t in sorted(kids, key=lambda r: r[1]) if t and t.strip()]
    return "\n\n".join(p for p in paras if p) + "\n"


def note_block(b, text):
    """Agent note under a post. Goes through new_child (re-find + re-tag): a bare create (no #AI-GENERATED tag,
    seen with tags + props in one CLI call) would otherwise be pushed as part of the post's text."""
    if DRY:
        return
    if b in PAGE_POSTS:                  # page post: a top-level agent block at the end of the page
        return new_child(parent_page=title_of(b), text=text, tags=[AI], props_edn="{:%s true}" % ACK)
    return new_child(parent_id=b, text=text, tags=[AI], props_edn="{:%s true}" % ACK)


def set_props(b, edn):
    if not DRY:
        L("upsert", "page" if b in PAGE_POSTS else "block", "--id", str(b), "--update-properties", edn)


def journal_title(d):
    return q('[:find ?t . :in $ ?d :where [?p :block/journal-day ?d] [?p :block/title ?t]]',
             "[%d]" % (d.year * 10000 + d.month * 100 + d.day))


def new_child(parent_page=None, parent_id=None, text="", tags=(), props_edn=None):
    """Create a block, then re-find it by parent + exact title (the CLI can return a wrong id or a bare block) and
    re-apply tags/props. Returns the db id."""
    a = ["upsert", "block", "--content", text]
    a += ["--target-page", parent_page] if parent_page else ["--target-id", str(parent_id), "--pos", "last-child"]
    if tags:
        a += ["--update-tags", json.dumps(list(tags))]
    if props_edn:
        a += ["--update-properties", props_edn]
    L(*a)
    if parent_page:   # journal pages: title '2026-12-08' but name 'dec 8th, 2026' -> try both
        rows = []
        for attr, val in (("name", parent_page.lower()), ("title", parent_page)):
            rows += q('[:find ?b ?t :in $ ?n :where [?p :block/%s ?n] [?b :block/page ?p] [?b :block/parent ?p] [?b :block/title ?t]]'
                      % attr, json.dumps([val])) or []
    else:
        rows = q('[:find ?b ?t :in $ ?p :where [?b :block/parent ?p] [?b :block/title ?t]]', "[%d]" % parent_id) or []
    cand = [r[0] for r in rows if (r[1] or "").strip() == text.strip()]
    if not cand and "[[" in text:   # refs are stored as written ([[uuid]]); fall back to a prefix match
        cand = [r[0] for r in rows if (r[1] or "").strip()[:40] == text.strip()[:40]]
    if not cand:
        raise RuntimeError("new block not found: %s" % text[:60])
    b = max(cand)
    have = set(q('[:find [?t ...] :in $ ?b :where [?b :block/tags ?t]]', "[%d]" % b) or [])
    if tags and not set(tags) <= have:
        L("upsert", "block", "--id", str(b), "--update-tags", json.dumps(list(tags)))
    if props_edn:
        L("upsert", "block", "--id", str(b), "--update-properties", props_edn)
    if "[[" in text:   # refs can drop when content + tags go in one call: re-send the content
        L("upsert", "block", "--id", str(b), "--content", text)
    return b


def studio_items():
    out, cur = [], None
    for _ in range(20):
        s, r = call("GET", "/items?limit=100" + ("&cursor=" + urllib.parse.quote(cur) if cur else ""))
        if s != 200:
            raise RuntimeError("GET /items %s %s" % (s, str(r)[:200]))
        out += r.get("items", [])
        cur = (r.get("page") or {}).get("nextCursor")
        if not cur:
            break
    return out


def get_item(i):
    s, item = call("GET", "/items/%s" % i)
    if s != 200:
        raise RuntimeError("GET item %s: %s %s" % (i, s, str(item)[:200]))
    return item


def live_md(item):
    pub = item.get("published")
    if isinstance(pub, dict) and pub.get("contentMd") is not None:
        return pub["contentMd"]
    return item.get("contentMd", "") if item.get("status") == "public" else ""


# ---------------------------------------------------------------------------------------------------------------
# STUDIO WRITES
def patch(rec, item, md):
    """PATCH the working copy (draft, or a public item's staged copy)."""
    if item.get("contentMd") == md:
        return item["revision"]
    s, r = call("PATCH", "/items/%s" % item["id"], {"contentMd": md, "expectedRevision": item["revision"]})
    if s != 200:
        raise RuntimeError("PATCH %s: %s %s" % (item["id"], s, str(r)[:200]))
    item["revision"], item["contentMd"] = r.get("revision", item["revision"] + 1), md
    rec.update(revision=item["revision"], studio_hash=sshash(md))
    return item["revision"]


def release(rec, item, note):
    """POST /items/{id}/publish (item must carry its current revision)."""
    body = {"expectedRevision": item["revision"]}
    if note:
        body["note"] = note
    s, r = call("POST", "/items/%s/publish" % item["id"], body)
    if s != 200:
        raise RuntimeError("publish %s: %s %s" % (item["id"], s, str(r)[:300]))
    item["revision"] = r.get("revision", item["revision"])
    item["status"] = "public"
    rec.update(revision=item["revision"], studio_hash=sshash(item.get("contentMd", "")), published=url(item))
    return r


def republish(st, b, rec, item, md, note, restore=None, tell=True):
    """Make `md` the live version with `note`. restore = working-copy text to put back afterwards (staged edits)."""
    if DRY:
        print("would republish %s (block %d) note=%r%s" % (item["id"], b, note, " (then restore staged copy)" if restore else ""))
        return None
    patch(rec, item, md)
    r = release(rec, item, note)
    rec["body_hash"] = shash(strip_backlinks(md))
    if restore and restore != md:
        patch(rec, item, restore)
    if tell:
        say(st, "Republished %s (version %s): %s" % (rec.get("published"), r.get("version"), note))
    return r


# ---------------------------------------------------------------------------------------------------------------
# LINK REVIEW GATE
def gkey(post, target):
    return "%d:%d" % (post, target)


def ask(st, post, ptitle, target, ttitle):
    g = st.setdefault("gate", {})
    k = gkey(post, target)
    if k in g:
        return
    if DRY:
        print("would ask link question for post %d -> %d (%s)" % (post, target, label(ttitle)))
        return
    qb = None
    if QCFG.get("parent"):
        puid = q('[:find ?u . :in $ ?b :where [?b :block/uuid ?u]]', "[%d]" % post)
        tuid = q('[:find ?u . :in $ ?b :where [?b :block/uuid ?u]]', "[%d]" % target)
        text = ("Blyg link review: post [[%s]] links to [[%s]], which isn't a blyg post, so the post is on hold. "
                "Reply under this with placeholder (new placeholder post, linked), text (its title as plain text) "
                "or remove (drop the link text).") % (puid, tuid)
        props = "{:%s true%s}" % (ACK, " :%s [%d %d]" % (RELATED, post, target) if RELATED else "")
        qb = new_child(parent_id=QCFG["parent"], text=text, tags=QCFG.get("tags", []), props_edn=props)
        try:
            L("upsert", "task", "--id", str(qb), "--status", "todo")
        except RuntimeError as e:
            print("question status: %s" % e, file=sys.stderr)
    g[k] = {"post": post, "target": target, "title": ttitle, "q": qb, "asked": int(time.time()), "decision": None}
    save(st)
    g[k]["msg"] = say(st, (
        "Holding blyg post '%s' (Logseq block %d): it links to '%s' (block %d), which isn't a blyg post. "
        "Choose: placeholder (I make a placeholder post and link it), text (plain title), or remove (drop the "
        "link text). Answer under the question in Logseq%s, or for %s:\n"
        "blyg-publish.py link %d %d placeholder\nblyg-publish.py link %d %d text\nblyg-publish.py link %d %d remove")
        % (label(ptitle), post, label(ttitle), target, " (block %d)" % qb if qb else "", AGENT, post, target, post, target, post, target))


CHOICE = re.compile(r"\b(placeholder|text|remove)\b", re.I)


def read_answers(st):
    """The author's untagged reply under an open link question -> decision; question Done; reply acked."""
    open_q = {v["q"]: k for k, v in st.get("gate", {}).items() if v.get("q") and not v.get("decision")}
    if not open_q:
        return
    rows = q('[:find ?q ?c ?t :in $ [?q ...] :where [?c :block/parent ?q] [?c :block/title ?t] '
             '(not [?c :block/tags _]) (not [?c :logseq.property/created-from-property _])]', json.dumps([sorted(open_q)])) or []
    for qb, c, t in sorted(rows, key=lambda r: r[1]):
        k = open_q.get(qb)
        m = CHOICE.search(t or "")
        if not k or not m or st["gate"][k].get("decision"):
            continue
        decide(st, k, m.group(1).lower(), reply=c)


def make_placeholder(st, k):
    """New #BlygPost on today's journal standing in for a non-post link target (related = target)."""
    g = st["gate"][k]
    jt = journal_title(today())
    if not jt:
        raise RuntimeError("today's journal page not found")
    props = "{:%s true%s}" % (ACK, " :%s [%d]" % (RELATED, g["target"]) if RELATED else "")
    pb = new_child(parent_page=jt, text=label(g["title"]) or "Placeholder", tags=[TAG], props_edn=props)
    g["placeholder"] = pb
    save(st)
    new_child(parent_id=pb, text=PLACEHOLDER_TEXT)
    st["posts"].setdefault(str(pb), {})["placeholder_for"] = k
    print("placeholder post block %d for %s" % (pb, k))
    return pb


def decide(st, k, choice, reply=None):
    g = st["gate"][k]
    if DRY:
        print("would record link decision %s = %s" % (k, choice))
        return
    if choice == "placeholder" and not g.get("placeholder"):
        make_placeholder(st, k)
    g.update(decision=choice, decided=int(time.time()))
    save(st)
    if g.get("q"):
        try:
            L("upsert", "task", "--id", str(g["q"]), "--status", "done")
        except RuntimeError as e:
            print("question done: %s" % e, file=sys.stderr)
        note_block(g["q"], "Applied (Hermes, %s): %s%s." % (
            stamp(), choice, " -> placeholder post block %d" % g["placeholder"] if g.get("placeholder") else ""))
    if reply:
        set_props(reply, "{:%s true}" % ACK)
    print("link %s: %s" % (k, choice))


# ---------------------------------------------------------------------------------------------------------------
# SYNC (Logseq -> Studio)
def preview(st, b, item, md, r=None):
    first = md.strip().split("\n")[0][:60]
    say(st, "Draft %s, %d chars. Feed title: '%s'\nblyg-id %s (Logseq block %d)\n%sReply /publish to post it, or tick "
            "'publish' on the block. Edits to the Logseq block update the draft until it's published.\n"
            "(for %s: on /publish run blyg-publish.py publish %s)"
        % (item.get("kind", "?"), len(md), first, item["id"], b, excl_report(r) + "\n" if r else "", AGENT, item["id"]))


def context(st, ps, status, items=None):
    """-> (trees {post: children}, Ctx). items (Studio, by id) tell which posts keep literal item-page md links."""
    tr, ents, titles, blocks = trees(ps)
    decisions = {(v["post"], v["target"]): v for v in st.get("gate", {}).values()}
    bids = {b: p.get("bid") or (st["posts"].get(str(b)) or {}).get("id") for b, p in ps.items()}
    keep = {b for b, i in bids.items() if i and i in (items or {}) and literal_md_links(items[i].get("contentMd"))}
    quotes = {b: (st["posts"].get(str(b)) or {}).get("quotes") or {} for b in ps}
    legacy = {b for b in ps if (st["posts"].get(str(b)) or {}).get("legacy_embeds")}
    pp = {}
    for b, p in ps.items():
        if p.get("page") and p["page"] != b:
            pp.setdefault(p["page"], []).append(b)
    whole = {b for b in ps if (st["posts"].get(str(b)) or {}).get("whole_quotes")}
    ctx = Ctx(posts={b: {"title": p["title"], "bid": bids[b]} for b, p in ps.items()},
              status=status, ents=ents, titles=titles, decisions=decisions, tag_ids={TAG}, keep_md=keep, quotes=quotes,
              legacy_embeds=legacy, blocks=blocks, page_posts=pp, contain=containment(tr), whole_quotes=whole)
    find_passages(tr, ps, ctx, items)
    return tr, ctx


def containment(tr):
    """{block id: post} for every block in a post's tree (nested posts stop the walk: their blocks are theirs)."""
    out = {}

    def walk(b, nodes):
        for n in nodes:
            if n.get("id") in tr:
                continue
            out.setdefault(n["id"], b)
            walk(b, n.get("children", []))
    for b, kids in tr.items():
        walk(b, kids)
    return out


_LIVE = {}      # blyg id -> (version, stored HTML of the live version); per process
_PREVIEW = {}   # markdown -> (html, errors) from Studio's /preview; per process


def live_html(bid, version=None):
    """Stored HTML of an item's LIVE version (what a quote of it is matched against)."""
    got = _LIVE.get(bid)
    if got and (version is None or got[0] == version):
        return got[1]
    it = get_item(bid)
    pub = it.get("published") if isinstance(it.get("published"), dict) else {}
    _LIVE[bid] = (pub.get("version", it.get("version")), pub.get("contentHtml") or "")
    return _LIVE[bid][1]


def preview_html(md):
    """Studio's own rendering of `md` (POST /preview, read-only): -> (html, errors)."""
    if md not in _PREVIEW:
        s, r = call("POST", "/preview", {"contentMd": md, "kind": "thread"})
        if s != 200:
            raise RuntimeError("POST /preview: %s %s" % (s, str(r)[:200]))
        _PREVIEW[md] = (r.get("html") or "", r.get("errors") or [])
    return _PREVIEW[md]


def find_passages(tr, ps, ctx, items=None):
    """Fill ctx.passages / ctx.why for every native embed whose target is PUBLIC:
    A1 embed of a post -> the post's live body (title line included) minus 'Linked from', unless that body has a
       formula or quotes other posts (a passage would flatten them) -> whole-post quote;
    A2 embed of a block inside a post -> the block + subtree as that post renders it (Studio's own rendering via
       /preview), found in the post's live version; else the block is inlined (reason in ctx.why)."""
    need1, need2 = set(), set()

    def scan(nodes):
        for n in nodes:
            lk = n.get("link")
            if lk in ctx.posts:
                need1.add(lk)
            elif lk in ctx.contain and ctx.contain[lk] in ctx.posts:
                need2.add((ctx.contain[lk], lk))
            scan(n.get("children", []))
    for kids in tr.values():
        scan(kids)
    for n in ctx.blocks.values():
        scan([n])
    ver = {i: it.get("version") for i, it in (items or {}).items()}
    for t in sorted(need1):
        if not ctx.public(t):
            continue
        bid = ctx.posts[t]["bid"]
        html = body_html(live_html(bid, ver.get(bid)))
        if "<math" in html:
            ctx.why[(t, None)] = "its text has a formula, which a passage can't include"
        elif "blyg-transclusion" in html:
            ctx.why[(t, None)] = "it quotes other posts, which a passage would flatten to plain text"
        elif selection_text(html):
            ctx.passages[(t, None)] = selection_text(html)
        else:
            ctx.why[(t, None)] = "empty live text"
    rendered = {}
    for t, x in sorted(need2):
        if not ctx.public(t):
            continue
        if t not in rendered:
            rendered[t] = render(t, ps[t]["title"], tr.get(t, []), ctx, ps[t].get("src"))
        frag = rendered[t].frags.get(x)
        if not frag:
            ctx.why[(t, x)] = "the block isn't part of that post's text (excluded or empty)"
            continue
        html, errs = preview_html(frag)
        sel = selection_text(html)
        bid = ctx.posts[t]["bid"]
        hay = selection_text(body_html(live_html(bid, ver.get(bid))))
        if "<math" in html:
            ctx.why[(t, x)] = "the block has a formula, which a passage can't include"
        elif errs or "blyg-transclusion" in html:
            ctx.why[(t, x)] = "the block quotes another post, which a passage would flatten"
        elif not sel or sel not in hay:
            ctx.why[(t, x)] = "the block's text isn't in the post's live version (unpublished edits?)"
        else:
            ctx.passages[(t, x)] = sel


def build(st, ps, status, items=None):
    """Render every post + compute backlink sections (from PUBLIC referrers only)."""
    tr, ctx = context(st, ps, status, items)
    rs = {b: render(b, p["title"], tr.get(b, []), ctx, p.get("src")) for b, p in ps.items()}
    return rs, backlinks(rs, ctx, {b: p["title"] for b, p in ps.items()}), ctx


def backlinks(rs, ctx, titles):
    back = {}
    for b, r in rs.items():
        bid = ctx.posts[b]["bid"]
        if not bid or ctx.status.get(bid) != "public" or r.gate or r.problems:
            continue
        for t in r.live:
            back.setdefault(t, []).append((bid, titles[b], b))
    return {t: backlink_section([(i, ti) for i, ti, _ in sorted(v, key=lambda x: x[2])]) for t, v in back.items()}


def do_publish(st, b, rec, ps=None, status=None):
    """Draft -> public (the author's act). Publishes pending placeholder posts first, re-renders so their links resolve."""
    item = get_item(rec["id"])
    if item.get("status") == "public" and not item.get("dirty"):
        rec["published"] = url(item)
        return True
    if item.get("status") == "public":       # staged changes: release them
        return publish_staged(st, b, rec, item, NOTE_ARG)
    for g in st.get("gate", {}).values():    # placeholders chosen for this post's links go out with it
        if g.get("post") == b and g.get("decision") == "placeholder" and g.get("placeholder"):
            prec = st["posts"].get(str(g["placeholder"])) or {}
            if not prec.get("id"):
                print("block %d: placeholder %d has no draft yet; publishing next run" % (b, g["placeholder"]))
                return False
            if not prec.get("published"):
                do_publish(st, g["placeholder"], prec)
    if ps is not None and not DRY:
        status = dict(status or {})
        for prec in st["posts"].values():
            if prec.get("published") and prec.get("id"):
                status[prec["id"]] = "public"
        rs, sect, _ = build(st, ps, status, {item["id"]: item})
        r = rs.get(b)
        if r and not r.gate and not r.problems and sshash(item.get("contentMd")) == rec.get("studio_hash"):
            md = join_section(r.body, sect.get(b, ""))
            if md != item.get("contentMd"):
                patch(rec, item, md)
                rec["body_hash"] = shash(r.body)
    if DRY:
        print("would publish", rec["id"], "rev", item["revision"])
        return False
    try:
        r = release(rec, item, None)
    except RuntimeError as e:
        say(st, "Publish failed for block %d: %s" % (b, e))
        return False
    set_props(b, '{:%s "%s" :%s true}' % (BURL, rec["published"], PUB))
    note_block(b, "Published (Hermes, %s): %s (version %s)" % (stamp(), rec["published"], r.get("version")))
    say(st, "Published: %s" % rec["published"])
    return True


def publish_staged(st, b, rec, item, note=None):
    note = note or (rec.get("review") or {}).get("note") or auto_note(live_md(item), item.get("contentMd", ""))
    if DRY:
        print("would publish staged changes of %s with note %r" % (item["id"], note))
        return False
    r = release(rec, item, note)
    rec["body_hash"] = shash(strip_backlinks(item.get("contentMd", "")))
    if rec.get("staged_hash"):
        rec["hash"] = rec.pop("staged_hash")
    mid = (rec.pop("review", None) or {}).get("msg")
    note_block(b, "Published changes (Hermes, %s): version %s, note '%s'." % (stamp(), r.get("version"), note))
    msg = "Published version %s of %s with note '%s'." % (r.get("version"), rec["published"], note)
    if not tg_edit(mid, msg):
        say(st, msg)
    else:
        print(msg)
    return True


def series_add(st, b, p, item, ps):
    """A public series post: add it under the hub heading (a [[ref]] block = link; a native embed = transclusion
    when the hub's series_hubs entry says transclude), add it to the hopper, drop 'Coming soon.'."""
    rec = st["posts"][str(b)]
    hub = p["series"]
    if rec.get("series_added") == hub or hub not in ps:
        return
    hcfg = SERIES_HUBS.get(str(hub)) or {}
    head = {**SERIES_HEADINGS, **(hcfg.get("headings") or {})}.get(p.get("kind") or "")
    if head is None:
        return
    if DRY:
        print("would add block %d to series %d under '%s'" % (b, hub, head or "(hub block)"))
        return
    if head:
        kids = q('[:find ?c ?t :in $ ?p :where [?c :block/parent ?p] [?c :block/title ?t]]', "[%d]" % hub) or []
        hb = next((c for c, t in kids if re.sub(r"^#+\s*", "", t or "").strip().lower() == head.lower()), None)
        if not hb:
            hb = new_child(parent_id=hub, text="## " + head)
    else:
        hb = hub
    have = q('[:find ?c . :in $ ?p ?l :where [?c :block/parent ?p] (or [?c :block/link ?l] [?c :block/refs ?l])]',
             "[%d %d]" % (hb, b))
    if not have and hcfg.get("transclude"):
        if not EMBED_CMD:
            raise RuntimeError("series hub %d wants embeds but embed_cmd is not configured" % hub)
        r = sh("%s %s %d %d" % (EMBED_CMD, shlex.quote(G), hb, b))
        if r.returncode != 0:
            raise RuntimeError("embed failed: %s" % (r.stdout + r.stderr)[-300:])
        e = q('[:find ?c . :in $ ?p ?l :where [?c :block/parent ?p] [?c :block/link ?l]]', "[%d %d]" % (hb, b))
        if e:
            set_props(e, "{:%s true}" % ACK)
    elif not have:
        u = q('[:find ?u . :in $ ?b :where [?b :block/uuid ?u]]', "[%d]" % b)
        c = new_child(parent_id=hb, text="[[%s]]" % u)
        set_props(c, "{:%s true}" % ACK)
    for c, t in q('[:find ?c ?t :in $ ?p :where [?c :block/parent ?p] [?c :block/title ?t]]', "[%d]" % hb) or []:
        if (t or "").strip().lower() == "coming soon.":
            L("remove", "block", "--id", str(c))
    hop = SERIES_HOPPERS.get(str(hub))
    if hop and rec.get("hopper") != hop:
        s, r = call("PUT", "/hoppers/%s/items/~own/%s" % (hop, item["id"]))
        if s in (200, 201, 204):
            rec["hopper"] = hop
        else:
            print("hopper add %s: %s %s" % (item["id"], s, str(r)[:200]), file=sys.stderr)
    rec["series_added"] = hub
    print("series: block %d added to hub %d (%s)" % (b, hub, head or "hub block"))


def review(st, b, p, rec, item, r=None):
    """Staged changes waiting: one review message per post per REVIEW_EVERY, edited in place in between."""
    live, work = live_md(item), item.get("contentMd", "")
    note = auto_note(live, work)
    diff = word_diff(strip_backlinks(live), strip_backlinks(work))
    text = ("Staged changes on '%s' (%s), not live yet.\nDiff vs live: %s\nProposed change note: %s\n"
            "Reply /publish to release them with that note, or /publish <your note>; or tick 'publish-changes' on "
            "block %d.\n(for %s: blyg-publish.py publish %s [--note '...'])%s"
            % (label(p["title"]), rec.get("published"), diff, note, b, AGENT, rec["id"],
               "\n" + excl_report(r, rec.get("note")) if r is not None else ""))
    rv = rec.get("review") or {}
    if rv.get("text") == text:
        return
    now = time.time()
    if rv.get("msg") and now - rv.get("at", 0) < REVIEW_EVERY and tg_edit(rv["msg"], text):
        rv.update(text=text, note=note)
        print(text)
    else:
        if rv.get("msg"):
            tg_delete(rv["msg"])
        rv = {"msg": say(st, text), "at": now, "text": text, "note": note}
    rec["review"] = rv


def process(st, b, p, r, sect, items, ps):
    rec = st["posts"].setdefault(str(b), {})
    bad = problem(r)
    if bad:
        if rec.get("refused") != shash(r.canon):
            say(st, "Not sending Logseq block %d to the blyg: %s." % (b, bad))
            rec["refused"] = shash(r.canon)
        return
    rec.pop("refused", None)
    if r.gate:
        for t, title in r.gate:
            ask(st, b, p["title"], t, title)
        return
    if r.quote_edits and rec.get("quote_notice") != shash(r.canon):
        say(st, "Block %d (%s): you edited a paragraph that quotes another post (block %s). Logseq only holds a "
                "readable copy of a quote, so Studio keeps the original quote and the rest of the post still syncs. "
                "To change the quote, edit it in Studio; or tell me what you meant." % (
                    b, rec.get("id") or "no draft yet", ", ".join(map(str, r.quote_edits))))
        rec["quote_notice"] = shash(r.canon)
    h = shash(r.canon)
    section = sect.get(b, "")
    md = join_section(r.body, section)
    if r.notes and rec.get("embed_notes") != shash("\n".join(r.notes)):
        say(st, "Block %d (%s): %s." % (b, rec.get("id") or "no draft yet", "; ".join(r.notes)))
        rec["embed_notes"] = shash("\n".join(r.notes))
    elif not r.notes:
        rec.pop("embed_notes", None)
    # recomputed every run (a once-structured post whose tree is flat again may take Studio rewrites again)
    rec["structured"] = bool(r.links or r.nested or p.get("is_page") or
                             any(v.get("post") == b for v in st.get("gate", {}).values()))
    if rec.get("id") and rec.get("hv") != 2:
        # v1 -> v2 migration: if only the renderer changed (old flat render == recorded hash), adopt silently
        if rec.get("hash") != h and rec.get("hash") == shash(content_v1(b, p["title"])):
            rec["hash"] = h
        rec["hv"] = 2
    if rec.get("id") and "body_hash" not in rec and rec.get("hash") == h:
        rec["body_hash"] = shash(r.body)       # baseline: what's in Studio now counts as this render
    if not rec.get("id"):
        if p.get("bid"):   # block already carries a blyg-id (state lost/overwritten): never mint a second draft
            print("block %d has blyg-id %s but no state record; not creating a draft" % (b, p["bid"]), file=sys.stderr)
            return
        if any(e[2] == "backstop" for e in r.excluded):
            backstop(st, b, r)
        kind = "fragment" if len(md) <= FRAGMENT_CAP and r.nkids == 0 else "thread"
        if DRY:
            print("would create draft", kind, b, md[:60])
            return
        s, item = call("POST", "/items", {"contentMd": md, "kind": kind})
        if s not in (200, 201):
            say(st, "Draft create failed for block %d (%s): %s" % (b, s, str(item)[:300]))
            return
        rec.update(id=item["id"], hash=h, hv=2, body_hash=shash(r.body), revision=item.get("revision"),
                   studio_hash=sshash(item.get("contentMd", md)))
        save(st)
        set_props(b, '{:%s "%s"}' % (BID, item["id"]))
        rec["note"] = note_block(b, draft_note(item["id"], kind, len(md), r))
        rec["excl"] = shash(excl_report(r, rec.get("note")))
        preview(st, b, item, md, r)
        return
    item = items.get(rec["id"])
    if not item or item.get("status") not in ("draft", "public"):
        return
    if r.excluded and any(e[2] == "backstop" for e in r.excluded):
        backstop(st, b, r)
    if rec.get("note") and rec.get("excl") != shash(excl_report(r, rec["note"])) and not DRY:
        try:                              # keep the Draft note's exclusion report current (edit, don't add)
            L("upsert", "block", "--id", str(rec["note"]), "--content",
              draft_note(rec["id"], item.get("kind", "?"), len(md), r, rec["note"]))
            rec["excl"] = shash(excl_report(r, rec["note"]))
        except RuntimeError as e:
            print("draft note %s: %s" % (rec["note"], e), file=sys.stderr)
    converge(rec, item, r, h)
    studio_same = sshash(item.get("contentMd", "")) == rec.get("studio_hash")
    cur_body, cur_sect = split_backlinks(item.get("contentMd", ""))
    if item["status"] == "draft":
        if rec.get("lossy"):
            # Logseq can't hold this text: only the generated backlink section is maintained, on Studio's copy
            if rec.get("hash") != h and rec.get("changed_notice") != h:
                say(st, "Block %d (%s) came from Studio with text Logseq can't hold (a quote, or a link I couldn't "
                        "resolve), so I won't push your Logseq edit over it. Edit it in Studio (that syncs back "
                        "here)." % (b, rec["id"]))
                rec["changed_notice"] = h
            if cur_sect != section and studio_same:
                if DRY:
                    print("would update backlinks on draft", rec["id"])
                else:
                    patch(rec, get_item(rec["id"]), join_section(cur_body, section))
                    print("backlinks updated on draft", rec["id"])
        elif rec.get("hash") != h or rec.get("body_hash") != shash(r.body) or cur_sect != section:
            if not studio_same:
                if rec.get("hash") != h and rec.get("conflict_notice") != h:
                    say(st, "Block %d (%s) was edited in both Logseq and Studio since the last sync, so I didn't "
                            "push either way. Tell me which copy to keep." % (b, rec["id"]))
                    rec["conflict_notice"] = h
                # else: a Studio-only edit; the pull handles it
            elif DRY:
                print("would update draft", rec["id"], "from block", b)
            else:
                patch(rec, get_item(rec["id"]), md)
                rec.update(hash=h, body_hash=shash(r.body))
                print("updated draft", rec["id"], "from block", b)
        if p["publish"] and not rec.get("published"):
            do_publish(st, b, rec, ps, {i: it.get("status") for i, it in items.items()})
        return
    # ---------------- public item ----------------
    if not rec.get("published"):
        rec["published"] = url(item)
    if p.get("series"):
        series_add(st, b, p, item, ps)
    if item.get("dirty") and "published" not in item:
        item = get_item(rec["id"])      # the list endpoint has no live version; a dirty item needs it
    live = live_md(item)
    live_body, live_sect = split_backlinks(live)
    if not studio_same and not rec.get("staged_hash"):
        return      # edited/published in Studio since our last sync: the pull deals with it first
    if rec.get("lossy"):
        if live_sect != section and not item.get("dirty"):
            republish(st, b, rec, item, join_section(live_body, section), backlink_note(live_sect, section))
        if rec.get("hash") != h and rec.get("changed_notice") != h:
            say(st, "Block %d changed after it was published (%s), but it came from Studio with text Logseq can't "
                    "hold (a quote, or a link I couldn't resolve): edit it in Studio." % (b, rec["published"]))
            rec["changed_notice"] = h
        return
    mode = p["mode"] if p["mode"] in ("manual", "staged", "living") else "manual"
    if mode == "living" and p["hold"]:
        mode = "staged"
    body_changed = rec.get("body_hash") not in (None, shash(r.body))
    pq_changed = sorted(r.passages) != sorted(rec.get("pq", []))
    if not body_changed:
        rec["pq"] = sorted(r.passages)
    if rec.get("hash") == h and not rec.get("staged_hash") and not (body_changed and pq_changed):
        # no author edits since the live version: links that turned live / backlink changes -> auto republish.
        # (An embedded block turning into a passage quote of another post, or back (A2), is NOT automatic: it goes
        # through the post's mode below like an edit: staged -> staged + review, manual -> notice.)
        if body_changed or section != live_sect:
            ln = live_note(live_body, r.body) or ("Updated links" if body_changed else "")
            note = backlink_note(live_sect, section, ln) if section != live_sect else cap(ln)
            newmd = md if body_changed else join_section(live_body, section)
            republish(st, b, rec, item, newmd, note)
        rec.pop("settle", None)
        return
    # author edits pending (Logseq differs from what's live)
    if section != live_sect:
        restore = item.get("contentMd") if item.get("dirty") else None
        republish(st, b, rec, item, join_section(live_body, section), backlink_note(live_sect, section),
                  restore=join_section(strip_backlinks(restore), section) if restore else None)
        if DRY:
            return
        item = get_item(rec["id"])
        live = live_md(item)
    if mode == "manual":
        if rec.get("changed_notice") != h:
            say(st, "Block %d changed after it was published (%s). It's in manual mode, so I don't revise it on "
                    "my own: reply here with what to do, or set publish-mode to staged or living." % (b, rec["published"]))
            rec["changed_notice"] = h
        return
    if mode == "staged":
        if rec.get("staged_hash") != h or item.get("contentMd") != md:
            if DRY:
                print("would stage changes on", rec["id"])
                return
            patch(rec, get_item(rec["id"]), md)
            rec["staged_hash"] = h
            item = get_item(rec["id"])
        if p["publish_changes"]:
            publish_staged(st, b, rec, item, NOTE_ARG)
            set_props(b, "{:%s false}" % PCH)
            return
        review(st, b, p, rec, item, r)
        return
    # living
    s = rec.get("settle")
    now = time.time()
    if not s or s[0] != h:
        rec["settle"] = [h, now]
        print("living: block %d changed, publishing once it has been stable for %ds" % (b, SETTLE))
        return
    if now - s[1] < SETTLE:
        return
    note = auto_note(live, md)
    if DRY:
        print("would publish living post", rec["id"], "note", note)
        return
    republish(st, b, rec, get_item(rec["id"]), md, note)
    rec.update(hash=h, body_hash=shash(r.body))
    tg_edit((rec.get("review") or {}).get("msg"), "Released by living mode (hold off) with note '%s'." % note)
    for k in ("settle", "staged_hash", "review"):
        rec.pop(k, None)


def draft_note(iid, kind, n, r, own=None):
    return ("Draft (Hermes, %s): Studio draft %s, %s, %d chars. %s Tick 'publish' or reply /publish in the Blyg "
            "drafts topic to post it." % (stamp(), iid, kind, n, excl_report(r, own)))


def same_text(studio_md, body):
    """Equal up to the final newline (the render always ends with one; Studio's editor drops it on save)."""
    return (studio_md or "").rstrip("\n") == (body or "").rstrip("\n")


def converge(rec, item, r, h):
    """Both copies already say the same thing (the Logseq render IS the Studio text, byte for byte): adopt that as
    the sync baseline. Clears `lossy` (nothing was lost) and stale hashes, e.g. after a hand-copied edit or after
    the renderer learned to round-trip something. Public items only when nothing is staged."""
    if item.get("status") == "public" and (item.get("dirty") or rec.get("staged_hash")):
        return False
    cur = item.get("contentMd")
    if cur is None or not same_text(strip_backlinks(cur), r.body):
        return False
    if item.get("status") == "public" and isinstance(item.get("published"), dict) and \
            not same_text(strip_backlinks(live_md(item)), r.body):
        return False
    new = dict(hash=h, body_hash=shash(r.body), studio_hash=sshash(cur))
    if all(rec.get(k) == v for k, v in new.items()) and not rec.get("lossy"):
        return False
    rec.update(new, lossy=False, revision=item.get("revision", rec.get("revision")))
    for k in ("changed_notice", "conflict_notice", "studio_notice", "conflict"):
        rec.pop(k, None)
    print("block baseline: Logseq and Studio agree on %s; sync state reset (two-way)" % rec["id"])
    return True


def sync(st, only=None, items=None):
    ps = posts()
    auto_noblyg(ps)
    if items is None:
        items = {i["id"]: i for i in studio_items()}
    try:
        read_answers(st)
    except RuntimeError as e:
        print("answers: %s" % e, file=sys.stderr)
    rs, sect, _ = build(st, ps, {i: it.get("status") for i, it in items.items()}, items)
    for b, p in sorted(ps.items()):
        if (only and b != only) or (ONLY and b not in ONLY):
            continue
        try:
            process(st, b, p, rs[b], sect, items, ps)
        except RuntimeError as e:
            if str(e) != "frozen":
                print("block %d: %s" % (b, e), file=sys.stderr)
        save(st)
    # placeholders chosen while the referrer is already public: publish them now (the author chose it)
    for g in st.get("gate", {}).values():
        if g.get("decision") == "placeholder" and g.get("placeholder") and (not ONLY or g["post"] in ONLY):
            ref = st["posts"].get(str(g["post"])) or {}
            prec = st["posts"].get(str(g["placeholder"])) or {}
            if ref.get("published") and prec.get("id") and not prec.get("published"):
                try:
                    do_publish(st, g["placeholder"], prec)
                except RuntimeError as e:
                    print("placeholder %s: %s" % (g["placeholder"], e), file=sys.stderr)
                save(st)
    return items


# ---------------------------------------------------------------------------------------------------------------
# PULL (Studio -> Logseq): posts written in Studio (or edited there) come back into the graph.
# - A Studio item with no state record becomes a #BlygPost block on the journal day it was created: first
#   paragraph = the block, one child per further paragraph, blyg-id set, plus an #AI-GENERATED 'From Studio'
#   child (reply-to / quoted sources).
# - #words, [[ and (( would become Logseq tags/refs: a zero-width space goes in (undone on push). Blyg links
#   [[id | label]] become markdown links to the item's page (undone on push). Quotes (![[id ...]]) show as
#   'Quoted from ...' text; the paragraph's original markdown goes in the hidden blyg-src property and is sent back
#   verbatim. A record is `lossy` only if some paragraph can't round-trip; Logseq edits never push over those.
# - The generated '## Linked from' section is stripped first and never lands in Logseq.
# - Studio text changed (studio_hash) and the Logseq copy untouched since the last sync -> Logseq is rewritten;
#   structured posts (links/embeds/nesting live in the Logseq tree) only take word-level paragraph edits
#   (word_edits), anything else -> one notice. Both changed -> one conflict notice, nothing written.
def sources(item):
    """id -> (url, author) for transcluded / stubbed items, from stubOf and the public item JSON."""
    m = {}
    so = item.get("stubOf") or {}
    if so.get("id"):
        m[so["id"]] = (so.get("origin", "").rstrip("/") + "/t/%s/" % so["id"], None)
    if item.get("status") == "public":
        try:
            req = urllib.request.Request("%s/items/%s.json" % (SITE, item["id"]), headers={"User-Agent": UA})
            pj = json.loads(urllib.request.urlopen(req, timeout=20).read())
            for t in pj.get("transclusions") or []:
                c = t.get("cited") or {}
                m[t["id"]] = (c.get("url") or t.get("origin", "").rstrip("/") + "/t/%s/" % t["id"], c.get("author"))
            c = (pj.get("stub_of") or {}).get("cited") or {}
            if so.get("id") and c.get("url"):
                m[so["id"]] = (c["url"], c.get("author"))
        except Exception:
            pass
    return m


TRANS = re.compile(r"!?\[\[\s*([0-9a-z]{20,32})\s*(?:\|\s*([^\]]*?))?\s*\]\]")


def split_paras(md):
    return [p.strip() for p in re.split(r"\n\s*\n", md or "") if p.strip()]


def to_logseq(md, srcs, urls=None):
    """Studio markdown -> (Logseq paragraphs, lossy). Inline blyg links `[[id | label]]` become markdown links
    `[label](<item url>)` when the item's URL is known (urls: id -> url); `#word`, `[[`, `((` get a zero-width
    space (escape_ls). Both are undone by studio_text() on push, so lossy = the push render of the paragraphs
    would NOT give back the same paragraphs (quotes, unknown link URLs, odd label spacing...)."""
    blocks, lossy = to_blocks(md, srcs, urls)
    return [t for t, _ in blocks], lossy or any(src for _, src in blocks)


def to_blocks(md, srcs, urls=None):
    """Like to_logseq, but a paragraph holding a quote (`![[id ...]]`) comes with its original markdown as `src`
    (saved in the hidden blyg-src property and sent back verbatim), so quotes no longer make a post lossy.
    -> ([(shown text, src or None)], lossy)."""
    md = strip_backlinks(md)
    urls = urls or {}
    keep = literal_md_links(md)     # the text writes item-page markdown links itself: those stay, blyg links can't

    def rep(mt):
        url_, au = srcs.get(mt.group(1), (None, None))
        lab = (mt.group(2) or "").strip()
        if not mt.group(0).startswith("!"):   # inline [[id | label]] link, not a quote
            u = urls.get(mt.group(1)) or url_
            if not keep and lab and u and re.fullmatch(ITEM_URL, u) and not re.search(r"[\[\]\n]", lab):
                return "[%s](%s)" % (lab, u)
            return "%s (%s)" % (lab or "link", u or "blyg item %s" % mt.group(1))
        bits = ["Quoted from", au or "", ("'%s'" % lab) if lab else "", url_ or "(blyg item %s)" % mt.group(1)]
        return " ".join(b for b in bits if b)
    out, lossy = [], False
    for para in split_paras(md):
        shown = escape_ls(TRANS.sub(rep, para)).strip()
        if any(m.group(0).startswith("!") for m in TRANS.finditer(para)):
            out.append((shown, para))
            lossy = lossy or not BSRC          # nowhere to keep the original: can't send it back
        else:
            out.append((shown, None))
            lossy = lossy or studio_text(shown, not keep) != para
    return out, lossy


_IMPORTED = {}


def item_url_for(iid, items=None, st=None):
    """Public URL of a blyg item by id: own items (Studio list), then the state cache, then the Studio's imported
    reading list (other blygs' items it holds; one scan per run). None if unknown."""
    items = items or {}
    if iid in items:
        return url(items[iid])
    cache = (st or {}).setdefault("link_urls", {}) if st is not None else {}
    if iid in cache:
        return cache[iid]
    if not _IMPORTED.get("_done"):
        _IMPORTED["_done"] = True
        cur = None
        try:
            for _ in range(200):
                s, r = call("GET", "/reading/imported?limit=100" + ("&cursor=" + urllib.parse.quote(cur) if cur else ""))
                if s != 200:
                    break
                for e in r.get("items", []):
                    o, rid, page = (e.get("origin") or "").rstrip("/") + "/", e.get("remoteId"), e.get("page") or ""
                    u = (o + page.lstrip("/")) if re.fullmatch(r"[tf]/%s/" % re.escape(rid or "-"), page.lstrip("/")) else \
                        "%s%s/%s/" % (o, "t" if e.get("kind") == "thread" else "f", rid)
                    _IMPORTED.setdefault(rid, u)
                cur = (r.get("page") or {}).get("nextCursor")
                if not cur:
                    break
        except Exception as e:   # network trouble: links stay plain text this run (record marked lossy)
            print("imported scan: %s" % e, file=sys.stderr)
    u = _IMPORTED.get(iid)
    if u and st is not None:
        cache[iid] = u
    return u


def link_urls(md, items=None, st=None):
    """id -> url for every inline (non-quote) blyg link in md whose URL can be found."""
    out = {}
    for m in TRANS.finditer(strip_backlinks(md or "")):
        if not m.group(0).startswith("!") and m.group(1) not in out:
            u = item_url_for(m.group(1), items, st)
            if u:
                out[m.group(1)] = u
    return out


def et_date(iso):
    d = datetime.datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    return d.astimezone(TZ).date()


def source_note(item, srcs):
    so = item.get("stubOf") or {}
    bits = ["From Studio (Hermes, %s): %s %s, %s." % (today(), item.get("status"), item.get("kind"), item["id"])]
    if so.get("id"):
        u, a = srcs.get(so["id"], (so.get("origin"), None))
        bits.append("Stub (reply) to %s%s." % (u, " by " + a if a else ""))
    others = [v for k, v in srcs.items() if k != so.get("id")]
    if others:
        bits.append("Quotes: " + "; ".join("%s%s" % (u, " (%s)" % a if a else "") for u, a in others) + ".")
    bits.append("Edits in Studio sync here; edits here sync back to drafts only%s." % (
        "" if not item.get("_lossy") else " when the text has nothing Logseq can't hold, like quotes (this one has, "
        "so they don't)"))
    return " ".join(bits)


def src_edn(src):
    return "{:%s %s}" % (BSRC, json.dumps(src, ensure_ascii=False))


def body_kids(b):
    """Direct children of a post that are body paragraphs (not agent notes, not property values), in order."""
    rows = q('[:find ?c ?o ?t :in $ ?p ?ai :where [?c :block/parent ?p] [?c :block/order ?o] [?c :block/title ?t] '
             '(not [?c :logseq.property/created-from-property _]) (not [?c :block/tags ?ai])]', "[%d %d]" % (b, AI)) or []
    return [(c, t) for c, _, t in sorted(rows, key=lambda r: r[1])]


def write_children(b, paras):
    """paras = [text] or [(text, src)]: one child block each; src (a quote's original markdown) goes into the
    hidden blyg-src property, checked and re-applied after the write (the CLI can drop properties)."""
    paras = [x if isinstance(x, tuple) else (x, None) for x in paras]
    for text, src in paras:
        a = ["upsert", "block", "--target-id", str(b), "--pos", "last-child", "--content", text]
        if src and BSRC:
            a += ["--update-properties", src_edn(src)]
        L(*a)
    # Body paragraphs synced from Studio are the post itself, not notes for the agent: ack them so the
    # graph monitor doesn't relist each one. Ack-only writes on untagged blocks go to the gate's acks file.
    if paras:
        kids = body_kids(b)
        for c, _ in kids:
            L("upsert", "block", "--id", str(c), "--update-properties", "{:%s true}" % ACK)
        if BSRC and any(src for _, src in paras):
            have = dict(q('[:find ?c ?v :in $ ?p :where [?c :block/parent ?p] [?c :%s ?x] [?x :block/title ?v]]' % BSRC,
                          "[%d]" % b) or [])
            if len(kids) != len(paras):
                raise RuntimeError("block %d: wrote %d paragraphs, found %d" % (b, len(paras), len(kids)))
            for (c, _), (_, src) in zip(kids, paras):
                if src and have.get(c) != src:
                    set_props(c, src_edn(src))


def quote_map(blocks):
    """{shash(src): shash(shown)} for the quote paragraphs of a pull (state posts[].quotes)."""
    return {shash(src): shash(t.strip()) for t, src in blocks if src}


def set_root_src(b, src, had=None):
    if not BSRC or DRY:
        return
    if src:
        set_props(b, src_edn(src))
    elif had:
        L("upsert", "block", "--id", str(b), "--remove-properties", "[:%s]" % BSRC)


def canon_hash(st, b, ps=None):
    """Current canon hash of a post block (status-independent)."""
    ps = ps or posts()
    if b not in ps:
        return None
    tr, ctx = context(st, ps, {})     # all posts: a link to another post must hash as in the sync's own build
    return shash(render(b, ps[b]["title"], tr.get(b, []), ctx, ps[b].get("src")).canon)


def pull_new(st, item, items=None):
    srcs = sources(item)
    blocks, lossy = to_blocks(item.get("contentMd", ""), srcs, link_urls(item.get("contentMd"), items, st))
    paras = [t for t, _ in blocks]
    if not paras:
        return
    item["_lossy"] = lossy
    d = et_date(item["created"])
    jt = journal_title(d)
    if DRY:
        print("would pull", item["id"], item["status"], "->", jt, paras[0][:60], "(lossy)" if lossy else "")
        return
    if not jt:
        print("no journal page for", d, file=sys.stderr)
        return
    L("upsert", "block", "--target-page", jt, "--content", paras[0], "--update-tags", "[%d]" % TAG,
      "--update-properties", '{:%s "%s"}' % (BID, item["id"]))
    b = by_blyg_id(item["id"])
    if not b:   # rare bare-block create: find it on the page by title and re-apply
        rows = q('[:find ?b ?t :in $ ?d :where [?p :block/journal-day ?d] [?b :block/page ?p] [?b :block/parent ?p] [?b :block/title ?t]]',
                 "[%d]" % (d.year * 10000 + d.month * 100 + d.day)) or []
        cand = [r[0] for r in rows if r[1].strip() == paras[0].strip()]
        if not cand:
            raise RuntimeError("pulled block for %s not found" % item["id"])
        b = max(cand)
        L("upsert", "block", "--id", str(b), "--update-tags", "[%d]" % TAG, "--update-properties", '{:%s "%s"}' % (BID, item["id"]))
    rec = st["posts"].setdefault(str(b), {})
    rec.update(id=item["id"], origin="studio", lossy=lossy, revision=item.get("revision"),
               studio_hash=sshash(item.get("contentMd")), hv=2, quotes=quote_map(blocks))
    save(st)
    set_root_src(b, blocks[0][1])
    write_children(b, blocks[1:])
    note_block(b, source_note(item, srcs))
    if item.get("status") == "public":
        rec["published"] = url(item)
        L("upsert", "block", "--id", str(b), "--update-properties", '{:%s "%s" :%s true}' % (BURL, rec["published"], PUB))
    rec["hash"] = canon_hash(st, b)
    save(st)
    say(st, "Pulled from Studio into Logseq (journal %s, block %d): %s '%s'%s" % (
        jt, b, item.get("status"), paras[0][:60], " " + rec["published"] if rec.get("published") else ""))


HOLE = "\x00%d\x00"
_MARK = re.compile(r"^\s*(#{1,6} |[-*+] |\d+[.)] |> )?")
_TARGETS = re.compile(r"!?\[\[\s*([0-9a-z]{20,32})|\]\(([^)\s]+)\)")


def _targets(t):
    return [m.group(1) or m.group(2) for m in _TARGETS.finditer(t or "")]


def logseq_text(studio, old_title, links=True, more_urls=None):
    """A Studio paragraph edit -> Logseq block text (inverse of studio_text), reusing the old block's link URLs
    (more_urls: id -> item URL for links the old text didn't have)."""
    urls = dict(more_urls or {})
    urls.update({m.group(3): m.group(2) for m in MDLINK.finditer(old_title or "")})

    def rep(m):
        if m.group(0).startswith("!") or not links or m.group(1) not in urls or not m.group(2):
            return m.group(0)
        return "[%s](%s)" % (m.group(2).strip(), urls[m.group(1)])
    return escape_ls(TRANS.sub(rep, studio))


def word_edits(post, title, kids, ctx, new_md, root_src=None):
    """FIX for structured posts: a Studio edit that only changes words inside paragraphs/list items that map 1:1
    to plain Logseq leaf blocks (no refs, embeds or children) -> [(block id, new Logseq text)] for the changed
    ones. None when anything else changed (links, embeds, list structure, block count, headings, the title...)."""
    holes = []

    def mark(nodes, depth):
        out = []
        for n in nodes:
            m = dict(n)
            t = n.get("title") or ""
            leaf = (not n.get("skip") and not n.get("link") and not n.get("src") and t.strip()
                    and not any(not k.get("skip") for k in n.get("children", [])) and not REF.search(t)
                    and not (n.get("heading") and re.match(r"^#{1,6} ", t)))
            if leaf:
                m["title"] = HOLE % len(holes)
                holes.append((n, "" if depth is None else "  " * depth + "  "))
            m["children"] = mark(n.get("children", []), 0 if depth is None else depth + 1)
            out.append(m)
        return out
    marked = mark(kids, None)
    if not holes:
        return None
    links = post not in ctx.keep_md
    tmpl = render(post, title, marked, ctx, root_src).body
    olds = [studio_text((n.get("title") or "").strip(), links) for n, _ in holes]
    filled = re.sub(r"\x00(\d+)\x00", lambda m: olds[int(m.group(1))].replace("\n", "\n" + holes[int(m.group(1))][1]), tmpl)
    if filled != render(post, title, kids, ctx, root_src).body:
        return None                       # template doesn't reproduce the current render: don't guess
    parts = re.split(r"\x00(\d+)\x00", tmpl)
    pat = "".join(re.escape(x) if i % 2 == 0 else "([\\s\\S]*?)" for i, x in enumerate(parts))
    m = re.fullmatch(pat, (new_md or "").rstrip("\n") + "\n")
    if not m:
        return None
    edits, new_titles = [], {}
    for i, (n, ind) in enumerate(holes):
        g = m.group(i + 1)
        if g.count("\n") != olds[i].count("\n") or (ind and g.count("\n" + ind) != g.count("\n")):
            return None
        g = g.replace("\n" + ind, "\n") if ind else g
        if g == olds[i]:
            continue
        ol, nl = olds[i].split("\n"), g.split("\n")
        if any(_MARK.match(a).group(1) != _MARK.match(b).group(1) for a, b in zip(ol, nl)):
            return None
        if _targets(olds[i]) != _targets(g) or not g.strip():
            return None
        nt = logseq_text(g, n.get("title"), links)
        if studio_text(nt, links) != g:
            return None
        edits.append((n["id"], nt))
        new_titles[n["id"]] = nt

    def swap(nodes):
        return [dict(n, title=new_titles.get(n.get("id"), n.get("title")), children=swap(n.get("children", [])))
                for n in nodes]
    if not same_text(new_md, render(post, title, swap(kids), ctx, root_src).body):
        return None
    return edits


# ---------------------------------------------------------------------------------------------------------------
# STRUCTURAL PULL (pure planning): a Studio edit of a post built from a Logseq tree -> block operations.
# The current render is a sequence of units (title, top-level paragraphs, list items, quote paragraphs), each tied
# to one Logseq block. Studio's markdown is cut into units the same way, the two sequences are aligned (exact runs
# first, then the most similar pairs inside changed stretches), and the result is checked by rendering the
# simulated new tree: only a plan whose render equals Studio's text is applied.
_DIRECTIVE = re.compile(r"^\s*!\[\[\s*[0-9a-z]{20,32}\s*(?:\|[^\n]*)?\]\]\s*$")


def md_units(md):
    """Studio markdown -> [{kind, depth, text}] in the render's own conventions, or None when it doesn't parse
    as such (odd list indents, a list straight after the title...)."""
    out = []
    for i, chunk in enumerate(c for c in re.split(r"\n[ \t]*\n", (md or "").strip("\n")) if c.strip()):
        lines = chunk.split("\n")
        if i == 0:
            out.append({"kind": "title", "depth": -1, "text": chunk.strip()})
            continue
        if _DIRECTIVE.match(lines[0]):
            out.append({"kind": "quote", "depth": -1, "text": chunk.strip()})
            continue
        m = re.match(r"^( *)- ", lines[0])
        if not m:
            out.append({"kind": "para", "depth": -1, "text": chunk.strip()})
            continue
        if len(lines) == 1 and not m.group(1):
            # a one-line '- x' chunk is either a paragraph block whose text starts with '- ' or a one-item list:
            # both render the same; struct_plan picks whichever the current tree has (alt)
            out.append({"kind": "para", "depth": -1, "text": chunk.strip(), "alt": ("item", 0, chunk.strip()[2:])})
            continue
        cur = None
        for ln in lines:
            m = re.match(r"^( *)- (.*)$", ln)
            if m and len(m.group(1)) % 2 == 0 and (cur is None or len(m.group(1)) <= 2 * cur["depth"] + 2):
                cur = {"kind": "item", "depth": len(m.group(1)) // 2, "text": m.group(2), "ind": m.group(1) + "  "}
                out.append(cur)
            elif cur is not None and ln.startswith(cur["ind"]):
                cur["text"] += "\n" + ln[len(cur["ind"]):]
            else:
                return None
        for u in out:
            u.pop("ind", None)
    return out


def _words(t):
    return re.findall(r"\w+", (t or "").lower())


def _sim(a, b):
    """Similarity of two unit texts: max(ratio, share of the shorter text's words found in order in the other)."""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return 1.0 if a.strip() == b.strip() else 0.0
    sm = difflib.SequenceMatcher(None, wa, wb, autojunk=False)
    m = sum(x.size for x in sm.get_matching_blocks())
    return max(sm.ratio(), m / min(len(wa), len(wb)))


def _pair(old, new, thr=0.5):
    """Monotone pairing of two unit lists maximising total similarity (pairs below thr don't count) -> [(i, j)]."""
    n, m = len(old), len(new)
    if not n or not m:
        return []
    S = [[(_sim(old[i]["text"], new[j]["text"]) if old[i]["kind"] != "quote" and new[j]["kind"] != "quote"
           and not old[i].get("inl") else 0.0) for j in range(m)] for i in range(n)]
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            D[i][j] = max(D[i + 1][j], D[i][j + 1], (S[i][j] + D[i + 1][j + 1]) if S[i][j] >= thr else 0.0)
    out, i, j = [], 0, 0
    while i < n and j < m:
        if S[i][j] >= thr and abs(D[i][j] - (S[i][j] + D[i + 1][j + 1])) < 1e-9:
            out.append((i, j))
            i, j = i + 1, j + 1
        elif D[i][j] == D[i + 1][j]:
            i += 1
        else:
            j += 1
    return out


def align_units(old, new):
    """-> {new index: old index} (title to title), exact runs first, then similar pairs in changed stretches."""
    key = lambda u: (u["kind"] if u["kind"] != "item" else "item%d" % u["depth"], u["text"])
    mp = {0: 0}
    sm = difflib.SequenceMatcher(None, [key(u) for u in old[1:]], [key(u) for u in new[1:]], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                mp[j1 + k + 1] = i1 + k + 1
        elif op == "replace":
            for a, c in _pair(old[1 + i1:1 + i2], new[1 + j1:1 + j2]):
                mp[1 + j1 + c] = 1 + i1 + a
    return mp


def rebuild_title(post, node, new_text, ctx, urls=None):
    """Studio text of one unit -> Logseq title for `node`, keeping its refs as anchors: a live link must come back
    with the same target (a changed label -> labeled ref `[label]([[x]])`), a pending/plain-title ref's text must be
    unchanged; the text between anchors is taken from Studio (logseq_text). None when that doesn't round-trip."""
    old = node.get("title") or ""
    h = node.get("heading")
    if isinstance(h, int) and h > 0 and not re.match(r"^#{1,6} ", old):
        pre = "#" * min(h, 6) + " "
        if not new_text.startswith(pre):
            return None
        new_text = new_text[len(pre):]
    links = post not in ctx.keep_md
    out, cur, pos = [], 0, 0
    for m in LREF.finditer(old):
        scratch = Render()
        _, piece = conv(scratch, post, m.group(0), ctx)
        seg_old = old[pos:m.start()]
        pos = m.end()
        lm = LINK.fullmatch(piece)
        if lm:
            hit = next((x for x in LINK.finditer(new_text, cur) if x.group(1) == lm.group(1)), None)
            if not hit:
                return None
            seg, lab = new_text[cur:hit.start()], hit.group(2).strip()
            if lab == lm.group(2).strip():
                tok = m.group(0)
            elif m.group(1):                                   # [label]([[x]]) / [label](((x))): new label
                tok = "[%s]%s" % (lab, m.group(0)[m.group(0).index("]") + 1:])
            elif m.group(5) and not m.group(4):                # [[x]]
                tok = "[%s]([[%s]])" % (lab, m.group(5).strip())
            elif m.group(6):                                   # ((uuid))
                tok = "[%s](((%s)))" % (lab, m.group(6))
            else:
                return None
            cur = hit.end()
        elif piece:
            at = new_text.find(piece, cur)
            if at < 0:
                return None
            seg, tok, cur = new_text[cur:at], m.group(0), at + len(piece)
        else:
            return None                                        # a removed link leaves no anchor to align on
        if seg != studio_text(seg_old, links) and _unknown_links(seg, seg_old, urls):
            return None
        out.append(logseq_text(seg, seg_old, links, urls) if seg != studio_text(seg_old, links) else seg_old)
        out.append(tok)
    tail_old = old[pos:]
    tail = new_text[cur:]
    if tail != studio_text(tail_old, links) and _unknown_links(tail, tail_old, urls):
        return None
    out.append(logseq_text(tail, tail_old, links, urls) if tail != studio_text(tail_old, links) else tail_old)
    t = "".join(out)
    if conv(Render(), post, t, ctx)[1] != new_text.strip():
        return None
    return t


def _unknown_links(studio, old_title, urls):
    """Blyg links in a Studio segment whose item URL is unknown (they couldn't be written as Logseq links)."""
    known = set((urls or {}).keys()) | {m.group(3) for m in MDLINK.finditer(old_title or "")}
    return [m.group(1) for m in TRANS.finditer(studio) if not m.group(0).startswith("!") and m.group(1) not in known]


def raw_index(kids):
    out = {}

    def walk(nodes, parent):
        for n in nodes:
            out[n["id"]] = (n, parent)
            walk(n.get("children", []), n["id"])
    walk(kids, None)
    return out


def struct_plan(post, title, kids, ctx, new_md, root_src=None, is_page=False, urls=None):
    """Plan the Logseq changes that make this post render as `new_md` (Studio's text without 'Linked from').
    -> (plan, None) or (None, reason). plan = {"texts": [(block, new title)], "place": [(key, parent, prev)],
    "new": {key: title}, "removed": [block], "sim": simulated children}. key = a block id or 'new:<n>'; parent
    None = the post itself; prev None = first rendered child."""
    r = render(post, title, kids, ctx, root_src)
    if same_text(new_md, r.body):
        return {"texts": [], "place": [], "new": {}, "removed": [], "sim": kids}, None
    old = r.units
    new = md_units(new_md)
    if not new:
        return None, "Studio text doesn't parse as paragraphs and lists"
    have = {(u["kind"], u["depth"], u["text"]) for u in old}
    for u in new:
        a = u.pop("alt", None)
        if a and ("para", -1, u["text"]) not in have and a in have:
            u.update(kind=a[0], depth=a[1], text=a[2])
    mp = align_units(old, new)
    raw = raw_index(kids)
    used = set(mp.values())
    for i, u in enumerate(old):
        if u["inl"] and i not in used:
            return None, "an edit inside text inlined from an embedded block"
    for j, i in mp.items():
        if old[i]["inl"] and old[i]["text"] != new[j]["text"]:
            return None, "an edit inside text inlined from an embedded block"
        if old[i]["kind"] == "quote" and old[i]["text"] != new[j]["text"]:
            return None, "an edit inside a quote"
    texts, newt = [], {}
    if new[0]["text"] != old[0]["text"]:
        if is_page:
            return None, "the title of a page post changed (rename the page in Logseq)"
        if root_src:
            return None, "the title line is a quote"
        t = rebuild_title(post, {"title": title}, new[0]["text"], ctx, urls)
        if t is None:
            return None, "the title's links don't map back"
        texts.append((post, t))
    # desired tree
    placed, nkey = [], 0
    last_top, last_at = None, {}
    for j, u in enumerate(new[1:], 1):
        i = mp.get(j)
        o = old[i] if i is not None else None
        if o and o["inl"] == "in":
            last_at[u["depth"]] = "INLINE"
            continue
        if o is None:
            if u["kind"] == "quote":
                return None, "a quote was edited or added in Studio"
            if _DIRECTIVE.search(u["text"]) or re.search(r"(?m)^\s*!\[\[", u["text"]):
                return None, "a quote added in Studio"
            if post not in ctx.keep_md and _unknown_links(u["text"], "", urls):
                return None, "a link to an item I can't find the address of"
            nkey += 1
            key = "new:%d" % nkey
            newt[key] = logseq_text(u["text"], "", post not in ctx.keep_md, urls)
        else:
            key = o["tid"]
            if key not in raw:
                return None, "block %s isn't in the post's tree" % key
            if o["kind"] != "quote" and not o["inl"] and o["text"] != u["text"]:
                if o["node"].get("src") or o["node"].get("link"):
                    return None, "an edit inside a quote"
                t = rebuild_title(post, o["node"], u["text"], ctx, urls)
                if t is None:
                    return None, "links in an edited paragraph don't map back to the same targets"
                texts.append((key, t))
        if u["kind"] in ("para", "quote") and u["depth"] == -1:
            if u["kind"] == "quote" and o and raw[key][1] is not None:
                parent = raw[key][1]          # a quote inside a list keeps its place (markdown can't show it)
            else:
                parent, last_top = None, key
                last_at = {}
        else:
            d = u["depth"]
            parent = last_top if d == 0 else last_at.get(d - 1)
            if parent is None or parent == "INLINE":
                return None, "a list item without a paragraph or item above it"
            last_at = {k: v for k, v in last_at.items() if k < d}
            last_at[d] = key
        placed.append((key, parent))
    keys = {k for k, _ in placed}
    tpos = dict(texts)
    shown = {k for k in raw if not _hidden(raw, k)}
    removed = [k for k in raw if k in shown and k not in keys]
    removed = [k for k in removed if not _ancestor_in(raw, k, set(removed))]

    # simulate
    def mk(key):
        if str(key).startswith("new:"):
            return {"id": None, "title": newt[key], "children": [], "link": None, "heading": None, "skip": False}
        n = raw[key][0]
        return dict(n, title=tpos.get(key, n.get("title")), children=[])
    sim = {k: mk(k) for k in keys}
    top = []
    for k, par in placed:
        (top if par is None else sim[par]["children"]).append(sim[k])
    for k, (n, par) in raw.items():               # unrendered children (notes, #NoBlyg...) stay where they are
        if n.get("skip") and (par is None or par in sim):
            (top if par is None else sim[par]["children"]).append(n)
    rr = render(post, tpos.get(post, title), top, ctx, root_src)
    if not same_text(new_md, rr.body):
        return None, "couldn't map the edit onto the Logseq tree"
    place, prev = [], {}
    old_prev = {}
    for par_key in [None] + [k for k in raw]:
        sibs = [n["id"] for n in (kids if par_key is None else raw[par_key][0].get("children", []))
                if not n.get("skip") and n["id"] in keys]      # blocks leaving don't count as neighbours
        for a, b in zip([None] + sibs, sibs):
            old_prev[b] = (par_key, a)
    for k, par in placed:
        pv = prev.get(par)
        if str(k).startswith("new:") or old_prev.get(k) != (par, pv):
            place.append((k, par, pv))
        prev[par] = k
    return {"texts": texts, "place": place, "new": newt, "removed": removed, "sim": top}, None


def _hidden(raw, k):
    """True when the block or an ancestor is left out of the render (agent note, #NoBlyg, property value)."""
    while k is not None:
        if raw[k][0].get("skip"):
            return True
        k = raw[k][1]
    return False


def _ancestor_in(raw, k, ids):
    p = raw[k][1]
    while p is not None:
        if p in ids:
            return True
        p = raw[p][1]
    return False


def pull_words(st, b, rec, item, items=None, ps=None):
    """Structured post edited in Studio: apply word-only paragraph edits to the matching Logseq blocks.
    -> True when handled (applied, or nothing to apply), False when the edit needs a human."""
    ps = ps or posts()
    if b not in ps:
        return False
    tr, ctx = context(st, ps, {i: it.get("status") for i, it in (items or {}).items()}, items)
    edits = word_edits(b, ps[b]["title"], tr.get(b, []), ctx, strip_backlinks(item.get("contentMd")), ps[b].get("src"))
    if edits is None:
        return False
    if DRY:
        print("would apply Studio word edits to blocks %s of post %d" % ([e[0] for e in edits], b))
        return True
    done = []
    try:
        for nid, text in edits:
            L("upsert", "block", "--id", str(nid), "--content", text)
            done.append(nid)
    finally:
        if done and len(done) < len(edits):
            rec["hash"] = canon_hash(st, b, ps)  # Logseq holds part of it now: next run continues, no false conflict
    rec.update(studio_hash=sshash(item.get("contentMd")), revision=item.get("revision"))
    rec["hash"] = canon_hash(st, b, ps)
    rec.pop("body_hash", None)
    for k in ("conflict", "studio_notice"):
        rec.pop(k, None)
    say(st, "Studio edit synced into Logseq block %d (%s): %d paragraph block(s) updated (%s)." % (
        b, rec["id"], len(edits), ", ".join(str(e[0]) for e in edits) or "none"))
    return True


def et_day():
    n = datetime.datetime.now(TZ)
    return n.strftime("%a %b ") + str(n.day) + n.strftime(", %Y") + " " + CFG.get("tz_label", "ET")


def holding_block(b):
    """'Removed in Studio (<ET date>)' at the end of the post (tagged #NoBlyg + #AI-GENERATED, so neither it nor
    what's under it is ever rendered): where the structural pull moves blocks Studio removed. Reused per day."""
    text = "Removed in Studio (%s)" % et_day()
    if b in PAGE_POSTS:
        rows = q('[:find ?c ?t :in $ ?p :where [?c :block/page ?p] [?c :block/parent ?p] [?c :block/title ?t]]', "[%d]" % b) or []
    else:
        rows = q('[:find ?c ?t :in $ ?p :where [?c :block/parent ?p] [?c :block/title ?t]]', "[%d]" % b) or []
    hit = [c for c, t in rows if (t or "").strip() == text]
    if hit:
        return max(hit)
    tags = [AI] + ([NOBLYG[0]] if NOBLYG[0] else [])
    if b in PAGE_POSTS:
        return new_child(parent_page=title_of(b), text=text, tags=tags, props_edn="{:%s true}" % ACK)
    return new_child(parent_id=b, text=text, tags=tags, props_edn="{:%s true}" % ACK)


def apply_plan(b, plan):
    """Carry out a struct_plan: text updates, new blocks + moves in document order, then soft deletes (moved under
    the holding block, never removed). -> (new block ids, holding block or None)."""
    ids = {}

    def real(k):
        return ids.get(k, k)
    for nid, t in plan["texts"]:
        L("upsert", "block", "--id", str(nid), "--content", t)
    for k, par, pv in plan["place"]:
        parent = b if par is None else real(par)
        where = ["--target-id", str(real(pv)), "--pos", "sibling"] if pv is not None else \
            ["--target-id", str(parent), "--pos", "first-child"]
        if str(k).startswith("new:"):
            t = plan["new"][k]
            before = set(q('[:find [?c ...] :in $ ?p :where [?c :block/parent ?p]]', "[%d]" % parent) or [])
            L("upsert", "block", "--content", t, *where)
            rows = q('[:find ?c ?t :in $ ?p :where [?c :block/parent ?p] [?c :block/title ?t]]', "[%d]" % parent) or []
            cand = [c for c, tt in rows if c not in before and (tt or "").strip() == t.strip()] or \
                [c for c, tt in rows if c not in before]
            if not cand:
                raise RuntimeError("new block not found under %d: %s" % (parent, t[:60]))
            ids[k] = max(cand)
            L("upsert", "block", "--id", str(ids[k]), "--update-properties", "{:%s true}" % ACK)   # ack (untagged)
        else:
            L("upsert", "block", "--id", str(k), *where)
    hold = None
    if plan["removed"]:
        hold = holding_block(b)
        for k in plan["removed"]:
            L("upsert", "block", "--id", str(k), "--target-id", str(hold), "--pos", "last-child")
    return sorted(ids.values()), hold


def pull_struct(st, b, rec, item, items=None, ps=None):
    """Structured post edited in Studio beyond word changes: align and apply (see struct_plan).
    -> (True, None) when applied, (False, reason) when it needs a human."""
    ps = ps or posts()
    if b not in ps:
        return False, "post block not found"
    status = {i: it.get("status") for i, it in (items or {}).items()}
    tr, ctx = context(st, ps, status, items)
    new_md = strip_backlinks(item.get("contentMd"))
    urls = link_urls(new_md, items, st)
    plan, why = struct_plan(b, ps[b]["title"], tr.get(b, []), ctx, new_md, ps[b].get("src"), ps[b].get("is_page"), urls)
    if plan is None:
        return False, why
    summary = "%d text update(s), %d new block(s), %d moved, %d removed (soft)" % (
        len(plan["texts"]), len(plan["new"]), len([1 for k, _, _ in plan["place"] if not str(k).startswith("new:")]),
        len(plan["removed"]))
    if DRY:
        print("would apply Studio structure edit to post %d: %s" % (b, summary))
        return True, None
    new_ids, hold = apply_plan(b, plan)
    ps2 = posts()
    tr2, ctx2 = context(st, ps2, status, items)
    r2 = render(b, ps2[b]["title"], tr2.get(b, []), ctx2, ps2[b].get("src"))
    ok = same_text(new_md, r2.body)
    rec.update(studio_hash=sshash(item.get("contentMd")), revision=item.get("revision"))
    rec["hash"] = canon_hash(st, b, ps2)
    rec.pop("body_hash", None)
    for k in ("conflict", "studio_notice"):
        rec.pop(k, None)
    say(st, "Studio edit synced into Logseq post %d (%s): %s%s%s%s" % (
        b, rec["id"], summary, "; new blocks %s" % new_ids if new_ids else "",
        "; removed blocks are under 'Removed in Studio' (block %d, excluded from the post)" % hold if hold else "",
        "" if ok else ". WARNING: the Logseq render still differs from Studio; check the post"))
    return True, None


def pull_update(st, b, rec, item, cur_hash=None, items=None, ps=None):
    sh_ = sshash(item.get("contentMd"))
    if item.get("status") == "public" and not rec.get("published"):
        rec["published"] = url(item)
        if not DRY:
            set_props(b, '{:%s "%s" :%s true}' % (BURL, rec["published"], PUB))
            note_block(b, "Published (Hermes, %s, seen in Studio): %s (version %s)" % (stamp(), rec["published"], item.get("version")))
            say(st, "Published in Studio: %s (Logseq block %d updated)" % (rec["published"], b))
    if not rec.get("studio_hash"):
        rec["studio_hash"] = sh_          # baseline for records made before the pull existed
        return
    if rec["studio_hash"] == sh_:
        return
    if cur_hash is not None and cur_hash != rec.get("hash"):
        if rec.get("conflict") != sh_:
            say(st, "Conflict on block %d (%s): changed in both Studio and Logseq. Nothing synced; tell me which "
                    "side wins." % (b, rec["id"]))
            rec["conflict"] = sh_
        return
    if rec.get("structured") or b in PAGE_POSTS:     # page posts are always built from a tree
        if pull_words(st, b, rec, item, items, ps):
            return
        done, why = pull_struct(st, b, rec, item, items, ps)
        if done:
            return
        if rec.get("studio_notice") != sh_:
            say(st, "Block %d (%s) was edited in Studio, but I can't map the edit onto its Logseq tree (%s), so I "
                    "didn't change Logseq. Copy the edit into Logseq (for inlined text: into the embedded block "
                    "itself); the next sync pushes it back." % (b, rec["id"], why))
            rec["studio_notice"] = sh_
        return
    srcs = sources(item)
    blocks, lossy = to_blocks(item.get("contentMd", ""), srcs, link_urls(item.get("contentMd"), items, st))
    if DRY:
        print("would rewrite block", b, "from Studio", item["id"], "(lossy)" if lossy else "")
        return
    for c, _ in body_kids(b):
        L("remove", "block", "--id", str(c))
    L("upsert", "block", "--id", str(b), "--content", blocks[0][0] if blocks else "")
    had = BSRC and q('[:find ?v . :in $ ?b :where [?b :%s ?x] [?x :block/title ?v]]' % BSRC, "[%d]" % b)
    set_root_src(b, blocks[0][1] if blocks else None, had)
    write_children(b, blocks[1:])
    rec.update(studio_hash=sh_, lossy=lossy, revision=item.get("revision"), quotes=quote_map(blocks))   # not sticky
    rec["hash"] = canon_hash(st, b)
    rec.pop("body_hash", None)
    rec.pop("conflict", None)
    say(st, "Studio edit synced into Logseq block %d (%s)." % (b, rec["id"]))


def pull(st, items=None):
    byid = {rec.get("id"): int(b) for b, rec in st["posts"].items() if rec.get("id")}
    ignore = set(st.get("pull_ignore", []))
    if items is None:
        items = {i["id"]: i for i in studio_items()}
    ps = None
    for item in items.values():
        if item.get("status") not in ("draft", "public") or item["id"] in ignore:
            continue
        b = byid.get(item["id"])
        if ONLY and (not b or b not in ONLY):
            continue
        try:
            if b and title_of(b):
                rec = st["posts"][str(b)]
                cur = None
                if rec.get("studio_hash") and rec["studio_hash"] != sshash(item.get("contentMd")):
                    ps = ps or posts()
                    cur = canon_hash(st, b, ps)
                pull_update(st, b, rec, item, cur, items, ps)
            else:
                if b:   # block deleted in Logseq: forget the stale record, re-pull
                    st["posts"].pop(str(b), None)
                pull_new(st, item, items)
        except RuntimeError as e:
            if str(e) != "frozen":
                print("pull %s: %s" % (item.get("id"), e), file=sys.stderr)
        save(st)


def find_block(st, key):
    if key.isdigit():
        return int(key)
    for b, rec in st["posts"].items():
        if rec.get("id") == key:
            return int(b)
    return None


def lock(wait):
    """One run at a time: two overlapping runs during a graph-worker outage once both pulled the same Studio items
    (duplicate journal blocks + bogus new drafts). Cron sync skips if held; manual commands wait."""
    import fcntl
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    fh = open(STATE + ".lock", "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except BlockingIOError:
        sys.exit(0)
    return fh


def main():
    cmd = ARGS[0] if ARGS else "sync"
    _lk = lock(wait=cmd != "sync")
    st = load()
    if cmd == "sync":
        sync(st)
        pull(st)        # fresh item list: the sync's own PATCHes must not look like Studio edits
    elif cmd == "pull":
        pull(st)
    elif cmd == "link" and len(ARGS) == 4:
        post, target, choice = int(ARGS[1]), int(ARGS[2]), ARGS[3].lower()
        if choice not in ("placeholder", "text", "remove"):
            sys.exit("choice must be placeholder, text or remove")
        k = gkey(post, target)
        if k not in st.setdefault("gate", {}):
            st["gate"][k] = {"post": post, "target": target, "title": title_of(target), "q": None,
                             "asked": int(time.time()), "decision": None}
        decide(st, k, choice)
        save(st)
        sync(st, only=post)
    elif cmd == "publish" and len(ARGS) > 1:
        b = find_block(st, ARGS[1])
        if not b:   # a Studio draft made elsewhere: publish it directly
            s, item = call("GET", "/items/%s" % ARGS[1])
            if s != 200:
                sys.exit("unknown blyg-id/block: %s (%s)" % (ARGS[1], s))
            if DRY:
                print("would publish Studio item", item["id"], item["status"], "rev", item["revision"])
                return
            body = {"expectedRevision": item["revision"]}
            if NOTE_ARG:
                body["note"] = NOTE_ARG
            s, r = call("POST", "/items/%s/publish" % item["id"], body)
            say(st, "Published: %s" % url(item) if s == 200 else "Publish failed (%s): %s" % (s, str(r)[:300]))
            return
        rec = st["posts"].get(str(b), {})
        if rec.get("id"):
            item = get_item(rec["id"])
            if item.get("status") == "public" and item.get("dirty"):
                publish_staged(st, b, rec, item, NOTE_ARG)
                save(st)
                print("published staged changes", rec.get("published"))
                return
        if not DRY:
            posts()                      # fills PAGE_POSTS so a page post gets `upsert page`
            set_props(b, "{:%s true}" % PUB)
        sync(st, only=b)
        rec = st["posts"].get(str(b), {})
        print("published" if rec.get("published") else "NOT published", rec.get("published", ""))
    elif cmd == "capture" and len(ARGS) > 1:
        text = " ".join(ARGS[1:]).strip()
        jt = journal_title(today())
        if not jt:
            sys.exit("today's journal page not found")
        if DRY:
            print("would capture on", jt, text[:60])
            return
        L("upsert", "block", "--target-page", jt, "--content", text, "--update-tags", "[%d]" % TAG,
          "--update-properties", "{:%s true}" % ACK)
        new = q('[:find [?b ...] :in $ ?tag ?t :where [?b :block/tags ?tag] [?b :block/title ?t]]',
                json.dumps([TAG, text])) or []
        new = [b for b in new if str(b) not in st["posts"]]
        if not new:
            sys.exit("captured block not found (non-ASCII title?); the cron will pick it up")
        sync(st, only=max(new))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
