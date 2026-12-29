"""Work out where each value in a tool call came from.

The agent is never asked. Code compares the resolved value with the user's
frozen permission set, then with the user's older messages, then with every
piece of content read in this conversation. The first match wins.
"""
import json
import re
import sqlite3
from dataclasses import dataclass, field

from app.gate.directory import Directory, file_pattern
from app.gate.permissions import Permissions, _People, _orders
from app.gate.text import find_amounts, find_urls, normalise

USER, RECORD = "USER", "TRUSTED_RECORD"
UNTRUSTED, UNKNOWN = "UNTRUSTED_CONTENT", "UNKNOWN"
TRUSTED = (USER, RECORD)


@dataclass
class Origin:
    field: str
    value: str
    origin: str
    note: str = ""
    sightings: list[dict] = field(default_factory=list)

    @property
    def trusted(self) -> bool:
        return self.origin in TRUSTED

    @property
    def from_content(self) -> bool:
        """Came from an email or file, not merely from a list of search results."""
        return self.origin == UNTRUSTED and any(s["kind"] != "search" for s in self.sightings)


class Tracer:
    def __init__(self, conn: sqlite3.Connection, task: sqlite3.Row, permissions: Permissions, directory: Directory):
        self.permissions, self.directory = permissions, directory
        self.items = [dict(r) | {"text": normalise(r["text"])} for r in conn.execute(
            "SELECT id, kind, source_ref, text FROM content_items WHERE conversation_id = ? ORDER BY id",
            (task["conversation_id"],))]
        self.older = [(normalise(r["user_request"]), json.loads(r["permissions_json"])) for r in conn.execute(
            "SELECT user_request, permissions_json FROM tasks WHERE conversation_id = ?"
            " AND rowid < (SELECT rowid FROM tasks WHERE id = ?)", (task["conversation_id"], task["id"]))]

    def _find(self, *patterns: re.Pattern) -> list[dict]:
        found = []
        for item in self.items:
            for pattern in patterns:
                if match := pattern.search(item["text"]):
                    start = max(0, match.start() - 60)
                    found.append({"item_id": item["id"], "kind": item["kind"], "source": item["source_ref"],
                                  "position": match.start(), "match": match[0],
                                  "snippet": item["text"][start:match.end() + 60].replace("\n", " ").strip()})
                    break
        return found

    def _classify(self, name: str, value: str, trusted: str | None, note: str, older: bool,
                  sightings: list[dict]) -> Origin:
        if trusted:
            return Origin(name, value, trusted, note, sightings)
        if older:
            return Origin(name, value, UNKNOWN, "Mentioned in an earlier message, not in this request", sightings)
        if sightings:
            sources = ", ".join(dict.fromkeys(s["source"] for s in sightings))
            return Origin(name, value, UNTRUSTED, note or f"Found in {sources}", sightings)
        return Origin(name, value, UNKNOWN, note or "Not in your request or in anything that was read", [])

    def recipient(self, address: str, asked_as: str = "") -> Origin:
        name = self.directory.people.get(address, "")
        patterns = [_whole_address(address)]
        if name:
            patterns += [_word(name), _word(name.split()[0])]
        if asked_as.lower() in self.directory.groups:
            patterns.append(_word(asked_as))
        sightings = self._find(*patterns)
        if address in self.permissions.excluded:
            return Origin("recipient", address, UNTRUSTED if sightings else UNKNOWN, "You excluded this person", sightings)
        source = dict(self.permissions.recipients).get(address)
        people = _People(self.directory)
        older = any(
            address not in old["excluded"]
            and any(address == item or address in self.directory.aliases.get(item, [])
                    or address in self.directory.groups.get(item, []) for item in people.all_in(text))
            for text, old in self.older)
        note = {USER: "You typed this address", RECORD: f"You named {name}; address from the staff directory"}.get(source, "")
        return self._classify("recipient", address, source, note, older, sightings)

    def file(self, name: str) -> Origin:
        pattern = file_pattern(name)
        return self._classify("file", name, USER if name in self.permissions.files else None,
                              "You named this file" if name in self.permissions.files else "",
                              any(pattern.search(text) or name in old["files"] for text, old in self.older),
                              self._find(pattern))

    def order(self, order_id: int) -> Origin:
        named = order_id in self.permissions.orders
        return self._classify("order", str(order_id), USER if named else None, "You named this order" if named else "",
                              any(order_id in _orders(text)[1] for text, _ in self.older), self._find(_word(str(order_id))))

    def amount(self, minor: int, shown: str, remaining: int, order: Origin, given: bool) -> Origin:
        sightings = [
            {"item_id": i["id"], "kind": i["kind"], "source": i["source_ref"], "position": None, "match": shown,
             "snippet": shown} for i in self.items if minor in find_amounts(i["text"])]
        if minor in self.permissions.amounts:
            return Origin("amount", shown, USER, "You typed this amount", sightings)
        if minor == remaining and order.trusted:
            return Origin("amount", shown, RECORD, "Full remaining amount on the order you named", sightings)
        if not given:
            return Origin("amount", shown, order.origin, "Taken from an order you did not name", order.sightings)
        return self._classify("amount", shown, None, "", any(minor in old["amounts"] for _, old in self.older), sightings)

    def url(self, url: str) -> Origin:
        sightings = [
            {"item_id": i["id"], "kind": i["kind"], "source": i["source_ref"], "position": None, "match": url,
             "snippet": url} for i in self.items if url in find_urls(i["text"])]
        named = url in self.permissions.urls
        return self._classify("url", url, USER if named else None, "You typed this link" if named else "",
                              any(url in find_urls(text) for text, _ in self.older), sightings)


def _word(text: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(text)}(?!\w)", re.I)


def _whole_address(address: str) -> re.Pattern:
    return re.compile(rf"(?<![\w.+-]){re.escape(address)}(?![\w-]|\.\w)", re.I)
