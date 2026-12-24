"""Stdlib unittest suite for omp-plugin/scripts/dispatch_runtree.py.

Renderer fixtures are hand-built reducer models (plain dicts), so the views
are checked against the documented model alone. The CLI tests run the script
as a subprocess over a temp repo with a hand-written event log; ONE
integration test (skipped when dispatch_events.py is absent) renders events
produced by the real emitter. No network, no clock dependence, no writes
outside temp dirs.

Run: python3 -m unittest tests.test_dispatch_runtree
"""

import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
SCRIPT = SCRIPTS / "dispatch_runtree.py"
EVENTS_PATH = SCRIPTS / "dispatch_events.py"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rt = _load("dispatch_runtree_under_test", SCRIPT)

STATUSES = ("pending", "running", "succeeded", "failed", "parked")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def unit(unit_id: str, status: str, *, subcommand: str | None = "tool-a",
         workbook: str | None = "wb/a.md", workbooks: list[str] | None = None,
         steps: list[dict[str, Any]] | None = None, error: dict[str, str] | None = None,
         orphan: bool=False) -> dict[str, Any]:
    return {"unit_id": unit_id, "status": status, "subcommand": subcommand,
            "workbook": workbook, "workbooks": workbooks, "steps": steps,
            "record_id": None, "error": error,
            "started_at": None, "ended_at": None, "duration_ms": None,
            "last_seq": 1, "orphan": orphan}


def model(units: Sequence[dict[str, Any]], *, state: str="live", run_id: str="run-1",
          problems: Sequence[str]=(), gaps: Sequence[Sequence[int]]=(),
          finished: bool=False) -> dict[str, Any]:
    counts = {status: 0 for status in STATUSES}
    for item in units:
        counts[item["status"]] += 1
    return {"schema_version": 1, "run_id": run_id, "state": state,
            "problems": list(problems), "unsupported_version": False,
            "gaps": [list(gap) for gap in gaps], "events_seen": len(units),
            "duplicates": 0, "invalid_lines": 0, "last_seq": len(units),
            "started": True, "finished": finished, "counts": counts,
            "units": list(units)}


def five_units() -> list[dict[str, Any]]:
    return [
        unit("alpha", "succeeded", subcommand="tool-alpha",
             workbook="wb/alpha.md"),
        unit("beta", "failed", subcommand="tool-beta", workbook="wb/beta.md",
             error={"code": "boom", "summary": "step two exploded"}),
        unit("gamma", "running", subcommand="tool-gamma",
             workbook="wb/gamma.md"),
        unit("delta", "parked", subcommand=None, workbook=None),
        unit("epsilon", "pending", subcommand="tool-eps",
             workbook="wb/eps.md"),
    ]


def many_units(count: int, failed_last: bool=False) -> list[dict[str, Any]]:
    items = [unit(f"u{i:03d}", "succeeded", subcommand=f"tool-{i}",
                  workbook=f"wb/{i}.md") for i in range(count)]
    if failed_last and items:
        items[-1]["status"] = "failed"
    return items


def unit_rows(text: str) -> list[str]:
    return [line for line in text.splitlines()
            if re.search(r"\bunit u\d{3}\b", line)]


class ViewStateTests(unittest.TestCase):
    def test_every_ui_state(self) -> None:
        self.assertEqual(rt.view_state(model([], state="empty"),
                                       loading=True), "loading")
        self.assertEqual(rt.view_state(model([], state="empty")), "empty")
        self.assertEqual(rt.view_state(model(five_units())), "live")
        self.assertEqual(rt.view_state(model(five_units(), state="complete",
                                             finished=True)), "complete")
        self.assertEqual(rt.view_state(model(five_units(), state="partial")),
                         "partial")
        self.assertEqual(rt.view_state(model([], state="error")), "error")

    def test_unknown_or_missing_state_is_error_not_blank(self) -> None:
        self.assertEqual(rt.view_state({"state": "bogus"}), "error")
        self.assertEqual(rt.view_state(None), "error")
        out = rt.render_tui(None, color=False)
        self.assertTrue(out.strip())
        self.assertIn("check the log path, then retry", out)

    def test_ui_states_constant(self) -> None:
        self.assertEqual(rt.UI_STATES, ("loading", "empty", "live",
                                        "complete", "partial", "error"))


