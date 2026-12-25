#!/usr/bin/env python3
"""O(n) blinding sanitizer for live benchmark transcripts."""

from __future__ import annotations

import re

_FAST_TRIGGER_RE = re.compile(r"(?i)skill_activated|tokens_used|total_tokens|skills[/\\]")
_KV_KEYWORD_RE = re.compile(r"(?i)(?<!\w)(?:SKILL_ACTIVATED|TOKENS_USED)(?!\w)")
_JSON_KEY_RE = re.compile(r'(?i)"(?:skill_activated|total_tokens|tokens_used)"')
_JSON_SCALAR_RE = re.compile(r"(?i)(?:true|false|null|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?![A-Za-z0-9_])")
_SKILLS_PREFIX_RE = re.compile(r"(?i)(?<![A-Za-z0-9_-])skills[/\\]")
_SKILL_MD_RIGHT_RE = re.compile(r"(?i)[A-Za-z0-9._-]+[/\\]SKILL\.md(?![A-Za-z0-9_-]|\.[A-Za-z0-9])")
_NUM_QTY = (
    r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:[km](?![A-Za-z0-9_])|[ \t]+(?:thousand|million|billion)(?![A-Za-z0-9_]))?"
)
_APPROX_PREFIX = r"(?:~|≈|approx\.?[ \t]*|approximately[ \t]+|around[ \t]+|about[ \t]+)?"
_TOKEN_LABEL = r"(?:input|output|prompt|completion|cached|reasoning|total)(?:[ \t]*[:=][ \t]*|[ \t]+)"
_LABELED_SEP = r"(?:[ \t]*[,/;+&|][ \t]*|[ \t]+(?:and[ \t]+)?)"
_LABELED_PART = rf"{_TOKEN_LABEL}{_NUM_QTY}(?:[ \t]*tokens?)?"
_LABELED_LIST = rf"{_LABELED_PART}(?:{_LABELED_SEP}{_LABELED_PART})*"
_TOKENS_NUM_EXPR = (
    rf"{_APPROX_PREFIX}(?P<low>{_NUM_QTY})"
    rf"(?:[-–—](?P<high>{_NUM_QTY}))?"
    r"(?P<unit>[ \t]*tokens?)?(?![A-Za-z0-9_])"
)
_SPACED_RANGE_RE = re.compile(
    rf"(?i)[ \t]*[-–—][ \t]*(?P<high>{_NUM_QTY})(?P<unit>[ \t]*tokens?)?(?![A-Za-z0-9_])"
)
_SPACED_RANGE_TERM_RE = re.compile(
    r"(?i)(?:$|[ \t]*(?:$|\r|\n|\.(?:$|[ \t])|[,;:|(\)\]}`\"'*]|[-–—](?:$|[ \t])|[`\"'*]{0,4}(?:SKILL_ACTIVATED|TOKENS_USED)(?!\w)))"
)
_QTY_SCALES = (
    ("billion", 1e9),
    ("million", 1e6),
    ("thousand", 1e3),
    ("k", 1e3),
    ("m", 1e6),
)
_TOKENS_VAL_RE = re.compile(
    rf"(?i)(?:{_LABELED_LIST}(?![A-Za-z0-9_])|{_TOKENS_NUM_EXPR}"
    r"|(?:unknown|n/a|na|none|null|unavailable)(?![A-Za-z0-9_/]))"
)
_CONTINUATION_SEP_RE = re.compile(
    r"(?i)(?:[ \t]*,[ \t]*(?:and|or|&)[ \t]+|[ \t]*(?:,|;|\+|&|\||/)[ \t]*|[ \t]+(?:and|or)[ \t]+)"
)
_WRAPPED_LIST_SEP_RE = re.compile(
    r"(?i)(?:[ \t]*,[ \t]*(?:and|or|&)[ \t]+|[ \t]*(?:,|;|\+|&|/)[ \t]*|[ \t]+(?:and|or)[ \t]+)"
)
_LEADING_SEP_RE = re.compile(r"^[.,;:|/–—-]+[ \t]+")
_COLON_SEP_RE = re.compile(r"^[ \t]*[,;|/–—-][ \t]+")
_MD_PREFIX_RE = re.compile(r"(?:>|#+|[-*•]|\d+[.)])[ \t]*")

