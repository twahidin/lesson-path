"""The `window.lesson` runtime is executed under Node, in a stub of the sandboxed frame.

`node` is optional on a developer machine (the test skips with a reason); the Docker test stage
installs it, so the container's run skips nothing."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from app.services import lesson_runtime

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not on PATH")

_SHIM = r"""
globalThis.window = globalThis;
var __listeners = [];
globalThis.addEventListener = function (t, fn) { if (t === 'message') __listeners.push(fn); };
function __dispatch(data, source) {
  var ev = { data: structuredClone(data), source: source };
  __listeners.slice().forEach(function (fn) { fn(ev); });
}
var __posted = [];
var __warned = [];
console.warn = function () { __warned.push(Array.prototype.slice.call(arguments).join(' ')); };
var __stranger = {};
var __stub = {
  postMessage: function (msg, origin) {
    var copy = structuredClone(msg);
    __posted.push([copy, origin]);
    var a = __answers.length ? __answers.shift() : null;
    if (a === null) return;
    var reply = Object.assign({ tlp: 1, id: copy.id }, a.reply);
    var source = a.source === 'stranger' ? __stranger : __stub;
    setTimeout(function () { __dispatch(reply, source); }, 0);
  }
};
"""

_FINISH = r"""
var __sentinel = {};
function __print(o) { o.posted = __posted; o.warned = __warned; process.stdout.write(JSON.stringify(o)); }
setTimeout(function () {
  Promise.race([__p, Promise.resolve(__sentinel)]).then(
    function (v) { __print(v === __sentinel ? { pending: true } : { resolved: v === undefined ? '(undefined)' : v }); },
    function (e) { __print({ rejected: String(e.message) }); });
}, 20);
"""


def run_js(expr: str, *, parent: bool = True, answers: list[Any] | None = None,
           page: str = "", tmp_path: Path) -> dict[str, Any]:
    harness = (
        "var __answers = " + json.dumps(answers or []) + ";\n" + _SHIM
        + ("globalThis.parent = __stub;\n" if parent else "globalThis.parent = globalThis;\n")
        + lesson_runtime.SCRIPT + "\n"
        + "var __thrown = null;\n"
        + "try { require('vm').runInThisContext(" + json.dumps(page) + "); } catch (e) { __thrown = String(e); }\n"
        + "var __p = Promise.resolve(" + expr + ");\n__p.catch(function () {});\n"
        + _FINISH
    )
    path = tmp_path / "harness.js"
    path.write_text(harness, encoding="utf-8")
    r = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_script_is_valid_javascript(tmp_path):
    path = tmp_path / "r.js"
    path.write_text(lesson_runtime.SCRIPT, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True, timeout=10)
    assert r.returncode == 0, r.stderr


def test_lesson_is_version_one_and_frozen(tmp_path):
    out = run_js(
        "[lesson.version, Object.isFrozen(lesson), Object.keys(lesson).sort()]", tmp_path=tmp_path
    )
    assert out["resolved"] == [
        1, True, ["complete", "event", "load", "progress", "save", "score", "version"]
    ]


def test_a_page_declaring_its_own_lesson_does_not_throw(tmp_path):
    out = run_js("typeof lesson", page="let lesson = 1;", tmp_path=tmp_path)
    assert out["resolved"] == "number"


def test_progress_is_clamped_and_posted_to_any_origin(tmp_path):
    out = run_js("lesson.progress(2)", tmp_path=tmp_path)
    assert out["posted"] == [[{"tlp": 1, "call": "progress", "value": 1}, "*"]]
    out = run_js("lesson.progress(-3)", tmp_path=tmp_path)
    assert out["posted"][0][0]["value"] == 0


def test_a_bad_progress_warns_and_posts_nothing(tmp_path):
    out = run_js("lesson.progress(NaN) || lesson.progress('x')", tmp_path=tmp_path)
    assert out["posted"] == [] and len(out["warned"]) == 2


def test_score_posts_points_and_max(tmp_path):
    out = run_js("lesson.score(3, 5)", tmp_path=tmp_path)
    assert out["posted"][0][0] == {"tlp": 1, "call": "score", "points": 3, "max": 5}


@pytest.mark.parametrize("args", ["3, 0", "6, 5", "-1, 5", "NaN, 5", "1, Infinity", "'a', 5"])
def test_a_bad_score_warns_and_posts_nothing(tmp_path, args):
    out = run_js(f"lesson.score({args})", tmp_path=tmp_path)
    assert out["posted"] == [] and len(out["warned"]) == 1


def test_event_posts_name_and_data(tmp_path):
    out = run_js("lesson.event('hit', {a: 1})", tmp_path=tmp_path)
    assert out["posted"][0][0] == {"tlp": 1, "call": "event", "name": "hit", "data": {"a": 1}}
    out = run_js("lesson.event('hit')", tmp_path=tmp_path)
    assert "data" not in out["posted"][0][0]


def test_event_over_2_kb_warns_and_posts_nothing(tmp_path):
    out = run_js("lesson.event('x', 'a'.repeat(3000))", tmp_path=tmp_path)
    assert out["posted"] == [] and len(out["warned"]) == 1


def test_event_size_is_counted_in_utf8_bytes(tmp_path):
    # 800 three-byte characters are 2400 bytes but only 800 characters
    out = run_js("lesson.event('x', '\\u20ac'.repeat(800))", tmp_path=tmp_path)
    assert out["posted"] == [] and len(out["warned"]) == 1


@pytest.mark.parametrize("name", ["''", "'a'.repeat(65)", "5"])
def test_a_bad_event_name_warns_and_posts_nothing(tmp_path, name):
    out = run_js(f"lesson.event({name})", tmp_path=tmp_path)
    assert out["posted"] == [] and len(out["warned"]) == 1


def test_complete_posts(tmp_path):
    out = run_js("lesson.complete()", tmp_path=tmp_path)
    assert out["posted"][0][0] == {"tlp": 1, "call": "complete"}


def test_save_resolves_when_the_parent_answers(tmp_path):
    out = run_js("lesson.save({n: 1})", answers=[{"reply": {"ok": True}}], tmp_path=tmp_path)
    msg = out["posted"][0][0]
    assert out["resolved"] == "(undefined)"
    assert (msg["call"], msg["state"], msg["tlp"]) == ("save", {"n": 1}, 1)
    assert isinstance(msg["id"], str) and msg["id"]


def test_save_ignores_the_same_answer_from_another_source(tmp_path):
    out = run_js(
        "lesson.save({n: 1})",
        answers=[{"reply": {"ok": True}, "source": "stranger"}],
        tmp_path=tmp_path,
    )
    assert out["pending"] is True


def test_a_reply_without_the_tlp_marker_or_with_an_unknown_id_is_ignored(tmp_path):
    out = run_js("lesson.save(1)", answers=[{"reply": {"ok": True, "tlp": 2}}], tmp_path=tmp_path)
    assert out["pending"] is True
    out = run_js("lesson.save(1)", answers=[{"reply": {"ok": True, "id": "nope"}}], tmp_path=tmp_path)
    assert out["pending"] is True


def test_save_rejects_with_the_parents_error(tmp_path):
    out = run_js(
        "lesson.save(1)", answers=[{"reply": {"ok": False, "error": "too fast"}}], tmp_path=tmp_path
    )
    assert out["rejected"] == "too fast"


def test_a_70_kb_save_rejects_and_posts_nothing(tmp_path):
    out = run_js("lesson.save('a'.repeat(70000))", tmp_path=tmp_path)
    assert out["rejected"] == "save takes JSON up to 64 KB"
    assert out["posted"] == []


def test_a_save_of_something_that_is_not_json_rejects(tmp_path):
    out = run_js("lesson.save(function () {})", tmp_path=tmp_path)
    assert out["rejected"] == "save takes JSON up to 64 KB"


def test_load_resolves_the_parents_value(tmp_path):
    out = run_js(
        "lesson.load()", answers=[{"reply": {"ok": True, "value": {"n": 2}}}], tmp_path=tmp_path
    )
    assert out["resolved"] == {"n": 2}
    assert out["posted"][0][0]["call"] == "load"


def test_load_of_nothing_resolves_null(tmp_path):
    out = run_js("lesson.load()", answers=[{"reply": {"ok": True}}], tmp_path=tmp_path)
    assert out["resolved"] is None


def test_ids_share_a_per_document_nonce_and_differ_by_counter(tmp_path):
    out = run_js("Promise.all([lesson.load(), lesson.load()])", answers=[None, None], tmp_path=tmp_path)
    a, b = out["posted"][0][0]["id"], out["posted"][1][0]["id"]
    assert a != b and a.rsplit("-", 1)[0] == b.rsplit("-", 1)[0] and a.rsplit("-", 1)[0]


def test_with_no_parent_calls_do_nothing(tmp_path):
    out = run_js(
        "Promise.all([lesson.save({a: 1}), lesson.load(), lesson.progress(1), lesson.complete()])",
        parent=False, tmp_path=tmp_path,
    )
    assert out["resolved"] == [None, None, None, None]  # undefined serialises as null
    assert out["posted"] == []


def test_with_no_parent_load_resolves_null_and_save_resolves(tmp_path):
    assert run_js("lesson.load()", parent=False, tmp_path=tmp_path)["resolved"] is None
    assert run_js("lesson.save(1)", parent=False, tmp_path=tmp_path)["resolved"] == "(undefined)"
