"""Collective nouns from Witty's files (training_data/word_forms/witty) in
the rows built from the word data, which the API uses for nouns the rule
tables lack. The nouns here are also in the tables, which the API still
reads first."""

from app.french_forms import declension as french_declension
from app.german_forms import declension as german_declension
from app.models import BasicWordType


def test_a_french_row_gets_witty_collectives():
    assert french_declension("professeur")["collective_noun"] == "professorat"


def test_a_german_row_gets_witty_collectives():
    forms = german_declension("Unterstützer", BasicWordType.NOUN)
    assert (forms["collective_noun"], forms["collective_noun_2"]) == ("Unterstützende", None)


def test_a_noun_without_witty_row_has_none():
    assert french_declension("pâtissier")["collective_noun"] is None


def test_a_second_collective_goes_to_the_second_column():
    forms = german_declension("Mitarbeiter", BasicWordType.NOUN)
    assert (forms["collective_noun"], forms["collective_noun_2"]) == ("Mitarbeiterschaft", "Mitarbeitende")