_WRAPPER_TOKENS = ("**", "``", "*", "`", '"', "'")
_EMPTY_PAIRS = ('""', "''", "``")
_EMPTY_PAIR_FOLLOW = frozenset(" \t,;|.)]}!?")
_CONTAINER_PAIRS = {"[": "]", "(": ")", "{": "}"}
_SINGLE_CHAR_QUOTES = frozenset({'`', '"', "'"})
_BOUNDARY_DELIMS = frozenset(")]}|;")
_STATUS_SCALARS = frozenset({"true", "false", "none", "null", "yes", "no", "0", "1"})
_CONTAINER_VALUE_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._/\\,@&+|; \t-`\"'*"
)
_BARE_VALUE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._/\\@-")
_PATH_PREFIX_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._~:/\\-")
_SHELL_CHARS = frozenset("{}[]()\"'`*,.;:- \t")
_MAX_SCAN_WINDOW = 512


def _split_lines_exact(text: str) -> list[tuple[str, str]]:
    """Split strictly on LF, preserving CRLF vs LF vs missing trailing EOL."""
    out: list[tuple[str, str]] = []
    pos = 0
    length = len(text)
    while pos < length:
        nl = text.find("\n", pos)
        if nl == -1:
            out.append((text[pos:], ""))
            break
        if nl > pos and text[nl - 1] == "\r":
            out.append((text[pos : nl - 1], "\r\n"))
        else:
            out.append((text[pos:nl], "\n"))
        pos = nl + 1
    return out


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _skip_hspaces(line: str, pos: int) -> int:
    length = len(line)
    while pos < length and line[pos] in " \t":
        pos += 1
    return pos


def _scan_json_string(line: str, pos: int) -> int:
    """Scan a double-quoted string from opening quote; return end index or -1."""
    limit = len(line)
    cursor = pos + 1
    while cursor < limit:
        ch = line[cursor]
        if ch == "\\":
            cursor += 2
            continue
        if ch == '"':
            return cursor + 1
        cursor += 1
    return -1


def _scan_balanced_json(line: str, pos: int) -> int:
    """Scan a balanced JSON [...] or {...} container respecting quoted strings."""
    limit = len(line)
    expected: list[str] = []
    cursor = pos
    while cursor < limit:
        ch = line[cursor]
        if ch == '"':
            nxt = _scan_json_string(line, cursor)
            if nxt == -1:
                return -1
            cursor = nxt
            continue
        if ch == "[":
            expected.append("]")
        elif ch == "{":
            expected.append("}")
        elif ch in "]}":
            if not expected or expected[-1] != ch:
                return -1
            expected.pop()
            if not expected:
                return cursor + 1
        cursor += 1
    return -1


def _scan_left_wrappers(line: str, pos: int, min_left: int) -> list[tuple[int, str]]:
    """Collect adjacent left wrappers outermost-first, bounded by min_left."""
    inner_first: list[tuple[int, str]] = []
    cursor = pos
    while cursor > min_left:
        matched = False
        for tok in _WRAPPER_TOKENS:
            tlen = len(tok)
            if cursor - tlen >= min_left and line[cursor - tlen : cursor] == tok:
                cursor -= tlen
                inner_first.append((cursor, tok))
                matched = True
                break
        if not matched:
            break
    inner_first.reverse()
    return inner_first


def _pop_closing_wrappers(
    line: str,
    pos: int,
    stack: list[tuple[int, str]],
    popped_start: int,
) -> tuple[int, int]:
    while stack and line.startswith(stack[-1][1], pos):
        w_start, tok = stack.pop()
        pos += len(tok)
        popped_start = w_start
    return pos, popped_start


def _peel_wrappers(line: str, pos: int, max_depth: int = 4) -> tuple[int, list[str]]:
    wraps: list[str] = []
    cursor = pos
    for _ in range(max_depth):
        matched = False
        for tok in _WRAPPER_TOKENS:
            if line.startswith(tok, cursor):
                if wraps and tok in _SINGLE_CHAR_QUOTES and wraps[-1] == tok:
                    return cursor, wraps
                wraps.append(tok)
                cursor += len(tok)
                matched = True
                break
        if not matched:
            break
    return cursor, wraps


