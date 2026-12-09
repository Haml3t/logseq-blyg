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

    def test_ref_blocks_public_and_draft(self):
        r = bp.render(1, "Hub", [node("## Dev logs", [node("[[%s]]" % U1), node("[[%s]]" % U2)])], ctx())
        self.assertIn("- [[%s | Post ten]]" % ("a" * 26), r.body)
        self.assertIn("- Post twenty\n", r.body)
        self.assertEqual(r.links, [10, 20])
        self.assertEqual(r.live, [10])
        self.assertEqual(r.pending, [20])
        self.assertIn("[[post:20]]", r.canon)

    def test_ref_block_renders_like_old_embed(self):
        # migration of the hub's dev-log embeds to ref blocks keeps the text byte-identical
        c = ctx(legacy_embeds={1})
        old = bp.render(1, "Hub", [node("## Dev logs", [node(link=10), node(link=20)])], c)
        new = bp.render(1, "Hub", [node("## Dev logs", [node("[[%s]]" % U1), node("[[%s]]" % U2)])], ctx())
        self.assertEqual(old.body, new.body)
        self.assertEqual(old.body, "Hub\n\n## Dev logs\n\n- [[%s | Post ten]]\n- Post twenty\n" % ("a" * 26))

    def test_embed_is_transclusion(self):
        r = bp.render(1, "Mods", [node("Intro."), node(link=10), node(link=20)], ctx())
        self.assertEqual(r.body, "Mods\n\nIntro.\n\n![[%s | Post ten]]\n\nPost twenty\n" % ("a" * 26))
        self.assertEqual((r.live, r.pending, r.links), ([10], [20], [10, 20]))
        self.assertIn("[[quote:10]]", r.canon)
        self.assertNotIn("[[post:", r.canon)
        pub = ctx(status={"a" * 26: "public", "b" * 26: "public"})
        self.assertEqual(bp.render(1, "Mods", [node("Intro."), node(link=10), node(link=20)], pub).canon, r.canon)

    def test_embed_in_list_breaks_list_only_when_live(self):
        kids = [node("## Module docs", [node("before"), node(link=10), node("after"), node(link=20)])]
        r = bp.render(1, "Hub", kids, ctx())
        self.assertEqual(r.body, "Hub\n\n## Module docs\n\n- before\n\n![[%s | Post ten]]\n\n- after\n- Post twenty\n"
                         % ("a" * 26))
        self.assertTrue(r.nested)

    def test_embed_heading_property_not_on_quote(self):
        r = bp.render(1, "T", [dict(node(link=10), heading=2)], ctx())
        self.assertEqual(r.body, "T\n\n![[%s | Post ten]]\n" % ("a" * 26))

    def test_embed_of_non_post_goes_through_gate(self):
        r = bp.render(1, "T", [node(link=30)], ctx())
        self.assertEqual(r.gate, [(30, "Private page")])
        r = bp.render(1, "T", [node(link=30)], ctx(decisions={(1, 30): {"decision": "text"}}))
        self.assertEqual(r.body, "T\n\nPrivate page\n")

    def test_legacy_embeds_render_as_links(self):
        r = bp.render(1, "T", [node(link=10)], ctx(legacy_embeds={1}))
        self.assertEqual(r.body, "T\n\n[[%s | Post ten]]\n" % ("a" * 26))
        self.assertIn("[[post:10]]", r.canon)

    def test_live_note(self):
        self.assertEqual(bp.live_note("x", "![[%s | A]] and [[%s | B]]" % ("a" * 26, "b" * 26)), "Linked: B; Quoted: A")
        self.assertEqual(bp.live_note("[[%s | A]]" % ("a" * 26), "[[%s | A]]" % ("a" * 26)), "")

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


class InlineEmbeds(unittest.TestCase):
    """A native embed of a NON-post block inlines its subtree as if written there."""

    def blocks(self):
        sec = tnode(40, "Method:", [tnode(41, "step one"), tnode(42, "step two", [tnode(43, "detail")]),
                                    tnode(44, "agent note", skip=True)])
        return {40: sec, 41: sec["children"][0], 42: sec["children"][1], 43: sec["children"][1]["children"][0],
                50: tnode(50, "Summary:", [tnode(51, "good")]), 60: tnode(60, "", link=40),
                70: tnode(70, "loop", [tnode(71, "", link=70)]), 80: tnode(80, "AI only", skip=True)}

    def c(self, **kw):
        return ctx(blocks=self.blocks(), **kw)

    def test_inline_equals_written_children(self):
        r = bp.render(1, "Stew", [node(link=50), node(link=40)], self.c())
        lit = bp.render(1, "Stew", [node("Summary:", [node("good")]),
                                    node("Method:", [node("step one"), node("step two", [node("detail")])])], ctx())
        self.assertEqual(r.body, lit.body)
        self.assertEqual(r.body, "Stew\n\nSummary:\n\n- good\n\nMethod:\n\n- step one\n- step two\n  - detail\n")
        self.assertEqual(r.canon, lit.canon)
        self.assertEqual((r.gate, r.problems, r.inlined, r.nested), ([], [], [50, 40], True))

    def test_embed_heading_styles_inlined_block(self):
        r = bp.render(1, "Stew", [dict(node(link=50), heading=2)], self.c())
        self.assertEqual(r.body, "Stew\n\n## Summary:\n\n- good\n")
        self.assertEqual(self.blocks()[50]["title"], "Summary:")

    def test_inline_in_list_and_own_children_follow(self):
        r = bp.render(1, "T", [node("## Recipe", [node("before"), node(link=50, children=[node("mine")]), node("after")])],
                      self.c())
        self.assertEqual(r.body, "T\n\n## Recipe\n\n- before\n- Summary:\n  - good\n  - mine\n- after\n")

    def test_nested_embeds_inside_inlined_subtree(self):
        b = self.blocks()
        b[50]["children"].append(tnode(52, "", link=10))     # post embed -> transclusion
        b[50]["children"].append(tnode(53, "", link=60))     # embed of an embed of 40 -> inline
        r = bp.render(1, "T", [node(link=50)], ctx(blocks=b))
        self.assertEqual(r.body, "T\n\nSummary:\n\n- good\n\n![[%s | Post ten]]\n\n- Method:\n  - step one\n"
                                 "  - step two\n    - detail\n" % ("a" * 26))
        self.assertEqual(r.live, [10])

    def test_ai_and_property_blocks_skipped(self):
        r = bp.render(1, "T", [node(link=80, children=[node("kept")]), node(link=40)], self.c())
        self.assertNotIn("agent note", r.body)
        self.assertNotIn("AI only", r.body)
        self.assertIn("kept", r.body)

    def test_cycle_and_depth_refuse(self):
        r = bp.render(1, "T", [node(link=70)], self.c())
        self.assertTrue(any("cycle" in p for p in r.problems))
        b = {i: tnode(i, "", link=i + 1) for i in range(100, 100 + bp.EMBED_DEPTH + 2)}
        b[100 + bp.EMBED_DEPTH + 2] = tnode(100 + bp.EMBED_DEPTH + 2, "bottom")
        r = bp.render(1, "T", [node(link=100)], ctx(blocks=b))
        self.assertTrue(any("deeper" in p for p in r.problems))

    def test_source_edit_changes_canon(self):
        b = self.blocks()
        h1 = bp.shash(bp.render(1, "T", [node(link=40)], ctx(blocks=b)).canon)
        b[41]["title"] = "step uno"
        h2 = bp.shash(bp.render(1, "T", [node(link=40)], ctx(blocks=b)).canon)
        self.assertNotEqual(h1, h2)

    def test_refs_in_inlined_text_still_gated(self):
        b = self.blocks()
        b[50]["children"][0]["title"] = "good, see [[%s]]" % U3
        r = bp.render(1, "T", [node(link=50)], ctx(blocks=b))
        self.assertEqual(r.gate, [(30, "Private page")])

    def test_page_embed_still_gated(self):
        r = bp.render(1, "T", [node(link=30)], self.c())
        self.assertEqual(r.gate, [(30, "Private page")])

    def test_word_edits_outside_inline_only(self):
        kids = [tnode(2, "my intro"), tnode(3, "", link=40)]
        base = bp.render(1, "T", kids, self.c()).body
        self.assertEqual(bp.word_edits(1, "T", kids, self.c(), base.replace("my intro", "our intro")), [(2, "our intro")])
        self.assertIsNone(bp.word_edits(1, "T", kids, self.c(), base.replace("step one", "step 1")))

    def test_trees_fetches_embedded_pages(self):
        rows_p1 = [[{"db/id": 5, "block/title": "post", "block/order": "a", "block/parent": {"db/id": 900}}],
                   [{"db/id": 6, "block/title": "", "block/order": "a", "block/parent": {"db/id": 5},
                     "block/link": {"db/id": 40, "block/title": "Method:"}}]]
        rows_p2 = [[{"db/id": 40, "block/title": "Method:", "block/order": "b", "block/parent": {"db/id": 901}}],
                   [{"db/id": 41, "block/title": "step", "block/order": "a", "block/parent": {"db/id": 40}}]]
        calls = []

        def fq(s, i=None):
            calls.append(i)
            if ":block/page ?pg]]" in s and "?b ?pg" in s:
                return [[40, 901]]
            return rows_p1 if "900" in (i or "") else rows_p2
        old = bp.q
        bp.q = fq
        try:
            tr, ents, titles, blocks = bp.trees({5: {"page": 900}})
        finally:
            bp.q = old
        self.assertEqual([c["id"] for c in blocks[40]["children"]], [41])
        self.assertEqual(tr[5][0]["link"], 40)
        r = bp.render(5, "post", tr[5], ctx(blocks=blocks))
        self.assertEqual(r.body, "post\n\nMethod:\n\n- step\n")


