"""Person and group classes from Wiktionary's definitions
(bin/build_person_classes.py)."""

from bin.build_person_classes import classify, features, signals


def entry(word, lang, *glosses, forms=(), tags=(), topics=()):
    return features(
        {
            "word": word,
            "pos": "noun",
            "lang_code": lang,
            "tags": list(tags),
            "forms": [{"form": form, "tags": form_tags} for form, form_tags in forms],
            "senses": [{"glosses": [gloss], "topics": list(topics)} for gloss in glosses],
        },
        lang,
    )


def classes(lang, *entries, frequent=(), strict=(), first=(), non_person=()):
    by_word = {}
    for e in entries:
        by_word.setdefault(e["w"], []).append(e)
    found = signals(lang, by_word, set(), set(non_person))
    return classify(
        lang,
        found,
        lambda word: 5.0 if word in frequent else 1.0,
        set(strict),
        set(first),
    )


def test_a_definition_of_a_person_counts():
    found = classes(
        "en",
        entry("glassblower", "en", "A person who blows glass."),
        entry("idea", "en", "A thought or notion."),
    )
    assert found == {"glassblower": "person"}


def test_a_definition_of_persons_or_things_does_not_count():
    assert classes("en", entry("inhibitor", "en", "One who, or that which, inhibits.")) == {}


def test_a_device_sense_rules_out_the_person():
    found = classes(
        "en",
        entry("monitor", "en", "A person who watches over something.", "An electronic device that displays images."),
    )
    assert found == {}


def test_a_frequent_word_with_a_rare_person_sense_is_no_person():
    # "computer": the person sense comes first in Wiktionary, but nothing
    # else confirms the frequent word.
    computer = entry("computer", "en", "A person employed to perform computations.", "A programmable machine.")
    assert classes("en", computer, frequent={"computer"}) == {}


def test_a_frequent_word_needs_a_second_source():
    teacher = entry("teacher", "en", "A person who teaches.")
    assert classes("en", teacher, frequent={"teacher"}) == {}
    assert classes("en", teacher, frequent={"teacher"}, first={"teacher"}) == {"teacher": "person"}
    assert classes("en", teacher, frequent={"teacher"}, strict={"teacher"}) == {"teacher": "person"}


def test_an_animal_is_no_person():
    found = classes("de", entry("Hund", "de", "Haustier, ein Säugetier aus der Familie der Hunde"))
    assert found == {}


def test_a_homonym_of_another_meaning_rules_out_the_person():
    # "der Leiter" (leader) and "die Leiter" (ladder).
    found = classes(
        "de",
        entry("Leiter", "de", "Person, die etwas leitet", tags=["masculine"]),
        entry("Leiter", "de", "Gerät zum Steigen aus zwei Holmen", tags=["feminine"]),
    )
    assert found == {}


def test_german_definitions_and_their_regular_counterpart():
    found = classes(
        "de",
        entry("Lehrer", "de", "Person, die an einer Schule unterrichtet", forms=[("Lehrerin", ["feminine"])]),
        entry("Lehrerin", "de", "weibliche Person, die an einer Schule unterrichtet"),
    )
    assert found == {"Lehrer": "person", "Lehrerin": "person"}


def test_a_counterpart_of_another_word_does_not_confirm_a_frequent_word():
    # "Krankenpfleger" is no regular counterpart of "Krankenschwester".
    nurse = entry(
        "Krankenschwester",
        "de",
        "Person, die Kranke pflegt",
        forms=[("Krankenpfleger", ["masculine"])],
    )
    assert classes("de", nurse, frequent={"krankenschwester"}) == {}


def test_a_french_definition_with_celui_qui():
    found = classes("fr", entry("pâtissier", "fr", "Celui qui fait de la pâtisserie."))
    assert found == {"pâtissier": "person"}


def test_a_definition_that_is_no_person():
    found = classes("fr", entry("nord", "fr", "Celui des points cardinaux qui est opposé au sud."))
    # "Celui des points cardinaux" names a point, not a person.
    assert found == {}


def test_a_group_of_people():
    found = classes(
        "en",
        entry("staff", "en", "A group of people who work together."),
        entry("bouquet", "en", "A bunch of flowers."),
    )
    assert found == {"staff": "group"}


def test_derjenige_needs_a_relative_clause_of_a_person():
    found = classes(
        "de",
        entry("Abbiegespur", "de", "diejenige Spur einer Fahrbahn, die zum Abbiegen dient"),
        entry("Gönner", "de", "derjenige, der jemanden fördert"),
    )
    assert found == {"Gönner": "person"}


def test_a_scientific_name_has_no_person_head():
    # "Nom scientifique du calmar": the head is "nom", not "scientifique".
    found = classes(
        "fr",
        entry("scientifique", "fr", "Personne qui pratique les sciences."),
        entry("loligo", "fr", "Nom scientifique du calmar."),
    )
    assert found == {"scientifique": "person"}


def test_individual_and_native_as_adjectives_are_no_person():
    found = classes(
        "en",
        entry("headlamp", "en", "An individual headlight."),
        entry("halite", "en", "Native salt; rock salt."),
        entry("Parisian", "en", "A native of Paris."),
        entry("Mallorcan", "en", "A native or inhabitant of Mallorca."),
        entry("Cherokee", "en", "A Native American of the Cherokee people."),
        entry("soloist", "en", "An individual who performs alone."),
    )
    assert found == {"Parisian": "person", "Mallorcan": "person", "Cherokee": "person", "soloist": "person"}


def test_an_agent_noun_that_is_also_an_object_or_machine_is_no_person():
    found = classes(
        "en",
        entry("eraser", "en", "One who erases.", "An object used to erase something written."),
        entry("grinder", "en", "One who grinds something.", "Any of various machines or devices that grind things."),
        entry("filler", "en", "One who fills.", "Something added to fill a space."),
        entry("baker", "en", "A person who bakes bread."),
    )
    assert found == {"baker": "person"}


def test_quelqu_un_des_is_one_of_some_things():
    found = classes("fr", entry("ganglion", "fr", "Quelqu’un des divers organes qui ont l’apparence de petits paquets."))
    assert found == {}


def test_a_head_that_is_also_a_thing_does_not_make_a_person():
    # "avertisseur", "cuisinière": a person, and a device.
    found = classes(
        "fr",
        entry("avertisseur", "fr", "Celui qui avertit."),
        entry("cuisinière", "fr", "Celle qui fait la cuisine."),
        entry("klaxon", "fr", "Avertisseur sonore généralement électrique qui équipe un véhicule."),
        entry("gazinière", "fr", "Cuisinière fonctionnant au gaz."),
    )
    assert found == {"avertisseur": "person", "cuisinière": "person"}