def _scan_balanced_container(line: str, pos: int) -> int:
    """Scan a balanced [...], {...}, or (...) container respecting double-quoted strings."""
    limit = len(line)
    expected: list[str] = []
    cursor = pos
    while cursor < limit:
        ch = line[cursor]
        if ch == '"':
            nxt = _scan_json_string(line, cursor)
            if nxt == -1:
                return -1
            cursor = nxt
            continue
        if ch in _CONTAINER_PAIRS:
            expected.append(_CONTAINER_PAIRS[ch])
        elif ch in "]})":
            if not expected or expected[-1] != ch:
                return -1
            expected.pop()
            if not expected:
                return cursor + 1
        cursor += 1
    return -1


def _is_fallback_boundary(line: str, pos: int, cursor: int, stop_tok: str | None) -> bool:
    limit = len(line)
    if stop_tok is not None and line.startswith(stop_tok, cursor):
        return True
    ch = line[cursor]
    if ch in _BOUNDARY_DELIMS:
        return True
    if ch == ",":
        in_digits = cursor > pos and line[cursor - 1].isdigit() and cursor + 1 < limit and line[cursor + 1].isdigit()
        return not in_digits
    if ch in "-–—" and cursor > pos and line[cursor - 1] in " \t":
        return cursor + 1 >= limit or line[cursor + 1] in " \t"
    return ch in ".!?" and (cursor + 1 >= limit or line[cursor + 1] in " \t\r\n")


def _scan_sentence_boundary(
    line: str,
    pos: int,
    stop_tok: str | None,
    unclosed_delims: set[str],
) -> int:
    limit = len(line)
    if pos < limit and line[pos] in _CONTAINER_PAIRS and line[pos] not in unclosed_delims:
        end = _scan_balanced_container(line, pos)
        if end != -1:
            return end
        unclosed_delims.add(line[pos])
    open_stack: list[str] = []
    first_boundary: int | None = None
    cursor = pos
    while cursor < limit:
        ch = line[cursor]
        if ch in _CONTAINER_PAIRS and ch not in unclosed_delims:
            open_stack.append(ch)
        elif ch in "]})":
            if open_stack and _CONTAINER_PAIRS[open_stack[-1]] == ch:
                open_stack.pop()
            elif not open_stack:
                return cursor
            elif first_boundary is None:
                first_boundary = cursor
        elif _is_fallback_boundary(line, pos, cursor, stop_tok):
            if not open_stack:
                return cursor
            if first_boundary is None:
                first_boundary = cursor
        cursor += 1
    if open_stack:
        unclosed_delims.update(open_stack)
        return first_boundary if first_boundary is not None else limit
    return limit


def _parse_value_item(line: str, pos: int) -> tuple[int, str, bool] | None:
    """Parse empty pair, container, nested-wrapped, or bare skill marker value."""
    limit = len(line)
    if pos >= limit:
        return None
    if line[pos : pos + 2] in _EMPTY_PAIRS and (
        pos + 2 >= limit or line[pos + 2] in _EMPTY_PAIR_FOLLOW
    ):
        return pos + 2, "", True
    if line[pos] in _CONTAINER_PAIRS:
        close_ch = _CONTAINER_PAIRS[line[pos]]
        close = line.find(close_ch, pos + 1, min(limit, pos + _MAX_SCAN_WINDOW))
        if close == -1:
            return None
        inner = line[pos + 1 : close]
        if inner and any(ch not in _CONTAINER_VALUE_CHARS for ch in inner):
            return None
        return close + 1, inner, True
    inner_pos, wraps = _peel_wrappers(line, pos)
    if wraps:
        close_tok = "".join(reversed(wraps))
        close = line.find(close_tok, inner_pos, min(limit, inner_pos + _MAX_SCAN_WINDOW))
        if close == -1:
            return None
        inner = line[inner_pos:close]
        if inner and any(ch not in _CONTAINER_VALUE_CHARS for ch in inner):
            return None
        return close + len(close_tok), inner, True
    end = pos
    while end < limit and line[end] in _BARE_VALUE_CHARS:
        end += 1
    while end > pos and line[end - 1] == ".":
        end -= 1
    if end == pos:
        return None
    return end, line[pos:end], False


