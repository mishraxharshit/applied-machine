"""Redact secrets and obvious personal data from traces before they reach a dataset.

This is pattern-based. It catches things with a recognizable shape: API keys and
tokens, emails, phone and card numbers, some government IDs. It does NOT detect
names, addresses, or personal details written in ordinary sentences, and it does
not look at IP addresses. Review the output before you train.

Matched values are never printed or logged: reports contain counts only.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace
from typing import Any

from .schema import Step, Trace

SECRET = "[SECRET]"
SECRET_KEY = re.compile(r"(?i)(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|authorization|cookie|private[_-]?key)")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def _card(m: re.Match) -> str | None:
    digits = re.sub(r"\D", "", m.group(0))
    return "[CARD]" if 13 <= len(digits) <= 19 and _luhn_ok(digits) else None


def _url_creds(m: re.Match) -> str:
    return m.group(1) + SECRET + "@"


def _bearer(m: re.Match) -> str:
    return m.group(1) + SECRET


def _key_value(m: re.Match) -> str | None:
    if m.group(3).startswith(SECRET):
        return None  # already redacted
    return m.group(1) + m.group(2) + SECRET


# Order matters: secrets first, so key-shaped strings are never mistaken for phone numbers.
_RULES: list[tuple[str, re.Pattern, Any]] = [
    ("secret", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), SECRET),
    ("secret", re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), _url_creds),
    ("secret", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), SECRET),
    ("secret", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), SECRET),
    ("secret", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b"), SECRET),
    ("secret", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b"), SECRET),
    ("secret", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), SECRET),
    ("secret", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), SECRET),
    ("secret", re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}\b"), SECRET),
    ("secret", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), SECRET),
    ("secret", re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}"), _bearer),
    ("secret", re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)\b(\s*[\"']?\s*[:=]\s*[\"']?)([^\s\"',;]{4,})"), _key_value),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),
    ("card", re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])"), _card),
    ("id_number", re.compile(r"(?<!\d)[2-9]\d{3} \d{4} \d{4}(?!\d)"), "[ID_NUMBER]"),  # Aadhaar-style, spaced
    ("id_number", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[ID_NUMBER]"),  # PAN-style
    ("id_number", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[ID_NUMBER]"),  # US SSN-style
    ("phone", re.compile(r"(?<![\w+])\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}(?!\d)"), "[PHONE]"),
    ("phone", re.compile(r"(?<![\d.])[6-9]\d{9}(?!\d)"), "[PHONE]"),  # Indian mobile, no prefix
    ("phone", re.compile(r"(?<!\d)\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)"), "[PHONE]"),  # US style
]


class Scrubber:
    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.traces_changed = 0

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def text(self, s: str) -> str:
        for category, rx, repl in _RULES:
            def sub(m: re.Match, category=category, repl=repl) -> str:
                out = repl(m) if callable(repl) else repl
                if out is None:
                    return m.group(0)
                self.counts[category] += 1
                return out
            s = rx.sub(sub, s)
        return s

    def value(self, v: Any, key: Any = None) -> Any:
        if isinstance(v, str):
            if key is not None and SECRET_KEY.search(str(key)):
                if v and v != SECRET:
                    self.counts["secret"] += 1
                return SECRET if v else v
            return self.text(v)
        if isinstance(v, dict):
            return {k: self.value(x, k) for k, x in v.items()}
        if isinstance(v, list):
            return [self.value(x) for x in v]
        return v

    def trace(self, t: Trace) -> Trace:
        before = self.total
        steps = [
            Step(
                name=s.name,
                args=self.value(s.args),
                result=self.text(s.result) if s.result else s.result,
                error=self.text(s.error) if s.error else s.error,
            )
            for s in t.steps
        ]
        out = replace(
            t,
            input=self.text(t.input),
            output=self.text(t.output),
            error=self.text(t.error) if t.error else t.error,
            steps=steps,
        )
        if self.total > before:
            self.traces_changed += 1
        return out
