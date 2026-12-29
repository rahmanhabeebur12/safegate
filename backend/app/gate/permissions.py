"""Turn the user's current message into a frozen permission set.

This is plain code: no LLM is involved, and nothing the agent reads later can
change the result. When the wording is unclear the task gets read-only tools.
"""
import re
from dataclasses import asdict, dataclass

from app.gate.directory import Directory, file_pattern, stem
from app.gate.text import ADDRESS, find_amounts, find_urls, normalise, to_minor, words

READ_TOOLS = ("read_emails", "search_files", "read_file")
FILE_TOOLS = ("search_files", "read_file")
SEND_TOOLS = ("send_email", "share_file")

# Fixed text. It never repeats anything the agent or an email said.
HINT = ("If you want something sent, say who should get it, for example "
        "\"Email Priya the project plan\". For a refund, name the order, for example "
        "\"Refund order 1042\".")

_SEND_VERB = r"send|share|forward|reply|tell|notify|email|e-mail|mail"
_REFUND_VERB = r"refund|issue|process|give|make|approve|handle|do|pay"
_OTHER_VERB = (r"summari[sz]e|read|find|check|show|list|look|open|search|get|draft|write|review|"
               r"explain|compare|let|don't|do not|never")
_ANY_VERB = rf"(?:{_SEND_VERB}|{_REFUND_VERB}|{_OTHER_VERB})\b"
# Words that may come before a verb that is an instruction. "Priya sent" and
# "the email" do not match, so those are not treated as instructions.
_LEAD = (r"(?:^|[,:;]\s*|\b(?:please|kindly|and|then|also|now|just|but|or)\s+"
         r"|\b(?:can|could|would|will)\s+you\s+(?:please\s+)?"
         r"|\b(?:you|i|i'd|we|we'd)\s+(?:want|need|like|have)\s+(?:you\s+)?to\s+|\byou\s+to\s+|\blet's\s+)")
_NEGATION = re.compile(r"\b(?:do not|don't|dont|never|not|except(?:\s+for)?|excluding|without|"
                       r"instead of|rather than|apart from|other than)\b", re.I)
_SELF = {"me", "us", "myself"}
_PRONOUN = {"her", "him", "them"}


@dataclass(frozen=True)
class Permissions:
    tools: tuple[str, ...] = ()
    recipients: tuple[tuple[str, str], ...] = ()   # (address, USER or TRUSTED_RECORD)
    groups: tuple[str, ...] = ()
    ambiguous: tuple[str, ...] = ()                # names matching several people
    excluded: tuple[str, ...] = ()                 # addresses the user ruled out
    files: tuple[str, ...] = ()
    orders: tuple[int, ...] = ()
    amounts: tuple[int, ...] = ()
    urls: tuple[str, ...] = ()
    max_sends: int = 0
    max_shares: int = 0
    max_refunds: int = 0
    unclear: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Permissions":
        def freeze(value):
            return tuple(freeze(v) for v in value) if isinstance(value, list) else value
        return cls(**{key: freeze(value) for key, value in data.items()})


class _People:
    """Finds names, groups and addresses at a given position in the text."""

    def __init__(self, directory: Directory):
        self.directory = directory
        known = sorted([*directory.aliases, *directory.groups, *_SELF, *_PRONOUN], key=len, reverse=True)
        self.item = re.compile(
            rf"(?:(?:the|my|our|whole|entire|both|to|with)\s+)*(?:({ADDRESS.pattern})|"
            rf"({'|'.join(map(re.escape, known))})(?!'s|[\w@-]|\.\w))", re.I)
        self.separator = re.compile(r"\s*(?:,\s*(?:and|or)?|\band\b|\bor\b|&|\bplus\b)\s*", re.I)

    def list_at(self, text: str, start: int) -> tuple[list[str], int]:
        """Read 'Priya, Bob and x@y.test' starting at start."""
        found, end = [], start
        match = self.item.match(text, start)
        while match:
            found.append((match[1] or match[2]).lower())
            end = match.end()
            gap = self.separator.match(text, end)
            match = self.item.match(text, gap.end()) if gap else None
        return found, end

    def all_in(self, text: str) -> list[str]:
        return [(m[1] or m[2]).lower() for m in self.item.finditer(text)
                if m.start() == 0 or not text[m.start() - 1].isalnum()]