def _is_known_skill_token(value: str, known_lower: frozenset[str]) -> bool:
    stripped = value.strip()
    low = stripped.lower()
    if low in _STATUS_SCALARS:
        return False
    return low in known_lower or bool(_SKILLS_PREFIX_RE.match(stripped))


def _try_consume_wrapped_skill_list(
    line: str,
    pos: int,
    stop_tok: str,
    known_lower: frozenset[str],
) -> int | None:
    """Consume unknown wrapped list items ONLY if the list fills up to stop_tok."""
    cursor = pos
    while True:
        sep = _WRAPPED_LIST_SEP_RE.match(line, cursor)
        if not sep:
            break
        cand = _parse_value_item(line, sep.end())
        if cand is None:
            return None
        next_pos, val, _wrapped = cand
        stripped = val.strip()
        low = stripped.lower()
        if not stripped or any(ch in " \t" for ch in stripped):
            return None
        if low in _STATUS_SCALARS and low not in known_lower:
            return None
        cursor = next_pos
        if line.startswith(stop_tok, cursor):
            return cursor
    return None


def _parse_qty_value(raw: str) -> float:
    val = raw.strip().lower().replace(",", "")
    scale = 1.0
    for suffix, mult in _QTY_SCALES:
        if val.endswith(suffix):
            val = val[: -len(suffix)].strip()
            scale = mult
            break
    return float(val) * scale


def _scan_tokens_used(
    line: str,
    pos: int,
    stop_tok: str | None,
    unclosed_delims: set[str],
) -> int:
    if pos >= len(line) or (stop_tok is not None and line.startswith(stop_tok, pos)):
        return pos
    if line[pos] == "{" and "{" not in unclosed_delims:
        end = _scan_balanced_json(line, pos)
        if end != -1:
            return end
        unclosed_delims.add("{")
    inner_pos, wraps = _peel_wrappers(line, pos)
    match = _TOKENS_VAL_RE.match(line, inner_pos)
    if not match:
        return _scan_sentence_boundary(line, pos, stop_tok, unclosed_delims)
    end = match.end()
    if match.group("low") is not None and match.group("high") is None and not match.group("unit"):
        rm = _SPACED_RANGE_RE.match(line, end)
        if rm is not None:
            low_val = _parse_qty_value(match.group("low"))
            high_val = _parse_qty_value(rm.group("high"))
            if high_val >= low_val and (
                bool(rm.group("unit")) or _SPACED_RANGE_TERM_RE.match(line, rm.end()) is not None
            ):
                end = rm.end()
    if wraps:
        close_tok = "".join(reversed(wraps))
        if not line.startswith(close_tok, end):
            return _scan_sentence_boundary(line, pos, stop_tok, unclosed_delims)
        end += len(close_tok)
    return end


def _scan_skill_activated(
    line: str,
    pos: int,
    stack: list[tuple[int, str]],
    popped_start: int,
    known_lower: frozenset[str],
    unclosed_delims: set[str],
) -> tuple[int, int]:
    stop_tok = stack[-1][1] if stack else None
    if pos >= len(line) or (stop_tok is not None and line.startswith(stop_tok, pos)):
        return _pop_closing_wrappers(line, pos, stack, popped_start)
    first = _parse_value_item(line, pos)
    if first is None:
        end = _scan_sentence_boundary(line, pos, stop_tok, unclosed_delims)
        return _pop_closing_wrappers(line, end, stack, popped_start)
    pos, _val, _wrapped = first
    if stack and line.startswith(stack[-1][1], pos):
        return _pop_closing_wrappers(line, pos, stack, popped_start)
    while True:
        sep = _CONTINUATION_SEP_RE.match(line, pos)
        if not sep:
            break
        cand_pos = sep.end()
        if stack and line.startswith(stack[-1][1], cand_pos):
            break
        cand = _parse_value_item(line, cand_pos)
        if cand is None:
            break
        next_pos, cand_val, _cand_wrapped = cand
        if _is_known_skill_token(cand_val, known_lower):
            pos = next_pos
            if stack and line.startswith(stack[-1][1], pos):
                break
            continue
        if stop_tok is not None:
            wrapped_end = _try_consume_wrapped_skill_list(line, pos, stop_tok, known_lower)
            if wrapped_end is not None:
                pos = wrapped_end
        break
    return _pop_closing_wrappers(line, pos, stack, popped_start)


