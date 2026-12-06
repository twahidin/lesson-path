"""The `window.lesson` runtime an interactive page gets: `progress`, `score`, `event`, `complete`,
`save` and `load`, each a `postMessage` to the parent window (the student page), which validates
every message again, because the page is untrusted. A page in a sandboxed frame has an opaque
origin, so it posts to `'*'` (nothing either way is secret) and accepts a reply only from
`window.parent`.

The script is added on the way out (`inject`, called only by `api/interactives`), never stored.
`tests/test_lesson_runtime_js.py` executes it under Node.
"""

import re
from typing import Final

# A raw string, so no Python escape can collapse a JS one. Never `</script` (it would close its
# own tag).
SCRIPT: Final[str] = r"""(function () {
  'use strict';
  var pending = new Map();
  var counter = 0;
  var MAX_EVENT = 2048;
  var MAX_SAVE = 65536;
  // One per document: the app's frame element outlives the documents shown in it, so an answer
  // meant for a previous document must never match a call from this one.
  var nonce = '';
  try {
    var bytes = new Uint8Array(8);
    window.crypto.getRandomValues(bytes);
    for (var i = 0; i < bytes.length; i++) nonce += bytes[i].toString(36);
  } catch (e) {
    nonce = '';
  }
  if (!nonce) nonce = Math.random().toString(36).slice(2, 12) || 'n';

  function hasParent() {
    return window.parent !== window;
  }

  function warn(text) {
    try {
      console.warn('lesson: ' + text);
    } catch (e) {
      // no console: nothing to say it to
    }
  }

  function byteLength(text) {
    try {
      return new TextEncoder().encode(text).length;
    } catch (e) {
      return unescape(encodeURIComponent(text)).length;
    }
  }

  // The JSON text of `value`, or undefined when it has none (a function, a cycle, undefined).
  function jsonOf(value) {
    try {
      return JSON.stringify(value);
    } catch (e) {
      return undefined;
    }
  }

  function isNumber(n) {
    return typeof n === 'number' && isFinite(n);
  }

  window.addEventListener('message', function (event) {
    if (event.source !== window.parent) return;
    var msg = event.data;
    if (!msg || typeof msg !== 'object' || msg.tlp !== 1 || typeof msg.id !== 'string') return;
    var call = pending.get(msg.id);
    if (!call) return;
    pending.delete(msg.id);
    if (msg.ok === true) call.resolve(msg.value);
    else call.reject(new Error(typeof msg.error === 'string' ? msg.error : 'The lesson refused that'));
  });

  function post(msg) {
    if (!hasParent()) return;
    try {
      window.parent.postMessage(msg, '*');
    } catch (e) {
      warn('could not reach the lesson');
    }
  }

  function ask(msg) {
    return new Promise(function (resolve, reject) {
      counter += 1;
      msg.id = nonce + '-' + counter;
      pending.set(msg.id, { resolve: resolve, reject: reject });
      try {
        window.parent.postMessage(msg, '*');
      } catch (e) {
        pending.delete(msg.id);
        reject(e);
      }
    });
  }

  function progress(f) {
    if (!isNumber(f)) return warn('progress takes a number from 0 to 1');
    post({ tlp: 1, call: 'progress', value: Math.min(1, Math.max(0, f)) });
  }

  function score(points, max) {
    if (!isNumber(points) || !isNumber(max) || max <= 0 || points < 0 || points > max) {
      return warn('score takes points and a max above 0, with points from 0 to max');
    }
    post({ tlp: 1, call: 'score', points: points, max: max });
  }

  function event(name, data) {
    if (typeof name !== 'string' || name.length < 1 || name.length > 64) {
      return warn('an event name is 1 to 64 characters');
    }
    var msg = { tlp: 1, call: 'event', name: name };
    if (data !== undefined) {
      var json = jsonOf(data);
      if (json === undefined || byteLength(json) > MAX_EVENT) {
        return warn('event data is JSON up to 2 KB');
      }
      msg.data = JSON.parse(json);
    }
    post(msg);
  }

  function complete() {
    post({ tlp: 1, call: 'complete' });
  }

  function save(state) {
    var json = jsonOf(state);
    if (json === undefined || byteLength(json) > MAX_SAVE) {
      return Promise.reject(new Error('save takes JSON up to 64 KB'));
    }
    if (!hasParent()) return Promise.resolve();
    return ask({ tlp: 1, call: 'save', state: JSON.parse(json) }).then(function () {
      return undefined;
    });
  }

  function load() {
    if (!hasParent()) return Promise.resolve(null);
    return ask({ tlp: 1, call: 'load' }).then(function (value) {
      return value === undefined ? null : value;
    });
  }

  // Plain assignment: a configurable property, so a page's own `let lesson` or `var lesson` is
  // not a redeclaration error.
  window.lesson = Object.freeze({
    version: 1,
    progress: progress,
    score: score,
    event: event,
    complete: complete,
    save: save,
    load: load
  });
})();"""