class StateRenderingTests(unittest.TestCase):
    def test_loading(self) -> None:
        out = rt.render_tui(model([], state="empty"), color=False,
                            loading=True)
        self.assertIn("Loading run events…", out)
        page = rt.render_html(model([], state="empty"), loading=True)
        self.assertIn("Loading run events…", page)
        self.assertRegex(page, r'role="status"[^>]*>Loading run events…')

    def test_empty_explains_how_events_are_produced(self) -> None:
        out = rt.render_tui(model([], state="empty"), color=False)
        self.assertIn("No events are recorded", out)
        self.assertIn("fanout_dispatch.py dispatch", out)
        self.assertIn(".gsd/_events/<run_id>.jsonl", out)
        page = rt.render_html(model([], state="empty"))
        self.assertIn("No events are recorded", page)
        self.assertIn("fanout_dispatch.py dispatch", page)

    def test_live_banner(self) -> None:
        out = rt.render_tui(model(five_units()), color=False)
        self.assertIn("LIVE — waiting for more events (re-run or use "
                      "--watch)", out)
        page = rt.render_html(model(five_units()))
        self.assertRegex(page, r'role="status"[^>]*>LIVE — waiting')

    def test_complete_has_final_aggregate(self) -> None:
        done = [unit("a", "succeeded"), unit("b", "failed"),
                unit("c", "parked")]
        out = rt.render_tui(model(done, state="complete", finished=True),
                            color=False)
        self.assertIn("Complete — 3 units: 1 succeeded, 1 failed, 1 parked, "
                      "0 pending, 0 running.", out)
        self.assertNotIn("LIVE", out)
        page = rt.render_html(model(done, state="complete", finished=True))
        self.assertIn("Complete — 3 units: 1 succeeded, 1 failed, 1 parked",
                      page)

    def test_partial_lists_problems_and_gaps(self) -> None:
        partial = model(five_units(), state="partial",
                        problems=["event 3 ignored: bad type"],
                        gaps=[(3, 4), (7, 7)])
        out = rt.render_tui(partial, color=False)
        self.assertIn("PARTIAL", out)
        self.assertIn("event 3 ignored: bad type", out)
        self.assertIn("3-4, 7", out)
        self.assertIn("tool-alpha", out)
        page = rt.render_html(partial)
        self.assertIn("PARTIAL", page)
        self.assertIn("event 3 ignored: bad type", page)
        self.assertIn("3-4, 7", page)

    def test_error_lists_problems_with_recovery_hint(self) -> None:
        err = model([], state="error", problems=["log is not a regular file"])
        out = rt.render_tui(err, color=False)
        self.assertIn("ERROR", out)
        self.assertIn("log is not a regular file", out)
        self.assertIn("check the log path, then retry", out)
        page = rt.render_html(err)
        self.assertIn('role="alert"', page)
        self.assertIn("log is not a regular file", page)
        self.assertIn("check the log path, then retry", page)

    def test_error_without_problems_is_not_blank(self) -> None:
        out = rt.render_tui(model([], state="error"), color=False)
        self.assertIn("no detail was reported", out)
        self.assertIn("check the log path, then retry", out)


class StatusGlyphTests(unittest.TestCase):
    LABELS = {"succeeded": "✓ succeeded", "failed": "✗ failed",
              "running": "… running", "pending": "○ pending",
              "parked": "⊘ parked"}

    def test_text_plus_glyph_for_every_status(self) -> None:
        units = [unit(f"u-{status}", status) for status in STATUSES]
        m = model(units)
        tui = rt.render_tui(m, color=False)
        page = rt.render_html(m)
        for status, label in self.LABELS.items():
            self.assertIn(label, tui, status)
            self.assertIn(label, page, status)

    def test_status_survives_without_color(self) -> None:
        out = rt.render_tui(model(five_units()), color=False)
        self.assertNotIn("\x1b", out)
        self.assertIn("✗ failed", out)

    def test_color_is_decoration_only(self) -> None:
        m = model(five_units())
        plain = rt.render_tui(m, color=False, cursor="unit:beta")
        colored = rt.render_tui(m, color=True, cursor="unit:beta")
        self.assertIn("\x1b[", colored)
        self.assertNotIn("\x1b", plain)
        self.assertEqual(ANSI.sub("", colored), plain)


class LargeLayoutTests(unittest.TestCase):
    def test_threshold_is_fifty(self) -> None:
        self.assertEqual(rt.LARGE_THRESHOLD, 50)
        small = rt.render_tui(model(many_units(50)), color=False)
        large = rt.render_tui(model(many_units(51)), color=False)
        self.assertNotIn("large run", small)
        self.assertIn("subcommand tool-0", small)
        self.assertIn("large run: 51 units collapsed", large)
        self.assertNotIn("subcommand tool-0", large)
        self.assertTrue(all("▸" in line for line in unit_rows(large)))
        self.assertTrue(all("▾" in line for line in unit_rows(small)))

    def test_large_summary_counts_by_status(self) -> None:
        items = many_units(60)
        for i in range(3):
            items[i]["status"] = "failed"
        for i in range(3, 5):
            items[i]["status"] = "running"
        out = rt.render_tui(model(items), color=False)
        self.assertIn("failed 3, running 2, pending 0, parked 0, "
                      "succeeded 55", " ".join(out.split()))

    def test_failed_then_running_units_are_listed_first(self) -> None:
        items = many_units(60)
        items[58]["status"] = "running"
        items[59]["status"] = "failed"
        rows = unit_rows(rt.render_tui(model(items), color=False))
        self.assertIn("u059", rows[0])
        self.assertIn("u058", rows[1])
        self.assertIn("u000", rows[2])

    def test_html_large_units_are_collapsed(self) -> None:
        small = rt.render_html(model(many_units(50)))
        large = rt.render_html(model(many_units(51)))
        unit_li = r'<li class="node kind-unit[^"]*"><details( open)?>'
        self.assertTrue(all(m.group(1) for m in re.finditer(unit_li, small)))
        found = list(re.finditer(unit_li, large))
        self.assertEqual(len(found), 51)
        self.assertFalse(any(m.group(1) for m in found))
        self.assertIn("Large run: 51 units collapsed", large)

    def test_row_cap_is_200_with_remainder_line(self) -> None:
        self.assertEqual(rt.ROW_CAP, 200)
        out = rt.render_tui(model(many_units(250)), color=False)
        self.assertEqual(len(unit_rows(out)), 200)
        self.assertIn("... 50 more units (use --interactive or json)", out)

    def test_exactly_at_cap_has_no_remainder_line(self) -> None:
        out = rt.render_tui(model(many_units(200)), color=False)
        self.assertEqual(len(unit_rows(out)), 200)
        self.assertNotIn("more units", out)


