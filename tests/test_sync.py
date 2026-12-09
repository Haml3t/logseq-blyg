#!/usr/bin/env python3
"""Dry unit tests for blyg-publish.py: render, backlinks, hashes, pull strip, modes, link review gate.
No network, no graph: Studio is a fake in memory and the Logseq CLI is stubbed.
Run: python3 tests/test_sync.py  (uses config.example.json via BLYG_CONFIG)"""
import importlib.util, json, os, sys, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["BLYG_CONFIG"] = os.path.join(ROOT, "config.example.json")
os.environ["BLYG_QUIET"] = "1"
sys.argv = [sys.argv[0]]
spec = importlib.util.spec_from_file_location("bp", os.path.join(ROOT, "blyg-publish.py"))
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

U1, U2, U3 = ("00000000-0000-0000-0000-00000000000%d" % i for i in (1, 2, 3))


def ctx(**kw):
    base = dict(posts={10: {"title": "Post ten", "bid": "a" * 26}, 20: {"title": "Post twenty", "bid": "b" * 26}},
                status={"a" * 26: "public", "b" * 26: "draft"},
                ents={U1: (10, "Post ten"), U2: (20, "Post twenty"), U3: (30, "Private page")},
                titles={10: "Post ten", 20: "Post twenty", 30: "Private page"}, tag_ids={999})
    base.update(kw)
    return bp.Ctx(**base)


def node(title="", children=(), link=None, heading=None, skip=False):
    return {"title": title, "children": list(children), "link": link, "heading": heading, "skip": skip}


class Render(unittest.TestCase):
    def test_flat_is_v1_compatible(self):
        r = bp.render(1, "Title", [node("one"), node("## Head"), node("two"), node("note", skip=True)], ctx())
        self.assertEqual(r.body, "Title\n\none\n\n## Head\n\ntwo\n")
        self.assertEqual(r.canon, r.body)
        self.assertFalse(r.nested)

    def test_nested_lists(self):
        kids = [node("## Section", [node("a", [node("a1"), node("a2", [node("deep")])]), node("b")]),
                node("para", [node("x"), node("ai", skip=True)])]
        r = bp.render(1, "T", kids, ctx())
        self.assertEqual(r.body, "T\n\n## Section\n\n- a\n  - a1\n  - a2\n    - deep\n- b\n\npara\n\n- x\n")
        self.assertTrue(r.nested)

    def test_heading_property(self):
        r = bp.render(1, "T", [node("Dev logs", heading=2)], ctx())
        self.assertEqual(r.body, "T\n\n## Dev logs\n")

    def test_embed_public_and_draft(self):
        r = bp.render(1, "Hub", [node("## Dev logs", [node(link=10), node(link=20)])], ctx())
        self.assertIn("- [[%s | Post ten]]" % ("a" * 26), r.body)
        self.assertIn("- Post twenty\n", r.body)
        self.assertEqual(r.links, [10, 20])
        self.assertEqual(r.live, [10])
        self.assertEqual(r.pending, [20])
        self.assertIn("[[post:20]]", r.canon)

    def test_canon_independent_of_status(self):
        kids = [node("see [[%s]] now" % U2)]
        a = bp.render(1, "T", kids, ctx())
        b = bp.render(1, "T", kids, ctx(status={"a" * 26: "public", "b" * 26: "public"}))
        self.assertEqual(a.canon, b.canon)
        self.assertNotEqual(a.body, b.body)
        self.assertIn("see [[%s | Post twenty]] now" % ("b" * 26), b.body)

    def test_ref_to_post_and_inline_post_tag(self):
        r = bp.render(1, "T #[[%s]]" % "tagu", [node("((%s)) and [[%s]]" % (U1, U1))],
                      ctx(ents={U1: (10, "Post ten"), "tagu": (999, "BlygPost")}))
        self.assertEqual(r.body.split("\n")[0], "T")
        self.assertIn("[[%s | Post ten]] and [[%s | Post ten]]" % ("a" * 26, "a" * 26), r.body)

    def test_gate_and_decisions(self):
        kids = [node("see [[%s]] here" % U3)]
        r = bp.render(1, "T", kids, ctx())
        self.assertEqual(r.gate, [(30, "Private page")])
        r = bp.render(1, "T", kids, ctx(decisions={(1, 30): {"decision": "text"}}))
        self.assertEqual((r.gate, r.body), ([], "T\n\nsee Private page here\n"))
        r = bp.render(1, "T", kids, ctx(decisions={(1, 30): {"decision": "remove"}}))
        self.assertEqual(r.body, "T\n\nsee here\n")
        c = ctx(decisions={(1, 30): {"decision": "placeholder", "placeholder": 40}})
        c.posts[40] = {"title": "Private page", "bid": "c" * 26}
        c.status["c" * 26] = "public"
        r = bp.render(1, "T", kids, c)
        self.assertEqual(r.body, "T\n\nsee [[%s | Private page]] here\n" % ("c" * 26))
        self.assertIn(40, r.live)

    def test_unresolved_is_a_problem(self):
        r = bp.render(1, "T", [node("[[Nope]]")], ctx())
        self.assertTrue(bp.problem(r))

    def test_label(self):
        self.assertEqual(bp.label("hlidskjalf dev log #\u200b1: meal prep"), "hlidskjalf dev log #1: meal prep")
        long = "word " * 30
        self.assertTrue(len(bp.label(long)) <= 63 and bp.label(long).endswith("..."))
        self.assertEqual(bp.label("a | b ]] c"), "a - b )) c")


