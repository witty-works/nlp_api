"""Which Wiktionary entries and forms bin/build_word_forms.py keeps."""

import gzip
import json

from bin.build_word_forms import collect


def extract(tmp_path, *entries):
    path = tmp_path / "extract.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps({"lang_code": "en", **entry}) + "\n")
    return path


def verb(senses, forms, **more):
    return {
        "word": "lead",
        "pos": "verb",
        "senses": [{"glosses": ["x"]}] * senses,
        "forms": [{"form": form, "tags": tags} for form, tags in forms],
        **more,
    }


def test_the_entry_with_the_most_senses_is_kept(tmp_path):
    path = extract(
        tmp_path,
        verb(2, [("leaded", ["past"])]),
        verb(21, [("led", ["past"]), ("leaded", ["archaic", "past"])]),
    )
    [entry] = collect(path, "en")[("lead", "verb")]
    # Archaic forms are left out; the order is Wiktionary's.
    assert entry["forms"] == [("led", ("past",))]


def test_entries_of_as_many_senses_are_all_kept(tmp_path):
    path = extract(
        tmp_path, verb(3, [("led", ["past"])]), verb(3, [("leaded", ["past"])])
    )
    assert len(collect(path, "en")[("lead", "verb")]) == 2


def test_a_sense_that_is_a_form_of_another_word_does_not_count(tmp_path):
    form_of = {
        "word": "found",
        "pos": "verb",
        "senses": [{"tags": ["form-of"]}] * 5,
        "forms": [],
    }
    own = dict(verb(1, [("founded", ["past"])]), word="found")
    [entry] = collect(extract(tmp_path, form_of, own), "en")[("found", "verb")]
    assert entry["forms"] == [("founded", ("past",))]


def test_markers_from_the_head_line(tmp_path):
    noun = {
        "word": "information",
        "pos": "noun",
        "senses": [{"tags": ["uncountable", "usually"]}],
        "head_templates": [
            {"expansion": "information (usually uncountable, plural informations)"}
        ],
        "forms": [{"form": "informations", "tags": ["plural"]}],
    }
    [entry] = collect(extract(tmp_path, noun), "en")[("information", "noun")]
    assert entry["markers"] == {"uncountable", "usually-uncountable"}


def test_an_entry_with_nothing_the_api_uses_is_left_out(tmp_path):
    # "is" leaves the lookup to "be", whose form it is.
    path = extract(tmp_path, dict(verb(1, []), word="is"))
    assert ("is", "verb") not in collect(path, "en")


def test_forms_that_are_not_forms_of_the_word_are_left_out(tmp_path):
    noun = {
        "word": "parent-to-be",
        "pos": "noun",
        "senses": [{"glosses": ["x"]}],
        "forms": [
            # Another word's plural, text, a suffix.
            {"form": "fathers-to-be", "tags": ["plural"]},
            {"form": '"parents" in all senses', "tags": ["plural"]},
            {"form": "-s", "tags": ["plural"]},
            {"form": "parents-to-be", "tags": ["plural"]},
        ],
    }
    [entry] = collect(extract(tmp_path, noun), "en")[("parent-to-be", "noun")]
    assert entry["forms"] == [("parents-to-be", ("plural",))]


def test_comparisons_with_more_and_most_are_kept(tmp_path):
    adjective = {
        "word": "fierce",
        "pos": "adj",
        "senses": [{"glosses": ["x"]}],
        "forms": [
            {"form": "fiercer", "tags": ["comparative"]},
            {"form": "more fierce", "tags": ["comparative"]},
        ],
    }
    [entry] = collect(extract(tmp_path, adjective), "en")[("fierce", "adj")]
    assert [form for form, _ in entry["forms"]] == ["fiercer", "more fierce"]


def test_the_letter_check_is_for_noun_plurals_only(tmp_path):
    be = dict(verb(1, [("are", ["plural", "present"]), ("was", ["past"])]), word="be")
    [entry] = collect(extract(tmp_path, be), "en")[("be", "verb")]
    assert [form for form, _ in entry["forms"]] == ["are", "was"]


def german(tmp_path, *entries):
    path = tmp_path / "de.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps({"lang_code": "de", "senses": [{"glosses": ["x"]}], **entry}) + "\n")
    return path


def forms(word, pos, rows):
    return {"word": word, "pos": pos, "forms": [{"form": form, "tags": tags} for form, tags in rows]}


def test_german_noun_keeps_cases_gender_and_pair(tmp_path):
    kunde = dict(
        forms(
            "Kunde",
            "noun",
            [
                ("Kundin", ["feminine"]),
                ("Kunde", ["nominative", "singular"]),
                ("Kunden", ["genitive", "plural"]),
                ("Kunden", ["genitive", "singular"]),
            ],
        ),
        tags=["masculine"],
    )
    [entry] = collect(german(tmp_path, kunde), "de")[("Kunde", "noun")]
    assert entry["markers"] == {"masculine"}
    assert entry["forms"] == [
        ("Kundin", ("feminine",)),
        ("Kunde", ("nominative", "singular")),
        ("Kunden", ("genitive", "plural")),
        ("Kunden", ("genitive", "singular")),
    ]


