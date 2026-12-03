"""No form the adjective rules give an alternative is a term the rule data
flags as offensive: declining "trans" gave "transe", a slur (app/adjectives.py).

Every one-word alternative in the rule data is put into every form the rules
can give it, and each form, and the form without its ending (the rules match
lemmas), is looked up among the terms of the offensive diversity dimensions.
Terms a client adds as its own replacements are not covered."""

import json
import sqlite3
from collections import defaultdict
from pathlib import Path

import pytest

import app.adjectives as adjectives
from app.adjectives import (
    agree_french_adjective,
    decline_german_adjective,
    german_adjective_takes_no_ending,
)

DUMP = Path(__file__).resolve().parents[1] / "database" / "dump.sql"
OFFENSIVE = {
    "ableism",
    "antimuslim",
    "antisemitism",
    "homophobia",
    "offensive_language",
    "racism",
    "sexism",
    "transphobia",
    "xenophobia",
}


@pytest.fixture(scope="module")
def rule_data():
    db = sqlite3.connect(":memory:")
    db.executescript(DUMP.read_text(encoding="utf-8"))
    flagged = defaultdict(set)
    for lang, lemma, dimensions in db.execute(
        "SELECT language, lemma, diversity_dimension_json FROM rules_rule"
        " WHERE is_active"
    ):
        if set(json.loads(dimensions or "[]")) & OFFENSIVE:
            flagged[lang].add(lemma.lower())
    alternatives = db.execute(
        "SELECT DISTINCT r.language, a.lemma FROM rules_alternative a"
        " JOIN rules_rule r ON r.id = a.rule_id"
        " WHERE a.is_active AND r.is_active AND a.lemma != ''"
        " AND a.lemma NOT LIKE '% %' AND a.lemma NOT LIKE '%~%'"
    ).fetchall()
    db.close()
    return flagged, alternatives


def flagged_forms(flagged, alternatives) -> list[tuple[str, str, str]]:
    found = []
    for lang, word in alternatives:
        if lang == "de":
            if german_adjective_takes_no_ending(word):
                continue
            forms = {
                decline_german_adjective(word, ending)
                for ending in ("e", "en", "er", "es", "em")
            }
        elif lang == "fr":
            forms = {
                agree_french_adjective(word, feminine, plural)
                for feminine in (False, True)
                for plural in (False, True)
            }
        else:
            continue
        for form in forms:
            lower = form.lower()
            if lower == word.lower():
                continue
            for term in {lower, lower[:-1], lower[:-2], lower.removesuffix("s")}:
                if term and term != word.lower() and term in flagged[lang]:
                    found.append((lang, word, form))
    return sorted(set(found))


def test_no_generated_form_is_an_offensive_term(rule_data):
    flagged, alternatives = rule_data
    assert flagged["de"] and flagged["fr"] and alternatives
    assert flagged_forms(flagged, alternatives) == []


def test_the_check_finds_a_slur_without_the_lists(rule_data, monkeypatch):
    # Without the invariable words "trans" declines to "transe".
    monkeypatch.setattr(adjectives, "GERMAN_INVARIABLE_ADJECTIVES", set())
    flagged, alternatives = rule_data
    assert ("de", "trans", "transe") in flagged_forms(flagged, alternatives)