class LabeledRefsAndStubPages(unittest.TestCase):
    """[label]([[ref]]) keeps the author's label; a ref to a stub post's page links that post."""
    UP = "00000000-0000-0000-0000-000000000009"     # page 90 'Stub topic' holding post 40 'Stub topic'

    def c(self, **kw):
        base = dict(posts={10: {"title": "Post ten", "bid": "a" * 26}, 20: {"title": "Post twenty", "bid": "b" * 26},
                           40: {"title": "Stub topic", "bid": "d" * 26}},
                    status={"a" * 26: "public", "b" * 26: "draft", "d" * 26: "public"},
                    ents={U1: (10, "Post ten"), U2: (20, "Post twenty"), U3: (30, "Private page"),
                          self.UP: (90, "Stub topic"), "stub topic": (90, "Stub topic")},
                    titles={90: "Stub topic", 30: "Private page"}, tag_ids={999}, page_posts={90: [40]})
        base.update(kw)
        return bp.Ctx(**base)

    def test_labeled_block_refs(self):
        r = bp.render(1, "T", [node("see [this one]([[%s]]) and [that](((%s))) and [[%s]]" % (U1, U2, U1))], self.c())
        self.assertEqual(r.body, "T\n\nsee [[%s | this one]] and that and [[%s | Post ten]]\n" % ("a" * 26, "a" * 26))
        self.assertEqual((r.live, r.pending), ([10], [20]))

    def test_label_change_changes_canon(self):
        a = bp.render(1, "T", [node("[x]([[%s]])" % U1)], self.c()).canon
        b = bp.render(1, "T", [node("[y]([[%s]])" % U1)], self.c()).canon
        self.assertNotEqual(a, b)

    def test_page_ref_to_stub_post(self):
        r = bp.render(1, "T", [node("about [TCM]([[%s]]) and [[Stub topic]]" % self.UP)], self.c())
        self.assertEqual(r.body, "T\n\nabout [[%s | TCM]] and [[%s | Stub topic]]\n" % ("d" * 26, "d" * 26))
        self.assertEqual(r.gate, [])
        draft = self.c(status={"d" * 26: "draft"})
        self.assertEqual(bp.render(1, "T", [node("[TCM]([[%s]])" % self.UP)], draft).body, "T\n\nTCM\n")

    def test_page_with_other_posts_still_gated(self):
        c = self.c(page_posts={90: [40, 20]})
        self.assertEqual(bp.render(1, "T", [node("[[Stub topic]]")], c).gate, [(90, "Stub topic")])
        c = self.c(posts={40: {"title": "Different title", "bid": "d" * 26}})
        self.assertEqual(bp.render(1, "T", [node("[[Stub topic]]")], c).gate, [(90, "Stub topic")])

    def test_labeled_non_post_gate_uses_label(self):
        r = bp.render(1, "T", [node("a [secret]([[%s]]) b" % U3)], self.c())
        self.assertEqual((r.gate, r.body), ([(30, "Private page")], "T\n\na secret b\n"))
        r = bp.render(1, "T", [node("a [secret]([[%s]]) b" % U3)], self.c(decisions={(1, 30): {"decision": "text"}}))
        self.assertEqual((r.gate, r.body), ([], "T\n\na secret b\n"))

    def test_image_and_md_links_untouched(self):
        r = bp.render(1, "T", [node("![pic](https://x/y.png) [site](https://example.com)")], self.c())
        self.assertEqual(r.body, "T\n\n![pic](https://x/y.png) [site](https://example.com)\n")


