#!/usr/bin/env python3
"""Publish to the blyg without opening Studio (task 57478, guide §34). No LLM. Runs on hermesbot.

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
State: ~/.hermes/state/blyg-publish.json"""
import datetime, hashlib, json, os, re, shlex, subprocess, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.expanduser("~/work/blyg"))
from blyg_api import call  # noqa: E402

G = "hlidskjalf"
DRY = "--dry-run" in sys.argv
ARGS = [a for a in sys.argv[1:] if a != "--dry-run"]
STATE = os.path.expanduser("~/.hermes/state/blyg-publish.json")
TAG = 57547                      # #BlygPost
AI = 324                         # #AI-GENERATED
ACK = "user.property/hermes-ack-ezspkesm"
PUB = "user.property/publish-ZyjfUS_O"
BID = "user.property/blyg-id-zrvZYFH2"
BURL = "user.property/blyg-url-fc4WlXlQ"
CHAT = os.environ.get("BLYG_TG_CHAT", "")   # Telegram chat for previews
SITE = "https://powerfantasy.xyz/blyg"
FRAGMENT_CAP = 1000


def L(*a):
    cmd = "HL_JOB=blyg-publish ~/bin/lsq " + " ".join(shlex.quote(x) for x in a) + " --graph %s -o json" % G
    d = {}
    for i in range(3):
        r = subprocess.run(["ssh", "logseq", cmd], capture_output=True, text=True, timeout=300)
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
    return next((l.split("=", 1)[1].strip().strip('"') for l in open(os.path.expanduser("~/.hermes/.env"))
                 if l.startswith("TELEGRAM_BOT_TOKEN=")), None)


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
    if DRY:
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
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5))).date()


def preview(st, b, item, md):
    first = md.strip().split("\n")[0][:60]
    say(st, "Draft %s, %d chars. Feed title: '%s'\nblyg-id %s (Logseq block %d)\nReply /publish to post it, or tick "
            "'publish' on the block. Edits to the Logseq block update the draft until it's published.\n"
            "(for Hermes: on /publish run ~/.hermes/scripts/blyg-publish.py publish %s)"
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
                rec.update(id=item["id"], hash=h, revision=item.get("revision"))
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
            elif rec.get("hash") != h:
                s, item = call("GET", "/items/%s" % rec["id"])
                if s == 200 and item.get("status") == "draft" and not DRY:
                    s2, r = call("PATCH", "/items/%s" % rec["id"], {"contentMd": md, "expectedRevision": item["revision"]})
                    if s2 == 200:
                        rec.update(hash=h, revision=r.get("revision"))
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
    elif cmd == "publish" and len(ARGS) > 1:
        b = find_block(st, ARGS[1])
        if not b:   # a Studio draft made elsewhere (e.g. the GTA VI notes): publish it directly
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