def _find_json_spans(line: str) -> tuple[list[tuple[int, int]], str | None]:
    spans: list[tuple[int, int]] = []
    opened_mode: str | None = None
    unclosed_bracket = False
    unclosed_brace = False
    cursor = 0
    while True:
        match = _JSON_KEY_RE.search(line, cursor)
        if match is None:
            break
        key_start = match.start()
        key_low = match.group(0).lower()
        p = _skip_hspaces(line, match.end())
        if p >= len(line) or line[p] != ":":
            cursor = match.end()
            continue
        p = _skip_hspaces(line, p + 1)
        if p >= len(line):
            cursor = match.end()
            continue
        end = _parse_json_value_end(line, p, key_low, unclosed_bracket, unclosed_brace)
        if end in (-2, -5):
            spans.append((key_start, len(line)))
            opened_mode = "array" if end == -2 else "object"
            break
        if end == -3:
            unclosed_bracket = True
            cursor = p + 1
            continue
        if end == -4:
            unclosed_brace = True
            cursor = p + 1
            continue
        if end == -1:
            cursor = match.end()
            continue
        trail = _skip_hspaces(line, end)
        if trail < len(line) and line[trail] == ",":
            end = _skip_hspaces(line, trail + 1)
        spans.append((key_start, end))
        cursor = end
    return spans, opened_mode


def _parse_json_value_end(
    line: str,
    pos: int,
    key_low: str,
    unclosed_bracket: bool,
    unclosed_brace: bool,
) -> int:
    ch = line[pos]
    if ch == '"':
        return _scan_json_string(line, pos)
    if ch == "[":
        if key_low == '"skill_activated"' and _skip_hspaces(line, pos + 1) >= len(line):
            return -2
        if unclosed_bracket:
            return -3
        end = _scan_balanced_json(line, pos)
        return -3 if end == -1 else end
    if ch == "{":
        if key_low in ('"tokens_used"', '"total_tokens"') and _skip_hspaces(line, pos + 1) >= len(line):
            return -5
        if unclosed_brace:
            return -4
        end = _scan_balanced_json(line, pos)
        return -4 if end == -1 else end
    scalar = _JSON_SCALAR_RE.match(line, pos)
    return scalar.end() if scalar is not None else -1


def _find_kv_spans(
    line: str,
    known_lower: frozenset[str],
    excluded_spans: list[tuple[int, int]],
) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    unclosed_delims: set[str] = set()
    cursor = 0
    min_left = 0
    ex_idx = 0
    while True:
        match = _KV_KEYWORD_RE.search(line, cursor)
        if match is None:
            break
        while ex_idx < len(excluded_spans) and excluded_spans[ex_idx][1] <= match.start():
            ex_idx += 1
        if ex_idx < len(excluded_spans) and excluded_spans[ex_idx][0] <= match.start() < excluded_spans[ex_idx][1]:
            end_ex = excluded_spans[ex_idx][1]
            min_left = max(min_left, end_ex)
            cursor = end_ex
            continue
        kw = match.group(0).upper()
        stack = _scan_left_wrappers(line, match.start(), min_left)
        pos, popped_start = _pop_closing_wrappers(line, match.end(), stack, match.start())
        pos = _skip_hspaces(line, pos)
        if pos >= len(line) or line[pos] != ":":
            cursor = match.end()
            continue
        pos += 1
        pos, popped_start = _pop_closing_wrappers(line, pos, stack, popped_start)
        val_pos = _skip_hspaces(line, pos)
        if kw == "TOKENS_USED":
            end_pos = _scan_tokens_used(line, val_pos, stack[-1][1] if stack else None, unclosed_delims)
            pos, popped_start = _pop_closing_wrappers(line, end_pos, stack, popped_start)
        else:
            pos, popped_start = _scan_skill_activated(
                line, val_pos, stack, popped_start, known_lower, unclosed_delims
            )
        start, end = popped_start, pos
        if start > min_left and end < len(line) and line[start - 1] == "(" and line[end] == ")":
            start -= 1
            end += 1
        spans.append((start, end))
        min_left = end
        cursor = max(end, match.end())
    return spans