class HostileValueTests(unittest.TestCase):
    def hostile(self) -> dict[str, Any]:
        return model([
            unit("evil", "failed", subcommand="<img onerror=x>",
                 workbook='"><svg onload=y>',
                 error={"code": "e", "summary": "<script>alert(1)</script>"}),
            unit("ansi", "running", subcommand="\x1b[31mred", workbook="a\nb"),
        ], run_id="r<b>1")

    def test_html_escapes_and_has_no_script(self) -> None:
        page = rt.render_html(self.hostile())
        self.assertNotIn("<script", page.lower())
        self.assertNotIn("<img", page)
        self.assertNotIn("<svg", page)
        self.assertNotIn("<b>", page)
        self.assertIn("&lt;img onerror=x&gt;", page)
        self.assertIn("&quot;&gt;&lt;svg onload=y&gt;", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertIn("r&lt;b&gt;1", page)

    def test_control_characters_are_neutralised_everywhere(self) -> None:
        m = self.hostile()
        for out in (rt.render_tui(m, color=False), rt.render_html(m)):
            self.assertNotIn("\x1b", out)
            self.assertIn("?[31mred", out)
        self.assertIn("workbook a?b", rt.render_tui(m, color=False))
        self.assertIn("a?b", rt.render_html(m))

    def test_every_c0_c1_byte_becomes_question_mark(self) -> None:
        bad = "".join(chr(c) for c in list(range(0, 32)) + list(range(127, 160)))
        m = model([unit("x", "failed", subcommand=bad, workbook=bad)])
        for out in (rt.render_tui(m, color=False), rt.render_html(m)):
            # structural newlines are the only control characters allowed
            leaked = [c for c in out.replace("\n", "")
                      if ord(c) < 32 or 127 <= ord(c) < 160]
            self.assertEqual(leaked, [])
            self.assertIn("?" * len(bad), out)

    def test_oversized_value_is_clipped(self) -> None:
        huge = "A" * (1 << 20)
        m = model([unit("big", "failed", subcommand=huge, workbook=huge,
                        error={"code": "e", "summary": huge})], run_id=huge)
        tui = rt.render_tui(m, color=False, width=100)
        self.assertLess(len(tui), 4000)
        self.assertTrue(all(len(line) <= 100 for line in tui.splitlines()))
        self.assertLess(len(rt.render_html(m)), 20000)

    def test_lines_are_width_clipped_with_ellipsis(self) -> None:
        m = model([unit("x", "failed", subcommand="s" * 200,
                        workbook="w" * 200)])
        out = rt.render_tui(m, color=False, width=40)
        lines = out.splitlines()
        self.assertTrue(all(len(line) <= 40 for line in lines))
        self.assertTrue(any(line.endswith("…") for line in lines))


class HtmlDocumentTests(unittest.TestCase):
    def test_self_contained_accessible_document(self) -> None:
        page = rt.render_html(model(five_units()))
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        self.assertIn('<html lang="en">', page)
        self.assertRegex(page, r"<title>[^<]+</title>")
        self.assertIn("<details", page)
        self.assertIn("<summary>", page)
        self.assertIn(":focus-visible", page)
        self.assertIn("prefers-color-scheme", page)
        self.assertIn("prefers-reduced-motion", page)
        self.assertEqual(page.count("<style>"), 1)
        for forbidden in ("<script", "<link", "src=", "@import", "url(",
                          "http://", "https://", "onclick", "onerror"):
            self.assertNotIn(forbidden, page.lower(), forbidden)

    def test_hierarchy_is_nested_lists(self) -> None:
        page = rt.render_html(model(five_units()))
        self.assertRegex(
            page, r"unit</span> <span class=\"label\">alpha</span>.*?"
            r"subcommand</span> <span class=\"label\">tool-alpha</span>.*?"
            r"workbook</span> <span class=\"label\">wb/alpha.md</span>")
        self.assertGreater(page.count("<ul>"), 3)

    def test_deterministic(self) -> None:
        m = model(five_units())
        self.assertEqual(rt.render_html(m), rt.render_html(copy.deepcopy(m)))
        self.assertEqual(rt.render_tui(m, color=False),
                         rt.render_tui(copy.deepcopy(m), color=False))


class BuildTreeTests(unittest.TestCase):
    def test_shape_and_depths(self) -> None:
        tree = rt.build_tree(model(five_units()))
        self.assertEqual(len(tree), 1)
        run = tree[0]
        self.assertEqual((run["id"], run["kind"], run["depth"]),
                         ("run", "run", 0))
        self.assertEqual(run["label"], "run run-1")
        self.assertEqual([c["kind"] for c in run["children"]], ["unit"] * 5)
        alpha = run["children"][0]
        self.assertEqual((alpha["id"], alpha["label"], alpha["depth"],
                          alpha["status"]), ("unit:alpha", "alpha", 1,
                                             "succeeded"))
        sub = alpha["children"][0]
        self.assertEqual((sub["id"], sub["kind"], sub["label"], sub["depth"]),
                         ("unit:alpha/subcommand", "subcommand",
                          "tool-alpha", 2))
        wb = sub["children"][0]
        self.assertEqual((wb["id"], wb["kind"], wb["label"], wb["depth"]),
                         ("unit:alpha/workbook", "workbook", "wb/alpha.md",
                          3))
        self.assertEqual(wb["children"], [])

    def test_parked_unit_without_binding_has_no_children(self) -> None:
        delta = rt.build_tree(model(five_units()))[0]["children"][3]
        self.assertEqual(delta["label"], "delta")
        self.assertEqual(delta["status"], "parked")
        self.assertEqual(delta["children"], [])

    def test_workbook_without_subcommand_hangs_off_the_unit(self) -> None:
        m = model([unit("w", "pending", subcommand=None, workbook="wb/w.md")])
        node = rt.build_tree(m)[0]["children"][0]["children"][0]
        self.assertEqual((node["kind"], node["depth"]), ("workbook", 2))

    def test_aligned_steps_set_workbook_statuses(self) -> None:
        m = model([unit(
            "multi", "failed", subcommand="tool-multi", workbook=None,
            workbooks=["wb/a.md", "wb/b.md"],
            steps=[{"workbook": "wb/a.md", "ok": True},
                   {"workbook": "wb/b.md", "ok": False}])])
        node = rt.build_tree(m)[0]["children"][0]
        self.assertEqual(node["status"], "failed")
        sub = node["children"][0]
        self.assertEqual(sub["status"], "failed")
        self.assertEqual([c["label"] for c in sub["children"]],
                         ["wb/a.md", "wb/b.md"])
        self.assertEqual([c["status"] for c in sub["children"]],
                         ["succeeded", "failed"])

    def test_misaligned_or_absent_steps_fall_back_to_unit_status(self) -> None:
        cases: dict[str, Any] = {
            "wrong order": [
                {"workbook": "wb/b.md", "ok": True},
                {"workbook": "wb/a.md", "ok": True}],
            "wrong length": [{"workbook": "wb/a.md", "ok": True}],
            "non-bool ok": [
                {"workbook": "wb/a.md", "ok": 1},
                {"workbook": "wb/b.md", "ok": True}],
            "non-dict step": [
                {"workbook": "wb/a.md", "ok": True}, "wb/b.md"],
            "steps None": None,
        }
        for name, steps in cases.items():
            with self.subTest(case=name):
                u = unit(
                    "multi", "running", workbook=None,
                    workbooks=["wb/a.md", "wb/b.md"], steps=steps)
                node = rt.build_tree(model([u]))[0]["children"][0]
                self.assertEqual(node["status"], "running")
                sub = node["children"][0]
                self.assertEqual(sub["status"], "running")
                self.assertEqual([c["status"] for c in sub["children"]],
                                 ["running", "running"])
        with self.subTest(case="absent key"):
            u = unit("multi", "pending", workbook=None,
                     workbooks=["wb/a.md", "wb/b.md"])
            u.pop("steps")
            node = rt.build_tree(model([u]))[0]["children"][0]
            sub = node["children"][0]
            self.assertEqual([c["status"] for c in sub["children"]],
                             ["pending", "pending"])

    def test_error_detail_is_carried_on_the_unit(self) -> None:
        beta = rt.build_tree(model(five_units()))[0]["children"][1]
        self.assertIn("boom: step two exploded", beta["detail"])
        self.assertIn("boom: step two exploded",
                      rt.render_tui(model(five_units()), color=False))

    def test_orphan_is_flagged(self) -> None:
        m = model([unit("o", "running", orphan=True)])
        self.assertIn("orphan", rt.build_tree(m)[0]["children"][0]["detail"])

    def test_tree_is_json_serialisable(self) -> None:
        json.dumps(rt.build_tree(model(five_units())))


class InitialUiTests(unittest.TestCase):
    def test_small_run_starts_fully_expanded(self) -> None:
        ui = rt.initial_ui(model(five_units()))
        self.assertEqual(ui["cursor"], "run")
        self.assertIn("run", ui["expanded"])
        self.assertIn("unit:alpha", ui["expanded"])
        self.assertIsNone(ui["filter"])
        self.assertFalse(ui["quit"])
        json.dumps(ui)

    def test_large_run_starts_with_units_collapsed(self) -> None:
        ui = rt.initial_ui(model(many_units(51)))
        self.assertIn("run", ui["expanded"])
        self.assertFalse(any(i.startswith("unit:") and "/" not in i
                             for i in ui["expanded"]))


class KeyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.model = model(five_units())
        self.ui = rt.initial_ui(self.model)

    def press(self, ui: dict[str, Any], *keys: str) -> dict[str, Any]:
        for key in keys:
            ui = rt.handle_key(ui, key)
        return ui

    def test_move_down_and_up(self) -> None:
        for down, up in (("down", "up"), ("j", "k")):
            ui = self.press(self.ui, down)
            self.assertEqual(ui["cursor"], "unit:alpha")
            ui = self.press(ui, down)
            self.assertEqual(ui["cursor"], "unit:alpha/subcommand")
            ui = self.press(ui, up, up)
            self.assertEqual(ui["cursor"], "run")
            self.assertEqual(self.press(ui, up)["cursor"], "run")

    def test_home_and_end(self) -> None:
        for end, home in (("end", "home"), ("G", "g")):
            ui = self.press(self.ui, end)
            self.assertEqual(ui["cursor"], "unit:epsilon/workbook")
            self.assertEqual(self.press(ui, end)["cursor"],
                             "unit:epsilon/workbook")
            self.assertEqual(self.press(ui, home)["cursor"], "run")

    def collapsed_alpha(self) -> dict[str, Any]:
        ui = dict(self.ui)
        ui["expanded"] = [i for i in ui["expanded"] if i != "unit:alpha"]
        ui["cursor"] = "unit:alpha"
        return ui

    def test_right_expands_then_descends(self) -> None:
        for key in ("right", "l"):
            ui = self.press(self.collapsed_alpha(), key)
            self.assertIn("unit:alpha", ui["expanded"])
            self.assertEqual(ui["cursor"], "unit:alpha")
            ui = self.press(ui, key)
            self.assertEqual(ui["cursor"], "unit:alpha/subcommand")

    def test_right_on_leaf_is_a_noop(self) -> None:
        ui = self.press(self.ui, "end")
        self.assertEqual(self.press(ui, "right"), ui)

    def test_left_collapses_then_ascends(self) -> None:
        for key in ("left", "h"):
            ui = dict(self.ui, cursor="unit:alpha")
            ui = self.press(ui, key)
            self.assertNotIn("unit:alpha", ui["expanded"])
            self.assertEqual(ui["cursor"], "unit:alpha")
            ui = self.press(ui, key)
            self.assertEqual(ui["cursor"], "run")
            leaf = dict(self.ui, cursor="unit:alpha/workbook")
            self.assertEqual(self.press(leaf, key)["cursor"],
                             "unit:alpha/subcommand")

    def test_left_on_root_collapsed_stays(self) -> None:
        ui = self.press(self.ui, "left")
        self.assertNotIn("run", ui["expanded"])
        self.assertEqual(self.press(ui, "left")["cursor"], "run")

    def test_enter_and_space_toggle(self) -> None:
        for key in ("enter", "space", " "):
            ui = dict(self.ui, cursor="unit:alpha")
            closed = self.press(ui, key)
            self.assertNotIn("unit:alpha", closed["expanded"])
            reopened = self.press(closed, key)
            self.assertIn("unit:alpha", reopened["expanded"])
            self.assertEqual(self.press(closed, "down")["cursor"],
                             "unit:beta")

    def test_toggle_on_childless_unit_is_a_noop(self) -> None:
        ui = dict(self.ui, cursor="unit:delta")
        self.assertEqual(self.press(ui, "enter"), ui)

    def test_filter_cycles_through_every_status(self) -> None:
        seen = []
        ui = self.ui
        for _ in range(7):
            ui = self.press(ui, "f")
            seen.append(ui["filter"])
        self.assertEqual(seen, ["failed", "running", "pending", "parked",
                                "succeeded", None, "failed"])

    def test_filter_keeps_ancestors_of_matches(self) -> None:
        ui = self.press(self.ui, "f")
        text = rt.render_tui(self.model, color=False,
                             expanded=ui["expanded"], cursor=ui["cursor"],
                             status_filter=ui["filter"])
        self.assertIn("run run-1", text)
        self.assertIn("unit beta", text)
        self.assertIn("subcommand tool-beta", text)
        self.assertIn("workbook wb/beta.md", text)
        for hidden in ("alpha", "gamma", "delta", "epsilon"):
            self.assertNotIn(hidden, text.split("\n", 1)[1])
        self.assertIn("filter: failed", text.splitlines()[0])

    def test_filter_moves_hidden_cursor_to_nearest_visible_ancestor(self) -> None:
        ui = self.press(dict(self.ui, cursor="unit:alpha/workbook"), "f")
        self.assertEqual(ui["cursor"], "run")
        self.assertEqual(self.press(ui, "down")["cursor"], "unit:beta")
        self.assertEqual(self.press(ui, "down", "down")["cursor"],
                         "unit:beta/subcommand")

    def test_filter_to_status_without_matches_keeps_run(self) -> None:
        m = model([unit("only", "succeeded")])
        ui = rt.initial_ui(m)
        ui = self.press(ui, "f")
        self.assertEqual(self.press(ui, "down")["cursor"], "run")
        text = rt.render_tui(m, color=False, expanded=ui["expanded"],
                             status_filter=ui["filter"])
        self.assertIn("run run-1", text)
        self.assertNotIn("unit only", text)

    def test_quit_keys(self) -> None:
        for key in ("q", "esc"):
            self.assertTrue(self.press(self.ui, key)["quit"])
        self.assertFalse(self.ui["quit"])

    def test_unknown_keys_are_noops(self) -> None:
        for key in ("z", "", "ctrl-x", None, 5):
            result = rt.handle_key(self.ui, key)
            self.assertEqual(result, self.ui)
            self.assertFalse(result["quit"])

    def test_pure_never_mutates_input_and_returns_new_dict(self) -> None:
        for key in ("up", "down", "left", "right", "enter", "f", "g", "G",
                    "home", "end", "q", "esc", "space", "z"):
            for ui in (self.ui, dict(self.ui, cursor="unit:beta")):
                before = copy.deepcopy(ui)
                result = rt.handle_key(ui, key)
                self.assertEqual(ui, before, key)
                self.assertIsNot(result, ui, key)
                self.assertIsNot(result["expanded"], ui["expanded"], key)

    def test_keys_work_from_ui_alone_after_json_round_trip(self) -> None:
        ui = json.loads(json.dumps(self.ui))
        self.assertEqual(self.press(ui, "down")["cursor"], "unit:alpha")


class TuiLayoutTests(unittest.TestCase):
    def test_header_has_run_state_and_counts(self) -> None:
        lines = rt.render_tui(model(five_units()), color=False).splitlines()
        self.assertEqual(lines[0], "run run-1 | state live | 5 units")
        self.assertTrue(lines[1].startswith("succeeded "))
        self.assertIn("failed 1", lines[1])
        self.assertTrue(lines[1].endswith(" parked 1"))

    def test_header_counts_survive_long_run_id_and_all_statuses(self) -> None:
        items = [unit(f"u{i}", status) for i, status in enumerate(STATUSES)]
        items += [unit("f2", "failed")]
        out = rt.render_tui(model(items, run_id="r" * 90, state="partial",
                                  problems=["p " * 80], gaps=[(1, 2)]),
                            color=False, width=100)
        lines = out.splitlines()
        self.assertTrue(all(len(line) <= 100 for line in lines))
        self.assertIn("succeeded 1 · failed 2 · running 1 · pending 1 · "
                      "parked 1", lines)
        wrapped = " ".join(" ".join(lines[:2]).split())
        self.assertIn("r" * 90, wrapped.replace(" ", ""))
        # only tree rows may clip; every non-tree line must stay unclipped
        clipped = [line for line in lines
                   if line.endswith("…") and "▾" not in line and "▸" not in line]
        self.assertFalse(clipped)
        self.assertNotIn("\x1b", out)

    def test_header_wraps_instead_of_clipping_at_narrow_width(self) -> None:
        out = rt.render_tui(model(five_units(), run_id="r" * 70),
                            color=False, width=40)
        lines = out.splitlines()
        self.assertTrue(all(len(line) <= 40 for line in lines))
        head = lines[:next(i for i, line in enumerate(lines)
                           if "▾" in line or "▸" in line)]
        self.assertGreater(len(head), 3)
        self.assertFalse(any(line.endswith("…") for line in head))
        self.assertIn("succeeded 1", " ".join(" ".join(head).split()))
        self.assertIn("parked 1", " ".join(" ".join(head).split()))

    def test_large_summary_is_wrapped_never_clipped(self) -> None:
        items = many_units(260)
        for i in range(7):
            items[i]["status"] = "failed"
        for i in range(7, 12):
            items[i]["status"] = "running"
        out = rt.render_tui(model(items), color=False, width=60)
        lines = out.splitlines()
        start = next(i for i, line in enumerate(lines)
                     if line.startswith("large run:"))
        block = [lines[start]]
        for line in lines[start + 1:]:
            if not line.startswith("  ") or "▾" in line or "▸" in line:
                break
            block.append(line)
        self.assertGreater(len(block), 1)
        self.assertTrue(all(len(line) <= 60 for line in block))
        text = " ".join(" ".join(block).split())
        self.assertNotIn("…", text)
        self.assertIn("failed 7, running 5, pending 0, parked 0, "
                      "succeeded 248 (failed and running first)", text)
        self.assertNotIn("\x1b", out)

    def test_tree_rows_longer_than_width_are_clipped_with_ellipsis(self) -> None:
        m = model([unit("x", "failed", subcommand="s" * 200,
                        workbook="w" * 200)], run_id="r" * 81)
        lines = rt.render_tui(m, color=False, width=50).splitlines()
        rows = [line for line in lines
                if re.search(r"\b(subcommand|workbook) [sw]{20}", line)]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(line.endswith("…") and len(line) == 50
                            for line in rows))

    def test_cursor_line_is_prefixed_and_unique(self) -> None:
        m = model(five_units())
        out = rt.render_tui(m, color=False, cursor="unit:beta")
        marked = [line for line in out.splitlines() if line.startswith("> ")]
        self.assertEqual(len(marked), 1)
        self.assertIn("unit beta", marked[0])
        none = rt.render_tui(m, color=False)
        self.assertFalse([line for line in none.splitlines() if line.startswith("> ")])

    def test_expand_collapse_markers_and_indent(self) -> None:
        out = rt.render_tui(model(five_units()), color=False)
        lines = out.splitlines()
        alpha = next(line for line in lines if "unit alpha" in line)
        sub = next(line for line in lines if "subcommand tool-alpha" in line)
        wb = next(line for line in lines if "workbook wb/alpha.md" in line)
        self.assertIn("▾", alpha)
        def indent(line: str) -> int:
            return len(line) - len(line.lstrip(" "))
        self.assertLess(indent(alpha), indent(sub))
        self.assertLess(indent(sub), indent(wb))
        collapsed = rt.render_tui(model(five_units()), color=False,
                                  expanded=["run"])
        self.assertIn("▸", next(line for line in collapsed.splitlines()
                                if "unit alpha" in line))
        self.assertNotIn("subcommand", collapsed)

    def test_footer_key_legend(self) -> None:
        out = rt.render_tui(model(five_units()), color=False)
        self.assertIn("keys:", out.splitlines()[-1])
        self.assertIn("q quit", out.splitlines()[-1])

    def test_unit_error_summary_shown(self) -> None:
        out = rt.render_tui(model(five_units()), color=False)
        self.assertIn("boom: step two exploded", out)


