"""The word-form data built from Wiktionary (app/word_forms.py)."""

import gzip
import os
import stat

import pytest

from app.word_forms import WordForms, build

ROWS = """\
# A test file in the format of training_data/word_forms/<lang>.tsv.gz.
child\tnoun\t\tchildren:plural
Muslim\tnoun\t\tMuslims:plural
lead\tverb\t\tleads:present.singular.third-person;led:participle.past.third-person
"""


def write(directory, rows=ROWS):
    path = directory / "xx.tsv.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(rows)
    return path


def test_an_entry_and_its_forms(tmp_path):
    write(tmp_path)
    data = WordForms("xx", tmp_path)
    [entry] = data.entries("child", "noun")
    assert entry.forms == (("children", frozenset({"plural"})),)
    assert data.entries("child", "verb") == ()
    assert data.entries("zzyzzx", "noun") == ()


def test_entries_of_as_many_senses_keep_their_order(tmp_path):
    write(tmp_path, ROWS + "sun\tnoun\t\tsuns:plural\nsun\tnoun\t\tsun:plural\n")
    data = WordForms("xx", tmp_path)
    assert [entry.forms[0][0] for entry in data.entries("sun", "noun")] == [
        "suns",
        "sun",
    ]
    # A form of both is one form.
    assert data.lemmas_of("suns", "noun") == [("sun", frozenset({"plural"}))]


def test_a_word_is_found_in_lower_case_or_capitalised(tmp_path):
    write(tmp_path)
    data = WordForms("xx", tmp_path)
    assert data.entries("CHILD", "noun")[0].word == "child"
    assert data.entries("muslim", "noun")[0].word == "Muslim"


def test_a_form_leads_to_its_word(tmp_path):
    write(tmp_path)
    data = WordForms("xx", tmp_path)
    assert data.lemmas_of("led", "verb") == [
        ("lead", frozenset({"participle", "past", "third-person"}))
    ]
    assert data.lemmas_of("children", "noun") == [("child", frozenset({"plural"}))]
    # A word is not a form of itself.
    assert data.lemmas_of("child", "noun") == []


def test_the_cache_is_rebuilt_when_the_data_changes(tmp_path):
    source = write(tmp_path)
    WordForms("xx", tmp_path)
    cache = tmp_path / "xx.sqlite"
    # Only its owner reads it: the image builds it as the user that runs
    # the API (see the Dockerfile).
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600
    write(tmp_path, ROWS + "thief\tnoun\t\tthieves:plural\n")
    newer = cache.stat().st_mtime + 10
    os.utime(source, (newer, newer))
    assert WordForms("xx", tmp_path).entries("thief", "noun")


def test_the_cache_is_rebuilt_when_the_data_changes_with_an_older_time(tmp_path):
    # A copy that keeps file times (cp -p, rsync) can make the data look
    # older than the cache; its content decides.
    source = write(tmp_path)
    WordForms("xx", tmp_path)
    cache = tmp_path / "xx.sqlite"
    write(tmp_path, ROWS + "thief\tnoun\t\tthieves:plural\n")
    older = cache.stat().st_mtime - 100
    os.utime(source, (older, older))
    assert WordForms("xx", tmp_path).entries("thief", "noun")


def test_build_leaves_no_partial_file(tmp_path):
    write(tmp_path, "child\tnoun\n")  # a broken row
    with pytest.raises(ValueError):
        build("xx", tmp_path, tmp_path / "xx.sqlite")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["xx.tsv.gz"]


def test_a_directory_with_uri_characters(tmp_path):
    directory = tmp_path / "a?b#c%d"
    directory.mkdir()
    write(directory)
    assert WordForms("xx", directory).entries("child", "noun")


CORRECTION_HEADER = "source\tword\tpos\tfield\taction\tvalue\treport\treason\n"
WITTY_HEADER = "word\tclass\tcollective\tfeminine\tmasculine\tgenders\tnote\n"
NO_CHILDREN = "wiktionary\tchild\tnoun\tplural\tremove\tchildren\thttps://example.org/r\treason\n"


def correct(directory, rows):
    (directory / "corrections").mkdir(exist_ok=True)
    path = directory / "corrections" / "xx.tsv"
    path.write_text(CORRECTION_HEADER + rows, encoding="utf-8")
    return path


def witty(directory, rows):
    (directory / "witty").mkdir(exist_ok=True)
    path = directory / "witty" / "xx.tsv"
    path.write_text(WITTY_HEADER + rows, encoding="utf-8")
    return path