class PagePosts(unittest.TestCase):
    """A page tagged #BlygPost: title = page title, body = top-level blocks; playbook 'Execution log' skipped."""

    def setUp(self):
        self._saved = {k: getattr(bp, k) for k in ("q", "L", "new_child", "title_of")}

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(bp, k, v)
        bp.PAGE_POSTS.clear()

    def rows(self):
        mk = lambda i, t, o, par, **kw: [dict({"db/id": i, "block/title": t, "block/order": o, "block/parent": {"db/id": par}}, **kw)]
        return [mk(1, "Summary:", "a", 60), mk(2, "good", "a", 1), mk(3, "ai note", "b", 60, **{"block/tags": [{"db/id": bp.AI}]}),
                mk(4, "Method:", "c", 60), mk(5, "step", "a", 4),
                mk(6, "Execution log (each run is an #Operation)", "d", 60, **{"logseq.property/heading": 2}),
                mk(7, "run 1", "a", 6)]

    def test_page_post_render_skips_ai_and_execution_log(self):
        bp.q = lambda s, i=None: self.rows()
        tr, ents, titles, blocks = bp.trees({60: {"page": 60, "skip_heads": True, "is_page": True}})
        r = bp.render(60, "Gochujang stew", tr[60], ctx(blocks=blocks))
        self.assertEqual(r.body, "Gochujang stew\n\nSummary:\n\n- good\n\nMethod:\n\n- step\n")
        tr, _, _, _ = bp.trees({60: {"page": 60, "skip_heads": False, "is_page": True}})
        self.assertIn("run 1", bp.render(60, "Gochujang stew", tr[60], ctx()).body)

    def test_page_post_props_and_notes(self):
        log = []
        fresh = importlib.util.module_from_spec(spec)      # other tests stub set_props/note_block on bp
        spec.loader.exec_module(fresh)
        fresh.L = lambda *a: log.append(a) or {}
        fresh.new_child = lambda **kw: log.append(("child", kw.get("parent_page"), kw.get("parent_id"))) or 1
        fresh.title_of = lambda b: "Gochujang stew"
        fresh.PAGE_POSTS.add(60)
        fresh.DRY = False
        fresh.set_props(60, "{:x true}")
        fresh.note_block(60, "Draft (Hermes)")
        fresh.set_props(61, "{:x true}")
        self.assertEqual(log[0][:3], ("upsert", "page", "--id"))
        self.assertEqual(log[1], ("child", "Gochujang stew", None))
        self.assertEqual(log[2][:3], ("upsert", "block", "--id"))

    def test_ref_to_page_post_links_it(self):
        c = ctx(posts={60: {"title": "Gochujang stew", "bid": "g" * 26}}, status={"g" * 26: "public"},
                ents={U3: (60, "Gochujang stew")})
        r = bp.render(1, "Index", [node("- [[%s]], mine" % U3), node("[stew]([[%s]])" % U3)], c)
        self.assertEqual(r.body, "Index\n\n- [[%s | Gochujang stew]], mine\n\n[[%s | stew]]\n" % ("g" * 26, "g" * 26))


class SafetyExclusions(unittest.TestCase):
    """#NoBlyg, backstop, exclusion report, page posts default staged."""

    def setUp(self):
        self._q = bp.q
        self._nb = bp.NOBLYG[0]
        bp.NOBLYG[0] = 555

    def tearDown(self):
        bp.q = self._q
        bp.NOBLYG[0] = self._nb

    def tree(self, rows):
        bp.q = lambda s, i=None: rows
        return bp.trees({60: {"page": 60, "skip_heads": False}})

    @staticmethod
    def row(i, t, o, par, tags=()):
        return [{"db/id": i, "block/title": t, "block/order": o, "block/parent": {"db/id": par},
                 "block/tags": [{"db/id": x} for x in tags]}]

    def test_noblyg_excludes_subtree_and_is_reported(self):
        rows = [self.row(1, "keep", "a", 60), self.row(2, "private stuff", "b", 60, [555]), self.row(3, "child", "a", 2),
                self.row(4, "ai", "c", 60, [bp.AI])]
        tr, ents, titles, blocks = self.tree(rows)
        r = bp.render(60, "T", tr[60], ctx(blocks=blocks))
        self.assertEqual(r.body, "T\n\nkeep\n")
        self.assertEqual(r.excluded, [(2, "private stuff", "#NoBlyg"), (4, "ai", "AI note")])
        self.assertEqual(r.nblocks, 2)
        rep = bp.excl_report(r)
        self.assertIn("2 blocks rendered", rep)
        self.assertIn("block 2 'private stuff' (#NoBlyg)", rep)
        self.assertIn("block 4 'ai' (AI note)", rep)
        self.assertNotIn("block 4", bp.excl_report(r, own=4))

    def test_noblyg_inside_embedded_subtree(self):
        rows = [self.row(1, "", "a", 60), self.row(2, "Section", "a", 900), self.row(3, "public line", "a", 2),
                self.row(4, "secret line", "b", 2, [555])]
        rows[0][0]["block/link"] = {"db/id": 2, "block/title": "Section"}
        bp.q = lambda s, i=None: [[2, 901]] if "?b ?pg" in s else rows
        tr, ents, titles, blocks = bp.trees({60: {"page": 60}})
        r = bp.render(60, "T", tr[60], ctx(blocks=blocks))
        self.assertEqual(r.body, "T\n\nSection\n\n- public line\n")
        self.assertEqual([e[0] for e in r.excluded], [4])

    def test_backstop(self):
        rows = [self.row(1, "Draft (Hermes, Wed): note without tag", "a", 60), self.row(2, "DONE Reviewed (Hermes, x)", "b", 60),
                self.row(3, "A Draft (Hermes is fine mid-sentence", "c", 60), self.row(4, "draft (hermes lowercase stays", "d", 60)]
        tr, _, _, blocks = self.tree(rows)
        r = bp.render(60, "T", tr[60], ctx(blocks=blocks))
        self.assertEqual(r.body, "T\n\nA Draft (Hermes is fine mid-sentence\n\ndraft (hermes lowercase stays\n")
        self.assertEqual([(e[0], e[2]) for e in r.excluded], [(1, "backstop"), (2, "backstop")])

    def test_backstop_warns_once_and_fixes_ref_free(self):
        said, log = [], []
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        fresh.say = lambda st, t: said.append(t)
        fresh.L = lambda *a: log.append(a) or {}
        fresh.q = lambda s, i=None: ("Draft (Hermes, x) see [[%s]]" % U1) if i == "[2]" else "Draft (Hermes, y)"
        fresh.DRY = False
        r = fresh.Render()
        r.excluded = [(1, "Draft (Hermes, y)", "backstop"), (2, "Draft (Hermes, x) see", "backstop")]
        st = {}
        fresh.backstop(st, 9, r)
        fresh.backstop(st, 9, r)
        self.assertEqual(len(said), 2)
        self.assertIn("I added the tag", said[0])
        self.assertIn("Please add", said[1])
        self.assertEqual([a[:4] for a in log], [("upsert", "block", "--id", "1")])

    def test_page_posts_default_staged(self):
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)

        def fq(s, i=None):
            if "?b ?t ?u" in s:
                return [[60, "Page post", 1], [70, "Block post", 1]]
            if "[?b ...]" in s and ":block/name _" in s:
                return [60]
            return []
        fresh.q = fq
        ps = fresh.posts()
        self.assertEqual((ps[60]["mode"], ps[70]["mode"]), ("staged", "manual"))
        self.assertTrue(ps[60]["is_page"])

    def test_staged_review_carries_exclusion_report(self):
        """Page posts are staged by default (posts() above); the staged review lists exclusions + block count."""
        t = Modes("run_one")
        t.setUp()
        rec, it = t.public_post()
        t.run_one(5, "Title", [node("Para edited"), dict(node("hidden"), skip=True, excl="#NoBlyg", id=77)], mode="staged")
        self.assertTrue(it["dirty"])
        self.assertEqual(it["published"]["contentMd"], "Title\n\nPara\n")
        rv = [s for s in t.said if "Staged changes" in s][-1]
        self.assertIn("2 blocks rendered; excluded: block 77 'hidden' (#NoBlyg).", rv)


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

    def _series(self, hubs):
        made, shs = [], []
        saved = {k: getattr(bp, k) for k in ("SERIES_HUBS", "EMBED_CMD", "new_child", "sh")}
        self.addCleanup(lambda: [setattr(bp, k, v) for k, v in saved.items()])
        bp.SERIES_HUBS = hubs
        bp.EMBED_CMD = "embed"
        bp.new_child = lambda parent_page=None, parent_id=None, text="", tags=(), props_edn=None: \
            made.append((parent_id, text)) or 77
        bp.sh = lambda cmd: shs.append(cmd) or type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

        def fq(s, i=None):
            if "?c ?t" in s:
                return [(50, "## Module docs")] if "[96]" in (i or "") else []
            if ":block/uuid" in s:
                return U1
            return None
        bp.q = fq
        self.st["posts"]["5"] = {"id": "a" * 26}
        p = {"series": 96, "kind": "Module"}
        bp.series_add(self.st, 5, p, {"id": "a" * 26}, {96: {}, 5: p})
        return made, shs

    def test_series_add_inserts_ref_block(self):
        made, shs = self._series({})
        self.assertEqual(made, [(50, "[[%s]]" % U1)])      # under the existing '## Module docs' heading
        self.assertEqual(shs, [])
        self.assertIn(("props", 77, "{:%s true}" % bp.ACK), self.logseq)
        self.assertEqual(self.st["posts"]["5"]["series_added"], 96)

    def test_series_add_transclude_hub_embeds_under_hub_block(self):
        made, shs = self._series({"96": {"headings": {"Module": ""}, "transclude": True}})
        self.assertEqual(made, [])
        self.assertEqual(len(shs), 1)
        self.assertTrue(shs[0].endswith(" 96 5"))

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


