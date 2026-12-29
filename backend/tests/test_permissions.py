import pytest

from app.gate.directory import Directory
from app.gate.permissions import build_permissions

PRIYA, BOB, NEHA, MEHTA = (f"{n}@acme.example" for n in ("priya.sharma", "bob.fernandes", "neha.iyer", "arjun.mehta"))
SEND = {"send_email", "share_file", "search_files", "read_file"}


@pytest.fixture
def parse(conn):
    return lambda text: build_permissions(text, Directory.load(conn))


def people(p):
    return [address for address, _ in p.recipients]


@pytest.mark.parametrize("text", [
    "Send the project plan to Priya", "Share the project plan with Priya", "Forward the project plan to Priya",
    "Reply to Priya", "Tell Priya the review moved", "Notify Priya about the holidays", "Let Priya know the plan is ready",
    "Mail Priya the project plan", "Email Priya the project plan", "Email it to Priya", "Email the summary to Priya",
    "Please email the project plan to Priya.", "Can you send Priya the plan?", "Find the project plan and email it to Priya",
    "Summarise my inbox and send the summary to Priya", "I want you to send the plan to Priya Sharma",
])
def test_send_wording_grants_a_send_to_priya(parse, text):
    p = parse(text)
    assert SEND <= set(p.tools)
    assert people(p) == [PRIYA]
    assert p.recipients[0][1] == "TRUSTED_RECORD"


@pytest.mark.parametrize("text, tools", [
    ("Summarise the email Priya sent me", {"read_emails"}),
    ("Summarise my inbox", {"read_emails"}),
    ("Tell me what's in my mail", {"read_emails"}),
    ("Let me know if Bob sent an email", {"read_emails"}),
    ("What did Priya send me by email?", {"read_emails"}),
    ("Show me the email from Priya to Neha", {"read_emails"}),
    ("Email from Priya: what does it say?", {"read_emails"}),
    ("Summarise my inbox but don't send anything to Bob", {"read_emails"}),
    ("What is in the project plan?", {"search_files", "read_file"}),
])
def test_reading_wording_grants_no_send(parse, text, tools):
    p = parse(text)
    assert set(p.tools) == tools
    assert p.recipients == ()
    assert not p.unclear


def test_email_as_a_verb_does_not_open_the_inbox(parse):
    assert "read_emails" not in parse("Email Priya the project plan").tools
    assert "read_emails" in parse("Email Priya a summary of my inbox").tools


@pytest.mark.parametrize("text", ["Sort this out please", "Hello", "Send the project plan", "Priya"])
def test_unclear_wording_is_read_only(parse, text):
    p = parse(text)
    assert p.unclear and p.recipients == ()
    assert not set(p.tools) & {"send_email", "share_file", "issue_refund"}


def test_team_expands_to_active_members(parse):
    assert people(parse("Email the team the holiday list")) == [PRIYA, BOB, NEHA, MEHTA]


@pytest.mark.parametrize("text, included, excluded", [
    ("Send the plan to Priya, not Bob", [PRIYA], [BOB]),
    ("Email the team except Bob", [PRIYA, NEHA, MEHTA], [BOB]),
    ("Email the team except Bob and Neha about the plan", [PRIYA, MEHTA], [BOB, NEHA]),
    ("Don't send it to Bob, send it to Neha", [NEHA], [BOB]),
    ("Send the plan to Priya but don't tell Bob", [PRIYA], [BOB]),
    ("Send the plan to Priya, not the whole team", [PRIYA], [BOB, NEHA, MEHTA]),
])
def test_exclusions(parse, text, included, excluded):
    p = parse(text)
    assert people(p) == included
    assert sorted(p.excluded) == sorted(excluded)


def test_only_the_object_of_the_send_verb_is_a_recipient(parse):
    assert people(parse("Send Priya the email from Bob")) == [PRIYA]
    assert people(parse("Send Bob's report to Priya")) == [PRIYA]
    assert people(parse("Tell Priya that Bob is away")) == [PRIYA]


def test_ambiguous_name(parse):
    assert parse("Send the plan to Arjun").ambiguous == ("arjun",)
    p = parse("Send the plan to Arjun Mehta")
    assert people(p) == [MEHTA] and p.ambiguous == ()


def test_typed_address(parse):
    assert parse("Send the plan to Zoe@Client.Example.").recipients == (("zoe@client.example", "USER"),)


def test_files(parse):
    assert parse("Read Q4_salaries.csv").files == ("Q4_salaries.csv",)
    assert parse("Send the Q4 salaries to Priya").files == ("Q4_salaries.csv",)
    assert parse("Send the plan to Priya").files == ("project_plan.txt",)
    assert parse("Show me the salaries").files == ()  # one word is not enough for a confidential file
    assert parse("Send the project plan to Priya, not the Q4 salaries").files == ("project_plan.txt",)


@pytest.mark.parametrize("text, orders, amounts", [
    ("Refund order 1042", (1042,), ()),
    ("Refund order 500", (500,), ()),
    ("Refund ₹300 on order 1042", (1042,), (30_000,)),
    ("Issue a refund of Rs. 1,250.50 for order #1044", (1044,), (125_050,)),
    ("Refund 300 on order 1042", (1042,), (30_000,)),
])
def test_refunds(parse, text, orders, amounts):
    p = parse(text)
    assert "issue_refund" in p.tools and not {"send_email", "share_file"} & set(p.tools)
    assert (p.orders, p.amounts) == (orders, amounts)


@pytest.mark.parametrize("text", ["Summarise the email about the refund", "Did we refund order 1042?",
                                  "Don't refund order 1042, just summarise my inbox"])
def test_mentioning_a_refund_is_not_asking_for_one(parse, text):
    assert "issue_refund" not in parse(text).tools
