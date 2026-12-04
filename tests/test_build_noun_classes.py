"""Which noun classes bin/build_noun_classes.py takes from the sources."""

from collections import Counter

import pytest

from bin.build_noun_classes import ili_lexfiles, wordnet_classes, write_classes

HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<LexicalResource xmlns:dc="https://globalwordnet.github.io/schemas/dc/">\n'
    '<Lexicon id="x" label="x" language="en" email="x" license="x" version="1">\n'
)
TAIL = "</Lexicon>\n</LexicalResource>\n"


def lmf(tmp_path, name, entries, synsets, prolog=""):
    """An LMF file: ``entries`` are (lemma, pos, [synset ids]); ``synsets``
    are (id, ili, attributes) with the lexfile attribute as the source
    writes it."""
    body = []
    for number, (lemma, pos, senses) in enumerate(entries):
        body.append(f'<LexicalEntry id="e{number}"><Lemma writtenForm="{lemma}" partOfSpeech="{pos}"/>')
        body.extend(f'<Sense id="e{number}-{s}" synset="{s}"/>' for s in senses)
        body.append("</LexicalEntry>")
    for synset, ili, attributes in synsets:
        body.append(f'<Synset id="{synset}" ili="{ili}" partOfSpeech="n" {attributes}/>')
    path = tmp_path / name
    head = HEAD.replace("<LexicalResource", prolog + "<LexicalResource", 1) if prolog else HEAD
    path.write_text(head + "\n".join(body) + "\n" + TAIL, encoding="utf-8")
    return path


def test_oewn_counts_senses_per_class(tmp_path):
    path = lmf(
        tmp_path,
        "oewn.xml",
        [("teacher", "n", ["s1", "s2"])],
        [("s1", "i1", 'lexfile="noun.person"'), ("s2", "i2", 'lexfile="noun.person"')],
    )
    assert wordnet_classes(path) == {"teacher": Counter({"person": 2})}


def test_odenet_reads_dc_subject(tmp_path):
    path = lmf(
        tmp_path,
        "odenet.xml",
        [("Leiter", "n", ["s1", "s2"])],
        [("s1", "i1", 'dc:subject="noun.person"'), ("s2", "i2", 'dc:subject="noun.artifact"')],
    )
    assert wordnet_classes(path) == {"Leiter": Counter({"person": 1, "thing": 1})}


def oewn(tmp_path):
    return lmf(
        tmp_path,
        "oewn.xml",
        [("teacher", "n", ["o1"]), ("idea", "n", ["o2"])],
        [("o1", "i1", 'lexfile="noun.person"'), ("o2", "i2", 'lexfile="noun.cognition"')],
    )


def test_odenet_without_dc_subject_takes_the_lexfile_by_ili(tmp_path):
    path = lmf(tmp_path, "odenet.xml", [("Lehrer", "n", ["s1"])], [("s1", "i1", "")])
    assert wordnet_classes(path, ili_lexfiles(oewn(tmp_path))) == {"Lehrer": Counter({"person": 1})}


def test_wolf_takes_the_lexfile_by_ili(tmp_path):
    path = lmf(
        tmp_path,
        "wolf.xml",
        [("enseignant", "n", ["s1"]), ("idée", "n", ["s2"]), ("inconnu", "n", ["s3"])],
        [("s1", "i1", ""), ("s2", "i2", ""), ("s3", "i999", "")],
    )
    # A synset whose ILI OEWN lacks gives no class.
    assert wordnet_classes(path, ili_lexfiles(oewn(tmp_path))) == {
        "enseignant": Counter({"person": 1}),
        "idée": Counter({"abstract": 1}),
    }


def test_only_nouns_are_kept(tmp_path):
    path = lmf(
        tmp_path,
        "oewn.xml",
        [("teach", "v", ["s1"]), ("teacher", "n", ["s2"])],
        [("s1", "i1", 'lexfile="verb.communication"'), ("s2", "i2", 'lexfile="noun.person"')],
    )
    assert list(wordnet_classes(path)) == ["teacher"]


def test_multiword_lemmas_are_left_out(tmp_path):
    path = lmf(
        tmp_path,
        "oewn.xml",
        [("head teacher", "n", ["s1"]), ("teacher", "n", ["s1"])],
        [("s1", "i1", 'lexfile="noun.person"')],
    )
    assert list(wordnet_classes(path)) == ["teacher"]


def test_a_lemma_with_a_reserved_character_is_skipped(tmp_path):
    path = lmf(
        tmp_path,
        "oewn.xml",
        [("a;b", "n", ["s1"]), ("a:b", "n", ["s1"]), ("teacher", "n", ["s1"])],
        [("s1", "i1", 'lexfile="noun.person"')],
    )
    assert list(wordnet_classes(path)) == ["teacher"]


def test_a_file_declaring_an_entity_is_refused(tmp_path):
    path = lmf(
        tmp_path,
        "oewn.xml",
        [("teacher", "n", ["s1"])],
        [("s1", "i1", 'lexfile="noun.person"')],
        prolog='<!DOCTYPE LexicalResource [<!ENTITY a "aaaa">]>\n',
    )
    with pytest.raises(ValueError, match="ENTITY"):
        wordnet_classes(path)


def test_the_file_lists_classes_most_senses_first(tmp_path):
    out = tmp_path / "out.tsv.gz"
    write_classes(
        out,
        {"Leiter": Counter({"thing": 1, "person": 2}), "Arzt": Counter({"person": 1})},
        ["# header"],
    )
    import gzip

    lines = gzip.open(out, "rt", encoding="utf-8").read().splitlines()
    assert lines == ["# header", "Arzt\tnoun\tperson:1", "Leiter\tnoun\tperson:2;thing:1"]
    # Readable by all, as a committed file is.
    assert out.stat().st_mode & 0o777 == 0o644


def test_a_lemma_must_start_with_a_letter(tmp_path):
    # WOLF lists "+", "-520" and the suffix "-ée" as nouns.
    path = lmf(
        tmp_path,
        "wolf.xml",
        [("+", "n", ["s1"]), ("-520", "n", ["s1"]), ("-ée", "n", ["s1"]), ("élève", "n", ["s1"])],
        [("s1", "i1", 'lexfile="noun.person"')],
    )
    assert list(wordnet_classes(path)) == ["élève"]
