#!/usr/bin/env python3
"""logseq-blyg: two-way sync between a Logseq DB graph and a Blygger Studio blyg. WIP. No LLM.

Logseq side: a block tagged #BlygPost becomes a Studio DRAFT (title = first paragraph, each direct child = one
more paragraph; Hermes's own #AI-GENERATED children are skipped). While it is a draft, edits in Logseq update the
draft. Tick the block's `publish` checkbox -> it is published (POST /items/{id}/publish with expectedRevision) and
`blyg-url` is filled. Telegram side: each new draft gets a preview in the 'Blyg drafts' topic; reply `/publish`
to the preview (the Hermes session there runs `blyg-publish.py publish <blyg-id>`), or `capture <text>` makes a
new #BlygPost journal block + draft from a message.

Refuses (and says why in the topic): [[links]] / ((refs)) in the text (private titles would leak), empty text.
Published items are never revised automatically (a revision needs a change note); it posts one notice instead.

Usage: blyg-publish.py [sync]            (cron, every 5 min; prints nothing when idle)
       blyg-publish.py publish <blyg-id|block-id>
       blyg-publish.py capture <text>     (new #BlygPost on today's journal + draft + preview)
       blyg-publish.py --dry-run          (show what sync would do)
Config: config.json next to this script (or $BLYG_CONFIG); see config.example.json.
State: config "state" (default ~/.local/state/logseq-blyg/state.json)"""
import datetime, hashlib, json, os, re, shlex, subprocess, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from blyg_api import call, CFG  # noqa: E402

G = CFG["graph"]
DRY = "--dry-run" in sys.argv
ARGS = [a for a in sys.argv[1:] if a != "--dry-run"]
STATE = os.path.expanduser(CFG.get("state", "~/.local/state/logseq-blyg/state.json"))
TAG = CFG["tags"]["post"]            # db id of the #BlygPost tag
AI = CFG["tags"]["ai_generated"]     # db id of the #AI-GENERATED tag (agent notes, never sent)
P = CFG["properties"]                # user.property/<name>-<suffix> idents in your graph
ACK, PUB, BID, BURL = P["ack"], P["publish"], P["blyg_id"], P["blyg_url"]
CHAT = str(CFG.get("telegram", {}).get("chat_id", ""))   # empty = no Telegram, print only
SITE = CFG["site"].rstrip("/")
TZ = datetime.timezone(datetime.timedelta(hours=CFG.get("utc_offset_hours", 0)))
LSQ = CFG.get("logseq_cmd", "logseq")                  # e.g. "lsq" or "logseq"
LSQ_SSH = CFG.get("logseq_ssh_host")                   # run the CLI over ssh on this host, or locally if unset
UA = CFG.get("user_agent", "logseq-blyg/0.1 (+https://github.com/Haml3t/logseq-blyg)")
FRAGMENT_CAP = 1000


def L(*a):
    cmd = "HL_JOB=blyg-publish %s " % LSQ + " ".join(shlex.quote(x) for x in a) + " --graph %s -o json" % shlex.quote(G)
    d = {}
    for i in range(3):
        argv = ["ssh", LSQ_SSH, cmd] if LSQ_SSH else ["bash", "-c", cmd]
        r = subprocess.run(argv, capture_output=True, text=True, timeout=300)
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
        if DRY:
            return None
        r = tg("createForumTopic", name="Blyg drafts")
        st["topic"] = r["result"]["message_thread_id"]
        save(st)
        tg("sendMessage", message_thread_id=st["topic"], text=(
            "Blyg drafts. Each #BlygPost block in Logseq (or a message here starting with 'post:') becomes a Studio "
            "draft, and I post a preview here. Reply /publish to a preview to publish it, or tick 'publish' on the "
            "block. Nothing goes public without that."))
    return st["topic"]


def say(st, text):
    print(text)
    if DRY or not CHAT:
        return
    t = topic(st)
    tg("sendMessage", message_thread_id=t, text=text, disable_web_page_preview="true")


def posts():
    rows = q('[:find ?b ?t ?u :in $ ?tag :where [?b :block/tags ?tag] [?b :block/title ?t] [?b :block/updated-at ?u]]',
             "[%d]" % TAG) or []
    pub = {r for r in (q('[:find [?b ...] :in $ ?tag :where [?b :block/tags ?tag] [?b :%s true]]' % PUB, "[%d]" % TAG) or [])}
    return {r[0]: {"title": r[1], "publish": r[0] in pub} for r in rows}