def test_german_verb_forms_lose_their_pronoun(tmp_path):
    arbeiten = forms(
        "arbeiten",
        "verb",
        [
            ("arbeite", ["present"]),
            ("gearbeitet", ["participle-2", "perfect"]),
            ("haben", ["auxiliary", "perfect"]),
            ("arbeite!", ["imperative", "singular"]),
            ("arbeitet!", ["imperative", "plural"]),
            ("zu arbeiten", ["active", "extended", "infinitive"]),
            ("gearbeitet zu haben", ["active", "extended", "infinitive", "perfect"]),
            ("arbeiten Sie!", ["imperative", "honorific", "present", "active"]),
            ("ich arbeite", ["first-person", "singular", "present", "active", "indicative"]),
            ("ich arbeite", ["first-person", "singular", "present", "active", "subjunctive-i"]),
            ("es wird gearbeitet", ["third-person", "singular", "present", "processual-passive", "indicative"]),
            ("er/sie/es arbeitet", ["third-person", "singular", "present", "active", "indicative"]),
            ("ich arbeitete", ["first-person", "singular", "past", "active", "subjunctive-ii"]),
            ("ich habe gearbeitet", ["first-person", "singular", "perfect", "active", "indicative"]),
        ],
    )
    [entry] = collect(german(tmp_path, arbeiten), "de")[("arbeiten", "verb")]
    assert entry["forms"] == [
        ("gearbeitet", ("participle-2", "perfect")),
        ("haben", ("auxiliary", "perfect")),
        ("arbeite", ("imperative", "singular")),
        ("arbeitet", ("imperative", "plural")),
        ("zu arbeiten", ("active", "extended", "infinitive")),
        ("arbeite", ("active", "first-person", "indicative", "present", "singular")),
        ("arbeitet", ("active", "indicative", "present", "singular", "third-person")),
        ("arbeitete", ("active", "first-person", "past", "singular", "subjunctive-ii")),
    ]


def test_a_separable_verb_keeps_its_particle(tmp_path):
    aufstehen = forms(
        "aufstehen",
        "verb",
        [
            ("sein", ["auxiliary", "perfect"]),
            ("aufzustehen", ["auxiliary", "auxiliary verb", "active", "extended", "infinitive"]),
            ("ich stehe auf", ["auxiliary", "first-person", "singular", "present", "active", "main-clause", "indicative"]),
            ("ich aufstehe", ["auxiliary", "first-person", "singular", "present", "active", "subordinate-clause", "indicative"]),
        ],
    )
    [entry] = collect(german(tmp_path, aufstehen), "de")[("aufstehen", "verb")]
    texts = [form for form, _ in entry["forms"]]
    assert texts == ["sein", "aufzustehen", "stehe auf"]


def test_german_superlative_without_am(tmp_path):
    schnell = forms(
        "schnell",
        "adj",
        [
            ("schnell", ["positive"]),
            ("schneller", ["comparative"]),
            ("am schnellsten", ["superlative"]),
            ("schneller", ["positive", "nominative", "strong", "singular", "masculine"]),
        ],
    )
    [entry] = collect(german(tmp_path, schnell), "de")[("schnell", "adj")]
    assert entry["forms"] == [("schneller", ("comparative",)), ("schnellsten", ("superlative",))]


def test_german_nouns_keep_every_entry_most_senses_first(tmp_path):
    # "der Kunde" (customer) and "die Kunde" (news): the person must stay.
    news = dict(forms("Kunde", "noun", [("Kunden", ["nominative", "plural"])]), tags=["feminine"])
    news["senses"] = [{"glosses": ["x"]}, {"glosses": ["y"]}]
    customer = dict(
        forms("Kunde", "noun", [("Kundin", ["feminine"]), ("Kunden", ["nominative", "plural"])]),
        tags=["masculine"],
    )
    entries = collect(german(tmp_path, customer, news), "de")[("Kunde", "noun")]
    assert [entry["markers"] for entry in entries] == [{"feminine"}, {"masculine"}]


def test_a_german_adjective_without_comparison_is_kept(tmp_path):
    # "absolut" is not compared; the API needs to know it is an adjective.
    absolut = forms("absolut", "adj", [("absolut", ["positive"])])
    [entry] = collect(german(tmp_path, absolut), "de")[("absolut", "adj")]
    assert entry["forms"] == []


