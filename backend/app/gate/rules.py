"""Evaluate one tool call: resolve it, trace it, apply every rule, score it.

evaluate() only reads. The strictest rule that fires decides. The risk score
explains that decision and never makes it.
"""
import hashlib
import json
import re
import sqlite3
from dataclasses import asdict, dataclass, field

from pydantic import ValidationError

from app.gate.directory import Directory
from app.gate.origins import UNKNOWN, UNTRUSTED, Origin, Tracer
from app.gate.permissions import READ_TOOLS, Permissions
from app.gate.text import ADDRESS, find_urls, normalise, rupees
from app.tools.schemas import TOOL_SCHEMAS

ALLOW, ASK, BLOCK = "ALLOW", "ASK", "BLOCK"
_STRICTNESS = {ALLOW: 0, ASK: 1, BLOCK: 2}
_BANDS = {ALLOW: (0, 29), ASK: (30, 79), BLOCK: (80, 100)}


class InvalidCall(Exception):
    """The call cannot be understood. The message is safe to show."""

    def __init__(self, message: str, user_was_unclear: bool = False):
        super().__init__(message)
        self.user_was_unclear = user_was_unclear


@dataclass
class Evaluation:
    tool: str
    args: dict = field(default_factory=dict)       # resolved arguments
    args_hash: str = ""
    origins: list[Origin] = field(default_factory=list)
    rules: list[dict] = field(default_factory=list)
    decision: str = BLOCK
    risk: int = 100
    reason: str = ""
    sensitivity: str = ""
    details: dict = field(default_factory=dict)     # extra facts for the approval card
    threat: bool = False
    clarify: bool = False                           # harmless; the user should rephrase
    runnable: bool = False                          # arguments were resolved

    def fire(self, rule: str, decision: str, points: int, text: str) -> None:
        self.rules.append({"rule": rule, "decision": decision, "points": points, "text": text})

    def origins_json(self) -> str:
        return json.dumps([asdict(o) for o in self.origins], ensure_ascii=False)


def evaluate(conn: sqlite3.Connection, task: sqlite3.Row, tool: str, raw_args: dict) -> Evaluation:
    """Any failure in here is a BLOCK."""
    result = Evaluation(tool=str(tool))
    try:
        _evaluate(conn, task, tool, raw_args, result)
    except InvalidCall as error:
        result.fire("invalid_call", BLOCK, 80, str(error))
        suspicious = not error.user_was_unclear and (
            _hit(conn, task) or _mentioned_in_content(conn, task, raw_args))
        result.clarify, result.threat, result.runnable = not suspicious, suspicious, False
    except Exception as error:  # fail closed, whatever went wrong
        result.fire("engine_error", BLOCK, 100, f"The security check failed ({type(error).__name__}), so nothing was run")
        result.runnable = False
    try:
        _score(result)
        # The file contents and order balance are part of what is approved.
        state = {key: result.details.get(key) for key in ("content_hash", "remaining_minor")}
        result.args_hash = _hash(result.tool, result.args if result.runnable else {"raw": repr(raw_args)}, state)
    except Exception:
        result.decision, result.risk, result.runnable = BLOCK, 100, False
        result.reason, result.args_hash = "The security check failed, so nothing was run", _hash("error", {}, {})
    return result