def content(b, title):
    kids = q('[:find ?c ?o ?t :in $ ?p ?ai :where [?c :block/parent ?p] [?c :block/order ?o] [?c :block/title ?t] '
             '(not [?c :logseq.property/created-from-property _]) (not [?c :block/tags ?ai])]', "[%d %d]" % (b, AI)) or []
    paras = [title.strip()] + [t.strip() for _, _, t in sorted(kids, key=lambda r: r[1]) if t and t.strip()]
    return "\n\n".join(p for p in paras if p) + "\n", len(kids)


def problem(md):
    if not md.strip():
        return "empty text"
    if "[[" in md or "((" in md:
        return "it has [[links]] or ((refs)) (they would leak private page titles); replace them with plain text or URLs"
    return None


def url(item):
    return "%s/%s/%s/" % (SITE, "f" if item.get("kind") == "fragment" else "t", item["id"])


def note_block(b, text):
    if DRY:
        return
    L("upsert", "block", "--target-id", str(b), "--pos", "last-child", "--content", text,
      "--update-tags", "[%d]" % AI, "--update-properties", "{:%s true}" % ACK)


def today():
    return datetime.datetime.now(TZ).date()


def preview(st, b, item, md):
    first = md.strip().split("\n")[0][:60]
    say(st, "Draft %s, %d chars. Feed title: '%s'\nblyg-id %s (Logseq block %d)\nReply /publish to post it, or tick "
            "'publish' on the block. Edits to the Logseq block update the draft until it's published.\n"
            "(for the agent: on /publish run blyg-publish.py publish %s)"
        % (item.get("kind", "?"), len(md), first, item["id"], b, item["id"]))


def do_publish(st, b, rec):
    s, item = call("GET", "/items/%s" % rec["id"])
    if s != 200:
        say(st, "Publish failed for block %d: GET item %s %s" % (b, s, str(item)[:200]))
        return False
    if item.get("status") == "public" and not item.get("dirty"):
        rec["published"] = url(item)
        return True
    if DRY:
        print("would publish", rec["id"], "rev", item["revision"])
        return False
    s, r = call("POST", "/items/%s/publish" % rec["id"], {"expectedRevision": item["revision"]})
    if s != 200:
        say(st, "Publish failed for block %d (%s): %s" % (b, s, str(r)[:300]))
        return False
    rec["published"] = url(item)
    rec["revision"] = r.get("revision", item["revision"])
    L("upsert", "block", "--id", str(b), "--update-properties", '{:%s "%s" :%s true}' % (BURL, rec["published"], PUB))
    note_block(b, "Published (Hermes, %s): %s (version %s)" % (today(), rec["published"], r.get("version")))
    say(st, "Published: %s" % rec["published"])
    return True


def sync(st, only=None):
    ps = posts()
    for b, p in sorted(ps.items()):
        if only and b != only:
            continue
        rec = st["posts"].setdefault(str(b), {})
        try:
            md, nkids = content(b, p["title"])
            h = hashlib.sha256(md.encode()).hexdigest()[:16]
            bad = problem(md)
            if bad:
                if rec.get("refused") != h:
                    say(st, "Not sending Logseq block %d to the blyg: %s." % (b, bad))
                    rec["refused"] = h
                continue
            rec.pop("refused", None)
            if not rec.get("id"):
                kind = "fragment" if len(md) <= FRAGMENT_CAP and nkids == 0 else "thread"
                if DRY:
                    print("would create draft", kind, b, md[:60])
                    continue
                s, item = call("POST", "/items", {"contentMd": md, "kind": kind})
                if s not in (200, 201):
                    say(st, "Draft create failed for block %d (%s): %s" % (b, s, str(item)[:300]))
                    continue
                rec.update(id=item["id"], hash=h, revision=item.get("revision"), studio_hash=shash(item.get("contentMd", md)))
                save(st)
                L("upsert", "block", "--id", str(b), "--update-properties", '{:%s "%s"}' % (BID, item["id"]))
                note_block(b, "Draft (Hermes, %s): Studio draft %s, %s, %d chars. Tick 'publish' or reply /publish in "
                              "the Blyg drafts topic to post it." % (today(), item["id"], kind, len(md)))
                preview(st, b, item, md)
            elif rec.get("published"):
                if rec.get("hash") != h and rec.get("changed_notice") != h:
                    say(st, "Block %d changed after it was published (%s). I don't revise published posts on my own "
                            "(a revision needs a change note): reply here with what to do." % (b, rec["published"]))
                    rec["changed_notice"] = h
            elif rec.get("hash") != h and rec.get("lossy"):
                if rec.get("changed_notice") != h:   # pulled text with quotes/#tags: pushing would drop them
                    say(st, "Block %d (%s) came from Studio and has quotes or #tags that Logseq can't hold, so I "
                            "won't push your Logseq edit over it. Edit it in Studio (that syncs back here)." % (b, rec["id"]))
                    rec["changed_notice"] = h
            elif rec.get("hash") != h:
                s, item = call("GET", "/items/%s" % rec["id"])
                if s == 200 and item.get("status") == "draft" and not DRY:
                    s2, r = call("PATCH", "/items/%s" % rec["id"], {"contentMd": md, "expectedRevision": item["revision"]})
                    if s2 == 200:
                        rec.update(hash=h, revision=r.get("revision"), studio_hash=shash(r.get("contentMd", md)))
                        print("updated draft", rec["id"], "from block", b)
                    else:
                        say(st, "Draft update failed for block %d (%s): %s" % (b, s2, str(r)[:300]))
                elif s == 200 and item.get("status") == "public":
                    rec["published"] = url(item)
            if p["publish"] and rec.get("id") and not rec.get("published"):
                do_publish(st, b, rec)
        except RuntimeError as e:
            if str(e) != "frozen":
                print("block %d: %s" % (b, e), file=sys.stderr)
        save(st)