def test_a_german_noun_form_in_another_case_is_left_out(tmp_path):
    # German Wiktionary's table for "Stutz" yields "der" as a genitive
    # plural: an article, not a form.
    stutz = forms(
        "Stutz",
        "noun",
        [("Stutz", ["nominative", "singular"]), ("der", ["genitive", "plural"])],
    )
    [entry] = collect(german(tmp_path, stutz), "de")[("Stutz", "noun")]
    assert entry["forms"] == [("Stutz", ("nominative", "singular"))]


def french(tmp_path, *entries):
    path = tmp_path / "fr.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps({"lang_code": "fr", "senses": [{"glosses": ["x"]}], **entry}) + "\n")
    return path


def test_french_noun_keeps_plural_and_feminine(tmp_path):
    ingenieur = dict(
        forms(
            "ingénieur",
            "noun",
            [
                ("ingénieurs", ["plural"]),
                ("ingénieure", ["feminine"]),
                ("ingénieuse", ["feminine"]),
                ("ingéniaire", ["neuter"]),
                ("ingénieur·e", None),
            ],
        ),
        tags=["masculine"],
    )
    [entry] = collect(french(tmp_path, ingenieur), "fr")[("ingénieur", "noun")]
    assert entry["markers"] == {"masculine"}
    assert entry["forms"] == [
        ("ingénieurs", ("plural",)),
        ("ingénieure", ("feminine",)),
        ("ingénieuse", ("feminine",)),
    ]


def test_french_adjective_keeps_gender_and_number(tmp_path):
    actif = forms(
        "actif",
        "adj",
        [
            ("actifs", ["plural", "masculine"]),
            ("active", ["singular", "feminine"]),
            ("actives", ["plural", "feminine"]),
        ],
    )
    [entry] = collect(french(tmp_path, actif), "fr")[("actif", "adj")]
    assert entry["forms"] == [
        ("actifs", ("masculine", "plural")),
        ("active", ("feminine", "singular")),
        ("actives", ("feminine", "plural")),
    ]


def test_french_adjective_marked_invariable(tmp_path):
    chic = dict(forms("chic", "adj", []), tags=["feminine", "invariable", "masculine"])
    [entry] = collect(french(tmp_path, chic), "fr")[("chic", "adj")]
    assert entry["markers"] == {"feminine", "invariable", "masculine"}


def test_french_adjective_without_forms_is_kept(tmp_path):
    # "trans" lists no forms; the entry stays, for its markers and for
    # corrections to apply to.
    [entry] = collect(french(tmp_path, forms("trans", "adj", [])), "fr")[("trans", "adj")]
    assert entry["forms"] == []
    assert entry["markers"] == set()


def test_french_nouns_keep_every_entry_most_senses_first(tmp_path):
    # "chef": the entry with "cheffe" has fewer senses, and must stay.
    plain = dict(forms("chef", "noun", [("chefs", ["plural"])]), tags=["masculine"])
    plain["senses"] = [{"glosses": ["x"]}, {"glosses": ["y"]}]
    person = dict(
        forms("chef", "noun", [("chefs", ["plural"]), ("cheffe", ["feminine"])]),
        tags=["feminine", "masculine"],
    )
    entries = collect(french(tmp_path, person, plain), "fr")[("chef", "noun")]
    assert [entry["markers"] for entry in entries] == [{"masculine"}, {"feminine", "masculine"}]


def test_french_verbs_are_not_kept(tmp_path):
    lever = forms("lever", "verb", [("lève", ["indicative", "present"])])
    assert collect(french(tmp_path, lever), "fr") == {}


def test_a_french_form_of_several_words_is_left_out(tmp_path):
    binaire = forms(
        "non-binaire",
        "adj",
        [("non-binaires", ["plural"]), ("non binaires", ["plural"])],
    )
    [entry] = collect(french(tmp_path, binaire), "fr")[("non-binaire", "adj")]
    assert entry["forms"] == [("non-binaires", ("plural",))]


def test_french_adjectives_keep_every_entry_most_senses_first(tmp_path):
    # "marron": the colour does not change, the other sense ("un médecin
    # marron") does; the colour has fewer senses and must stay.
    other = forms("marron", "adj", [("marronne", ["feminine", "singular"])])
    other["senses"] = [{"glosses": ["x"]}, {"glosses": ["y"]}]
    colour = dict(forms("marron", "adj", []), tags=["invariable"])
    entries = collect(french(tmp_path, colour, other), "fr")[("marron", "adj")]
    assert [entry["markers"] for entry in entries] == [set(), {"invariable"}]


def test_french_typographic_forms_are_left_out(tmp_path):
    # Wiktionary lists the abbreviation "1ʳᵉ" for "1er" and "Cᵉ" for "ce".
    first = forms("1er", "adj", [("1ʳᵉ", ["feminine", "singular"]), ("1res", ["feminine", "plural"])])
    ce = forms("ce", "adj", [("Cᵉ", ["feminine", "singular"])])
    kept = collect(french(tmp_path, first, ce), "fr")
    assert kept[("1er", "adj")][0]["forms"] == [("1res", ("feminine", "plural"))]
    assert kept[("ce", "adj")][0]["forms"] == []