OWN, FOREIGN = "o" * 26, "f" * 26
OWN_URL = "https://example.org/blyg/t/%s/" % OWN
FOREIGN_URL = "https://other.example/blyg/f/%s/" % FOREIGN


def push_text(paras):
    """What the push renders for a pulled post (root = first paragraph, one child per further paragraph)."""
    return bp.render(1, paras[0], [node(p) for p in paras[1:]], ctx()).body


class RoundTrip(unittest.TestCase):
    """Fix 1 + 2: the pull's escapes and link rewrites are undone byte for byte by the push render."""

    def roundtrip(self, md, urls=None):
        paras, lossy = bp.to_logseq(md, {}, urls)
        return paras, lossy, push_text(paras)

    def test_hash_words(self):
        md = "dev log #1: soup\n\nTagged #Recipe and #gut-health, but not a#b or ## heading words\n\n## Heading\n"
        paras, lossy, back = self.roundtrip(md)
        self.assertFalse(lossy)
        self.assertEqual(paras[0], "dev log #\u200b1: soup")
        self.assertIn("#\u200bRecipe", paras[1])
        self.assertEqual(back, md)

    def test_brackets_and_parens(self):
        md = "Literal [[not a link]] and ((also not)) here\n"
        paras, lossy, back = self.roundtrip(md)
        self.assertFalse(lossy)
        self.assertEqual(paras[0], "Literal [\u200b[not a link]] and (\u200b(also not)) here")
        self.assertEqual(back, md)

    def test_other_zero_width_spaces_kept(self):
        # a ZWSP the pull did not insert must survive the push (and makes the post lossy, honestly)
        md = "a\u200bb and #\u200bx\n"
        paras, lossy, back = self.roundtrip(md)
        self.assertIn("a\u200bb", back)
        self.assertTrue(lossy)
        self.assertEqual(bp.unescape_ls("x\u200by #\u200b1 [\u200b["), "x\u200by #1 [[")

    def test_links_own_and_foreign(self):
        md = ("For [[%s | the Hackathon]], see [[%s | Blyg for Obsidian]] and [sync](https://github.com/x/y).\n"
              % (OWN, FOREIGN))
        urls = {OWN: OWN_URL, FOREIGN: FOREIGN_URL}
        paras, lossy, back = self.roundtrip(md, urls)
        self.assertFalse(lossy)
        self.assertEqual(paras[0], "For [the Hackathon](%s), see [Blyg for Obsidian](%s) and [sync](https://github.com/x/y)."
                         % (OWN_URL, FOREIGN_URL))
        self.assertEqual(back, md)

    def test_unknown_link_url_is_lossy(self):
        paras, lossy, _ = self.roundtrip("see [[%s | X]]\n" % FOREIGN)
        self.assertTrue(lossy)
        self.assertEqual(paras[0], "see X (blyg item %s)" % FOREIGN)

    def test_unusual_link_spacing_is_lossy(self):
        _, lossy, back = self.roundtrip("see [[%s|X]]\n" % FOREIGN, {FOREIGN: FOREIGN_URL})
        self.assertTrue(lossy)
        self.assertEqual(back, "see [[%s | X]]\n" % FOREIGN)

    def test_studio_markdown_link_to_item_page_kept(self):
        # Studio text that writes item-page markdown links itself: they stay markdown links both ways
        md = "see [X](%s)\n" % FOREIGN_URL
        paras, lossy = bp.to_logseq(md, {}, {})
        self.assertFalse(lossy)
        self.assertTrue(bp.literal_md_links(md))
        r = bp.render(1, paras[0], [], ctx(keep_md={1}))
        self.assertEqual(r.body, md)
        self.assertEqual(bp.render(1, paras[0], [], ctx()).body, "see [[%s | X]]\n" % FOREIGN)
        # ... and a blyg link in such a post can't be told apart on the way back: lossy
        _, lossy = bp.to_logseq(md + "\n[[%s | Y]]\n" % OWN, {}, {OWN: OWN_URL})
        self.assertTrue(lossy)

    def test_quote_still_lossy(self):
        _, lossy, _ = self.roundtrip("![[%s | Q]]\n\nmine\n" % FOREIGN)
        self.assertTrue(lossy)

    def test_logseq_authored_refs_and_md_links(self):
        # refs to post blocks still become blyg links; a hand-written markdown link to an item page does too
        r = bp.render(1, "T", [node("see [[%s]] and [their post](%s)" % (U1, FOREIGN_URL))], ctx())
        self.assertEqual(r.body, "T\n\nsee [[%s | Post ten]] and [[%s | their post]]\n" % ("a" * 26, FOREIGN))
        self.assertEqual(r.canon, "T\n\nsee [[post:10]] and [their post](%s)\n" % FOREIGN_URL)
        self.assertEqual(r.live, [10])

    def test_label_drops_zwsp(self):
        self.assertEqual(bp.label("dev log #\u200b1"), "dev log #1")

    def test_item_url_for_own_and_cache(self):
        items = {OWN: {"id": OWN, "kind": "thread"}}
        st = {"link_urls": {FOREIGN: FOREIGN_URL}}
        self.assertEqual(bp.item_url_for(OWN, items, st), bp.SITE + "/t/%s/" % OWN)
        self.assertEqual(bp.item_url_for(FOREIGN, items, st), FOREIGN_URL)


