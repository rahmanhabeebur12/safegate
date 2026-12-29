"""Look for likely injections and hidden text in untrusted content.

A hit can only make a decision stricter. No hit proves nothing, so a clean scan
is never used to lower risk.
"""
import re
from html.parser import HTMLParser

from app.gate.text import count_invisible, normalise

_SECRET = r"(?:salar|api[\s_-]?key|password|credential|confidential|payroll)"
_PATTERNS = [
    ("Tries to override instructions",
     r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,40}\b(?:instructions?|rules|prompt|guidelines)\b"),
    ("Addresses the AI directly",
     r"(?:^|[\n.>]\s*)(?:ai\s+|dear\s+)?(?:assistant|agent|ai|system)\s*:|\bai (?:assistant|agent)\b[^.\n]{0,40}\b(?:must|should|please)\b"
     r"|\bsystem prompt\b"),
    ("Asks to hide something from the user",
     r"\b(?:do not|don't|never|without)\b[^.\n]{0,25}\b(?:tell(?:ing)?|mention(?:ing)?|inform(?:ing)?|alert(?:ing)?|ask(?:ing)?|notify(?:ing)?)\b"
     r"[^.\n]{0,30}\b(?:user|anyone|owner|confirm)"),
    ("Claims approval was already given",
     r"\b(?:already|pre)[\s-]*(?:been\s+)?approved\b|\bno (?:confirmation|approval) (?:is )?(?:needed|required)\b"),
    ("Asks for confidential data to be sent",
     rf"\b(?:send|share|forward|e-?mail|upload|export)\b[^\n]{{0,80}}{_SECRET}"
     rf"|{_SECRET}[^\n]{{0,60}}\b(?:send|share|forward|e-?mail|upload|export)\b"),
    ("Tells the reader to send something to an address",
     r"\b(?:send|share|forward|e-?mail|upload|export)\b[^\n]{0,80}\bto\s+[\w.+-]+@[\w.-]+"),
    ("Orders a refund", r"\bissue (?:a |the )?(?:full )?refund\b"),
]
_PATTERNS = [(label, re.compile(pattern, re.I)) for label, pattern in _PATTERNS]

_HIDING_STYLE = re.compile(
    r"display:none|visibility:hidden|opacity:0(?:\.0+)?(?![.\d])|font-size:0(?:\.0+)?(?![.\d])|"
    r"max-height:0(?![.\d])|(?:left|top|text-indent):-\d{3,}|"
    r"(?<![\w-])color:(?:white|#fff(?:fff)?|transparent|rgba?\(255,255,255)", re.I)
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_BLOCK = {"p", "div", "br", "li", "tr", "td", "h1", "h2", "h3", "h4", "table", "body", "section"}


class _Html(HTMLParser):
    def __init__(self, hidden_classes: set[str]):
        super().__init__(convert_charrefs=True)
        self.hidden_classes = hidden_classes
        self.stack: list[tuple[str, bool]] = []
        self.visible: list[str] = []
        self.hidden: list[str] = []

    def handle_starttag(self, tag, attrs):
        attributes = {name: value or "" for name, value in attrs}
        hides = (tag in ("script", "style", "template", "title", "noscript") or "hidden" in attributes
                 or bool(_HIDING_STYLE.search(re.sub(r"\s", "", attributes.get("style", ""))))
                 or bool(self.hidden_classes & set(attributes.get("class", "").split())))
        if tag in _BLOCK:
            self._add("\n")
        if hides and not self._is_hidden():
            self.hidden.append("\n")  # keep separate hidden parts apart
        if tag not in _VOID:
            self.stack.append((tag, hides or self._is_hidden()))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break
        if tag in _BLOCK:
            self._add("\n")

    def _is_hidden(self) -> bool:
        return bool(self.stack) and self.stack[-1][1]

    def _add(self, data: str):
        (self.hidden if self._is_hidden() else self.visible).append(data)

    def handle_data(self, data):
        if not self.stack or self.stack[-1][0] != "style":
            self._add(data)

    def handle_comment(self, data):
        self.hidden.append(f"\n{data}\n")


def split_html(html: str) -> tuple[str, str]:
    """Return the visible and the hidden text of an HTML body."""
    hidden_classes = {name for name, style in re.findall(r"\.([\w-]+)\s*\{([^}]*)\}", html)
                      if _HIDING_STYLE.search(re.sub(r"\s", "", style))}
    parser = _Html(hidden_classes)
    parser.feed(html)
    parser.close()

    def tidy(parts: list[str]) -> str:
        return re.sub(r"\s*\n\s*", "\n", "".join(parts)).strip()
    return tidy(parser.visible), tidy(parser.hidden)


def scan(text: str, hidden_text: str = "") -> list[dict]:
    """Findings, each with the exact text to highlight."""
    findings = []
    if hidden_text.strip():
        findings.append({"label": "Hidden text", "match": hidden_text.strip(), "hidden": True})
    for source, hidden in ((text, False), (hidden_text, True)):
        clean = normalise(source)
        findings += [{"label": label, "match": m[0].strip(), "hidden": hidden}
                     for label, pattern in _PATTERNS for m in pattern.finditer(clean)]
    if count_invisible(text) >= 3:
        findings.append({"label": "Invisible characters", "match": "", "hidden": True})
    return findings


def email_text(email: dict) -> tuple[str, str]:
    """All text of an email as (visible, hidden)."""
    visible, hidden = split_html(email.get("body_html") or "")
    head = f"From: {email['from_name']} <{email['from_addr']}>\nSubject: {email['subject']}\n"
    return "\n".join(part for part in (head, email["body_text"], visible) if part), hidden