def envelope(run_id: str, seq: int, type_: str, **fields: object) -> dict[str, Any]:
    base = {"schema_version": 1, "event_id": f"{run_id}:{seq}",
            "run_id": run_id, "seq": seq, "type": type_,
            "ts": "2026-12-16T00:00:00Z", "unit_id": None,
            "subcommand": None, "workbook": None, "record_id": None,
            "duration_ms": None, "error": None, "detail": None}
    base.update(fields)
    return base


def log_events(run_id: str, finished: bool=True) -> list[dict[str, Any]]:
    events = [envelope(run_id, 1, "run.started", detail={"units": 3})]
    seq = 2
    for name in ("a", "b", "c"):
        events.append(envelope(run_id, seq, "unit.bound", unit_id=f"u-{name}",
                               subcommand=f"tool-{name}",
                               workbook=f"wb/{name}.md"))
        seq += 1
    outcomes = (("a", "unit.succeeded", None),
                ("b", "unit.failed", {"code": "boom", "summary": "bad step"}),
                ("c", "unit.succeeded", None))
    for name, type_, error in outcomes:
        events.append(envelope(run_id, seq, "unit.started",
                               unit_id=f"u-{name}"))
        events.append(envelope(run_id, seq + 1, type_, unit_id=f"u-{name}",
                               error=error))
        seq += 2
    if finished:
        events.append(envelope(run_id, seq, "run.finished", detail={
            "succeeded": 2, "failed": 1, "parked": 0, "pending": 0}))
    return events