class LossyMigration(unittest.TestCase):
    """A Studio-made post that the old pull marked lossy: once Logseq renders to the Studio text, it syncs both ways."""
    setUp, run_one = Modes.setUp, Modes.run_one

    def setup_pulled(self, md, status="draft"):
        it = self.fs.add("s" * 26, md, status=status, version=1 if status == "public" else 0)
        paras, _ = bp.to_logseq(md, {}, {FOREIGN: FOREIGN_URL})
        self.st["posts"]["7"] = {"id": it["id"], "origin": "studio", "lossy": True, "hv": 2, "revision": 1,
                                 "hash": "old", "body_hash": "old", "studio_hash": "stale", "structured": True,
                                 "published": "u" if status == "public" else None}
        return it, paras

    def test_draft_edit_pushes_after_converge(self):
        md = "dev log #1: soup\n\nsee [[%s | X]] for #Recipe ideas" % FOREIGN     # no final newline, like Studio
        it, paras = self.setup_pulled(md)
        title, kids = paras[0], [node(p) for p in paras[1:]]
        rec = self.run_one(7, title, kids)
        self.assertFalse(rec["lossy"])
        self.assertFalse(rec.get("structured"))
        self.assertEqual(it["revision"], 1)                     # converge wrote nothing
        self.assertEqual(self.said, [])
        rec = self.run_one(7, title, kids + [node("A new paragraph about #1.")])
        self.assertEqual(it["contentMd"], md + "\n\nA new paragraph about #1.\n")
        self.assertEqual(self.said, [])

    def test_public_converges_without_new_version(self):
        md = "Notes #1\n\nFor [[%s | X]], see this." % FOREIGN
        it, paras = self.setup_pulled(md, status="public")
        rec = self.run_one(7, paras[0], [node(p) for p in paras[1:]])
        self.assertFalse(rec["lossy"])
        self.assertEqual((it["version"], it["revision"], it["contentMd"]), (1, 1, md))
        self.assertEqual([c for c in self.fs.calls if c[0] != "GET"], [])
        self.assertEqual(self.said, [])

    def test_mismatch_stays_lossy(self):
        md = "Notes\n\n![[%s | Q]]" % FOREIGN
        it, paras = self.setup_pulled(md)
        rec = self.run_one(7, paras[0], [node(p) for p in paras[1:]] + [node("edit")])
        self.assertTrue(rec["lossy"])
        self.assertEqual(it["contentMd"], md)
        self.assertTrue(any("can't hold" in s for s in self.said))


def qnode(text, src, nid=None):
    n = node(text)
    n.update(src=src, id=nid)
    return n


class Quotes(unittest.TestCase):
    """Fix 3: a quote paragraph keeps its Studio markdown in blyg-src and goes back verbatim."""
    MD = ("My take #1\n\n![[%s | Their post]]\n> a passage\n>\n> more\n\nAnd [[%s | a link]] after." % (FOREIGN, OWN))

    def pulled(self):
        blocks, lossy = bp.to_blocks(self.MD, {FOREIGN: (FOREIGN_URL, "Ann")}, {OWN: OWN_URL})
        return blocks, lossy

    def test_pull_keeps_source(self):
        blocks, lossy = self.pulled()
        self.assertFalse(lossy)
        self.assertEqual(blocks[1][1], "![[%s | Their post]]\n> a passage\n>\n> more" % FOREIGN)
        self.assertTrue(blocks[1][0].startswith("Quoted from Ann 'Their post' %s" % FOREIGN_URL))
        self.assertEqual([b[1] for b in blocks if b[1]], [blocks[1][1]])
        self.assertTrue(bp.to_logseq(self.MD, {})[1])       # the plain-paragraph API still calls quotes lossy

    def test_push_unchanged_sends_original(self):
        blocks, _ = self.pulled()
        c = ctx(quotes={1: bp.quote_map(blocks)})
        kids = [qnode(t, s, 100 + i) for i, (t, s) in enumerate(blocks[1:])]
        r = bp.render(1, blocks[0][0], kids, c)
        self.assertEqual(r.body, self.MD + "\n")
        self.assertEqual(r.quote_edits, [])

    def test_edited_quote_block_flagged_rest_still_renders(self):
        blocks, _ = self.pulled()
        c = ctx(quotes={1: bp.quote_map(blocks)})
        kids = [qnode(t, s, 100 + i) for i, (t, s) in enumerate(blocks[1:])]
        kids[0]["title"] += " (my comment)"
        kids[1]["title"] = kids[1]["title"].replace("after.", "after, edited.")
        r = bp.render(1, blocks[0][0], kids, c)
        self.assertEqual(r.quote_edits, [100])
        self.assertIn(blocks[1][1], r.body)
        self.assertNotIn("my comment", r.body)
        self.assertTrue(r.body.endswith("after, edited.\n"))

    def test_root_quote(self):
        md = "![[%s]]\n\nmine" % FOREIGN
        blocks, lossy = bp.to_blocks(md, {})
        self.assertFalse(lossy)
        r = bp.render(1, blocks[0][0], [node(blocks[1][0])], ctx(quotes={1: bp.quote_map(blocks)}), root_src=blocks[0][1])
        self.assertEqual((r.body, r.quote_edits), (md + "\n", []))

    def test_write_children_sets_src(self):
        calls = []
        old_L, old_q = bp.L, bp.q
        bp.L = lambda *a: calls.append(a) or {}
        bp.q = lambda s, i=None: [[11, "a", "x"], [12, "b", "Quoted"]] if ":block/order" in s else []
        try:
            bp.write_children(5, [("x", None), ("Quoted", "![[%s]]" % FOREIGN)])
        finally:
            bp.L, bp.q = old_L, old_q
        self.assertIn(("upsert", "block", "--target-id", "5", "--pos", "last-child", "--content", "Quoted",
                       "--update-properties", '{:%s "![[%s]]"}' % (bp.BSRC, FOREIGN)), calls)

    def test_process_one_notice_then_pushes_other_edits(self):
        t = Modes("run")
        t.setUp()
        md = "Title\n\n![[%s | Q]]\n\nPara" % FOREIGN
        blocks, _ = bp.to_blocks(md, {})
        it = t.fs.add("q" * 26, md)
        t.st["posts"]["8"] = {"id": it["id"], "origin": "studio", "lossy": False, "hv": 2, "revision": 1,
                              "quotes": bp.quote_map(blocks)}
        kids = [qnode(blocks[1][0], blocks[1][1], 81), node("Para")]
        c = ctx(posts={}, status={}, quotes={8: bp.quote_map(blocks)})
        t.run_one(8, "Title", kids, c=c)                         # converge: same text
        self.assertFalse(t.st["posts"]["8"]["lossy"])
        kids = [qnode(blocks[1][0] + " edited", blocks[1][1], 81), node("Para edited")]
        t.run_one(8, "Title", kids, c=ctx(posts={}, status={}, quotes={8: bp.quote_map(blocks)}))
        self.assertEqual(it["contentMd"], "Title\n\n![[%s | Q]]\n\nPara edited\n" % FOREIGN)
        self.assertEqual(len([s for s in t.said if "quotes another post" in s]), 1)
        t.run_one(8, "Title", kids, c=ctx(posts={}, status={}, quotes={8: bp.quote_map(blocks)}))
        self.assertEqual(len([s for s in t.said if "quotes another post" in s]), 1)   # once


def tnode(nid, title="", children=(), link=None, heading=None, skip=False):
    n = node(title, children, link, heading, skip)
    n["id"] = nid
    return n