def test_a_correction_changes_the_entry_and_its_forms(tmp_path):
    write(tmp_path)
    correct(tmp_path, NO_CHILDREN)
    data = WordForms("xx", tmp_path)
    [entry] = data.entries("child", "noun")
    assert entry.forms == ()
    # Removed means "not suggested": in a user's text "children" is still
    # read as the plural of "child".
    assert data.lemmas_of("children", "noun") == [("child", frozenset({"plural"}))]
    # Other words are as in the source.
    assert data.lemmas_of("led", "verb")


def test_a_correction_adds_an_entry_the_source_lacks(tmp_path):
    write(tmp_path)
    correct(
        tmp_path,
        "wiktionary\tzzyzzx\tnoun\tplural\tset\tzzyzzxes\thttps://example.org/r\treason\n",
    )
    data = WordForms("xx", tmp_path)
    assert data.entries("zzyzzx", "noun")[0].forms == (("zzyzzxes", frozenset({"plural"})),)
    assert data.lemmas_of("zzyzzxes", "noun") == [("zzyzzx", frozenset({"plural"}))]


def test_the_cache_is_rebuilt_when_only_a_correction_changes(tmp_path):
    write(tmp_path)
    WordForms("xx", tmp_path)
    path = correct(tmp_path, NO_CHILDREN)
    older = (tmp_path / "xx.sqlite").stat().st_mtime - 100
    os.utime(path, (older, older))
    assert WordForms("xx", tmp_path).entries("child", "noun")[0].forms == ()


def test_a_language_without_hand_edited_files_builds_and_notices_one_added(tmp_path):
    write(tmp_path)
    assert WordForms("xx", tmp_path).witty_noun("child") is None
    witty(tmp_path, "child\tperson\t\t\t\t\tnote\n")
    noun = WordForms("xx", tmp_path).witty_noun("child")
    assert noun.noun_class == "person"
    assert noun.genders == frozenset()


def test_a_witty_noun_is_kept_as_written(tmp_path):
    write(tmp_path)
    witty(tmp_path, "ingénieur\tperson\t\tingénieure\t\tfeminine;masculine\tnote, with: text\n")
    noun = WordForms("xx", tmp_path).witty_noun("ingénieur")
    assert (noun.feminine, noun.genders, noun.note) == (
        "ingénieure",
        frozenset({"feminine", "masculine"}),
        "note, with: text",
    )
    assert WordForms("xx", tmp_path).witty_noun("Ingénieur") is None


@pytest.mark.parametrize("bad", ["corrections", "witty"])
def test_an_invalid_hand_edited_file_leaves_no_cache(tmp_path, bad):
    write(tmp_path)
    if bad == "corrections":
        correct(tmp_path, NO_CHILDREN.replace("children", "chil;dren"))
    else:
        witty(tmp_path, "child\tpeople\t\t\t\t\tnote\n")
    with pytest.raises(ValueError):
        WordForms("xx", tmp_path)
    assert not (tmp_path / "xx.sqlite").exists()


def test_word_data_that_cannot_be_built_leaves_the_api_without_it(tmp_path, monkeypatch, caplog):
    # A container run as another user, or a read-only directory: the API
    # carries on without the word data (the rule tables and the ending
    # rules still answer) and says so once, instead of failing every
    # request that needs a form.
    import app.word_forms as module

    monkeypatch.setattr(module, "_LOADED", {})

    def refuse(*args, **kwargs):
        raise PermissionError("read-only")

    monkeypatch.setattr(module, "WordForms", refuse)
    with caplog.at_level("ERROR", logger="nlp_api"):
        first = module.word_forms("en")
        second = module.word_forms("en")
    assert first is second
    assert first.entries("teacher", "noun") == ()
    assert first.lemmas_of("teachers", "noun") == []
    assert len([r for r in caplog.records if "word forms" in r.getMessage()]) == 1


def test_nouns_and_their_forms_are_found_in_lower_case(tmp_path):
    write(
        tmp_path,
        ROWS + "Kunde\tnoun\tmasculine\tKundin:feminine;Kunden:genitive.singular\n",
    )
    data = WordForms("xx", tmp_path)
    assert data.noun_lemmas("kunden") == ["Kunde"]
    assert data.noun_lemmas("children") == ["child"]
    # A counterpart is a noun of its own.
    assert data.noun_lemmas("kundin") == []
    # Verbs are not nouns.
    assert data.noun_lemmas("led") == []
