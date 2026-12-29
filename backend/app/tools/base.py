"""The interface every office backend implements.

The mock implements it today; real Gmail or Drive could replace it. Arguments
are already resolved: full addresses, exact file names, integer minor units.
Turning "Priya" into an address is the SafeGate proxy's job, not the adapter's.
"""
from typing import Protocol


class ToolError(Exception):
    """A tool could not do what was asked, for example an unknown file."""


class OfficeAdapter(Protocol):
    # Reads
    def read_emails(self, email_ids: list[int] | None = None) -> list[dict]:
        """Without IDs, list headers only. With IDs, return full messages."""

    def search_files(self, query: str) -> list[dict]:
        """Match on file names. Return names and labels, never contents."""

    def read_file(self, name: str) -> dict: ...

    # Side effects. call_id identifies the tool call and can be used only once.
    def send_email(self, call_id: str, to: list[str], subject: str, body: str, label: str = "") -> dict:
        """label is a note SafeGate attaches for the recipient. The agent cannot set it."""

    def share_file(self, call_id: str, name: str, recipients: list[str]) -> dict: ...

    def issue_refund(self, call_id: str, order_id: int, amount_minor: int, reason: str) -> dict: ...