class Backlinks(unittest.TestCase):
    def test_section_roundtrip_and_hash(self):
        body = "T\n\npara\n"
        sec = bp.backlink_section([("a" * 26, "Post ten")])
        md = bp.join_section(body, sec)
        self.assertEqual(md, "T\n\npara\n\n## Linked from\n\n- [[%s | Post ten]]\n" % ("a" * 26))
        self.assertEqual(bp.split_backlinks(md), (body, sec))
        self.assertEqual(bp.sshash(md), bp.shash(body))
        self.assertEqual(bp.split_backlinks(body), (body, ""))
        self.assertEqual(bp.join_section(body, ""), body)

    def test_strip_on_pull(self):
        md = bp.join_section("T\n\npara\n", bp.backlink_section([("a" * 26, "Post ten")]))
        paras, lossy = bp.to_logseq(md, {})
        self.assertEqual((paras, lossy), (["T", "para"], False))

    def test_linked_from_inside_body_not_stripped(self):
        md = "T\n\n## Linked from\n\nhand-written paragraph\n"
        self.assertEqual(bp.strip_backlinks(md), md)

    def test_build_backlinks_public_referrers_only(self):
        c = ctx()
        c.posts[30] = {"title": "Draft referrer", "bid": "d" * 26}
        c.status["d" * 26] = "draft"
        rs = {10: bp.render(10, "Post ten", [node("[[%s]]" % U2)], c),
              30: bp.render(30, "Draft referrer", [node(link=10)], c),
              20: bp.render(20, "Post twenty", [], c)}
        sect = bp.backlinks(rs, c, {10: "Post ten", 20: "Post twenty", 30: "Draft referrer"})
        self.assertEqual(sect, {})             # 10 links 20, but 20 is a draft: no live link yet
        c.status["b" * 26] = "public"
        c.status["d" * 26] = "public"
        rs = {10: bp.render(10, "Post ten", [node("[[%s]]" % U2)], c),
              30: bp.render(30, "Draft referrer", [node(link=10)], c)}
        sect = bp.backlinks(rs, c, {10: "Post ten", 30: "Draft referrer"})
        self.assertEqual(sect[20], "## Linked from\n\n- [[%s | Post ten]]" % ("a" * 26))
        self.assertEqual(sect[10], "## Linked from\n\n- [[%s | Draft referrer]]" % ("d" * 26))

    def test_notes(self):
        old = bp.backlink_section([("a" * 26, "Post ten")])
        new = bp.backlink_section([("a" * 26, "Post ten"), ("d" * 26, "Other")])
        self.assertEqual(bp.backlink_note(old, new), "Linked from: Other")
        self.assertEqual(bp.backlink_note(new, old), "Updated links")
        self.assertEqual(bp.backlink_note("", old, "Linked: X"), "Linked: X; Linked from: Post ten")

    def test_auto_note(self):
        a = "T\n\nintro\n\n## Dev logs\n\n- one\n\n## Module docs\n\n- Coming soon.\n"
        b = a.replace("- Coming soon.", "- [[%s | Module A]]" % ("e" * 26))
        self.assertEqual(bp.auto_note(a, b), "Added: Module A")
        self.assertEqual(bp.auto_note(a, a.replace("- one", "- one!")), "Edited: Dev logs")
        self.assertEqual(bp.auto_note(a, a.replace("intro", "intro2")), "Edited: intro")
        self.assertEqual(bp.auto_note(a, a), "Updated")
        self.assertEqual(bp.auto_note(a, bp.join_section(a, bp.backlink_section([("a" * 26, "X")]))), "Updated")

    def test_word_diff(self):
        self.assertEqual(bp.word_diff("a b c", "a x c"), "a [-b-] {+x+} c")


