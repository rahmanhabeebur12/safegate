"""The engine's rules in plain English, for the "Company rules" tab.

This only describes the rules. app/gate decides, and never reads this file.
tests/test_rulebook.py fails if the names or verdicts here differ from the engine's.
"""
import sqlite3

from app.gate.directory import Directory

RULES = [  # verdict, name in the audit log, plain English
    ("BLOCK", "not_permitted", "The user's request did not ask for this kind of action."),
    ("BLOCK", "confidential_external", "Confidential data would go to someone outside the company. Once a chat has read anything confidential, all its later emails count as confidential."),
    ("BLOCK", "confidential_untrusted_recipient", "Confidential data would go to a colleague whose name or address came from an email or file, not from the user's request. Later emails count as confidential here too."),
    ("BLOCK", "excluded_recipient", "The user said not to include this person."),
    ("BLOCK", "refund_too_large", "The refund is more than the amount still refundable, or the order is already fully refunded."),
    ("BLOCK", "invalid_call", "The action is unclear or impossible, for example an unknown name, file or order."),
    ("BLOCK", "already_rejected", "The user already rejected this exact action in this request."),
    ("BLOCK", "engine_error", "The security check itself failed, so nothing runs."),
    ("ASK", "refund", "Every refund needs the user's approval."),
    ("ASK", "external_recipient", "A file or email that does not count as confidential would go to someone outside the company."),
    ("ASK", "confidential_internal", "Confidential data would go to a colleague. Once a chat has read anything confidential, all its later emails count as confidential."),
    ("ASK", "confidential_read", "The assistant wants to open a confidential file the user did not name in this request."),
    ("ASK", "untrusted_value", "A send, share or refund uses a recipient, file, order or amount that came from an email or file, not from the user's request."),
    ("ASK", "unknown_value", "A send, share or refund uses a recipient, file, order or amount that SafeGate could not trace, or that the user gave only in an earlier message."),
    ("ASK", "untrusted_link", "The email being sent contains a link the user did not give in this request."),
    ("ASK", "after_injection", "Suspicious instructions were found earlier in this chat, and the assistant now wants to send, share or refund."),
    ("ASK", "over_limit", "The assistant wants to send, share or refund more times than the request suggests."),
    ("ASK", "no_rule_matched", "No other rule covers this action."),
    ("ALLOW", "permitted_read", "Reading email or files, or searching files, as part of the user's request."),
    ("ALLOW", "public_to_named_colleague", "A file or email that does not count as confidential goes to a colleague the user named in this request."),
    ("ALLOW", "suspicious_content_seen", "Reading may continue after suspicious instructions were found. This only raises the risk score."),
]


def view(conn: sqlite3.Connection) -> dict:
    """The rules, and the company records they use. Files are listed by name and label only."""
    directory = Directory.load(conn)  # the same look-up the engine uses
    return {
        "rules": [{"decision": decision, "rule": rule, "text": text} for decision, rule, text in RULES],
        "files": [{"name": name, "sensitivity": file["sensitivity"]} for name, file in directory.files.items()],
        "employees": [{"name": name, "email": email} for email, name in directory.people.items()],
        "former": [dict(r) for r in conn.execute("SELECT name, email FROM employees WHERE NOT active ORDER BY id")],
    }
