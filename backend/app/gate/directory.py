"""Look-ups in the trusted records: staff, groups, files and orders.

Being found here says a value exists. It does not say the user asked for it.
"""
import re
import sqlite3
from dataclasses import dataclass, field

from app.gate.text import normalise, words


@dataclass
class Directory:
    people: dict[str, str]                       # address -> full name, active staff only
    groups: dict[str, list[str]]                 # group -> active addresses
    files: dict[str, dict]                       # name -> {sensitivity, content_hash}
    aliases: dict[str, list[str]] = field(default_factory=dict)  # "priya" -> addresses

    @classmethod
    def load(cls, conn: sqlite3.Connection) -> "Directory":
        people = {r["email"].lower(): r["name"]
                  for r in conn.execute("SELECT name, email FROM employees WHERE active ORDER BY id")}
        groups: dict[str, list[str]] = {}
        for r in conn.execute("SELECT g.group_name, e.email FROM employee_groups g JOIN employees e"
                              " ON e.id = g.employee_id WHERE e.active ORDER BY e.id"):
            groups.setdefault(r["group_name"].lower(), []).append(r["email"].lower())
        files = {r["name"]: {"sensitivity": r["sensitivity"], "content_hash": r["content_hash"]}
                 for r in conn.execute("SELECT name, sensitivity, content_hash FROM files ORDER BY id")}
        directory = cls(people, groups, files)
        for address, name in people.items():
            for alias in {name.lower(), *name.lower().split()}:
                directory.aliases.setdefault(alias, []).append(address)
        return directory

    def is_internal(self, address: str) -> bool:
        return address in self.people

    def find_file(self, name: str) -> str | None:
        """Exact name, or the same words written differently ('project plan')."""
        wanted = normalise(name).strip().lower()
        for known in self.files:
            if known.lower() == wanted:
                return known
        matches = [f for f in self.files if words(name) in (words(f), words(stem(f)))]
        return matches[0] if len(matches) == 1 else None


def stem(file_name: str) -> str:
    return file_name.rsplit(".", 1)[0]


def file_pattern(file_name: str) -> re.Pattern:
    """The file name in running text: Q4_salaries.csv, 'Q4 salaries', 'q4-salaries'."""
    return re.compile(r"(?<![a-z0-9])" + r"[\s_.-]+".join(map(re.escape, words(stem(file_name))))
                      + r"(?![a-z0-9])", re.I)
