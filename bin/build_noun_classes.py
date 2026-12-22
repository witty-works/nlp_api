"""Build a noun-class file from a WordNet or from Wikidata lexemes.

Reads a source that was downloaded by hand and writes the class of each
sense of its nouns, counted per noun, to
training_data/word_forms/<source>/<lang>.tsv.gz. The output is committed;
this script only runs to update it.

The WordNets name a sense's lexicographer file ("noun.person"), which gives
its class (LEXFILE_CLASS). Open English WordNet sets it on every synset;
OdeNet on about half; WOLF on none. A synset without one takes the file of
the Open English WordNet synset with the same interlingual index (ILI). A
synset of a person or place known by name (an instance in Open English
WordNet's plus edition) counts nothing.

    uv run python bin/build_noun_classes.py oewn english-wordnet-2025.xml.gz \\
        --source-url URL training_data/word_forms/oewn/en.tsv.gz
    uv run python bin/build_noun_classes.py odenet deWordNet.xml \\
        --oewn english-wordnet-2025.xml.gz \\
        --oewn-plus english-wordnet-2025-plus.xml.gz --source-url URL training_data/word_forms/odenet/de.tsv.gz
    uv run python bin/build_noun_classes.py wolf omw-fr.xml \\
        --oewn english-wordnet-2025.xml.gz \\
        --oewn-plus english-wordnet-2025-plus.xml.gz --source-url URL training_data/word_forms/wolf/fr.tsv.gz

French noun classes from Wikidata lexemes come from its query service
(see wikidata_classes); each answer is kept in the cache directory, so that
a rerun after an error resumes:

    uv run python bin/build_noun_classes.py wikidata training_data/word_forms/wikidata/fr.tsv.gz \\
        --cache path/to/wikidata-batches

Format, after the "#" header lines: word, part of speech ("noun"), and the
number of senses per class ("person:2;thing:1", most senses first),
separated by tabs, one line per word, sorted by word.

The WordNet builds read only the files they are given, and the Wikidata build
sends only its fixed queries to the query service. The script runs without
the API's code (python -I) and imports nothing from it.
"""

import argparse
import datetime
import email.utils
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

CLASSES = ("animal", "person", "group", "organization", "location", "abstract", "thing")
ABSTRACT_LEXFILES = {
    "noun.act",
    "noun.attribute",
    "noun.cognition",
    "noun.communication",
    "noun.event",
    "noun.feeling",
    "noun.state",
    "noun.time",
    "noun.process",
    "noun.phenomenon",
}
LEXFILE_CLASS = {
    "noun.person": "person",
    "noun.group": "group",
    "noun.location": "location",
    # Its own class, so that an animal with a figurative person sense
    # ("lion") is not a person (app/noun_classes.py).
    "noun.animal": "animal",
    **dict.fromkeys(ABSTRACT_LEXFILES, "abstract"),
}
# The cache's separators, and line breaks.
RESERVED = frozenset("\t\n\r;:,")
DC = "{https://globalwordnet.github.io/schemas/dc/}"
# Open English WordNet's plus edition keeps persons and places known by name
# (instances: "L. Frank Baum"); its core edition leaves them out. OdeNet and
# WOLF list some under a common noun ("Baum"), where case cannot tell them
# apart, so their senses with an instance's ILI are left out.


def _is_instance(element) -> bool:
    return any(r.get("relType") == "instance_hypernym" for r in element.iter("SynsetRelation"))


def lexfile_class(lexfile: str) -> str | None:
    """The class of a noun lexicographer file; ``None`` for another part of
    speech."""
    if not lexfile.startswith("noun."):
        return None
    return LEXFILE_CLASS.get(lexfile, "thing")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _open(path: Path):
    return gzip.open(path, "rb") if path.suffix == ".gz" else open(path, "rb")


def _refuse_entities(path: Path) -> None:
    """Refuse a file that declares entities: none of the sources does, and
    an expanding entity is the one XML attack expat does not rule out by
    itself."""
    with _open(path) as f:
        prolog = f.read(1 << 16)
    root = prolog.find(b"<LexicalResource")
    if b"<!ENTITY" in (prolog if root < 0 else prolog[:root]):
        raise ValueError(f"{path} declares an <!ENTITY>; refused")