# ---------------------------------------------------------------------------------------------------------------
class FakeStudio:
    def __init__(self):
        self.items, self.calls, self.n = {}, [], 0

    def add(self, iid, md, status="draft", version=0):
        self.items[iid] = {"id": iid, "kind": "thread", "status": status, "revision": 1, "version": version,
                           "contentMd": md, "dirty": False, "published": {"contentMd": md} if status == "public" else None,
                           "notes": []}
        return self.items[iid]

    def view(self, iid):
        it = dict(self.items[iid])
        it["published"] = dict(it["published"]) if it["published"] else None
        return it

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        parts = path.split("?")[0].strip("/").split("/")
        if method == "POST" and parts == ["items"]:
            self.n += 1
            it = self.add("new%022d" % self.n, body["contentMd"])
            return 201, self.view(it["id"])
        it = self.items.get(parts[1]) if len(parts) > 1 else None
        if method == "GET":
            return (200, self.view(it["id"])) if it else (404, {})
        if method == "PATCH":
            if body["expectedRevision"] != it["revision"]:
                return 409, {"error": "conflict"}
            it["contentMd"], it["revision"] = body["contentMd"], it["revision"] + 1
            it["dirty"] = it["status"] == "public" and it["contentMd"] != it["published"]["contentMd"]
            return 200, {"revision": it["revision"], "contentMd": it["contentMd"]}
        if method == "POST" and parts[-1] == "publish":
            if body["expectedRevision"] != it["revision"]:
                return 409, {"error": "conflict"}
            it.update(status="public", version=it["version"] + 1, revision=it["revision"] + 1, dirty=False,
                      published={"contentMd": it["contentMd"]})
            it["notes"].append(body.get("note"))
            return 200, {"ok": True, "version": it["version"], "revision": it["revision"]}
        if method == "PUT":
            return 204, {}
        return 400, {}


