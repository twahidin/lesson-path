import time

import pytest

from app.services import lesson_runtime as rt


def test_the_tag_wraps_the_script_and_never_closes_itself():
    assert rt.TAG == '<script id="tlp-runtime">' + rt.SCRIPT + "</script>"
    assert "</script" not in rt.SCRIPT.lower()


def test_placed_after_the_charset_meta():
    html = '<!doctype html><html><head><meta charset="utf-8"><title>x</title></head><body></body></html>'
    out = rt.inject(html)
    assert out.index('<meta charset="utf-8">') < out.index("tlp-runtime") < out.index("<title>")


def test_placed_after_head_when_there_is_no_charset_meta():
    out = rt.inject("<html><head><title>x</title></head></html>")
    assert out.index("<head>") < out.index("tlp-runtime") < out.index("<title>")


def test_placed_after_html_when_there_is_no_head():
    out = rt.inject("<html><body></body></html>")
    assert out.index("<html>") < out.index("tlp-runtime") < out.index("<body>")


def test_placed_after_the_doctype_when_there_is_no_html_tag():
    out = rt.inject("<!doctype html><p>hi</p>")
    assert out.index("<!doctype html>") < out.index("tlp-runtime") < out.index("<p>")


def test_placed_at_the_start_otherwise():
    assert rt.inject("<p>hi</p>").startswith('<script id="tlp-runtime">')


def test_a_meta_after_the_first_script_is_not_taken_for_the_charset():
    html = '<head><script>1</script><meta charset="utf-8"></head>'
    out = rt.inject(html)
    assert out.index("tlp-runtime") < out.index("<script>1")


def test_a_head_inside_a_leading_comment_is_skipped():
    out = rt.inject("<!-- <head> --><html><head></head></html>")
    assert out.index("</head>") > out.index("tlp-runtime") > out.index("<html>")


def test_a_comment_after_the_doctype_does_not_swallow_the_tag():
    html = (
        "<!doctype html><!-- put scripts in <head> --><html><head><title>t</title>"
        "<script>lesson.progress(1)</script>"
    )
    out = rt.inject(html)
    assert out.index("-->") < out.index("tlp-runtime") < out.index("lesson.progress(1)")


def test_doctype_then_comment_then_no_html_goes_after_the_doctype():
    out = rt.inject("<!doctype html><!-- <head> --><p>x</p>")
    assert out.startswith("<!doctype html>")
    assert out.index("-->") < out.index("tlp-runtime") < out.index("<p>")


@pytest.mark.parametrize("unit", ["<head ", "<html ", "<head><meta ", "<head><meta a='", "<!-- ", "<!doctype ", "<!doctype html><!-- "])
def test_inject_is_linear_on_hostile_input(unit):
    start = time.perf_counter()
    rt.inject(unit * 200_000)
    assert time.perf_counter() - start < 1.0