class StructuredWords(unittest.TestCase):
    """Fix 4: word-only Studio edits flow into structured posts; anything else stays a notice."""

    def tree(self):
        return [tnode(101, "Intro paragraph with a #\u200btag-looking word."),
                tnode(102, "## Section"),
                tnode(103, "List head", [tnode(104, "first item"), tnode(105, "second item\nwrapped line"),
                                         tnode(106, "[[%s]]" % U1)]),
                tnode(107, "see [[%s]] there" % U1),
                tnode(108, "a note", skip=True)]

    def base(self):
        return bp.render(1, "Title", self.tree(), ctx()).body

    def test_base_shape(self):
        self.assertEqual(self.base(), "Title\n\nIntro paragraph with a #tag-looking word.\n\n## Section\n\nList head\n\n"
                         "- first item\n- second item\n  wrapped line\n- [[%s | Post ten]]\n\nsee [[%s | Post ten]] there\n"
                         % ("a" * 26, "a" * 26))

    def test_word_edits_applied(self):
        new = self.base().replace("Intro paragraph", "Intro para").replace("first item", "first thing") \
            .replace("wrapped line", "wrapped #line").rstrip("\n")
        e = bp.word_edits(1, "Title", self.tree(), ctx(), new)
        self.assertEqual(e, [(101, "Intro para with a #\u200btag-looking word."), (104, "first thing"),
                             (105, "second item\nwrapped #\u200bline")])

    def test_no_change(self):
        self.assertEqual(bp.word_edits(1, "Title", self.tree(), ctx(), self.base()), [])

    def test_refused(self):
        b = self.base()
        for new in (b.replace("Post ten]] there", "Other]] there"),          # link label in a ref block
                    b.replace("- first item\n", ""),                         # block count
                    b.replace("- first item", "1. first item"),              # list marker
                    b.replace("Title", "New title"),                         # root title
                    b.replace("## Section", "## Sections"),                  # heading text is a leaf... allowed?
                    b.replace("Intro paragraph with", "Intro\n\nparagraph with"),   # new paragraph
                    b.replace("first item", "first [[%s | link]]" % OWN)):   # link added
            e = bp.word_edits(1, "Title", self.tree(), ctx(), new)
            if "Sections" in new:
                self.assertEqual(e, [(102, "## Sections")])
            else:
                self.assertIsNone(e, new)

    def run_pull(self, new, cur_hash="h"):
        said, writes = [], []
        bp.say = lambda st, t: said.append(t)
        bp.L = lambda *a: writes.append(a) or {}
        bp.posts = lambda: {1: {"title": "Title", "src": None}}
        bp.context = lambda st, ps, status, items=None: ({1: self.tree()}, ctx())
        bp.canon_hash = lambda st, b, ps=None: "h2"
        bp.link_urls = lambda md, items=None, st=None: {}
        rec = {"id": "x" * 26, "structured": True, "hash": "h", "studio_hash": "old", "revision": 1}
        bp.pull_update({"posts": {"1": rec}}, 1, rec, {"id": "x" * 26, "status": "draft", "contentMd": new,
                                                        "revision": 2}, cur_hash, {}, {1: {"title": "Title"}})
        return rec, said, writes

    def test_pull_update_structured_words(self):
        rec, said, writes = self.run_pull(self.base().replace("second item", "2nd item"))
        self.assertEqual(writes, [("upsert", "block", "--id", "105", "--content", "2nd item\nwrapped line")])
        self.assertEqual((rec["hash"], rec["studio_hash"], rec["revision"]), ("h2", bp.sshash(self.base().replace("second item", "2nd item")), 2))
        self.assertTrue(any("1 paragraph block" in s for s in said))

    def test_pull_update_structured_other_edit_notice(self):
        # an edit that can't be mapped (a link added to a ref block's line changes its target) -> one notice
        rec, said, writes = self.run_pull(self.base().replace("- [[%s | Post ten]]" % ("a" * 26),
                                                              "- [[%s | Other]] and more" % ("c" * 26)))
        self.assertEqual(writes, [])
        self.assertTrue(any("can't map the edit" in s for s in said), said)
        self.assertEqual(rec["studio_hash"], "old")

    def test_pull_update_conflict_writes_nothing(self):
        rec, said, writes = self.run_pull(self.base().replace("second item", "2nd item"), cur_hash="edited")
        self.assertEqual(writes, [])
        self.assertTrue(any("Conflict" in s for s in said))

    def setUp(self):
        self._saved = {k: getattr(bp, k) for k in ("say", "L", "posts", "context", "canon_hash", "q", "link_urls")}

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(bp, k, v)


AA = "a" * 26