class Modes(unittest.TestCase):
    def setUp(self):
        self.fs = FakeStudio()
        bp.call = self.fs
        self.said, self.logseq = [], []
        bp.say = lambda st, text: self.said.append(text) or None
        bp.L = lambda *a: self.logseq.append(a) or {}
        bp.q = lambda *a: []
        bp.note_block = lambda b, t: self.logseq.append(("note", b, t))
        bp.set_props = lambda b, e: self.logseq.append(("props", b, e))
        bp.content_v1 = lambda b, t: "v1"
        bp.SETTLE = 600
        self.st = {"posts": {}, "gate": {}}

    def run_one(self, b, title, kids, mode="manual", hold=False, publish=False, pch=False, c=None, sect=None):
        c = c or ctx(posts={}, status={})
        c.posts.setdefault(b, {"title": title, "bid": (self.st["posts"].get(str(b)) or {}).get("id")})
        c.status.update({i: it["status"] for i, it in self.fs.items.items()})
        r = bp.render(b, title, kids, c)
        p = {"title": title, "mode": mode, "hold": hold, "publish": publish, "publish_changes": pch,
             "series": None, "kind": None, "bid": c.posts[b]["bid"]}
        items = {i: self.fs.view(i) for i in self.fs.items}
        bp.process(self.st, b, p, r, sect or {}, items, {b: p})
        return self.st["posts"][str(b)]

    def public_post(self, b=5, text="Para"):
        rec = self.run_one(b, "Title", [node(text)])
        it = self.fs.items[rec["id"]]
        it.update(status="public", version=1, published={"contentMd": it["contentMd"]})
        rec["published"] = "u"
        return rec, it

    def test_create_then_update_draft(self):
        rec = self.run_one(5, "Title", [node("one")])
        self.assertEqual(self.fs.items[rec["id"]]["contentMd"], "Title\n\none\n")
        self.run_one(5, "Title", [node("one"), node("two")])
        self.assertEqual(self.fs.items[rec["id"]]["contentMd"], "Title\n\none\n\ntwo\n")
        n = len(self.fs.calls)
        self.run_one(5, "Title", [node("one"), node("two")])
        self.assertEqual(len([x for x in self.fs.calls[n:] if x[0] != "GET"]), 0)

    def test_manual_notice_only(self):
        rec, it = self.public_post()
        self.run_one(5, "Title", [node("Para edited")])
        self.assertEqual(it["contentMd"], "Title\n\nPara\n")
        self.assertTrue(any("manual mode" in s for s in self.said))
        k = len(self.said)
        self.run_one(5, "Title", [node("Para edited")])
        self.assertEqual(len(self.said), k)      # one notice per change

    def test_staged(self):
        rec, it = self.public_post()
        self.run_one(5, "Title", [node("## Sec"), node("Para edited")], mode="staged")
        self.assertTrue(it["dirty"])
        self.assertEqual(it["published"]["contentMd"], "Title\n\nPara\n")
        self.assertTrue(any("Staged changes" in s and "Proposed change note: Edited: Sec" in s for s in self.said))
        k = len(self.said)
        self.run_one(5, "Title", [node("## Sec"), node("Para edited")], mode="staged")
        self.assertEqual(len(self.said), k)      # unchanged -> no new review message
        self.run_one(5, "Title", [node("## Sec"), node("Para edited")], mode="staged", pch=True)
        self.assertFalse(it["dirty"])
        self.assertEqual(it["notes"][-1], "Edited: Sec")
        self.assertEqual(it["published"]["contentMd"], "Title\n\n## Sec\n\nPara edited\n")
        self.assertNotIn("staged_hash", rec)

    def test_staged_publish_with_own_note(self):
        rec, it = self.public_post()
        self.run_one(5, "Title", [node("Para 2")], mode="staged")
        bp.publish_staged(self.st, 5, rec, self.fs.view(rec["id"]), "my note")
        self.assertEqual(it["notes"][-1], "my note")

    def test_living_settles(self):
        rec, it = self.public_post()
        self.run_one(5, "Title", [node("Para"), node("more")], mode="living")
        self.assertEqual(it["version"], 1)
        rec["settle"][1] -= 601
        self.run_one(5, "Title", [node("Para"), node("more")], mode="living")
        self.assertEqual((it["version"], it["notes"][-1]), (2, "Edited: intro"))
        n = len(self.fs.calls)
        self.run_one(5, "Title", [node("Para"), node("more")], mode="living")
        self.assertEqual([x for x in self.fs.calls[n:] if x[0] != "GET"], [])

    def test_living_hold_is_staged(self):
        rec, it = self.public_post()
        self.run_one(5, "Title", [node("Para"), node("more")], mode="living", hold=True)
        self.assertTrue(it["dirty"])
        self.assertEqual(it["version"], 1)

    def test_backlink_only_autopublish_any_mode(self):
        rec, it = self.public_post()
        sec = bp.backlink_section([("r" * 26, "Referrer")])
        self.run_one(5, "Title", [node("Para")], mode="manual", sect={5: sec})
        self.assertEqual(it["notes"][-1], "Linked from: Referrer")
        self.assertTrue(it["published"]["contentMd"].endswith("## Linked from\n\n- [[%s | Referrer]]\n" % ("r" * 26)))
        self.assertEqual(rec["studio_hash"], bp.shash("Title\n\nPara\n"))

    def test_backlink_while_manual_edit_pending_uses_live_text(self):
        rec, it = self.public_post()
        sec = bp.backlink_section([("r" * 26, "Referrer")])
        self.run_one(5, "Title", [node("SECRET unpublished edit")], mode="manual", sect={5: sec})
        self.assertNotIn("SECRET", it["published"]["contentMd"])
        self.assertIn("Linked from", it["published"]["contentMd"])

    def test_backlink_while_staged_keeps_staged_copy(self):
        rec, it = self.public_post()
        self.run_one(5, "Title", [node("staged text")], mode="staged")
        sec = bp.backlink_section([("r" * 26, "Referrer")])
        self.run_one(5, "Title", [node("staged text")], mode="staged", sect={5: sec})
        self.assertNotIn("staged text", it["published"]["contentMd"])
        self.assertIn("Linked from", it["published"]["contentMd"])
        self.assertTrue(it["dirty"])
        self.assertEqual(it["contentMd"], bp.join_section("Title\n\nstaged text\n", sec))

    def test_link_turns_live(self):
        c = ctx(posts={}, status={})
        c.posts[20] = {"title": "Post twenty", "bid": "b" * 26}
        c.ents = {U2: (20, "Post twenty")}
        rec = self.run_one(5, "Title", [node("see [[%s]]" % U2)], c=c)
        it = self.fs.items[rec["id"]]
        self.assertEqual(it["contentMd"], "Title\n\nsee Post twenty\n")
        it.update(status="public", version=1, published={"contentMd": it["contentMd"]})
        c2 = ctx(posts={20: {"title": "Post twenty", "bid": "b" * 26}}, status={"b" * 26: "public"}, ents={U2: (20, "Post twenty")})
        self.run_one(5, "Title", [node("see [[%s]]" % U2)], c=c2)
        self.assertEqual(it["notes"][-1], "Linked: Post twenty")
        self.assertIn("[[%s | Post twenty]]" % ("b" * 26), it["published"]["contentMd"])

    def test_studio_edit_not_overwritten(self):
        rec, it = self.public_post()
        it["contentMd"] = it["published"]["contentMd"] = "Title\n\nStudio wording\n"
        sec = bp.backlink_section([("r" * 26, "Referrer")])
        self.run_one(5, "Title", [node("Para")], sect={5: sec})
        self.assertEqual(it["version"], 1)

    def test_migration_v1(self):
        rec, it = self.public_post()
        rec.pop("hv"), rec.pop("body_hash")
        rec["hash"] = bp.shash("v1")           # what the old flat renderer hashed
        self.said.clear()
        self.run_one(5, "Title", [node("Para")])
        self.assertEqual(rec["hash"], bp.shash("Title\n\nPara\n"))
        self.assertEqual(self.said, [])

    def test_gate_holds_post(self):
        asked = []
        bp.ask = lambda st, post, pt, t, tt: asked.append((post, t))
        c = ctx(posts={}, status={}, ents={U3: (30, "Private page")})
        self.run_one(5, "Title", [node("[[%s]]" % U3)], c=c)
        self.assertEqual(asked, [(5, 30)])
        self.assertEqual(self.fs.calls, [])
        c = ctx(posts={}, status={}, ents={U3: (30, "Private page")}, decisions={(5, 30): {"decision": "text"}})
        rec = self.run_one(5, "Title", [node("[[%s]]" % U3)], c=c)
        self.assertEqual(self.fs.items[rec["id"]]["contentMd"], "Title\n\nPrivate page\n")