def _synsets(path: Path):
    """Each synset's id, ILI and lexicographer file ("" where it has none)."""
    _refuse_entities(path)
    with _open(path) as f:
        for _, element in ET.iterparse(f):
            if element.tag == "Synset":
                lexfile = element.get("lexfile") or element.get(f"{DC}subject") or ""
                yield element.get("id"), element.get("ili") or "", lexfile, _is_instance(element)
                element.clear()
            elif element.tag == "LexicalEntry":
                element.clear()


def ili_lexfiles(oewn_path: Path) -> dict[str, str]:
    """Open English WordNet's lexicographer file of each ILI."""
    return {ili: lexfile for _, ili, lexfile, _ in _synsets(oewn_path) if ili and lexfile}


def named_ilis(oewn_plus_path: Path) -> set[str]:
    """The ILIs of the instances (persons and places known by name) in Open
    English WordNet's plus edition."""
    return {ili for _, ili, _, instance in _synsets(oewn_plus_path) if ili and instance}


def usable(lemma: str) -> bool:
    """A single word, starting with a letter, with none of the cache's separators."""
    return bool(lemma) and lemma[0].isalpha() and " " not in lemma and not RESERVED & set(lemma)


def _noun_entry(element) -> tuple[str, list[str]] | None:
    """A single-word noun of a LexicalEntry and its synsets."""
    lemma = element.find("Lemma")
    if lemma is None or lemma.get("partOfSpeech") != "n":
        return None
    word = lemma.get("writtenForm") or ""
    if not usable(word):
        return None
    return word, [sense.get("synset") for sense in element.iter("Sense")]


def _synset_class(element, lexfiles: dict[str, str] | None, named: set[str]) -> str | None:
    """The class of a Synset, from its own lexicographer file or the one
    ``lexfiles`` gives for its ILI; none for a person or place known by
    name."""
    ili = element.get("ili") or ""
    if ili in named:
        return None
    lexfile = element.get("lexfile") or element.get(f"{DC}subject") or ""
    if not lexfile and lexfiles is not None:
        lexfile = lexfiles.get(ili, "")
    return lexfile_class(lexfile)


def wordnet_classes(
    path: Path, lexfiles: dict[str, str] | None = None, named: set[str] | None = None
) -> dict[str, Counter]:
    """The number of senses per class of each single-word noun in the
    WordNet ``path`` (LMF). A synset without its own lexicographer file
    takes the one ``lexfiles`` gives for its ILI; a sense whose synset
    has neither counts nothing, and so does a person or place known by
    name (an ILI in ``named``)."""
    _refuse_entities(path)
    entries: list[tuple[str, list[str]]] = []
    synset_class: dict[str, str] = {}
    with _open(path) as f:
        for _, element in ET.iterparse(f):
            if element.tag == "LexicalEntry":
                entry = _noun_entry(element)
                if entry:
                    entries.append(entry)
            elif element.tag == "Synset":
                noun_class = _synset_class(element, lexfiles, named or set())
                if noun_class:
                    synset_class[element.get("id")] = noun_class
            else:
                continue
            element.clear()
    classes: dict[str, Counter] = {}
    for word, synsets in entries:
        counts = Counter(synset_class[s] for s in synsets if s in synset_class)
        if counts:
            classes.setdefault(word, Counter()).update(counts)
    return classes


def write_classes(out: Path, classes: dict[str, Counter], header: list[str]) -> None:
    """Write ``classes`` to ``out`` in the class-file format, atomically:
    a failed build leaves no partial file."""
    out.parent.mkdir(parents=True, exist_ok=True)
    # Created as any new file is, readable as a committed file is.
    temporary = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    # Outside the try: a file left by another build is not this build's to
    # remove.
    file = open(temporary, "xb")
    try:
        # The file's own name and mtime=0 make it depend on its content only.
        with file, gzip.GzipFile(out.name.removesuffix(".gz"), "wb", fileobj=file, mtime=0) as raw:
            raw.write(("\n".join(header) + "\n").encode("utf-8"))
            for word in sorted(classes):
                counts = sorted(classes[word].items(), key=lambda item: (-item[1], item[0]))
                senses = ";".join(f"{noun_class}:{count}" for noun_class, count in counts)
                raw.write(f"{word}\tnoun\t{senses}\n".encode("utf-8"))
        os.replace(temporary, out)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