# ---------------------------------------------------------------------------------------------------------------
# PULL (Studio -> Logseq, 2026-11-24): posts written in Studio (or edited there) come back into the graph.
# - A Studio item with no state record becomes a #BlygPost block on the journal day it was created (ET): first
#   paragraph = the block, one child per further paragraph, blyg-id set, plus an #AI-GENERATED 'From Studio'
#   child (reply-to / quoted sources). The fast lane then ingests it like any journal note (links, objects).
# - Blyg transclusions (![[id | label]]) and #words would become Logseq pages/tags, so they are rewritten to plain
#   text + URL; such records are marked `lossy` and Logseq edits are never pushed back over them.
# - Studio text changed (studio_hash) and the Logseq copy untouched since the last sync -> Logseq is rewritten.
#   Both changed -> one conflict notice in Blyg drafts, nothing written.
# - Published in Studio -> blyg-url + publish ticked + 'Published' note on the block.
def shash(md):
    return hashlib.sha256((md or "").encode()).hexdigest()[:16]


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


def to_logseq(md, srcs):
    lossy = False

    def rep(mt):
        url_, au = srcs.get(mt.group(1), (None, None))
        lab = (mt.group(2) or "").strip()
        bits = ["Quoted from", au or "", ("'%s'" % lab) if lab else "", url_ or "(blyg item %s)" % mt.group(1)]
        return " ".join(b for b in bits if b)
    t = TRANS.sub(rep, md)
    t2 = re.sub(r"(^|\s)#(?=\w)", "\\1#\u200b", t.replace("[[", "[\u200b[").replace("((", "(\u200b("))
    lossy = t2 != md
    paras = [p.strip() for p in re.split(r"\n\s*\n", t2) if p.strip()]
    return paras, lossy


def et_date(iso):
    d = datetime.datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    return d.astimezone(TZ).date()


def by_blyg_id(bid):
    return q('[:find ?b . :in $ ?v :where [?b :%s ?x] [?x :block/title ?v]]' % BID, json.dumps([bid]))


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
        "" if not item.get("_lossy") else " when the text has no quotes/#tags (this one has, so they don't)"))
    return " ".join(bits)


def write_children(b, paras):
    for p in paras:
        L("upsert", "block", "--target-id", str(b), "--pos", "last-child", "--content", p)


def pull_new(st, item):
    srcs = sources(item)
    paras, lossy = to_logseq(item.get("contentMd", ""), srcs)
    if not paras:
        return
    item["_lossy"] = lossy
    d = et_date(item["created"])
    jt = q('[:find ?t . :in $ ?d :where [?p :block/journal-day ?d] [?p :block/title ?t]]',
           "[%d]" % (d.year * 10000 + d.month * 100 + d.day))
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
               studio_hash=shash(item.get("contentMd")))
    save(st)
    write_children(b, paras[1:])
    note_block(b, source_note(item, srcs))
    if item.get("status") == "public":
        rec["published"] = url(item)
        L("upsert", "block", "--id", str(b), "--update-properties", '{:%s "%s" :%s true}' % (BURL, rec["published"], PUB))
    rec["hash"] = shash(content(b, title_of(b))[0])
    save(st)
    say(st, "Pulled from Studio into Logseq (journal %s, block %d): %s '%s'%s" % (
        jt, b, item.get("status"), paras[0][:60], " " + rec["published"] if rec.get("published") else ""))