class GateAnswers(unittest.TestCase):
    def test_read_answers(self):
        st = {"posts": {}, "gate": {"5:30": {"post": 5, "target": 30, "q": 77, "decision": None, "title": "P"}}}
        decided = []
        bp.q = lambda *a: [[77, 78, "Let's do Text please"], [77, 79, "something else"]]
        old = bp.decide
        bp.decide = lambda st, k, ch, reply=None: decided.append((k, ch, reply))
        try:
            bp.read_answers(st)
        finally:
            bp.decide = old
        self.assertEqual(decided, [("5:30", "text", 78)])

    def test_decide_text_closes_question(self):
        st = {"posts": {}, "gate": {"5:30": {"post": 5, "target": 30, "q": 77, "decision": None, "title": "P"}}}
        log = []
        bp.L = lambda *a: log.append(a) or {}
        bp.note_block = lambda b, t: log.append(("note", b))
        bp.set_props = lambda b, e: log.append(("ack", b))
        bp.save = lambda s: None
        bp.decide(st, "5:30", "text", reply=78)
        self.assertEqual(st["gate"]["5:30"]["decision"], "text")
        self.assertIn(("upsert", "task", "--id", "77", "--status", "done"), log)
        self.assertIn(("ack", 78), log)


if __name__ == "__main__":
    unittest.main(verbosity=1)