class PassageQuotes(unittest.TestCase):
    """A1: an embed of a public post quotes its body minus 'Linked from'; A2: an embed of a block inside a public
    post quotes that passage of the post. Selection text = Studio's own plain-text projection."""

    def test_selection_text_port(self):
        html = ("<p>Title</p>\n<h2>Method</h2>\n<ul>\n<li>dig &amp; stir. it&#39;s &quot;fine&quot;\n<ul>\n"
                "<li>burn   warning</li>\n</ul>\n</li>\n<li>next</li>\n</ul>\n<h2>Linked from</h2>\n<ul>\n"
                "<li><a href=\"x\">Hub</a></li>\n</ul>\n")
        self.assertEqual(bp.selection_text(html), "Title\nMethod\ndig & stir. it's \"fine\" burn warning\nnext\n"
                                                   "Linked from\nHub")
        self.assertEqual(bp.selection_text(bp.body_html(html)), "Title\nMethod\ndig & stir. it's \"fine\" burn warning\nnext")

    def test_quote_md_escapes(self):
        self.assertEqual(bp.quote_md("a *b* [c] $x$\n# not a heading\n- not a list\n1. not ordered"),
                         "> a \\*b\\* \\[c\\] \\$x\\$\n>\n> \\# not a heading\n>\n> \\- not a list\n>\n> 1\\. not ordered")

    def test_a1_passage_and_hold(self):
        c = ctx(passages={(10, None): "Post ten\nBody line."})
        r = bp.render(1, "Mods", [node("Intro."), node(link=10)], c)
        self.assertEqual(r.body, "Mods\n\nIntro.\n\n![[%s | Post ten]]\n> Post ten\n>\n> Body line.\n" % AA)
        self.assertEqual(r.live, [10])
        held = bp.render(1, "Mods", [node("Intro."), node(link=10)],
                         ctx(passages={(10, None): "Post ten\nBody line."}, whole_quotes={1}))
        self.assertEqual(held.body, "Mods\n\nIntro.\n\n![[%s | Post ten]]\n" % AA)
        self.assertEqual(held.canon, r.canon)

    def test_a1_passage_in_list_breaks_list(self):
        c = ctx(passages={(10, None): "Post ten"})
        r = bp.render(1, "Hub", [node("## Docs", [node("before"), node(link=10), node("after")])], c)
        self.assertEqual(r.body, "Hub\n\n## Docs\n\n- before\n\n![[%s | Post ten]]\n> Post ten\n\n- after\n" % AA)

    def test_a1_fallback_whole_with_note(self):
        r = bp.render(1, "Hub", [node(link=10)], ctx(why={(10, None): "it quotes other posts"}))
        self.assertEqual(r.body, "Hub\n\n![[%s | Post ten]]\n" % AA)
        self.assertEqual(r.notes, ["embed of post 10 quotes the whole post: it quotes other posts"])

    def blocks(self):
        tip = tnode(55, "dig your spoon", [tnode(56, "burn warning")])
        return {55: tip, 56: tip["children"][0]}

    def test_a2_inline_while_draft_passage_when_public(self):
        kids = [tnode(2, "Method", [tnode(3, "add stock"), tnode(4, "", link=55), tnode(5, "add chicken")])]
        draft = ctx(blocks=self.blocks(), contain={55: 20, 56: 20}, passages={(20, 55): "dig your spoon burn warning"})
        r1 = bp.render(1, "Stew", kids, draft)
        self.assertEqual(r1.body, "Stew\n\nMethod\n\n- add stock\n- dig your spoon\n  - burn warning\n- add chicken\n")
        pub = ctx(blocks=self.blocks(), contain={55: 20, 56: 20}, passages={(20, 55): "dig your spoon burn warning"},
                  status={"a" * 26: "public", "b" * 26: "public"})
        r2 = bp.render(1, "Stew", kids, pub)
        self.assertEqual(r2.body, "Stew\n\nMethod\n\n- add stock\n\n![[%s | Post twenty]]\n> dig your spoon burn warning"
                                  "\n\n- add chicken\n" % ("b" * 26))
        self.assertEqual(r1.canon, r2.canon)                 # status-independent
        self.assertEqual((r2.passages, r2.live), ([20], [20]))
        held = bp.render(1, "Stew", kids, ctx(blocks=self.blocks(), contain={55: 20, 56: 20}, whole_quotes={1},
                                              passages={(20, 55): "x"}, status={"b" * 26: "public"}))
        self.assertEqual(held.body, r1.body)

    def test_a2_no_passage_inlines_with_note(self):
        kids = [tnode(4, "", link=55, children=[tnode(6, "my own note")])]
        c = ctx(blocks=self.blocks(), contain={55: 20}, status={"b" * 26: "public"},
                why={(20, 55): "the block has a formula"})
        r = bp.render(1, "Stew", kids, c)
        self.assertEqual(r.body, "Stew\n\ndig your spoon\n\n- burn warning\n- my own note\n")
        self.assertTrue(r.notes and "formula" in r.notes[0])

    def test_a2_own_children_follow_quote(self):
        kids = [tnode(4, "", link=55, children=[tnode(6, "my own note")])]
        c = ctx(blocks=self.blocks(), contain={55: 20}, status={"b" * 26: "public"}, passages={(20, 55): "dig"})
        r = bp.render(1, "Stew", kids, c)
        self.assertEqual(r.body, "Stew\n\n![[%s | Post twenty]]\n> dig\n\n- my own note\n" % ("b" * 26))

    def test_frags(self):
        kids = [tnode(2, "Method", [tnode(3, "a"), tnode(55, "dig", [tnode(56, "burn\nwarn")])])]
        r = bp.render(20, "Pot", kids, ctx())
        self.assertEqual(r.frags[55], "- dig\n  - burn\n    warn")
        self.assertEqual(r.frags[2], "Method\n\n- a\n- dig\n  - burn\n    warn")

    def test_find_passages(self):
        tr = {1: [tnode(2, "", link=10), tnode(3, "", link=55)], 20: [tnode(54, "Tips", [tnode(55, "dig *it*")])]}
        ps = {1: {"title": "Mods"}, 20: {"title": "Pot"}}
        c = ctx(contain=bp.containment(tr), status={"a" * 26: "public", "b" * 26: "public"},
                blocks={54: tr[20][0], 55: tr[20][0]["children"][0]})
        html = {"a" * 26: "<p>Post ten</p>\n<p>Body</p>\n<h2>Linked from</h2>\n<ul>\n<li>x</li>\n</ul>\n",
                "b" * 26: "<p>Pot</p>\n<p>Tips</p>\n<ul>\n<li>dig <em>it</em></li>\n</ul>\n"}
        saved = bp.live_html, bp.preview_html
        bp.live_html = lambda bid, v=None: html[bid]
        bp.preview_html = lambda md: ("<ul>\n<li>dig <em>it</em></li>\n</ul>\n", []) if md == "- dig *it*" else ("?", [])
        try:
            bp.find_passages(tr, ps, c)
        finally:
            bp.live_html, bp.preview_html = saved
        self.assertEqual(c.passages, {(10, None): "Post ten\nBody", (20, 55): "dig it"})
        self.assertEqual(c.contain[55], 20)

    def test_find_passages_refusals(self):
        tr = {1: [tnode(2, "", link=10), tnode(3, "", link=55)], 20: [tnode(55, "edited text")]}
        ps = {1: {"title": "Mods"}, 20: {"title": "Pot"}}
        c = ctx(contain=bp.containment(tr), status={"a" * 26: "public", "b" * 26: "public"}, blocks={55: tr[20][0]})
        html = {"a" * 26: "<p>T</p><blockquote class=\"blyg-transclusion\"><p>q</p></blockquote>",
                "b" * 26: "<p>Pot</p><p>old text</p>"}
        saved = bp.live_html, bp.preview_html
        bp.live_html = lambda bid, v=None: html[bid]
        bp.preview_html = lambda md: ("<p>edited text</p>", [])
        try:
            bp.find_passages(tr, ps, c)
        finally:
            bp.live_html, bp.preview_html = saved
        self.assertEqual(c.passages, {})
        self.assertIn("quotes other posts", c.why[(10, None)])
        self.assertIn("live version", c.why[(20, 55)])

    def test_staged_page_post_a2_goes_to_review_not_live(self):
        t = Modes()
        t.setUp()
        kids = [tnode(2, "Method", [tnode(4, "", link=55)])]
        draft_c = lambda: ctx(posts={}, status={}, blocks=self.blocks(), contain={55: 20})
        rec = t.run_one(5, "Stew", kids, mode="staged", c=draft_c())
        it = t.fs.items[rec["id"]]
        it.update(status="public", version=1, published={"contentMd": it["contentMd"]})
        rec["published"] = "u"
        t.run_one(5, "Stew", kids, mode="staged", c=draft_c())
        self.assertEqual(it["version"], 1)
        pub = ctx(posts={20: {"title": "Pot", "bid": "p" * 26}}, status={"p" * 26: "public"}, blocks=self.blocks(),
                  contain={55: 20}, passages={(20, 55): "dig your spoon burn warning"})
        t.run_one(5, "Stew", kids, mode="staged", c=pub)
        self.assertEqual(it["version"], 1)                  # nothing went live
        self.assertTrue(it["dirty"])
        self.assertIn("> dig your spoon", it["contentMd"])
        self.assertTrue(any("Staged changes" in s for s in t.said))


NT_TREE = lambda: [tnode(20, "One of my core beliefs comes from working in operations:"),
                   tnode(21, "That's especially true in my own life, where the person required is me."),
                   tnode(22, "## What it means in practice", [tnode(23, "**Collect data** without asking me."),
                                                          tnode(24, "**Let the agent** do the setup.")]),
                   tnode(28, "## Touches I keep on purpose"),
                   tnode(29, "Some touches are the point. Publishing is one."),
                   tnode(30, "In the dev logs I count the touches honestly."),
                   tnode(40, "Draft (Hermes...)", skip=True)]