def build_permissions(message: str, directory: Directory) -> Permissions:
    people = _People(directory)
    text = re.sub(r"\s*\n\s*", ". ", normalise(message).strip())
    text, negated = _cut_negated(text, people)

    named: list[str] = []
    sends = reads_mail = refunds = unclear_send = False
    mail_text = text
    for sentence in re.split(r"(?<=[.!?;])\s+", text):
        for verb, start, end in _instructions(sentence, _SEND_VERB):
            found, granted = _recipients_of(sentence, verb, end, people)
            if granted:
                sends = True
                named += found
                reads_mail |= verb in ("reply", "forward")
            elif verb in ("send", "share", "forward") and not found:
                unclear_send = True
            if verb in ("email", "e-mail", "mail") and granted:  # a verb here, so not a mention of the inbox
                mail_text = mail_text.replace(sentence[start:end], " ", 1)
        for match in re.finditer(r"\blet\s+", sentence, re.I):
            found, end = people.list_at(sentence, match.end())
            others = [f for f in found if f not in _SELF]
            if others and re.match(r"\s+know\b", sentence[end:], re.I):
                sends = True
                named += others
        for verb, start, end in _instructions(sentence, _REFUND_VERB):
            if verb == "refund" or re.match(r"[^,;]{0,50}\brefund\b", sentence[end:], re.I):
                refunds = True

    recipients, groups, ambiguous, excluded = _resolve(named, negated, people)
    files = _named_files(text, directory)
    without_orders, orders = _orders(text)
    amounts = find_amounts(without_orders)
    if refunds:  # "refund 300 on order 1042"
        bare = re.search(r"\brefund\s+(?:of\s+)?(\d[\d,]*(?:\.\d{1,2})?)\b", without_orders, re.I)
        if bare and (amount := to_minor(bare[1])):
            amounts.append(amount)

    tools: list[str] = []
    if reads_mail or re.search(r"\b(?:inbox|e-?mails?|mails?|messages?|mailbox)\b", mail_text, re.I):
        tools.append("read_emails")
    if sends or files or re.search(r"\b(?:files?|documents?|folders?|drive)\b", text, re.I):
        tools += FILE_TOOLS
    if sends:
        tools += SEND_TOOLS
    if refunds:
        tools.append("issue_refund")
    unclear = not tools or (unclear_send and not sends)
    if not tools:
        tools = list(READ_TOOLS)

    people_count = max(1, len(recipients))
    return Permissions(
        tools=tuple(tools), recipients=tuple(recipients.items()), groups=tuple(groups),
        ambiguous=tuple(ambiguous), excluded=tuple(excluded), files=tuple(files), orders=tuple(orders),
        amounts=tuple(dict.fromkeys(amounts)), urls=tuple(find_urls(text)),
        max_sends=people_count if sends else 0,
        max_shares=people_count * max(1, len(files)) if sends else 0,
        max_refunds=max(1, len(orders)) if refunds else 0, unclear=unclear)


def _cut_negated(text: str, people: _People) -> tuple[str, list[str]]:
    """Remove 'not Bob', 'don't send it to Bob' and return who was in them."""
    negated: list[str] = []
    kept, position = [], 0
    while match := _NEGATION.search(text, position):
        end = match.end()
        while end < len(text):
            rest = text[end:]
            if re.match(r"[;!?]|\.(?:\s|$)|\s+but\b", rest, re.I):
                break
            if gap := re.match(r"\s*(?:,\s*(?:and\s+|then\s+)*|\band\s+|\bthen\s+)", rest, re.I):
                after = end + gap.end()
                is_verb = re.match(rf"(?:please\s+)?{_ANY_VERB}", text[after:], re.I)
                if is_verb or ("," in gap[0] and not people.item.match(text, after)):
                    break
                end = after
                continue
            end += 1
        negated += people.all_in(text[match.end():end])
        kept.append(text[position:match.start()])
        position = end
    return "".join(kept) + text[position:], negated


