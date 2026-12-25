#!/usr/bin/env python3
"""Logic-consistency and break-even checks for what-if v2.3 outputs.

Zero external dependencies (Python 3.10+ stdlib only).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

OP_MAP = {
    ">=": "ge", "≥": "ge", "at least": "ge", "no less than": "ge", "ge": "ge",
    ">": "gt", "above": "gt", "over": "gt", "exceed": "gt", "exceeds": "gt",
    "more than": "gt", "greater than": "gt", "gt": "gt",
    "<=": "le", "≤": "le", "at most": "le", "no more than": "le", "up to": "le", "le": "le",
    "<": "lt", "under": "lt", "below": "lt", "less than": "lt", "fewer than": "lt",
    "fall below": "lt", "falls below": "lt", "drop below": "lt", "drops below": "lt", "lt": "lt",
    "==": "eq", "=": "eq", "equal": "eq", "equals": "eq", "equal to": "eq", "eq": "eq",
    "!=": "ne", "<>": "ne", "ne": "ne",
}

UNIT_ALIASES = {
    "%": "%", "pct": "%", "percent": "%", "percentage": "%",
    "x": "x", "×": "x", "mult": "x", "multiple": "x",
    "s": "s", "sec": "s", "secs": "s", "second": "s", "seconds": "s",
    "min": "min", "mins": "min", "minute": "min", "minutes": "min",
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "d": "d", "day": "d", "days": "d",
    "w": "w", "wk": "w", "week": "w", "weeks": "w",
    "mo": "mo", "month": "mo", "months": "mo",
    "$": "$", "usd": "$", "dollar": "$", "dollars": "$",
    "k": "k", "m": "m",
}

STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "by", "with", "from", "into",
    "if", "when", "then", "than", "and", "or", "is", "are", "be", "stays", "stay", "remains",
    "pass", "passes", "signal", "kill", "rule", "stop", "drop", "abort", "pivot", "switch",
    "flip", "back", "immediately", "plan", "this", "that", "it", "they", "our", "we", "you",
    "per", "total", "all", "any", "as", "many", "least", "most", "more", "less", "fewer",
    "under", "below", "above", "over", "exceed", "exceeds", "falls", "drops", "equal", "equals",
    "true", "false", "must", "should", "will", "not", "no", "run", "runs", "test", "days",
    "day", "after", "within", "across", "consecutive", "first", "next", "currently",
    "vs", "up", "so", "do",
}

META_NUMERIC_KEYS = (
    "unit_cost_old", "unit_cost_new", "old_rate", "new_rate",
    "fee_old", "fee_new", "price_old", "price_new", "break_even",
)
NON_PRICING_RATE_MODIFIERS = frozenset({
    "conversion", "churn", "error", "bounce", "click", "through", "retention", "open",
    "reply", "close", "win", "fill", "hit", "miss", "success", "fail", "failure",
    "response", "completion", "dropoff", "cancel", "cancellation", "attrition", "defect",
    "reject", "rejection", "unsubscribe", "accept", "acceptance", "approval", "growth",
    "run", "sampling", "refresh", "frame", "bit", "utilization", "adoption", "activation",
    "renewal", "referral", "show", "answer", "connect", "contact", "booking", "engagement",
    "resolution", "rework", "return", "refund", "chargeback", "spam", "complaint",
    "incident", "outage", "retry", "timeout", "scrap", "yield", "pass", "kill", "tax",
    "interest", "burn", "hash", "flow",
})
PRICING_CONTEXT_RE = re.compile(
    r"(?i)\b(?:fee|price|pricing|commission|take[- ]?rate|retainer|billing|hourly|"
    r"day\s+rate|billable|unit\s+cost|margin|charge|charging|subscription|"
    r"revenue|profit|clients?|customers?|agency)\b"
)
VOLUME_METRIC_RE = re.compile(
    r"(?i)\b(?:vol(?:ume)?|rev(?:enue)?|sales?|deals?|clients?|customers?|accounts?|"
    r"orders?|bookings?|sign(?:ed|ings?|ups?)?|units?|leads?|pipeline|lift|"
    r"throughput|transactions?|contracts?|files?|claims?|cases?|break[- ]?even)\b"
)
NON_VOLUME_METRIC_RE = re.compile(
    r"(?i)\b(?:retention|churn|latency|error|defect|bounce|attrition|nps|csat|"
    r"refund|cancel\w*|uptime|downtime|support|ticket\w*|complaint\w*|open|click|rate)\b"
)

KV_RE = re.compile(
    r"([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"
    r"(?:\"([^\"]*)\"|'([^']*)'|((?i:days?|weeks?|wk|months?|mo)\s*[-:]?\s*\d+|[^,;\s)\]}]+))"
)
PARENS_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]")
COMPARATOR_RE = re.compile(
    r"(?i)(?P<op>>=|<=|==|!=|<>|≥|≤|>|<|=|"
    r"\bat\s+least\b|\bno\s+less\s+than\b|\bno\s+more\s+than\b|\bat\s+most\b|\bup\s+to\b|"
    r"\bmore\s+than\b|\bgreater\s+than\b|\bless\s+than\b|\bfewer\s+than\b|"
    r"\bfalls?\s+below\b|\bdrops?\s+below\b|\bequals?\s+to\b|\bequals?\b|"
    r"\babove\b|\bover\b|\bexceeds?\b|\bunder\b|\bbelow\b)"
    r"\s*(?P<dollar>\$)?(?P<val>-?\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(?P<unit>%|x|×|seconds?|secs?|s|minutes?|mins?|min|hours?|hrs?|h|days?|d|"
    r"weeks?|wk|w|months?|mo|pct|percent|k|m)?(?![a-zA-Z])"
)
INCONCLUSIVE_RE = re.compile(
    r"(?i)\b(?:inconclusive|middle\s+band|gray\s+zone|grey\s+zone|extend\s+(?:the\s+)?test|"
    r"between\s+\d+(?:\.\d+)?[a-z%×]*\s+(?:and|to|\.\.)\s*\d+(?:\.\d+)?[a-z%×]*|"
    r"\d+(?:\.\d+)?[a-z%×]*\s*\.\.\s*\d+(?:\.\d+)?[a-z%×]*)"
)
BREAK_EVEN_WORD_RE = re.compile(r"(?i)\bbreak[- ]?even\b")
RATE_DROP_RE = re.compile(
    r"(?i)(?:\b(?:drop|cut|lower|reduc\w*|halv\w*|chang\w*)\b[^.\n]{0,25})?"
    r"\b(?P<noun>fee|price|pricing|commission|take[- ]?rate|retainer|rate)\b[^.\n]{0,40}?"
    r"(?:from\s+)?(?P<da>\$)?(?P<a>\d+(?:\.\d+)?)\s*(?P<ua>%|pct)?\s*"
    r"(?:to|->|→)\s*(?P<db>\$)?(?P<b>\d+(?:\.\d+)?)\s*(?P<ub>%|pct)?"
)
MULT_RE = re.compile(r"(?i)(?P<m>\d+(?:\.\d+)?)\s*[x×](?![a-zA-Z])")
OFFSET_OR_RAMP_RE = re.compile(
    r"(?i)\b(?:ramp|early\s+checkpoint|interim|midpoint|halfway|pilot\s+week|"
    r"week\s*1|first\s+week|first\s+7\s+days|day\s*7|cost\s+offset|margin\s+offset|"
    r"lower\s+unit\s+cost|overhead\s+offset)\b"
)
FENCED_JSON_RE = re.compile(r"```(?:json)?\s*\n(.*?)\n```", re.DOTALL | re.IGNORECASE)
WORD_COMP_ALT = (
    r"at\s+least|no\s+less\s+than|no\s+more\s+than|at\s+most|up\s+to|"
    r"more\s+than|greater\s+than|less\s+than|fewer\s+than|"
    r"falls?\s+below|drops?\s+below|equals?|above|over|exceeds?|under|below"
)
LABEL_CLAUSE_RE = re.compile(
    r"(?i)(?:^|(?<=[\s;|,.*(]))"
    r"(?:\*\*)?"
    r"(?P<label>"
    r"pass_threshold|kill_threshold"
    r"|pass(?:\s+(?:signal|rule|if))?"
    r"|succeeds?\s+if"
    r"|kill(?:\s+(?:rule|signal|if))?"
    r"|stop\s+if|abort\s+if|pivot\s+if"
    r"|drop\s+[^,;|.\n]{1,25}?\s+if"
    r")"
    r"(?:"
    r"\s*:\*\*|\s*\*\*|\s*:"
    r"|(?=\s*(?:>=|<=|==|!=|<>|≥|≤|>|<|=|\{))"
    rf"|(?=\s+(?:{WORD_COMP_ALT})\b)"
    r"|(?<=\bsignal)(?=\s+)"
    r"|(?<=\brule)(?=\s+)"
    r"|(?<=\bif)(?=\s+)"
    r")"
)
CHECKPOINT_PATTERNS = (
    (re.compile(r"(?i)\b(?:(?:at|by|on|after|checkpoint)\s+)?(?:days?|d)\s*[-:]?\s*(\d+)\b"), "d"),
    (re.compile(r"(?i)\b(?:(?:at|by|on|after|checkpoint)\s+)?(?:weeks?|wk|w)\s*[-:]?\s*(\d+)\b"), "w"),
    (re.compile(r"(?i)\b(?:(?:at|by|on|after|checkpoint)\s+)?(?:months?|mo)\s*[-:]?\s*(\d+)\b"), "mo"),
    (re.compile(r"(?i)\b(?:at|by|on|after|checkpoint)\s+(\d+)\s*[- ]?(?:days?|d)\b"), "d"),
    (re.compile(r"(?i)\b(?:at|by|on|after|checkpoint)\s+(\d+)\s*[- ]?(?:weeks?|wk|w)\b"), "w"),
    (re.compile(r"(?i)\b(?:at|by|on|after|checkpoint)\s+(\d+)\s*[- ]?(?:months?|mo)\b"), "mo"),
    (re.compile(r"(?i)\b(\d+)d\b"), "d"),
    (re.compile(r"(?i)\b(\d+)w\b"), "w"),
    (re.compile(r"(?i)\b(\d+)mo\b"), "mo"),
)
STRUCT_JSON_HINT_RE = re.compile(
    r'(?i)^\s*\{.*"(?:pass_threshold|kill_threshold|unit_cost_old|unit_cost_new|old_rate|new_rate|fee_old|fee_new|price_old|price_new|break_even)"'
)


@dataclass(frozen=True)
class Threshold:
    kind: str
    metric: str
    op: str
    value: float
    unit: str
    checkpoint: str = ""
    raw: str = ""
    structured: bool = False
    stems: frozenset[str] = frozenset()


def _norm_unit(raw: str | None, dollar: bool = False) -> str:
    if dollar and not raw:
        return "$"
    if not raw:
        return ""
    key = raw.strip().lower()
    return UNIT_ALIASES.get(key, key)


def _norm_op(raw: str | None) -> str | None:
    if not raw:
        return None
    key = re.sub(r"\s+", " ", raw.strip().lower())
    return OP_MAP.get(key)


def _norm_metric(raw: str) -> str:
    cleaned = re.sub(r"[_-]+", " ", raw.lower())
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _norm_checkpoint(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"\s+", " ", raw.strip().lower())
    text = re.sub(r"\b(?:days?|d)\s*[-:]?\s*(\d+)\b", r"\1d", text)
    text = re.sub(r"\b(?:weeks?|wk|w)\s*[-:]?\s*(\d+)\b", r"\1w", text)
    text = re.sub(r"\b(?:months?|mo)\s*[-:]?\s*(\d+)\b", r"\1mo", text)
    text = re.sub(r"(\d+)\s*[- ]?(?:days?|d)\b", r"\1d", text)
    text = re.sub(r"(\d+)\s*[- ]?(?:weeks?|wk|w)\b", r"\1w", text)
    text = re.sub(r"(\d+)\s*[- ]?(?:months?|mo)\b", r"\1mo", text)
    return text.replace(" ", "")


def _extract_checkpoint(text: str) -> tuple[str, str]:
    cp = ""
    cleaned = text
    for rx, suffix in CHECKPOINT_PATTERNS:
        m = rx.search(cleaned)
        if m:
            if not cp:
                cp = f"{m.group(1)}{suffix}"
            cleaned = cleaned[: m.start()] + " " + cleaned[m.end() :]
    return cp, cleaned


def _stem(word: str) -> str:
    w = word.lower()
    for suffix in ("tion", "ment", "ness", "ing", "ies", "es", "ed", "s"):
        if len(w) > len(suffix) + 3 and w.endswith(suffix):
            return w[: -len(suffix)]
    return w


def _metric_stems(text: str) -> frozenset[str]:
    tokens = re.findall(r"[a-z0-9]{2,}", text.lower().replace("_", " ").replace("-", " "))
    return frozenset(_stem(t) for t in tokens if not t.isdigit() and t not in STOPWORDS)


def _to_intervals(op: str, val: float) -> list[tuple[float, bool, float, bool]]:
    inf = math.inf
    if op == "ge":
        return [(val, True, inf, False)]
    if op == "gt":
        return [(val, False, inf, False)]
    if op == "le":
        return [(-inf, False, val, True)]
    if op == "lt":
        return [(-inf, False, val, False)]
    if op == "eq":
        return [(val, True, val, True)]
    if op == "ne":
        return [(-inf, False, val, False), (val, False, inf, False)]
    return []


def _pair_intersects(
    a: tuple[float, bool, float, bool], b: tuple[float, bool, float, bool]
) -> bool:
    if a[0] > b[0]:
        lo, lo_inc = a[0], a[1]
    elif b[0] > a[0]:
        lo, lo_inc = b[0], b[1]
    else:
        lo, lo_inc = a[0], (a[1] and b[1])
    if a[2] < b[2]:
        hi, hi_inc = a[2], a[3]
    elif b[2] < a[2]:
        hi, hi_inc = b[2], b[3]
    else:
        hi, hi_inc = a[2], (a[3] and b[3])
    return lo < hi or (lo == hi and lo_inc and hi_inc)


def intervals_intersect(op_a: str, val_a: float, op_b: str, val_b: float) -> bool:
    return any(
        _pair_intersects(ia, ib)
        for ia in _to_intervals(op_a, val_a)
        for ib in _to_intervals(op_b, val_b)
    )


def intervals_have_gap(op_a: str, val_a: float, op_b: str, val_b: float) -> bool:
    if intervals_intersect(op_a, val_a, op_b, val_b):
        return False
    if op_a == "ne" or op_b == "ne":
        return False
    ia = _to_intervals(op_a, val_a)[0]
    ib = _to_intervals(op_b, val_b)[0]
    left, right = (ia, ib) if ia[2] <= ib[0] else (ib, ia)
    if left[2] < right[0]:
        return True
    return left[2] == right[0] and not (left[3] or right[1])


def _parse_finite_number(raw: Any) -> float | None:
    if isinstance(raw, bool):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def _ingest_meta(
    obj: dict[str, Any], meta: dict[str, Any], errors: list[str] | None = None
) -> None:
    if obj.get("inconclusive") or obj.get("inconclusive_action"):
        meta["has_inconclusive"] = True
    for key in META_NUMERIC_KEYS:
        if key not in obj or obj[key] is None:
            continue
        val = _parse_finite_number(obj[key])
        if val is None:
            if errors is not None:
                errors.append(f"Malformed structured threshold metadata '{key}': {obj[key]!r}")
            continue
        meta[key] = val


def _threshold_from_dict(
    kind: str, data: dict[str, Any], raw: str, errors: list[str] | None = None
) -> Threshold | None:
    if not isinstance(data, dict):
        if errors is not None:
            errors.append(f"Malformed structured {kind} threshold: expected object ({raw})")
        return None
    if "value" not in data or "metric" not in data:
        if errors is not None:
            errors.append(f"Malformed structured {kind} threshold: missing metric or value ({raw})")
        return None
    op = _norm_op(str(data.get("op", "")))
    if op is None:
        if errors is not None:
            errors.append(f"Malformed structured {kind} threshold: invalid operator {data.get('op')!r}")
        return None
    val = _parse_finite_number(data["value"])
    if val is None:
        if errors is not None:
            errors.append(f"Malformed structured {kind} threshold: invalid numeric value {data.get('value')!r}")
        return None
    metric = _norm_metric(str(data["metric"]))
    if not metric:
        if errors is not None:
            errors.append(f"Malformed structured {kind} threshold: empty metric ({raw})")
        return None
    unit = _norm_unit(str(data.get("unit", "")))
    checkpoint = _norm_checkpoint(str(data.get("checkpoint", "")))
    return Threshold(
        kind=kind, metric=metric, op=op, value=val, unit=unit,
        checkpoint=checkpoint, raw=raw, structured=True, stems=_metric_stems(metric),
    )


def _ingest_structured_obj(
    obj: dict[str, Any],
    thresholds: list[Threshold],
    meta: dict[str, Any],
    raw: str,
    errors: list[str] | None = None,
) -> None:
    _ingest_meta(obj, meta, errors)
    for field, kind in (("pass_threshold", "pass"), ("kill_threshold", "kill")):
        if field not in obj or obj[field] is None:
            continue
        item = obj[field]
        if isinstance(item, dict):
            items: list[Any] = [item]
        elif isinstance(item, list):
            items = item
        else:
            if errors is not None:
                errors.append(f"Malformed structured '{field}': expected object or list")
            continue
        for entry in items:
            if not isinstance(entry, dict):
                if errors is not None:
                    errors.append(f"Malformed structured '{field}' entry: expected object")
                continue
            _ingest_meta(entry, meta, errors)
            t = _threshold_from_dict(kind, entry, raw, errors)
            if t is not None:
                thresholds.append(t)


def _find_json_obj_end(text: str, start: int) -> int | None:
    depth = 0
    in_str = False
    escape = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return idx + 1
    return None


def _iter_labeled_clauses(line: str) -> list[tuple[str, str, int, int]]:
    matches = list(LABEL_CLAUSE_RE.finditer(line))
    out: list[tuple[str, str, int, int]] = []
    pos = 0
    while pos < len(matches):
        m = matches[pos]
        lbl = m.group("label").lower()
        body_start = m.end()
        ws_end = body_start
        while ws_end < len(line) and line[ws_end] in " \t:":
            ws_end += 1
        json_end = _find_json_obj_end(line, ws_end) if ws_end < len(line) and line[ws_end] == "{" else None
        if json_end is not None:
            next_pos = pos + 1
            while next_pos < len(matches) and matches[next_pos].start() < json_end:
                next_pos += 1
            out.append((lbl, line[ws_end:json_end], m.start(), json_end))
            pos = next_pos
            continue
        end = matches[pos + 1].start() if pos + 1 < len(matches) else len(line)
        out.append((lbl, line[body_start:end], m.start(), end))
        pos += 1
    return out


def _parse_structured_segment(
    lbl: str,
    raw_seg: str,
    thresholds: list[Threshold],
    meta: dict[str, Any],
    errors: list[str],
) -> bool:
    seg = raw_seg.lstrip(" \t:").rstrip(" \t;|,.")
    kind = "pass" if lbl.startswith(("pass", "succeed")) else "kill"
    if seg.startswith("{"):
        try:
            obj = json.loads(seg)
        except json.JSONDecodeError as exc:
            errors.append(f"Malformed labeled JSON {kind} threshold: {exc.msg}")
            return True
        if not isinstance(obj, dict):
            errors.append(f"Malformed labeled JSON {kind} threshold: expected JSON object")
            return True
        _ingest_meta(obj, meta, errors)
        t = _threshold_from_dict(kind, obj, seg[:120], errors)
        if t is not None:
            thresholds.append(t)
        return True
    pairs = {
        m.group(1).lower(): (m.group(2) or m.group(3) or m.group(4) or "")
        for m in KV_RE.finditer(seg)
    }
    if {"metric", "op", "value"}.intersection(pairs) or lbl in ("pass_threshold", "kill_threshold"):
        _ingest_meta(pairs, meta, errors)
        t = _threshold_from_dict(kind, pairs, seg[:120], errors)
        if t is not None:
            thresholds.append(t)
        return True
    return False


def _parse_structured_line(
    line: str,
    thresholds: list[Threshold],
    meta: dict[str, Any],
    errors: list[str],
    consumed_spans: list[tuple[int, int]] | None = None,
) -> bool:
    stripped = line.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            if STRUCT_JSON_HINT_RE.match(line):
                errors.append(f"Malformed structured JSON threshold: {exc.msg}")
                return True
            return False
        if isinstance(obj, dict) and any(
            k in obj for k in ("pass_threshold", "kill_threshold", *META_NUMERIC_KEYS)
        ):
            _ingest_structured_obj(obj, thresholds, meta, stripped[:120], errors)
            return True
    clauses = _iter_labeled_clauses(line)
    if not clauses:
        return False
    all_structured = True
    for lbl, raw_seg, start, end in clauses:
        if _parse_structured_segment(lbl, raw_seg, thresholds, meta, errors):
            if consumed_spans is not None:
                consumed_spans.append((start, end))
        else:
            all_structured = False
    return all_structured


def _parse_structured(
    text: str,
    errors: list[str] | None = None,
    consumed_spans: dict[int, list[tuple[int, int]]] | None = None,
) -> tuple[list[Threshold], dict[str, Any], set[int]]:
    errs = errors if errors is not None else []
    thresholds: list[Threshold] = []
    meta: dict[str, Any] = {"has_inconclusive": False}
    consumed_lines: set[int] = set()
    for block in FENCED_JSON_RE.finditer(text):
        try:
            obj = json.loads(block.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and any(
            k in obj for k in ("pass_threshold", "kill_threshold", *META_NUMERIC_KEYS)
        ):
            _ingest_structured_obj(obj, thresholds, meta, block.group(1)[:120], errs)
    for idx, line in enumerate(text.splitlines()):
        spans: list[tuple[int, int]] = []
        if _parse_structured_line(line, thresholds, meta, errs, spans):
            consumed_lines.add(idx)
        elif spans and consumed_spans is not None:
            consumed_spans[idx] = spans
    return thresholds, meta, consumed_lines


def _extract_prose_clauses(
    lines: list[str],
    consumed_lines: set[int],
    consumed_spans: dict[int, list[tuple[int, int]]] | None = None,
) -> tuple[list[tuple[str, str]], bool]:
    clauses: list[tuple[str, str]] = []
    has_inconclusive = False
    for idx, line in enumerate(lines):
        if idx in consumed_lines:
            continue
        if INCONCLUSIVE_RE.search(line):
            has_inconclusive = True
        clean = line.strip()
        if not clean or re.match(r"(?i)^between\b", clean):
            continue
        skipped = consumed_spans.get(idx, ()) if consumed_spans else ()
        for lbl, raw_seg, start, end in _iter_labeled_clauses(line):
            if any(start < s_end and end > s_start for s_start, s_end in skipped):
                continue
            kind = "pass" if lbl.startswith(("pass", "succeed")) else "kill"
            seg = re.split(r"\.(?:\s+|$)", raw_seg.lstrip(" \t:"), maxsplit=1)[0]
            seg = seg.strip(" \t;|,.")
            if seg:
                clauses.append((kind, seg))
    return clauses, has_inconclusive


def _parse_clause_thresholds(kind: str, raw_text: str) -> list[Threshold]:
    no_annot = PARENS_RE.sub(" ", raw_text).replace("`", "")
    parts = re.split(r";|\||,(?!\d)|\band\b|\bor\b", no_annot, flags=re.IGNORECASE)
    found: list[Threshold] = []
    for part in parts:
        part = part.strip()
        if not part or re.search(r"(?i)\bbetween\b", part):
            continue
        m = COMPARATOR_RE.search(part)
        if not m:
            continue
        op = _norm_op(m.group("op"))
        if op is None:
            continue
        try:
            val = float(m.group("val").replace(",", ""))
        except ValueError:
            continue
        unit = _norm_unit(m.group("unit"), dollar=bool(m.group("dollar")))
        lead_raw = part[: m.start()].strip()
        if re.search(r"(?i)\bif\b", lead_raw):
            lead_raw = re.split(r"(?i)\bif\b", lead_raw)[-1].strip()
        trail_raw = part[m.end() :].strip()
        cp_lead, lead_clean = _extract_checkpoint(lead_raw)
        cp_trail, trail_clean = _extract_checkpoint(trail_raw)
        checkpoint = cp_lead or cp_trail
        lead_norm = " ".join(t for t in _norm_metric(lead_clean).split() if t not in STOPWORDS)
        trail_norm = " ".join(t for t in _norm_metric(trail_clean).split() if t not in STOPWORDS)
        stems = _metric_stems(f"{lead_clean} {trail_clean}")
        phrase = lead_norm or trail_norm
        found.append(
            Threshold(
                kind=kind, metric=phrase, op=op, value=val, unit=unit,
                checkpoint=checkpoint, raw=part[:100], structured=False, stems=stems,
            )
        )
    return found


def _check_structured_pairs(
    thresholds: list[Threshold], has_inconclusive: bool, errors: list[str], warnings: list[str]
) -> None:
    passes = [t for t in thresholds if t.kind == "pass"]
    kills = [t for t in thresholds if t.kind == "kill"]
    for p in passes:
        for k in kills:
            if (p.metric, p.unit, p.checkpoint) != (k.metric, k.unit, k.checkpoint):
                continue
            cp = f", checkpoint='{p.checkpoint}'" if p.checkpoint else ""
            if intervals_intersect(p.op, p.value, k.op, k.value):
                errors.append(
                    f"Contradictory Pass/Kill threshold for '{p.metric}' ({p.unit or 'unitless'}{cp}): "
                    f"Pass {p.op} {p.value:g} intersects Kill {k.op} {k.value:g}"
                )
            elif intervals_have_gap(p.op, p.value, k.op, k.value) and not has_inconclusive:
                warnings.append(
                    f"Unhandled inconclusive gap for '{p.metric}' ({p.unit or 'unitless'}{cp}): "
                    f"Pass {p.op} {p.value:g} vs Kill {k.op} {k.value:g}"
                )


def _check_prose_pairs(
    prose_thresholds: list[Threshold], errors: list[str], warnings: list[str]
) -> None:
    passes = [t for t in prose_thresholds if t.kind == "pass"]
    kills = [t for t in prose_thresholds if t.kind == "kill"]
    for p in passes:
        for k in kills:
            if p.unit != k.unit or p.checkpoint != k.checkpoint:
                continue
            if not intervals_intersect(p.op, p.value, k.op, k.value):
                continue
            both_bare = not p.metric and not k.metric and not p.stems and not k.stems
            shared = p.stems & k.stems
            if not both_bare and not shared:
                continue
            same_metric = both_bare or (p.metric and p.metric == k.metric) or (p.stems == k.stems)
            label = p.metric or k.metric or "primary metric"
            unit_lbl = p.unit or "unitless"
            cp_lbl = f", checkpoint='{p.checkpoint}'" if p.checkpoint else ""
            if same_metric:
                errors.append(
                    f"Contradictory Pass/Kill prose threshold for '{label}' ({unit_lbl}{cp_lbl}): "
                    f"Pass {p.op} {p.value:g} overlaps Kill {k.op} {k.value:g}"
                )
            else:
                warnings.append(
                    f"Overlapping Pass/Kill prose thresholds sharing {sorted(shared)} ({unit_lbl}{cp_lbl}): "
                    f"Pass '{p.raw}' vs Kill '{k.raw}'"
                )


def _extract_unit_costs(text: str, meta: dict[str, Any]) -> tuple[float, float]:
    if "unit_cost_old" in meta or "unit_cost_new" in meta:
        return float(meta.get("unit_cost_old", 0.0)), float(meta.get("unit_cost_new", 0.0))
    if re.search(r"(?i)\b(?:zero|no)\s+(?:variable|unit)\s+cost\b", text):
        return 0.0, 0.0
    m_old = re.search(r"(?i)\bunit\s+cost\s*(?:old|before)\s*(?:=|:|of)?\s*\$?(\d+(?:\.\d+)?)\s*%?", text)
    m_new = re.search(r"(?i)\bunit\s+cost\s*(?:new|after)\s*(?:=|:|of)?\s*\$?(\d+(?:\.\d+)?)\s*%?", text)
    if m_old or m_new:
        return (float(m_old.group(1)) if m_old else 0.0, float(m_new.group(1)) if m_new else 0.0)
    m_same = re.search(r"(?i)\b(?:unit|variable)\s+cost(?:s)?\s*(?:=|:|of|is)\s*\$?(\d+(?:\.\d+)?)\s*%?", text)
    if m_same:
        c = float(m_same.group(1))
        return c, c
    return 0.0, 0.0


def _is_pricing_rate_match(text: str, match: re.Match[str]) -> bool:
    noun = re.sub(r"[- ]+", " ", match.group("noun").lower())
    if noun != "rate":
        return True
    before = text[max(0, match.start("noun") - 40) : match.start("noun")]
    prev_words = [w.lower() for w in re.findall(r"[a-z]+", before)][-2:]
    if any(w in NON_PRICING_RATE_MODIFIERS for w in prev_words):
        return False
    if match.group("da") or match.group("db"):
        return True
    sent_start = max(text.rfind(".", 0, match.start()), text.rfind("\n", 0, match.start())) + 1
    end_candidates = [i for i in (text.find(".", match.end()), text.find("\n", match.end())) if i != -1]
    sent_end = min(end_candidates) if end_candidates else len(text)
    return bool(PRICING_CONTEXT_RE.search(text[sent_start:sent_end]))


def _find_pricing_rate_drop(text: str) -> tuple[float, float] | None:
    for m in RATE_DROP_RE.finditer(text):
        if _is_pricing_rate_match(text, m):
            return float(m.group("a")), float(m.group("b"))
    return None


def _is_volume_or_revenue_metric(metric: str) -> bool:
    if not metric:
        return True
    return bool(VOLUME_METRIC_RE.search(metric)) and not bool(NON_VOLUME_METRIC_RE.search(metric))


def _check_break_even(
    text: str,
    the_number: str,
    meta: dict[str, Any],
    all_thresholds: list[Threshold],
    errors: list[str],
    warnings: list[str],
) -> None:
    rate_old = meta.get("old_rate", meta.get("fee_old", meta.get("price_old")))
    rate_new = meta.get("new_rate", meta.get("fee_new", meta.get("price_new")))
    if rate_old is None or rate_new is None:
        drop = _find_pricing_rate_drop(text)
        if not drop:
            return
        rate_old, rate_new = drop
    if not (rate_old > rate_new > 0):
        return

    stated = meta.get("break_even")
    if stated is None:
        if not BREAK_EVEN_WORD_RE.search(text):
            return
        bm = MULT_RE.search(the_number) if BREAK_EVEN_WORD_RE.search(the_number) else None
        if bm is not None:
            stated = float(bm.group("m"))
        else:
            m1 = re.search(r"(?i)break[- ]?even[^.\n]{0,40}?(\d+(?:\.\d+)?)\s*[x×](?![a-zA-Z])", text)
            m2 = re.search(r"(?i)(\d+(?:\.\d+)?)\s*[x×][^.\n]{0,40}?break[- ]?even", text)
            hit = m1 or m2
            stated = float(hit.group(1)) if hit is not None else None
    if stated is None:
        return

    cost_old, cost_new = _extract_unit_costs(text, meta)
    if rate_new <= cost_new:
        errors.append(
            f"Impossible break-even: new rate ({rate_new:g}) is at or below new unit cost ({cost_new:g})"
        )
        return
    expected = (rate_old - cost_old) / (rate_new - cost_new)
    if expected <= 0:
        errors.append(f"Invalid break-even ratio ({expected:.2f}x) for {rate_old:g} -> {rate_new:g}")
        return
    if abs(stated - expected) / expected > 0.05:
        errors.append(
            f"Break-even mismatch: stated {stated:g}x vs expected {expected:.2f}x "
            f"for {rate_old:g} -> {rate_new:g} (cost_old={cost_old:g}, cost_new={cost_new:g}, tol 5%)"
        )

    has_offset_or_ramp = bool(OFFSET_OR_RAMP_RE.search(text))
    for t in all_thresholds:
        if (
            t.kind == "kill"
            and t.unit == "x"
            and t.op in ("lt", "le")
            and t.value < expected - 1e-9
            and _is_volume_or_revenue_metric(t.metric)
        ):
            if has_offset_or_ramp:
                warnings.append(
                    f"Kill rule ({t.value:g}x) is below break-even ({expected:.2f}x); "
                    "verify stated ramp checkpoint or cost/margin offset"
                )
            else:
                errors.append(
                    f"Kill rule ({t.value:g}x) is strictly below break-even ({expected:.2f}x) "
                    "with no stated ramp checkpoint or cost/margin offset"
                )


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def check_logic_consistency(text: str, the_number: str = "") -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    consumed_spans: dict[int, list[tuple[int, int]]] = {}
    structured, meta, consumed_lines = _parse_structured(text, errors, consumed_spans)
    prose_clauses, prose_inconclusive = _extract_prose_clauses(
        text.splitlines(), consumed_lines, consumed_spans
    )
    prose_thresholds = [
        t for kind, clause in prose_clauses for t in _parse_clause_thresholds(kind, clause)
    ]
    has_inconclusive = bool(meta.get("has_inconclusive") or prose_inconclusive)
    _check_structured_pairs(structured, has_inconclusive, errors, warnings)
    _check_prose_pairs(prose_thresholds, errors, warnings)
    _check_break_even(text, the_number, meta, structured + prose_thresholds, errors, warnings)
    return _dedupe(errors), _dedupe(warnings)