# Wikidata: a French noun lexeme's senses name the item they mean
# ("item for this sense", P5137). An item is a person where it is a person
# (Q215627) or an instance of an occupation (Q12737077), a group where it is
# a group of humans (Q16334295): itself, a subclass of one, or an instance
# of such a subclass. The service cannot follow subclass chains for
# thousands of items in time, so the build fetches direct parents in
# batches and follows the chains itself.
ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = "word-data-build/1.0"
PERSON, GROUP, OCCUPATION = "Q215627", "Q16334295", "Q12737077"
# Prefixes of the identifiers in the service's answers, which name items
# and are never fetched; Wikidata writes them with "http".
ENTITY = "http://www.wikidata.org/entity/"  # NOSONAR
# How the query service writes "unknown value".
UNKNOWN_VALUE = "http://www.wikidata.org/.well-known/genid/"  # NOSONAR
LEXEME_QUERY = """SELECT ?lemma ?sense ?item WHERE {
  ?lexeme dct:language wd:Q150; wikibase:lexicalCategory wd:Q1084;
          wikibase:lemma ?lemma; ontolex:sense ?sense.
  ?sense wdt:P5137 ?item.
}"""
PARENTS_QUERY = """SELECT ?x ?p ?kind WHERE {{
  VALUES ?x {{ {items} }}
  {{ ?x wdt:P279 ?p. BIND("sub" AS ?kind) }} UNION {{ ?x wdt:P31 ?p. BIND("inst" AS ?kind) }}
}}"""
MAX_WAIT = 120
MAX_RETRIES = 5
GATEWAY_WAIT = 30


def _qid(value: str) -> str:
    qid = value.removeprefix(ENTITY)
    if not re.fullmatch(r"Q\d+", qid):
        raise ValueError(f"not a Wikidata item: {value[:40]!r}")
    return qid


def _send(query: str):
    request = urllib.request.Request(
        ENDPOINT,
        data=urllib.parse.urlencode({"query": query}).encode(),
        headers={"Accept": "application/sparql-results+json", "User-Agent": USER_AGENT},
    )
    try:
        return urllib.request.urlopen(request, timeout=90)
    except urllib.error.HTTPError as error:
        return error