TAG: Final[str] = '<script id="tlp-runtime">' + SCRIPT + "</script>"

# The prolog: comments (which may hold any text, `<head>` included) and doctypes, in any order,
# are skipped before any placement search. A tag name never holds `<`, so a search that fails
# ends at the next tag and no pattern rescans the rest of the file from each `<head `.
_PROLOG = re.compile(r"\s*(?:(<!--.*?-->)|(<!doctype[^<>]*>))", re.DOTALL | re.IGNORECASE)
_HEAD = re.compile(r"<head(?:\s[^<>]*)?>", re.IGNORECASE)
# Where the charset-meta search inside the head stops: the head's end, the body, or the first
# script, style or comment (past any of those a `<meta` may be text, or follow a page script).
_HEAD_STOP = re.compile(r"</head\s*>|<body[\s>/]|<script[\s>/]|<style[\s>/]|<!--", re.IGNORECASE)
# A meta tag whose quoted attribute values may hold `>`; group 1 is its attribute list. A name or
# an unquoted value never holds `<`, so a match attempt ends at the next tag (no quadratic scan).
_META = re.compile(r"""<meta((?:\s+[^\s=<>/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'<>]+))?)*)\s*/?>""", re.IGNORECASE)
_ATTR = re.compile(r"""([^\s=<>/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>]+)))?""")
_HTML = re.compile(r"<html(?:\s[^<>]*)?>", re.IGNORECASE)


def _declares_charset(attrs: str) -> bool:
    """True when a meta's attribute list has a `charset` attribute or `http-equiv="content-type"`
    (by attribute name, so `content="a charset converter"` does not count)."""
    for m in _ATTR.finditer(attrs):
        name = m.group(1).lower()
        value = next((v for v in m.group(2, 3, 4) if v is not None), "")
        if name == "charset" or (name == "http-equiv" and value.strip().lower() == "content-type"):
            return True
    return False


def _charset_meta_end(html: str, head_end: int) -> int | None:
    """The end of the first charset meta between `head_end` and the first `</head>`, `<body`,
    `<script`, `<style` or `<!--` after it, or None."""
    stop = _HEAD_STOP.search(html, head_end)
    region_end = stop.start() if stop else len(html)
    for m in _META.finditer(html, head_end, region_end):
        if _declares_charset(m.group(1)):
            return m.end()
    return None




def inject(html: str) -> str:
    """`html` with `TAG` and a newline inserted right after the first `<meta charset...>` or
    `<meta http-equiv="content-type"...>` tag of the head (so the encoding prescan still finds
    it), else after the first `<head>` open tag, else after the first `<html>` open tag, else
    after a leading doctype, else at the very start. The charset meta is looked for only inside
    the first head and before the first `<script`, `<style` or `<!--` in it, so the tag precedes
    every page script and never lands in a comment. Leading comments are skipped first. It never
    looks for a tag already there: the file is stored as uploaded and injected only on the way
    out."""
    tag = TAG + "\n"
    start = 0
    doctype = False
    while m := _PROLOG.match(html, start):
        start = m.end()
        if m.group(2):
            doctype = True
    head = _HEAD.search(html, start)
    if head:
        at = _charset_meta_end(html, head.end())
        at = head.end() if at is None else at
        return html[:at] + tag + html[at:]
    m = _HTML.search(html, start)
    if m:
        return html[: m.end()] + tag + html[m.end() :]
    if doctype:  # after the whole prolog, so never inside a comment
        return html[:start] + tag + html[start:]
    return tag + html