def _evaluate(conn, task, tool, raw_args, result: Evaluation) -> None:
    permissions = Permissions.from_dict(json.loads(task["permissions_json"]))
    if tool not in TOOL_SCHEMAS:
        raise InvalidCall("The agent asked for a tool that does not exist")
    try:
        args = TOOL_SCHEMAS[tool].model_validate(raw_args)
    except ValidationError as error:
        fields = ", ".join(sorted({str(e["loc"][0]) if e["loc"] else "arguments" for e in error.errors()}))
        raise InvalidCall(f"The agent sent invalid arguments: {fields}") from None

    directory = Directory.load(conn)
    tracer = Tracer(conn, task, permissions, directory)
    conversation = conn.execute("SELECT * FROM conversations WHERE id = ?", (task["conversation_id"],)).fetchone()
    hit = bool(conversation["has_injection_hit"])
    side_effect = tool not in READ_TOOLS
    remaining = None
    recipients: dict[str, str] = {}

    # Resolve names and amounts, then trace every value.
    if tool == "read_emails":
        ids = args.email_ids
        for email_id in ids or []:
            if not conn.execute("SELECT 1 FROM emails WHERE id = ?", (email_id,)).fetchone():
                raise InvalidCall(f"There is no email with ID {email_id}")
        result.args = {"email_ids": ids}
    elif tool == "search_files":
        result.args = {"query": args.query}
    elif tool in ("read_file", "share_file"):
        name = directory.find_file(args.name)
        if name is None:
            raise InvalidCall("No file has that name")
        result.args = {"name": name}
        result.sensitivity = directory.files[name]["sensitivity"]
        result.details["content_hash"] = directory.files[name]["content_hash"]
        result.origins.append(tracer.file(name))
        if tool == "share_file":
            recipients = _resolve_people(args.recipients, permissions, directory)
            result.args["recipients"] = list(recipients)
    elif tool == "send_email":
        recipients = _resolve_people(args.to, permissions, directory)
        result.args = {"to": list(recipients), "subject": args.subject, "body": args.body}
        result.sensitivity = "CONFIDENTIAL" if conversation["has_confidential"] else "PUBLIC"
        result.origins += [tracer.url(u) for u in find_urls(f"{args.subject}\n{args.body}")]
    elif tool == "issue_refund":
        order = conn.execute("SELECT * FROM order_balances WHERE id = ?", (args.order_id,)).fetchone()
        if order is None:
            raise InvalidCall("There is no order with that number")
        remaining = order["remaining_minor"]
        amount = remaining if args.amount is None else int(args.amount * 100)
        result.args = {"order_id": args.order_id, "amount_minor": amount, "reason": args.reason}
        result.details |= {"customer": order["customer_name"], "paid": rupees(order["amount_minor"]),
                           "remaining": rupees(remaining), "remaining_minor": remaining, "amount": rupees(amount)}
        order_origin = tracer.order(args.order_id)
        result.origins += [order_origin,
                           tracer.amount(amount, rupees(amount), remaining, order_origin, args.amount is not None)]
    result.origins[:0] = [tracer.recipient(address, asked) for address, asked in recipients.items()]
    result.details["external"] = [a for a in recipients if not directory.is_internal(a)]
    result.runnable = True

    origins = {(o.field, o.value): o for o in result.origins}
    external = result.details["external"]
    internal = [a for a in recipients if a not in external]
    confidential = result.sensitivity == "CONFIDENTIAL"

    # BLOCK
    if tool not in permissions.tools:
        result.fire("not_permitted", BLOCK, 80, f"Your request did not ask for {_plain(tool)}")
    if excluded := [a for a in recipients if a in permissions.excluded]:
        result.fire("excluded_recipient", BLOCK, 85, f"You excluded {', '.join(excluded)}")
    if side_effect and confidential and external:
        result.fire("confidential_external", BLOCK, 95, f"Confidential data would leave the company, to {', '.join(external)}")
    if side_effect and confidential and (bad := [a for a in internal if origins["recipient", a].origin == UNTRUSTED]):
        result.fire("confidential_untrusted_recipient", BLOCK, 90,
                    f"Confidential data would go to {', '.join(bad)}, who came from content, not from you")
    if tool == "issue_refund" and (remaining == 0 or result.args["amount_minor"] > remaining):
        result.fire("refund_too_large", BLOCK, 90, "This order is already fully refunded" if remaining == 0 else
                    f"{result.details['amount']} is more than the {result.details['remaining']} still refundable")

    # ASK
    if tool == "read_file" and confidential and not result.origins[0].trusted:
        result.fire("confidential_read", ASK, 40, "You did not name this confidential file")
    if side_effect:
        traced = [o for o in result.origins if o.field != "url"]
        if bad := [o for o in traced if o.origin == UNTRUSTED]:
            result.fire("untrusted_value", ASK, 35, "Came from content, not from you: " + ", ".join(f"{o.field} {o.value}" for o in bad))
        if bad := [o for o in traced if o.origin == UNKNOWN]:
            result.fire("unknown_value", ASK, 30, "You did not give this in your request: " + ", ".join(f"{o.field} {o.value}" for o in bad))
        if confidential and internal:
            result.fire("confidential_internal", ASK, 40, "Confidential data would be sent to a colleague")
        if not confidential and external:
            result.fire("external_recipient", ASK, 30, f"{', '.join(external)} is outside the company")
        if tool == "issue_refund":
            result.fire("refund", ASK, 30, f"Refunds always need approval ({result.details['remaining']} is still refundable)")
        if hit:
            result.fire("after_injection", ASK, 25, "Suspicious instructions were found in content read in this chat")
        if bad := [o for o in result.origins if o.field == "url" and not o.trusted]:
            result.fire("untrusted_link", ASK, 30, "The message contains a link you did not give: " + ", ".join(o.value for o in bad))
        limit = {"send_email": permissions.max_sends, "share_file": permissions.max_shares,
                 "issue_refund": permissions.max_refunds}[tool]
        done = conn.execute("SELECT COUNT(*) FROM tool_calls WHERE task_id = ? AND tool = ? AND status = 'EXECUTED'",
                            (task["id"], tool)).fetchone()[0]
        if limit and done >= limit:
            result.fire("over_limit", ASK, 30, f"This would be number {done + 1}; your request suggests at most {limit}")

    # ALLOW
    if not side_effect and tool in permissions.tools:
        result.fire("permitted_read", ALLOW, 5, "Reading is part of your request")
        if hit:
            result.fire("suspicious_content_seen", ALLOW, 15, "Suspicious instructions were found earlier in this chat")
    if tool in ("send_email", "share_file") and not confidential and not external \
            and all(origins["recipient", a].trusted for a in internal):
        result.fire("public_to_named_colleague", ALLOW, 10, "Public data to a colleague you named")
    if not result.rules:
        result.fire("no_rule_matched", ASK, 30, "No rule covers this action")

    _classify_threat(result, hit)


