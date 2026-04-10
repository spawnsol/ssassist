"""
Intent detection tests.
Run with: pytest tests/test_intent.py -v
"""
import pytest
from bot.intent_detector import IntentDetector, Intent


@pytest.fixture
def detector():
    return IntentDetector()


# --- Task intents ---
@pytest.mark.parametrize("text,expected_intent", [
    ("add a task to review the Herald contract", Intent.CREATE_TASK),
    ("create task: follow up with CCH tomorrow", Intent.CREATE_TASK),
    ("todo: prepare quarterly report", Intent.CREATE_TASK),
    ("I need to send the proposal to Dušan", Intent.CREATE_TASK),
    ("show my tasks", Intent.LIST_TASKS),
    ("list all tasks", Intent.LIST_TASKS),
    ("what's on my task list", Intent.LIST_TASKS),
    # Finance
    ("I spent 50 euros on fuel", Intent.ADD_EXPENSE),
    ("paid 200 EUR for AWS this month", Intent.ADD_EXPENSE),
    ("received 5000 euros from Herald", Intent.ADD_INCOME),
    ("Dušan's salary was 2000 this month", Intent.ADD_EXPENSE),
    ("show my finances", Intent.GET_FINANCE_SUMMARY),
    ("monthly financial summary", Intent.GET_FINANCE_SUMMARY),
    # Notes
    ("note: the Herald meeting went well", Intent.CREATE_NOTE),
    ("remember that we agreed on a 3-month retainer", Intent.CREATE_NOTE),
    ("show my recent notes", Intent.SEARCH_NOTES),
    # Reminders
    ("remind me to call Mirko on Friday", Intent.SET_REMINDER),
    ("set a reminder for the CCH meeting tomorrow at 3pm", Intent.SET_REMINDER),
    ("don't let me forget to send the proposal", Intent.SET_REMINDER),
    ("show my reminders", Intent.LIST_REMINDERS),
    # Contacts
    ("show my contacts", Intent.SEARCH_CONTACTS),
    ("find contact Mirko", Intent.SEARCH_CONTACTS),
    ("upcoming birthdays", Intent.GET_BIRTHDAYS),
    # General
    ("help", Intent.GET_HELP),
    ("/help", Intent.GET_HELP),
    ("status", Intent.GET_STATUS),
])
def test_intent_detection(detector, text, expected_intent):
    intent, confidence = detector.detect_intent(text)
    assert intent == expected_intent, f"Expected {expected_intent} for '{text}', got {intent} (confidence={confidence:.2f})"
    assert confidence >= 0.5, f"Confidence too low for '{text}': {confidence:.2f}"


def test_unknown_intent_has_low_confidence(detector):
    _, confidence = detector.detect_intent("blah blah random gibberish xyzzy")
    # Should still return something but with low confidence
    assert confidence < 0.9


def test_entity_extraction_amount(detector):
    entities = detector.extract_entities("I spent 150 EUR on hosting", Intent.ADD_EXPENSE)
    assert "amount" in entities
    assert float(entities["amount"]) == pytest.approx(150.0)


def test_entity_extraction_currency(detector):
    entities = detector.extract_entities("received 5000 USD from client", Intent.ADD_INCOME)
    assert entities.get("currency") == "USD"


def test_entity_extraction_task_title(detector):
    entities = detector.extract_entities("create task: send invoice to CCH", Intent.CREATE_TASK)
    assert "title" in entities
    assert "invoice" in entities["title"].lower() or "CCH" in entities["title"]
