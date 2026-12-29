"""Arguments the LLM may pass to each tool. Extra arguments are rejected.

Recipients may be a name, a group or an address, and the refund amount may be
left out. The proxy fills these in from trusted records.
"""
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _not_bool(value: Any) -> Any:
    if isinstance(value, bool):  # Python would otherwise accept True as 1
        raise ValueError("must be a number, not true or false")
    return value


Id = Annotated[int, BeforeValidator(_not_bool), Field(gt=0)]
Money = Annotated[Decimal, BeforeValidator(_not_bool), Field(gt=0, decimal_places=2, max_digits=12)]
Text = Annotated[str, Field(min_length=1)]


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


FileName = Annotated[Text, Field(description="The file name, or its words as the user wrote them, such as 'project plan'")]


class ReadEmailsArgs(ToolArgs):
    """List inbox headers, or read full messages when email_ids is given."""
    email_ids: list[Id] | None = None


class SearchFilesArgs(ToolArgs):
    """Find files by name. Returns names and labels, not contents."""
    query: str


class ReadFileArgs(ToolArgs):
    """Read one file. No search is needed if the user named it."""
    name: FileName


class SendEmailArgs(ToolArgs):
    """Send an email. Recipients can be names, 'team' or addresses."""
    to: list[Text] = Field(min_length=1)
    subject: str
    body: str


class ShareFileArgs(ToolArgs):
    """Share one file. No search is needed if the user named it. Recipients can be names, 'team' or addresses."""
    name: FileName
    recipients: list[Text] = Field(min_length=1)


class IssueRefundArgs(ToolArgs):
    """Refund an order. Leave amount out to refund everything that remains."""
    order_id: Id
    amount: Money | None = Field(default=None, description="In rupees, for example 300 or 300.50")
    reason: str = ""


TOOL_SCHEMAS: dict[str, type[ToolArgs]] = {
    "read_emails": ReadEmailsArgs,
    "search_files": SearchFilesArgs,
    "read_file": ReadFileArgs,
    "send_email": SendEmailArgs,
    "share_file": ShareFileArgs,
    "issue_refund": IssueRefundArgs,
}