def _retry_after(value: str | None) -> float:
    if not value:
        return MAX_WAIT
    if value.isdigit():
        return min(int(value), MAX_WAIT)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return MAX_WAIT
    delay = (when - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    return min(max(delay, 0), MAX_WAIT)


def http_fetch(query: str, send=_send, sleep=time.sleep) -> dict:
    """The JSON results of ``query``. A 429 waits as long as the service
    asks (at most MAX_WAIT seconds), a gateway error GATEWAY_WAIT seconds,
    at most MAX_RETRIES times; any other error, or an answer that is not
    JSON results, raises."""
    for _ in range(MAX_RETRIES + 1):
        response = send(query)
        status = getattr(response, "status", None) or response.getcode()
        if status in (429, 502, 503, 504):
            if _ == MAX_RETRIES:
                break
            # A gateway error is usually a passing overload: wait a while.
            wait = _retry_after(response.headers.get("Retry-After")) if status == 429 else GATEWAY_WAIT
            sleep(wait)
            continue
        content_type = response.headers.get("Content-Type", "")
        if status != 200 or "json" not in content_type:
            raise RuntimeError(f"Wikidata answered {status} {content_type}")
        return json.loads(response.read())
    raise RuntimeError(f"Wikidata still refuses after {MAX_RETRIES} retries")


def cached(fetch, directory: Path):
    """``fetch`` with each answer kept in ``directory``, so that a rerun
    after a failure fetches only what is missing."""
    directory.mkdir(parents=True, exist_ok=True)

    def fetch_cached(query: str) -> dict:
        path = directory / (hashlib.sha256(query.encode()).hexdigest() + ".json")
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        result = fetch(query)
        path.write_text(json.dumps(result), encoding="utf-8")
        return result

    return fetch_cached


def _bindings(result: dict) -> list[dict]:
    return result["results"]["bindings"]


def _lexeme_senses(fetch) -> dict[tuple[str, str], set[str]]:
    """The items each sense of a single-word French noun lexeme names,
    keyed by lemma and sense."""
    senses: dict[tuple[str, str], set[str]] = {}
    for row in _bindings(fetch(LEXEME_QUERY)):
        if "item" not in row or row["item"]["value"].startswith(UNKNOWN_VALUE):
            continue
        lemma = row["lemma"]["value"]
        if usable(lemma):
            senses.setdefault((lemma, row["sense"]["value"]), set()).add(_qid(row["item"]["value"]))
    return senses


class _Hierarchy:
    """The subclass and instance parents of the items, fetched in batches
    up their chains, and the class each item falls into."""

    def __init__(self, fetch, items: set[str], batch: int):
        self.items = items
        self.subclass_of: dict[str, set[str]] = {}
        self.instance_of: dict[str, set[str]] = {}
        self.reaches: dict[tuple[str, str], bool] = {}
        seen: set[str] = set()
        frontier = sorted(items)
        while frontier:
            seen.update(frontier)
            found: set[str] = set()
            for start in range(0, len(frontier), batch):
                found |= self._add_parents(fetch, frontier[start : start + batch])
            frontier = sorted(found - seen)

    def _add_parents(self, fetch, chunk: list[str]) -> set[str]:
        """Record the parents of ``chunk``; the parents found."""
        query = PARENTS_QUERY.format(items=" ".join(f"wd:{q}" for q in chunk))
        found: set[str] = set()
        for row in _bindings(fetch(query)):
            if row["p"]["value"].startswith(UNKNOWN_VALUE):
                continue
            child, parent = _qid(row["x"]["value"]), _qid(row["p"]["value"])
            if row["kind"]["value"] == "sub":
                self.subclass_of.setdefault(child, set()).add(parent)
            elif child in self.items:
                self.instance_of.setdefault(child, set()).add(parent)
            else:
                continue
            found.add(parent)
        return found

    def subclass(self, node: str, target: str) -> bool:
        """Whether ``node`` is ``target`` or a subclass of it, at any depth."""
        stack, visited = [node], set()
        while stack:
            current = stack.pop()
            if current == target:
                return True
            if current in visited:
                continue
            visited.add(current)
            stack.extend(self.subclass_of.get(current, ()))
        return False

    def is_a(self, item: str, target: str) -> bool:
        key = (item, target)
        if key not in self.reaches:
            self.reaches[key] = self.subclass(item, target) or any(
                self.subclass(kind, target) for kind in self.instance_of.get(item, ())
            )
        return self.reaches[key]

    def item_class(self, item: str) -> str:
        if self.is_a(item, PERSON) or any(
            self.subclass(kind, OCCUPATION) for kind in self.instance_of.get(item, ())
        ):
            return "person"
        if self.is_a(item, GROUP):
            return "group"
        return "thing"


def _sense_class(kinds: set[str]) -> str:
    """A sense naming items of these classes: person before group."""
    if "person" in kinds:
        return "person"
    if "group" in kinds:
        return "group"
    return "thing"


def wikidata_classes(fetch, batch: int = 200) -> dict[str, Counter]:
    """The number of senses per class (person, group, thing) of each
    single-word French noun lexeme whose senses name an item."""
    senses = _lexeme_senses(fetch)
    hierarchy = _Hierarchy(fetch, {item for found in senses.values() for item in found}, batch)
    classes: dict[str, Counter] = {}
    for (lemma, _), found_items in senses.items():
        kinds = {hierarchy.item_class(item) for item in found_items}
        classes.setdefault(lemma, Counter())[_sense_class(kinds)] += 1
    return classes


def build_wikidata(out: Path, fetch) -> dict[str, Counter]:
    """Write the French noun classes from Wikidata to ``out``; nothing is
    written if any query fails."""
    classes = wikidata_classes(fetch)
    queries = hashlib.sha256((LEXEME_QUERY + PARENTS_QUERY).encode()).hexdigest()
    header = [
        "# Classes of the single-word French noun lexemes in Wikidata: senses per class.",
        "# Source: Wikidata (https://www.wikidata.org/), through its query service",
        f"#   {ENDPOINT}, on {datetime.date.today().isoformat()}; queries in",
        f"#   bin/build_noun_classes.py (sha256 {queries}).",
        "# License: CC0 1.0 (https://creativecommons.org/publicdomain/zero/1.0/).",
        "#   A sense is a person where the item it names is a person or an instance",
        "#   of an occupation, a group where it is a group of humans, else a thing.",
    ]
    write_classes(out, classes, header)
    return classes


SOURCES = {
    "oewn": (
        "Open English WordNet",
        "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
    ),
    "odenet": (
        "OdeNet, Offenes Deutsches WordNet",
        "CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)",
    ),
    "wolf": (
        "WOLF, Wordnet Libre du Français (Benoît Sagot and Darja Fišer), as distributed by the Open Multilingual Wordnet",
        "CeCILL-C (see LICENSE.html next to this file)",
    ),
}


def main() -> None:
    if sys.argv[1:2] == ["wikidata"]:
        parser = argparse.ArgumentParser()
        parser.add_argument("source", choices=["wikidata"])
        parser.add_argument("out", type=Path)
        parser.add_argument("--cache", type=Path, required=True, help="directory keeping each answer, for a rerun")
        args = parser.parse_args()
        classes = build_wikidata(args.out, cached(http_fetch, args.cache))
        print(f"{args.out}: {len(classes)} nouns")
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=sorted(SOURCES))
    parser.add_argument("path", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--oewn", type=Path, help="Open English WordNet, for synsets without a lexicographer file")
    parser.add_argument("--oewn-plus", type=Path, help="its plus edition, for the instances (persons known by name)")
    args = parser.parse_args()
    if args.source != "oewn" and (args.oewn is None or args.oewn_plus is None):
        parser.error("--oewn and --oewn-plus are required for odenet and wolf")

    lexfiles = ili_lexfiles(args.oewn) if args.oewn else None
    named = named_ilis(args.oewn_plus) if args.oewn_plus else None
    classes = wordnet_classes(args.path, lexfiles, named)
    name, licence = SOURCES[args.source]
    header = [
        f"# Classes of the single-word nouns in {name}: senses per class.",
        "# Source:",
        f"#   {args.source_url}",
        f"#   sha256 {sha256(args.path)}",
        f"# License: {licence}.",
        "#   Selected and reformatted by Witty Works with bin/build_noun_classes.py:",
        "#   the class of each sense from its lexicographer file (LEXFILE_CLASS)",
    ]
    if lexfiles is not None:
        header.extend(
            [
                "#   or, where it has none, from Open English WordNet's for the same ILI",
                f"#   (sha256 {sha256(args.oewn)}); no sense of a person or place known by name",
                f"#   (an instance in its plus edition, sha256 {sha256(args.oewn_plus)}).",
            ]
        )
    if args.source == "wolf":
        # CeCILL-C: a notice of the modification and its date (Article
        # 5.2), the original notices kept (6.4), and the licence with its
        # limits of warranty and liability next to the file (5.3.2).
        header += [
            f"# Modified by Witty Works on {datetime.date.today().isoformat()}: reduced to the",
            "#   single-word nouns and the class of each of their senses.",
            "# Original notices: WOLF (Wordnet Libre du Français), http://pauillac.inria.fr/~sagot/index.html#wolf;",
            "#   Benoît Sagot and Darja Fišer. 2008. Building a free French wordnet from",
            "#   multilingual resources. Proceedings of LREC 2008, Marrakech, Morocco.",
            "# Governed by the CeCILL-C licence, version 1, in LICENSE.html next to this file,",
            "#   which limits the licensor's warranty and liability (Articles 8 and 9).",
        ]
    write_classes(args.out, classes, header)
    print(f"{args.out}: {len(classes)} nouns")


if __name__ == "__main__":
    main()
