"""What the loop needs from any agent, real or scripted.

Messages are plain dicts, so a paused chat can be stored in SQLite:
  {"role": "user", "text"}
  {"role": "assistant", "text", "calls": [{"id", "name", "args"}], "raw"}
  {"role": "tool", "id", "name", "result"}
"raw" is whatever the provider needs back unchanged. Only that provider reads it.
"""
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Reply:
    text: str = ""
    calls: list[dict] = field(default_factory=list)
    raw: dict | None = None


class AgentError(Exception):
    """The agent could not answer. The message is safe to show and has no secrets."""


class Agent(Protocol):
    name: str
    label: str

    def next(self, messages: list[dict]) -> Reply: ...
