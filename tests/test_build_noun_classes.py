"""Which noun classes bin/build_noun_classes.py takes from the sources."""

from collections import Counter

import pytest

from bin.build_noun_classes import ili_lexfiles, named_ilis, wordnet_classes, write_classes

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


def test_the_file_has_the_permissions_of_any_new_file(tmp_path):
    import os

    out = tmp_path / "out.tsv.gz"
    write_classes(out, {"Arzt": Counter({"person": 1})}, ["# header"])
    umask = os.umask(0)
    os.umask(umask)
    assert out.stat().st_mode & 0o777 == 0o666 & ~umask


def test_the_file_depends_on_its_content_only(tmp_path):
    first, second = tmp_path / "a" / "en.tsv.gz", tmp_path / "b" / "en.tsv.gz"
    for out in (first, second):
        write_classes(out, {"Arzt": Counter({"person": 1})}, ["# header"])
    assert first.read_bytes() == second.read_bytes()
    assert b"en.tsv" in first.read_bytes()[:32]


def test_a_lemma_must_start_with_a_letter(tmp_path):
    # WOLF lists "+", "-520" and the suffix "-ée" as nouns.
    path = lmf(
        tmp_path,
        "wolf.xml",
        [("+", "n", ["s1"]), ("-520", "n", ["s1"]), ("-ée", "n", ["s1"]), ("élève", "n", ["s1"])],
        [("s1", "i1", 'lexfile="noun.person"')],
    )
    assert list(wordnet_classes(path)) == ["élève"]


# Wikidata: ``fetch`` takes a SPARQL query and returns its JSON results.

from bin.build_noun_classes import (  # noqa: E402
    build_wikidata,
    cached,
    http_fetch,
    wikidata_classes,
)

PERSON, GROUP, OCCUPATION = "Q215627", "Q16334295", "Q12737077"