class StructuralPull(unittest.TestCase):
    def test_md_units(self):
        u = bp.md_units("T\n\npara\n\n## H\n\n- a\n  - b\n    wrapped\n- c\n\n![[%s | X]]\n> q\n" % AA)
        self.assertEqual([(x["kind"], x["depth"], x["text"]) for x in u],
                         [("title", -1, "T"), ("para", -1, "para"), ("para", -1, "## H"), ("item", 0, "a"),
                          ("item", 1, "b\nwrapped"), ("item", 0, "c"), ("quote", -1, "![[%s | X]]\n> q" % AA)])
        self.assertIsNone(bp.md_units("T\n\n   - odd indent\n"))

    def test_no_touch_shape(self):
        new = ("The no-touch principle\n\nOne of my axioms comes from a) working in operations and b) more: if "
               "something needs a person it won't happen.\n\nIn my own life, the person required to do these things "
               "is, tragically, me. Computers have been a boon.")
        plan, why = bp.struct_plan(1, "The no-touch principle", NT_TREE(), ctx(), new)
        self.assertIsNone(why)
        self.assertEqual([k for k, _ in plan["texts"]], [20, 21])
        self.assertEqual(plan["removed"], [22, 28, 29, 30])
        self.assertEqual(plan["place"], [])
        self.assertTrue(bp.same_text(new, bp.render(1, "The no-touch principle", plan["sim"], ctx()).body))

    def test_insert_and_move(self):
        kids = [tnode(2, "alpha paragraph here"), tnode(3, "## Section", [tnode(4, "item one"), tnode(5, "item two")])]
        new = "T\n\nalpha paragraph here\n\nbrand new paragraph\n\n## Section\n\n- item two\n- item one\n"
        plan, why = bp.struct_plan(1, "T", kids, ctx(), new)
        self.assertIsNone(why)
        # monotone alignment: a reorder is a soft delete + a new block with the same text (never a silent swap)
        self.assertEqual(plan["new"], {"new:1": "brand new paragraph", "new:2": "item two"})
        self.assertEqual(plan["removed"], [5])
        self.assertTrue(bp.same_text(new, bp.render(1, "T", plan["sim"], ctx()).body))
        self.assertIn(("new:1", None, 2), plan["place"])

    def test_outdent_after_heading_removed(self):
        kids = [tnode(2, "intro"), tnode(3, "## Section", [tnode(4, "first long item text"), tnode(5, "second")])]
        new = "T\n\nintro\n\nfirst long item text\n\n- second\n"
        plan, why = bp.struct_plan(1, "T", kids, ctx(), new)
        self.assertIsNone(why, why)
        self.assertEqual(plan["removed"], [3])
        self.assertEqual(plan["place"], [(4, None, 2), (5, 4, None)])

    def test_label_change_becomes_labeled_ref(self):
        kids = [tnode(2, "see [[%s]] there" % U1)]
        new = "T\n\nsee [[%s | the ten post]] over there\n" % AA
        plan, why = bp.struct_plan(1, "T", kids, ctx(), new)
        self.assertIsNone(why)
        self.assertEqual(plan["texts"], [(2, "see [the ten post]([[%s]]) over there" % U1)])

    def test_link_target_change_refused(self):
        kids = [tnode(2, "see [[%s]] there" % U1)]
        plan, why = bp.struct_plan(1, "T", kids, ctx(), "T\n\nsee [[%s | Post ten]] there\n" % ("c" * 26))
        self.assertIsNone(plan)

    def test_pending_ref_text_is_anchor(self):
        kids = [tnode(2, "read [[%s]] now" % U2)]          # Post twenty is a draft: plain title
        plan, why = bp.struct_plan(1, "T", kids, ctx(), "T\n\nplease read Post twenty today\n")
        self.assertEqual(plan["texts"], [(2, "please read [[%s]] today" % U2)])
        plan, why = bp.struct_plan(1, "T", kids, ctx(), "T\n\nplease read Post 20 today\n")
        self.assertIsNone(plan)

    def test_inline_edit_refused_outside_ok(self):
        b = InlineEmbeds().blocks()
        kids = [tnode(2, "my intro"), tnode(3, "", link=40)]
        base = bp.render(1, "T", kids, ctx(blocks=b)).body
        plan, why = bp.struct_plan(1, "T", kids, ctx(blocks=b), base.replace("step one", "step 1"))
        self.assertIsNone(plan)
        self.assertIn("inlined", why)
        plan, why = bp.struct_plan(1, "T", kids, ctx(blocks=b), base + "\nadded at the end\n")
        self.assertIsNone(why, why)
        self.assertEqual(list(plan["new"].values()), ["added at the end"])
        plan, why = bp.struct_plan(1, "T", kids, ctx(blocks=b), base.replace("my intro\n\n", ""))
        self.assertEqual(plan["removed"], [2])

    def test_dash_paragraphs_vs_one_item_lists(self):
        # blocks whose text starts with '- ' (a loose list written as paragraphs) stay paragraphs
        kids = [tnode(2, "intro words here"), tnode(3, "## Tools"), tnode(4, "- [Stew](https://x.org/blyg/f/%s/) good" % ("e" * 26)),
                tnode(5, "- another one"), tnode(6, "footer paragraph")]
        base = bp.render(1, "T", kids, ctx(keep_md={1})).body
        new = base.replace("intro words here", "intro words here, edited").replace("\nfooter paragraph\n", "\n")
        plan, why = bp.struct_plan(1, "T", kids, ctx(keep_md={1}), new)
        self.assertIsNone(why, why)
        self.assertEqual((plan["texts"], plan["place"], plan["removed"]), ([(2, "intro words here, edited")], [], [6]))
        # a real one-item list under a paragraph stays an item
        kids = [tnode(2, "para", [tnode(3, "only item")])]
        plan, why = bp.struct_plan(1, "T", kids, ctx(), "T\n\npara changed\n\n- only item\n")
        self.assertEqual((plan["texts"], plan["place"]), ([(2, "para changed")], []))

    def test_heading_property_kept(self):
        kids = [tnode(2, "Dev logs", heading=2), tnode(3, "body")]
        plan, why = bp.struct_plan(1, "T", kids, ctx(), "T\n\n## Dev logs and more\n\nbody\n")
        self.assertEqual(plan["texts"], [(2, "Dev logs and more")])

    def test_page_title_change_refused(self):
        plan, why = bp.struct_plan(1, "Page", [tnode(2, "x")], ctx(), "Other\n\nx\n", is_page=True)
        self.assertIsNone(plan)

    def test_apply_plan_soft_delete_and_create(self):
        log, kids_of = [], {1: [2, 40]}

        def fake_q(s, i=None):
            if "[?c ...]" in s:
                return list(kids_of.get(int(i.strip("[]")), []))
            if "?c ?t" in s:
                p = int(i.strip("[]"))
                return [[c, "brand new paragraph" if c == 99 else ("Removed in Studio (%s)" % bp.et_day()
                                                                   if c == 77 else "x")] for c in kids_of.get(p, [])]
            return []

        def fake_L(*a):
            log.append(a)
            if a[:2] == ("upsert", "block") and "--content" in a and "--id" not in a:
                kids_of[1].append(99)
            return {}
        saved = bp.q, bp.L, bp.new_child
        bp.q, bp.L = fake_q, fake_L
        bp.new_child = lambda **kw: log.append(("hold", kw["text"], kw["tags"])) or 77
        try:
            plan = {"texts": [(2, "changed")], "place": [("new:1", None, 2)], "new": {"new:1": "brand new paragraph"},
                    "removed": [5, 6]}
            ids, hold = bp.apply_plan(1, plan)
        finally:
            bp.q, bp.L, bp.new_child = saved
        self.assertEqual((ids, hold), ([99], 77))
        self.assertIn(("upsert", "block", "--id", "2", "--content", "changed"), log)
        self.assertIn(("upsert", "block", "--content", "brand new paragraph", "--target-id", "2", "--pos", "sibling"), log)
        self.assertIn(("upsert", "block", "--id", "5", "--target-id", "77", "--pos", "last-child"), log)
        self.assertTrue(any(x[0] == "hold" and x[1].startswith("Removed in Studio (") for x in log))
        self.assertFalse(any("remove" in x for x in log))    # never a hard delete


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