def _compile_target_patterns(installed_targets: list[str]) -> list[re.Pattern[str]]:
    names = sorted({t for t in installed_targets if t}, key=len, reverse=True)
    return [
        re.compile(rf"(?i){re.escape(name)}(?:[/\\][A-Za-z0-9._/\\-]*|(?![A-Za-z0-9_-]|\.[A-Za-z0-9]))")
        for name in names
    ]


def _expand_balanced_wrappers(line: str, start: int, end: int, min_left: int) -> tuple[int, int]:
    while True:
        expanded = False
        for tok in _WRAPPER_TOKENS:
            tlen = len(tok)
            if start - tlen >= min_left and end + tlen <= len(line):
                if line[start - tlen : start] == tok and line[end : end + tlen] == tok:
                    start -= tlen
                    end += tlen
                    expanded = True
                    break
        if not expanded and start > min_left and end < len(line):
            if line[start - 1] == "(" and line[end] == ")":
                start -= 1
                end += 1
                expanded = True
        if not expanded:
            break
    return start, end


def _find_path_spans(line: str, target_patterns: list[re.Pattern[str]]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    cursor = 0
    min_left = 0
    while True:
        match = _SKILLS_PREFIX_RE.search(line, cursor)
        if match is None:
            break
        right_start = match.end()
        right_match = _SKILL_MD_RIGHT_RE.match(line, right_start)
        if right_match is None:
            for pat in target_patterns:
                right_match = pat.match(line, right_start)
                if right_match is not None:
                    break
        if right_match is None:
            cursor = right_start
            continue
        start = match.start()
        end = right_match.end()
        while end > right_start and line[end - 1] == ".":
            end -= 1
        if start > min_left and line[start - 1] in "/\\":
            while start > min_left and line[start - 1] in _PATH_PREFIX_CHARS:
                start -= 1
        start, end = _expand_balanced_wrappers(line, start, end, min_left)
        spans.append((start, end))
        min_left = end
        cursor = max(end, right_start)
    return spans


def _is_standalone_punct(right: str) -> bool:
    if not right:
        return False
    if right[0] in ",;":
        return True
    return right[0] == "." and (len(right) == 1 or right[1] in " \t)\"]'")


def _clean_junction(left: str, right: str, *, is_start: bool, is_eol: bool) -> tuple[str, str]:
    if left.rstrip(" \t").endswith("{") and right.lstrip(" \t").startswith(","):
        right = right.lstrip(" \t")[1:].lstrip(" \t")
    if right.lstrip(" \t").startswith("}") and left.rstrip(" \t").endswith(","):
        left = left.rstrip(" \t")[:-1].rstrip(" \t")
    if is_start and (left.strip(" \t") == "" or left.strip(" \t") in _WRAPPER_TOKENS):
        right = right.lstrip(" \t")
        lead = _LEADING_SEP_RE.match(right)
        if lead is not None:
            right = right[lead.end() :]
        return left, right
    if left.rstrip(" \t").endswith(":"):
        sep = _COLON_SEP_RE.match(right)
        if sep is not None:
            return left.rstrip(" \t") + " ", right[sep.end() :]
    if _is_standalone_punct(right):
        left = left.rstrip(" \t")
    if left and right and left[-1] in " \t" and right[0] in " \t":
        right = right.lstrip(" \t")
    if is_eol and not right and left.strip(" \t"):
        left = left.rstrip(" \t")
    return left, right


def _stitch_without_spans(original: str, merged: list[tuple[int, int]]) -> str:
    segs: list[str] = [original[: merged[0][0]]]
    for idx in range(len(merged) - 1):
        segs.append(original[merged[idx][1] : merged[idx + 1][0]])
    segs.append(original[merged[-1][1] :])
    for idx in range(len(merged)):
        segs[idx], segs[idx + 1] = _clean_junction(
            segs[idx],
            segs[idx + 1],
            is_start=(idx == 0),
            is_eol=(idx == len(merged) - 1),
        )
    return "".join(segs)


def _consume_json_array_line(line: str) -> tuple[bool, bool, str]:
    """Consume one line of a multi-line JSON string array; return (handled, still_in_array, remainder)."""
    limit = len(line)
    pos = _skip_hspaces(line, 0)
    if pos >= limit:
        return True, True, ""
    while pos < limit:
        ch = line[pos]
        if ch == '"':
            end = _scan_json_string(line, pos)
            if end == -1:
                return False, False, ""
            pos = _skip_hspaces(line, end)
            if pos < limit and line[pos] == ",":
                pos = _skip_hspaces(line, pos + 1)
            continue
        if ch == "]":
            pos = _skip_hspaces(line, pos + 1)
            if pos < limit and line[pos] == ",":
                pos = _skip_hspaces(line, pos + 1)
            return True, False, line[pos:] if pos < limit else ""
        return False, False, ""
    return True, True, ""


def _consume_json_object_line(line: str, depth: int) -> tuple[bool, int, str]:
    """Consume one line of a multi-line JSON object; return (handled, new_depth, remainder)."""
    limit = len(line)
    pos = _skip_hspaces(line, 0)
    if pos >= limit:
        return True, depth, ""
    while pos < limit:
        if line[pos] == "}":
            depth -= 1
            pos = _skip_hspaces(line, pos + 1)
            if pos < limit and line[pos] == ",":
                pos = _skip_hspaces(line, pos + 1)
            if depth <= 0:
                return True, 0, line[pos:] if pos < limit else ""
            continue
        if line[pos] != '"':
            return False, 0, ""
        key_end = _scan_json_string(line, pos)
        if key_end == -1:
            return False, 0, ""
        pos = _skip_hspaces(line, key_end)
        if pos >= limit or line[pos] != ":":
            return False, 0, ""
        pos = _skip_hspaces(line, pos + 1)
        if pos >= limit:
            return False, 0, ""
        if line[pos] == "{" and _skip_hspaces(line, pos + 1) >= limit:
            return True, depth + 1, ""
        val_end = _parse_json_value_end(line, pos, "", False, False)
        if val_end < 0:
            return False, 0, ""
        pos = _skip_hspaces(line, val_end)
        if pos < limit and line[pos] == ",":
            pos = _skip_hspaces(line, pos + 1)
    return True, depth, ""


def _is_empty_shell(body: str) -> bool:
    pos = _skip_hspaces(body, 0)
    limit = len(body)
    while pos < limit:
        match = _MD_PREFIX_RE.match(body, pos)
        if match is None or match.end() == pos:
            break
        pos = _skip_hspaces(body, match.end())
    return pos >= limit or all(body[i] in _SHELL_CHARS for i in range(pos, limit))


def sanitize_blind_transcript(raw_stdout: str, installed_targets: list[str]) -> str:
    """Strip skill/token markers and skill paths in O(n) without altering clean lines."""
    known_lower = frozenset(t.lower() for t in installed_targets if t)
    target_patterns = _compile_target_patterns(installed_targets)
    out_parts: list[str] = []
    json_mode: str | None = None
    json_depth = 0
    for original, eol in _split_lines_exact(raw_stdout):
        if json_mode is not None:
            if json_mode == "array":
                handled, still_open, remainder = _consume_json_array_line(original)
                json_mode = "array" if still_open else None
            else:
                handled, json_depth, remainder = _consume_json_object_line(original, json_depth)
                json_mode = "object" if json_depth > 0 else None
            if handled:
                if not remainder:
                    continue
                original = remainder
        if not _FAST_TRIGGER_RE.search(original):
            out_parts.append(original + eol)
            continue
        json_spans, opened_mode = _find_json_spans(original)
        merged_json = _merge_spans(json_spans)
        kv_spans = _find_kv_spans(original, known_lower, merged_json)
        path_spans = _find_path_spans(original, target_patterns)
        merged = _merge_spans(merged_json + kv_spans + path_spans)
        if opened_mode is not None:
            json_mode = opened_mode
            json_depth = 1 if opened_mode == "object" else 0
        if not merged:
            out_parts.append(original + eol)
            continue
        stitched = _stitch_without_spans(original, merged)
        if _is_empty_shell(stitched):
            continue
        out_parts.append(stitched + eol)
    return "".join(out_parts)