def test_a_french_form_that_is_the_word_gives_its_markers(tmp_path):
    # Since wiktextract #1753 the extract keeps a table's cell for the word
    # itself, with the table's headers: "trans" under "Invariable" (fr-inv),
    # "witzig" also under "Masculin et féminin".
    trans = forms("trans", "adj", [("trans", ["invariable"])])
    witzig = forms("witzig", "adj", [("witzig", ["feminine", "invariable", "masculine"])])
    data = collect(french(tmp_path, trans, witzig), "fr")
    [entry] = data[("trans", "adj")]
    assert entry["markers"] == {"invariable"}
    assert entry["forms"] == []
    [entry] = data[("witzig", "adj")]
    assert entry["markers"] == {"feminine", "invariable", "masculine"}


def test_a_french_form_that_is_the_word_gives_no_gender_alone(tmp_path):
    # "animal" heads its own table as the masculine singular; that does not
    # make the adjective one of one gender.
    animal = forms(
        "animal",
        "adj",
        [("animal", ["masculine", "singular"]), ("animale", ["feminine", "singular"])],
    )
    [entry] = collect(french(tmp_path, animal), "fr")[("animal", "adj")]
    assert entry["markers"] == set()
    assert entry["forms"] == [("animale", ("feminine", "singular"))]


def test_a_french_noun_singular_and_plural_is_invariable(tmp_path):
    # "corps" is tagged singular and plural ({{sp}}); in the extract of
    # wiktextract #1753 the fr-inv cell for the word says so too.
    corps = dict(forms("corps", "noun", []), tags=["masculine", "plural", "singular"])
    souris = forms("souris", "noun", [("souris", ["plural", "singular"])])
    data = collect(french(tmp_path, corps, souris), "fr")
    assert data[("corps", "noun")][0]["markers"] == {"invariable", "masculine"}
    assert data[("souris", "noun")][0]["markers"] == {"invariable"}
    assert data[("souris", "noun")][0]["forms"] == []


def test_a_french_adjective_singular_and_plural_is_not_invariable(tmp_path):
    # "frais": the masculine cell spans both numbers; "fraîche" still differs.
    frais = forms(
        "frais",
        "adj",
        [("frais", ["masculine", "plural", "singular"]), ("fraîche", ["feminine", "singular"])],
    )
    [entry] = collect(french(tmp_path, frais), "fr")[("frais", "adj")]
    assert entry["markers"] == set()


def test_a_french_job_category_marks_a_person(tmp_path):
    enseignant = dict(
        forms("enseignant", "noun", [("enseignants", ["plural"])]),
        tags=["masculine"],
        categories=["Métiers de l’éducation en français", "Noms communs en français"],
    )
    [entry] = collect(french(tmp_path, enseignant), "fr")[("enseignant", "noun")]
    assert "person" in entry["markers"]


def test_a_french_person_category_on_a_sense_marks_a_person(tmp_path):
    capitaine = forms("capitaine", "noun", [("capitaines", ["plural"])])
    capitaine["senses"] = [
        {"glosses": ["x"], "categories": ["Mots masculins en français pouvant désigner des femmes"]}
    ]
    [entry] = collect(french(tmp_path, capitaine), "fr")[("capitaine", "noun")]
    assert "person" in entry["markers"]


def test_an_animal_with_a_counterpart_is_not_a_person(tmp_path):
    chien = dict(
        forms("chien", "noun", [("chiens", ["plural"]), ("chienne", ["feminine"])]),
        tags=["masculine"],
        categories=["Mammifères en français"],
    )
    [entry] = collect(french(tmp_path, chien), "fr")[("chien", "noun")]
    assert "person" not in entry["markers"]


def test_a_collective_noun_is_not_a_person(tmp_path):
    personnel = dict(
        forms("personnel", "noun", []), tags=["masculine"], categories=["Noms collectifs en français"]
    )
    [entry] = collect(french(tmp_path, personnel), "fr")[("personnel", "noun")]
    assert "person" not in entry["markers"]


def test_a_job_category_of_another_language_is_not_used(tmp_path):
    word = dict(forms("baker", "noun", []), categories=["Métiers en anglais"])
    entries = collect(french(tmp_path, word), "fr").get(("baker", "noun"), [])
    assert all("person" not in entry["markers"] for entry in entries)


def test_an_empty_form_of_a_french_entry_without_a_word_is_no_cell_of_its_own():
    from bin.build_word_forms import entry_of

    kept = entry_of({"pos": "noun", "forms": [{"tags": ["masculine", "feminine"]}]}, "fr")
    assert kept["markers"] == set()