def uri(qid):
    return {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"}


def fake_wikidata(senses, parents, fail_on=None):
    """``senses``: (lemma, sense, item or None); ``parents``: item ->
    [(kind, parent)] with kind "sub" or "inst"."""
    calls = []

    def fetch(query):
        calls.append(query)
        if fail_on is not None and len(calls) == fail_on:
            raise RuntimeError("batch failed")
        if "ontolex:sense" in query:
            rows = []
            for lemma, sense, item in senses:
                row = {"lemma": {"type": "literal", "value": lemma}, "sense": {"type": "uri", "value": sense}}
                if item:
                    row["item"] = uri(item)
                rows.append(row)
            return {"results": {"bindings": rows}}
        rows = []
        for qid, pairs in parents.items():
            if f"wd:{qid} " in query or f"wd:{qid}}}" in query:
                rows += [{"x": uri(qid), "p": uri(p), "kind": {"type": "literal", "value": k}} for k, p in pairs]
        return {"results": {"bindings": rows}}

    fetch.calls = calls
    return fetch


def test_wikidata_counts_senses_by_item_class():
    fetch = fake_wikidata(
        [("enseignant", "S1", "Q37226"), ("équipe", "S2", "Q327245"), ("chaise", "S3", "Q15026")],
        {
            # teacher: an occupation; also a subclass of educator, a person.
            "Q37226": [("inst", "Q28640"), ("sub", "Q974144")],
            "Q28640": [("sub", OCCUPATION)],
            "Q974144": [("sub", PERSON)],
            "Q327245": [("sub", GROUP)],
            "Q15026": [("sub", "Q14745")],
        },
    )
    assert wikidata_classes(fetch) == {
        "enseignant": Counter({"person": 1}),
        "équipe": Counter({"group": 1}),
        "chaise": Counter({"thing": 1}),
    }


def test_an_instance_of_an_occupation_is_a_person():
    fetch = fake_wikidata(
        [("boulanger", "S1", "Q160131")],
        {"Q160131": [("inst", "Q28640")], "Q28640": [("sub", OCCUPATION)]},
    )
    assert wikidata_classes(fetch) == {"boulanger": Counter({"person": 1})}


def test_a_sense_without_item_counts_nothing():
    fetch = fake_wikidata([("mot", "S1", None)], {})
    assert wikidata_classes(fetch) == {}


def test_an_item_id_that_is_not_a_qid_is_refused():
    fetch = fake_wikidata([("mot", "S1", "Q1 } DROP")], {})
    with pytest.raises(ValueError, match="item"):
        wikidata_classes(fetch)


def test_a_failed_batch_writes_no_file(tmp_path):
    out = tmp_path / "fr.tsv.gz"
    fetch = fake_wikidata([("enseignant", "S1", "Q37226")], {"Q37226": [("sub", PERSON)]}, fail_on=2)
    with pytest.raises(RuntimeError):
        build_wikidata(out, fetch)
    assert not out.exists()


class Response:
    def __init__(self, status, body=b"", content_type="application/sparql-results+json", retry_after=None):
        self.status = status
        self.body = body
        self.headers = {"Content-Type": content_type}
        if retry_after is not None:
            self.headers["Retry-After"] = retry_after

    def read(self):
        return self.body


def test_a_429_waits_for_retry_after():
    responses = [Response(429, retry_after="1"), Response(200, b'{"results": {"bindings": []}}')]
    waits = []
    result = http_fetch("SELECT", send=lambda query: responses.pop(0), sleep=waits.append)
    assert result == {"results": {"bindings": []}}
    assert waits == [1]


def test_retry_after_is_capped_and_retries_are_limited():
    waits = []
    with pytest.raises(RuntimeError):
        http_fetch("SELECT", send=lambda query: Response(429, retry_after="99999"), sleep=waits.append)
    assert waits
    assert max(waits) <= 120
    assert len(waits) <= 5


def test_an_html_error_page_fails_the_batch():
    with pytest.raises(RuntimeError):
        http_fetch("SELECT", send=lambda query: Response(200, b"<html>", "text/html"), sleep=lambda s: None)


def test_cached_batches_are_not_fetched_again(tmp_path):
    fetch = fake_wikidata([("mot", "S1", None)], {})
    once = cached(fetch, tmp_path)
    once("SELECT 1")
    again = cached(fetch, tmp_path)
    assert again("SELECT 1") == {"results": {"bindings": []}}
    assert len(fetch.calls) == 1


def test_a_gateway_error_is_retried():
    responses = [Response(502, b"<html>", "text/html"), Response(200, b'{"results": {"bindings": []}}')]
    waits = []
    assert http_fetch("SELECT", send=lambda query: responses.pop(0), sleep=waits.append) == {
        "results": {"bindings": []}
    }
    assert waits == [30]


def test_an_unknown_value_parent_is_skipped():
    # Wikidata writes "unknown value" as a blank-node URI, not an item.
    genid = "http://www.wikidata.org/.well-known/genid/0123abc"

    def fetch(query):
        if "ontolex:sense" in query:
            return {"results": {"bindings": [
                {"lemma": {"value": "juge"}, "sense": {"value": "S1"}, "item": uri("Q16533")}
            ]}}
        if "wd:Q16533" in query:
            return {"results": {"bindings": [
                {"x": uri("Q16533"), "p": {"type": "bnode", "value": genid}, "kind": {"value": "sub"}},
                {"x": uri("Q16533"), "p": uri(PERSON), "kind": {"value": "sub"}},
            ]}}
        return {"results": {"bindings": []}}

    assert wikidata_classes(fetch) == {"juge": Counter({"person": 1})}


def test_an_animal_sense_is_an_animal(tmp_path):
    path = lmf(
        tmp_path,
        "oewn.xml",
        [("lion", "n", ["s1", "s2"])],
        [("s1", "i1", 'lexfile="noun.animal"'), ("s2", "i2", 'lexfile="noun.person"')],
    )
    assert wordnet_classes(path) == {"lion": Counter({"animal": 1, "person": 1})}


def plus(tmp_path):
    """Open English WordNet's plus edition: L. Frank Baum, a named
    instance, has ILI i7."""
    path = tmp_path / "oewn-plus.xml"
    path.write_text(
        HEAD
        + '<Synset id="o1" ili="i7" partOfSpeech="n" lexfile="noun.person">'
        + "<Definition>United States writer of children's books</Definition>"
        + '<SynsetRelation relType="instance_hypernym" target="o2"/></Synset>\n'
        + '<Synset id="o2" ili="i8" partOfSpeech="n" lexfile="noun.person"><Definition>writes</Definition></Synset>\n'
        + TAIL,
        encoding="utf-8",
    )
    return path


def test_a_named_instance_is_found_in_the_plus_edition(tmp_path):
    assert named_ilis(plus(tmp_path)) == {"i7"}


def test_a_named_person_sense_is_left_out(tmp_path):
    # OdeNet lists L. Frank Baum under "Baum", where case cannot tell a
    # name from the common noun.
    path = lmf(
        tmp_path,
        "odenet.xml",
        [("Baum", "n", ["s1", "s2"])],
        [("s1", "i1", 'dc:subject="noun.plant"'), ("s2", "i7", 'dc:subject="noun.person"')],
    )
    assert wordnet_classes(path, named=named_ilis(plus(tmp_path))) == {"Baum": Counter({"thing": 1})}


def test_a_named_person_sense_is_left_out_by_ili(tmp_path):
    wolf = lmf(tmp_path, "wolf.xml", [("hugo", "n", ["s1"]), ("écrivain", "n", ["s2"])], [("s1", "i7", ""), ("s2", "i8", "")])
    lexfiles = ili_lexfiles(plus(tmp_path))
    assert wordnet_classes(wolf, lexfiles, named_ilis(plus(tmp_path))) == {"écrivain": Counter({"person": 1})}


def test_a_leftover_temporary_file_is_not_removed_by_a_build_that_did_not_create_it(tmp_path):
    import os

    out = tmp_path / "en.tsv.gz"
    leftover = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    leftover.write_text("another build")
    classes = {"Arzt": Counter({"person": 1})}
    with pytest.raises(FileExistsError):
        write_classes(out, classes, ["# header"])
    assert leftover.read_text() == "another build"