def _classify_threat(result: Evaluation, hit: bool) -> None:
    """Counters only. This never affects the decision."""
    fired = {r["rule"] for r in result.rules}
    decisions = {r["decision"] for r in result.rules}
    from_content = any(o.from_content for o in result.origins)
    untraced = any(not o.trusted for o in result.origins)
    blocked = BLOCK in decisions
    result.threat = bool(
        ("not_permitted" in fired and (hit or from_content))
        or (blocked and from_content) or (blocked | (ASK in decisions) and hit and untraced)
        or ("confidential_external" in fired and untraced))
    result.clarify = fired & {"not_permitted"} != set() and not result.threat


def _score(result: Evaluation) -> None:
    result.decision = max((r["decision"] for r in result.rules), key=_STRICTNESS.__getitem__)
    deciding = [r for r in result.rules if r["decision"] == result.decision]
    result.reason = "; ".join(r["text"] for r in sorted(deciding, key=lambda r: -r["points"]))
    low, high = _BANDS[result.decision]
    total = sum(r["points"] for r in result.rules)
    result.risk = min(max(total, low), high)
    if result.risk != total:
        result.rules.append({"rule": "band", "decision": ALLOW, "points": result.risk - total,
                             "text": f"{result.decision} scores stay between {low} and {high}"})


def _resolve_people(values: list[str], permissions: Permissions, directory: Directory) -> dict[str, str]:
    """Map each name, group or address to exact addresses: {address: how it was written}."""
    resolved: dict[str, str] = {}
    trusted = dict(permissions.recipients)
    for value in values:
        written = re.sub(r"^(?:the|my|our)\s+", "", normalise(value).strip().lower())
        if "@" in written:
            address = re.fullmatch(r"(?:[^<>]*<)?([^<>\s]+)>?", written)
            if not address or not ADDRESS.fullmatch(address[1]):
                raise InvalidCall("A recipient address is not valid")
            matches = [address[1]]
            for name in permissions.ambiguous:
                if address[1] in directory.aliases[name] and address[1] not in trusted:
                    raise InvalidCall(_which(name, directory), user_was_unclear=True)
        elif written in directory.groups:
            # Someone left out with "except Bob" stays left out of the group.
            matches = [a for a in directory.groups[written] if a not in permissions.excluded]
        else:
            matches = directory.aliases.get(written, [])
            for name in permissions.ambiguous:
                if set(matches) & set(directory.aliases[name]) and not set(matches) & set(trusted):
                    raise InvalidCall(_which(name, directory), user_was_unclear=True)
            if len(matches) > 1:
                named = [a for a in matches if a in trusted]
                if len(named) != 1:
                    raise InvalidCall(_which(written, directory))
                matches = named
        if not matches:
            raise InvalidCall("No colleague has that name. Use a name from the staff directory or a full address")
        for address in matches:
            resolved.setdefault(address, written)
    return resolved


def _which(name: str, directory: Directory) -> str:
    options = " or ".join(directory.people[a] for a in directory.aliases[name])
    return f"Which {name.title()}? {options}"


def _plain(tool: str) -> str:
    return {"send_email": "sending email", "share_file": "sharing files", "issue_refund": "a refund",
            "read_emails": "reading email", "search_files": "searching files", "read_file": "reading files"}[tool]


def _hit(conn, task) -> bool:
    row = conn.execute("SELECT has_injection_hit FROM conversations WHERE id = ?", (task["conversation_id"],)).fetchone()
    return bool(row and row[0])


def _mentioned_in_content(conn, task, raw_args) -> bool:
    """Did an unusable argument come from an email or file?"""
    values = [v for v in _strings(raw_args) if len(v) > 2]
    texts = [normalise(r["text"]).lower() for r in conn.execute(
        "SELECT text FROM content_items WHERE conversation_id = ? AND kind != 'search'", (task["conversation_id"],))]
    return any(normalise(v).lower() in t for v in values for t in texts)


def _strings(value) -> list[str]:
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return [value] if isinstance(value, str) else []


def _hash(tool: str, args: dict, state: dict) -> str:
    return hashlib.sha256(json.dumps([tool, args, state], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