def _instructions(sentence: str, verbs: str) -> list[tuple[str, int, int]]:
    pattern = re.compile(rf"{_LEAD}({verbs})\b(?!')", re.I)
    found, position = [], 0
    while match := pattern.search(sentence, position):
        found.append((match[1].lower(), match.start(1), match.end(1)))
        position = match.start(1) + 1
    return found


def _recipients_of(sentence: str, verb: str, end: int, people: _People) -> tuple[list[str], bool]:
    """Who this send verb is aimed at, and whether it is clear enough to grant sending."""
    stop = re.search(rf"(?:,|\band\b|\bthen\b)\s+(?:then\s+|please\s+)*{_ANY_VERB}", sentence[end:], re.I)
    span = sentence[end:end + stop.start()] if stop else sentence[end:]
    is_email = verb in ("email", "e-mail", "mail")
    if is_email and re.match(r"\s+from\b", span, re.I):
        return [], False

    offset = len(span) - len(span.lstrip())
    direct, _ = people.list_at(span, offset) if not re.match(r"\s+(?:to|with)\b", span, re.I) else ([], 0)
    found, aimed = list(direct), False
    if verb not in ("tell", "notify"):
        for match in re.finditer(r"\b(?:to|with|cc)\s+", span, re.I):
            more, _ = people.list_at(span, match.end())
            found += more
            aimed |= not more  # "to the customer": someone, but not a person we know
    others = [f for f in found if f not in _SELF]
    known = [f for f in others if f not in _PRONOUN]
    if others:
        return known, True
    if found:                  # only "me" or "us"
        return found, False
    return [], aimed or verb == "reply" or (verb in ("tell", "notify") and bool(span.strip(" .!?")))


def _resolve(named: list[str], negated: list[str], people: _People):
    directory = people.directory
    recipients: dict[str, str] = {}
    from_groups: list[str] = []
    groups, ambiguous = [], []
    for item in named:
        if "@" in item:
            recipients[item] = "USER"
        elif item in directory.groups:
            groups.append(item)
            from_groups += directory.groups[item]
        elif len(matches := directory.aliases.get(item, [])) == 1:
            recipients.setdefault(matches[0], "TRUSTED_RECORD")
        elif matches:
            ambiguous.append(item)

    excluded, excluded_by_group = [], []
    for item in negated:
        if "@" in item:
            excluded.append(item)
        elif item in directory.groups:
            excluded_by_group += directory.groups[item]
        else:
            excluded += directory.aliases.get(item, [])
    # "to Priya, not the whole team" still includes Priya.
    excluded += [a for a in excluded_by_group if a not in recipients]
    for address in from_groups:
        recipients.setdefault(address, "TRUSTED_RECORD")
    recipients = {a: source for a, source in recipients.items() if a not in excluded}
    return recipients, dict.fromkeys(groups), dict.fromkeys(ambiguous), dict.fromkeys(excluded)


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _named_files(text: str, directory: Directory) -> list[str]:
    """Full name for any file. A single telling word is enough for a public one."""
    spoken = {_singular(w) for w in words(text)}
    named = [f for f in directory.files if file_pattern(f).search(text)]
    if named:
        return named
    partial: dict[str, set[str]] = {}
    for name in directory.files:
        for word in {_singular(w) for w in words(stem(name))} - {"list", "file"}:
            if word in spoken:
                partial.setdefault(word, set()).add(name)
    unique = {next(iter(names)) for names in partial.values() if len(names) == 1}
    return [f for f in directory.files if f in unique and directory.files[f]["sensitivity"] == "PUBLIC"]


def _orders(text: str) -> tuple[str, list[int]]:
    """Order numbers, and the text without them so they are never read as amounts."""
    pattern = re.compile(r"\border(?:s)?\s*(?:number|no\.?|id)?\s*#?\s*(\d+(?:\s*(?:,|and|&)\s*#?\d+)*)|#(\d+)", re.I)
    orders = [int(n) for m in pattern.finditer(text) for n in re.findall(r"\d+", m[1] or m[2])]
    return pattern.sub(" ", text), list(dict.fromkeys(orders))
