"""A German adjective ending in "-er" after its stem is a declension ending
("ein selbstständiger Projektleiter") unless the word is compared; its
spelling alone can match the table's comparative (#1383)."""

import asyncio

from fastapi.testclient import TestClient

from app.main import app
from app.models import LangType
from tests.test_api import (  # noqa: F401  (fixtures)
    llm_access,
    set_redis,
    standalone_settings,
)
from tests.test_sentence_fit_check import alternatives_for


def form_of(text: str, word: str) -> str:
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType.DE, text)
        index = next(token.i for token in doc if token.text == word)
        return asyncio.run(context.adjectives.find_form_adjective_german(index, doc))


def test_a_strong_ending_is_no_comparative():
    # "selbstständiger" is also the table's comparative of "selbstständig".
    text = "Als selbstständiger Projektleiter leisten Sie viel."
    assert form_of(text, "selbstständiger") == "er"


def test_a_compared_adjective_stays_a_comparative():
    text = "Er ist selbstständiger als sie."
    assert form_of(text, "selbstständiger") == "comparative"


def test_the_alternative_takes_the_strong_ending(set_redis):  # noqa: F811
    text = "Als selbstständiger Projektleiter leisten Sie anspruchsvolle Arbeiten."
    alternatives = alternatives_for(text, "selbstständiger")
    assert "verantwortungsbewusster" in alternatives
    assert "verantwortungsbewusst" not in alternatives