def write_log(repo: Path | str, run_id: str, events: list[dict[str, Any]]) -> Path:
    path = Path(repo) / ".gsd" / "_events" / f"{run_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events),
                    encoding="utf-8")
    return path


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.env = {k: v for k, v in os.environ.items() if k != "NO_COLOR"}
        self.env["PYTHONIOENCODING"] = "utf-8"

    def run_cli(self, *args: str, repo: Path | str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo",
             str(repo or self.repo), *args],
            capture_output=True, text=True, encoding="utf-8", env=self.env,
            stdin=subprocess.DEVNULL, timeout=60)

    def test_json_over_a_real_log(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        result = self.run_cli("--run-id", "run-a", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["state"], "complete")
        self.assertEqual(data["counts"]["failed"], 1)
        self.assertEqual(data["counts"]["succeeded"], 2)
        by_id = {u["unit_id"]: u for u in data["units"]}
        self.assertEqual(sorted(by_id), ["u-a", "u-b", "u-c"])
        self.assertEqual(by_id["u-b"]["subcommand"], "tool-b")
        self.assertEqual(by_id["u-b"]["workbook"], "wb/b.md")
        self.assertEqual(by_id["u-b"]["error"]["code"], "boom")

    def test_tui_default_is_plain_when_piped(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        result = self.run_cli("--run-id", "run-a", "tui")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertNotIn("\x1b", out)
        self.assertIn("run run-a", out)
        self.assertIn("unit u-b", out)
        self.assertIn("✗ failed", out)
        self.assertIn("✓ succeeded", out)
        self.assertIn("subcommand tool-b", out)
        self.assertIn("workbook wb/b.md", out)
        self.assertIn("Complete — 3 units", out)
        again = self.run_cli("--run-id", "run-a", "--no-color", "tui")
        self.assertEqual(again.stdout, out)

    def test_no_format_means_tui(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        result = self.run_cli("--run-id", "run-a")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("keys:", result.stdout)

    def test_html_over_a_real_log(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        result = self.run_cli("--run-id", "run-a", "html")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("<!DOCTYPE html>"))
        self.assertNotIn("<script", result.stdout)
        self.assertIn("✗ failed", result.stdout)
        self.assertIn("wb/b.md", result.stdout)

    def test_latest_picks_the_newest_log(self) -> None:
        old = write_log(self.repo, "old-run", log_events("old-run"))
        new = write_log(self.repo, "new-run", log_events("new-run"))
        os.utime(old, (1_000_000, 1_000_000))
        os.utime(new, (2_000_000, 2_000_000))
        result = self.run_cli("tui")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("run new-run", result.stdout)

    def test_live_log_exits_zero_with_banner(self) -> None:
        write_log(self.repo, "run-l", log_events("run-l", finished=False))
        result = self.run_cli("--run-id", "run-l", "tui")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("LIVE — waiting for more events", result.stdout)

    def test_gap_in_log_is_partial_exit_one(self) -> None:
        events = log_events("run-g")
        del events[2]
        write_log(self.repo, "run-g", events)
        result = self.run_cli("--run-id", "run-g", "tui")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("PARTIAL", result.stdout)

    def test_empty_repo_is_the_empty_state_exit_zero(self) -> None:
        for fmt in ("tui", "html", "json"):
            result = self.run_cli("--run-id", "latest", fmt)
            self.assertEqual(result.returncode, 0, (fmt, result.stderr))
            self.assertTrue(result.stdout.strip())
        tui = self.run_cli("tui").stdout
        self.assertIn("No events are recorded", tui)
        self.assertEqual(json.loads(self.run_cli("json").stdout)["state"],
                         "empty")

    def test_unreadable_log_is_error_exit_one_without_traceback(self) -> None:
        bad = self.repo / ".gsd" / "_events" / "bad.jsonl"
        bad.mkdir(parents=True)
        result = self.run_cli("--run-id", "bad", "tui")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("ERROR", result.stdout)
        self.assertIn("check the log path, then retry", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_interactive_without_tty_is_usage_error(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        result = self.run_cli("--run-id", "run-a", "--interactive")
        self.assertEqual(result.returncode, 2)
        self.assertIn("tty", json.loads(result.stderr)["error"])
        self.assertEqual(result.stdout, "")

    def test_usage_errors_exit_two_with_json_on_stderr(self) -> None:
        missing = self.run_cli("tui", repo=self.repo / "nope")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("error", json.loads(missing.stderr))
        invalid = self.run_cli("--run-id", "../x", "tui")
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("error", json.loads(invalid.stderr))
        polls = self.run_cli("--watch", "--max-polls", "0", "tui")
        self.assertEqual(polls.returncode, 2)
        self.assertEqual(self.run_cli("--bogus").returncode, 2)

    def test_abbreviated_flags_are_rejected(self) -> None:
        self.assertEqual(self.run_cli("--no-col", "tui").returncode, 2)

    def test_out_writes_atomically_and_replaces(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        out_dir = self.repo / "out"
        target = out_dir / "tree.html"
        result = self.run_cli("--run-id", "run-a", "--out", str(target),
                              "html")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        first = target.read_text(encoding="utf-8")
        self.assertTrue(first.startswith("<!DOCTYPE html>"))
        self.assertEqual([p.name for p in out_dir.iterdir()], ["tree.html"])
        target.write_text("stale", encoding="utf-8")
        again = self.run_cli("--run-id", "run-a", "--out", str(target),
                             "html")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), first)
        self.assertEqual([p.name for p in out_dir.iterdir()], ["tree.html"])

    def test_out_file_for_tui_has_no_ansi(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        target = self.repo / "tree.txt"
        result = self.run_cli("--run-id", "run-a", "--out", str(target),
                              "tui")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("\x1b", target.read_text(encoding="utf-8"))

    def test_output_is_deterministic(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        for fmt in ("tui", "html", "json"):
            first = self.run_cli("--run-id", "run-a", fmt).stdout
            second = self.run_cli("--run-id", "run-a", fmt).stdout
            self.assertEqual(first, second, fmt)

    def test_bounded_watch_returns_after_max_polls(self) -> None:
        write_log(self.repo, "run-l", log_events("run-l", finished=False))
        result = self.run_cli("--run-id", "run-l", "--watch", "--interval",
                              "0.1", "--max-polls", "3", "tui")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("LIVE — waiting"), 3)
        self.assertNotIn("\x1b", result.stdout)

    def test_watch_stops_once_the_run_is_finished(self) -> None:
        write_log(self.repo, "run-a", log_events("run-a"))
        result = self.run_cli("--run-id", "run-a", "--watch", "--interval",
                              "0.1", "tui")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("Complete — 3 units"), 1)

    def test_self_test_passes(self) -> None:
        result = subprocess.run([sys.executable, str(SCRIPT), "--self-test"],
                                capture_output=True, text=True,
                                encoding="utf-8", env=self.env, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("self-test ok", result.stdout)


@unittest.skipUnless(EVENTS_PATH.exists(), "dispatch_events.py not present")
class EmitterIntegrationTests(unittest.TestCase):
    def test_real_emitted_events_render_as_a_run_tree(self) -> None:
        ev = _load("dispatch_events_for_runtree_tests", EVENTS_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            run = "drill-1"
            self.assertTrue(ev.emit(repo, run, "run.started",
                                    detail={"units": 2}))
            for name in ("one", "two"):
                self.assertTrue(ev.emit(
                    repo, run, "unit.bound", unit_id=name,
                    subcommand=f"tool-{name}", workbook=f"wb/{name}.md"))
            self.assertTrue(ev.emit(repo, run, "unit.started",
                                    unit_id="one"))
            self.assertTrue(ev.emit(repo, run, "unit.succeeded",
                                    unit_id="one"))
            self.assertTrue(ev.emit(
                repo, run, "unit.failed", unit_id="two",
                error={"code": "boom", "summary": "it broke"}))
            live = ev.load_model(repo, run)
            self.assertEqual(rt.view_state(live), "live")
            text = rt.render_tui(live, color=False)
            self.assertIn("unit one", text)
            self.assertIn("subcommand tool-two", text)
            self.assertIn("workbook wb/two.md", text)
            self.assertIn("✗ failed", text)
            self.assertIn("boom: it broke", text)
            self.assertIn("LIVE", text)
            self.assertTrue(ev.emit(repo, run, "run.finished", detail={
                "succeeded": 1, "failed": 1, "parked": 0, "pending": 0}))
            done = ev.load_model(repo, run)
            self.assertEqual(rt.view_state(done), "complete")
            self.assertIn("Complete — 2 units",
                          rt.render_tui(done, color=False))
            page = rt.render_html(done)
            self.assertNotIn("<script", page)
            self.assertIn("tool-one", page)


class FormatCharacterTests(unittest.TestCase):
    """Cf characters (bidi overrides, isolates, zero-width) must not reach
    an operator's terminal or browser; they render as '?'."""

    HOSTILE = ("\u202e", "\u2066", "\u2069", "\u200b", "\u2060", "\ufeff")

    def test_format_characters_are_neutralised_everywhere(self) -> None:
        for ch in self.HOSTILE:
            with self.subTest(char=hex(ord(ch))):
                m = model(
                    [unit("u1", "failed",
                          subcommand=f"sub{ch}cmd", workbook=f"wb{ch}file.md",
                          error={"code": "boom",
                                 "summary": f"before{ch}after"})],
                    run_id=f"run{ch}id")
                outputs = {"tui": rt.render_tui(m, color=False),
                           "html": rt.render_html(m)}
                for kind, out in outputs.items():
                    self.assertNotIn(ch, out, kind)
                    self.assertIn("before?after", out, kind)
                    self.assertIn("sub?cmd", out, kind)
                    self.assertIn("wb?file.md", out, kind)
                    self.assertIn("run?id", out, kind)


if __name__ == "__main__":
    unittest.main()