def title_of(b):
    return q('[:find ?t . :in $ ?b :where [?b :block/title ?t]]', "[%d]" % b) or ""


def pull_update(st, b, rec, item):
    sh = shash(item.get("contentMd"))
    if item.get("status") == "public" and not rec.get("published"):
        rec["published"] = url(item)
        if not DRY:
            L("upsert", "block", "--id", str(b), "--update-properties", '{:%s "%s" :%s true}' % (BURL, rec["published"], PUB))
            note_block(b, "Published (Hermes, %s, seen in Studio): %s (version %s)" % (today(), rec["published"], item.get("version")))
            say(st, "Published in Studio: %s (Logseq block %d updated)" % (rec["published"], b))
    if not rec.get("studio_hash"):
        rec["studio_hash"] = sh          # baseline for records made before the pull existed
        return
    if rec["studio_hash"] == sh:
        return
    md, _ = content(b, title_of(b))
    if shash(md) != rec.get("hash"):
        if rec.get("conflict") != sh:
            say(st, "Conflict on block %d (%s): changed in both Studio and Logseq. Nothing synced; tell me which "
                    "side wins." % (b, rec["id"]))
            rec["conflict"] = sh
        return
    srcs = sources(item)
    paras, lossy = to_logseq(item.get("contentMd", ""), srcs)
    if DRY:
        print("would rewrite block", b, "from Studio", item["id"])
        return
    kids = q('[:find [?c ...] :in $ ?p ?ai :where [?c :block/parent ?p] (not [?c :logseq.property/created-from-property _]) '
             '(not [?c :block/tags ?ai])]', "[%d %d]" % (b, AI)) or []
    for c in kids:
        L("remove", "block", "--id", str(c))
    L("upsert", "block", "--id", str(b), "--content", paras[0] if paras else "")
    write_children(b, paras[1:])
    rec.update(studio_hash=sh, lossy=lossy or rec.get("origin") == "studio" and rec.get("lossy", False),
               revision=item.get("revision"))
    rec["hash"] = shash(content(b, title_of(b))[0])
    rec.pop("conflict", None)
    say(st, "Studio edit synced into Logseq block %d (%s)." % (b, rec["id"]))


def pull(st):
    byid = {rec.get("id"): int(b) for b, rec in st["posts"].items() if rec.get("id")}
    ignore = set(st.get("pull_ignore", []))
    for item in studio_items():
        if item.get("status") not in ("draft", "public") or item["id"] in ignore:
            continue
        try:
            b = byid.get(item["id"])
            if b and title_of(b):
                pull_update(st, b, st["posts"][str(b)], item)
            else:
                if b:   # block deleted in Logseq: forget the stale record, re-pull
                    st["posts"].pop(str(b), None)
                pull_new(st, item)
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


def main():
    st = load()
    cmd = ARGS[0] if ARGS else "sync"
    if cmd == "sync":
        sync(st)
        pull(st)
    elif cmd == "pull":
        pull(st)
    elif cmd == "publish" and len(ARGS) > 1:
        b = find_block(st, ARGS[1])
        if not b:   # a Studio draft made elsewhere: publish it directly
            s, item = call("GET", "/items/%s" % ARGS[1])
            if s != 200:
                sys.exit("unknown blyg-id/block: %s (%s)" % (ARGS[1], s))
            if DRY:
                print("would publish Studio item", item["id"], item["status"], "rev", item["revision"])
                return
            s, r = call("POST", "/items/%s/publish" % item["id"], {"expectedRevision": item["revision"]})
            msg = "Published: %s" % url(item) if s == 200 else "Publish failed (%s): %s" % (s, str(r)[:300])
            say(st, msg)
            return
        if not DRY:
            L("upsert", "block", "--id", str(b), "--update-properties", "{:%s true}" % PUB)
        sync(st, only=b)
        rec = st["posts"].get(str(b), {})
        print("published" if rec.get("published") else "NOT published", rec.get("published", ""))
    elif cmd == "capture" and len(ARGS) > 1:
        text = " ".join(ARGS[1:]).strip()
        d = today()
        jt = q('[:find ?t . :in $ ?d :where [?p :block/journal-day ?d] [?p :block/title ?t]]',
               "[%d]" % (d.year * 10000 + d.month * 100 + d.day))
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
