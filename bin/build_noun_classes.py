"""Build a noun-class file from a WordNet or from Wikidata lexemes.

Reads a source that was downloaded by hand and writes the class of each
sense of its nouns, counted per noun, to
training_data/word_forms/<source>/<lang>.tsv.gz. The output is committed;
this script only runs to update it.

The WordNets name a sense's lexicographer file ("noun.person"), which gives
its class (LEXFILE_CLASS). Open English WordNet sets it on every synset;
OdeNet on about half; WOLF on none. A synset without one takes the file of
the Open English WordNet synset with the same interlingual index (ILI).

    uv run python bin/build_noun_classes.py oewn english-wordnet-2025.xml.gz \\
        --source-url URL training_data/word_forms/oewn/en.tsv.gz
    uv run python bin/build_noun_classes.py odenet deWordNet.xml \\
        --oewn english-wordnet-2025.xml.gz --source-url URL training_data/word_forms/odenet/de.tsv.gz
    uv run python bin/build_noun_classes.py wolf omw-fr.xml \\
        --oewn english-wordnet-2025.xml.gz --source-url URL training_data/word_forms/wolf/fr.tsv.gz

Format, after the "#" header lines: word, part of speech ("noun"), and the
number of senses per class ("person:2;thing:1", most senses first),
separated by tabs, one line per word, sorted by word.

The script reads only the files it is given; it runs without the API's code
(python -I) and imports nothing from it.
"""

import argparse
import datetime
import gzip
import hashlib
import os
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

CLASSES = ("person", "group", "organization", "location", "abstract", "thing")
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
    **{lexfile: "abstract" for lexfile in ABSTRACT_LEXFILES},
}
# The cache's separators, and line breaks.
RESERVED = frozenset("\t\n\r;:,")
DC = "{https://globalwordnet.github.io/schemas/dc/}"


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
                yield element.get("id"), element.get("ili") or "", lexfile
                element.clear()
            elif element.tag == "LexicalEntry":
                element.clear()


def ili_lexfiles(oewn_path: Path) -> dict[str, str]:
    """Open English WordNet's lexicographer file of each ILI."""
    return {ili: lexfile for _, ili, lexfile in _synsets(oewn_path) if ili and lexfile}


def usable(lemma: str) -> bool:
    """A single word, starting with a letter, with none of the cache's separators."""
    return bool(lemma) and lemma[0].isalpha() and " " not in lemma and not RESERVED & set(lemma)


def wordnet_classes(path: Path, lexfiles: dict[str, str] | None = None) -> dict[str, Counter]:
    """The number of senses per class of each single-word noun in the
    WordNet ``path`` (LMF). A synset without its own lexicographer file
    takes the one ``lexfiles`` gives for its ILI; a sense whose synset
    has neither counts nothing."""
    _refuse_entities(path)
    entries: list[tuple[str, list[str]]] = []
    synset_class: dict[str, str] = {}
    with _open(path) as f:
        for _, element in ET.iterparse(f):
            if element.tag == "LexicalEntry":
                lemma = element.find("Lemma")
                if lemma is not None and lemma.get("partOfSpeech") == "n":
                    word = lemma.get("writtenForm") or ""
                    if usable(word):
                        entries.append((word, [s.get("synset") for s in element.iter("Sense")]))
                element.clear()
            elif element.tag == "Synset":
                lexfile = element.get("lexfile") or element.get(f"{DC}subject") or ""
                if not lexfile and lexfiles is not None:
                    lexfile = lexfiles.get(element.get("ili") or "", "")
                noun_class = lexfile_class(lexfile)
                if noun_class:
                    synset_class[element.get("id")] = noun_class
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
    handle, temporary = tempfile.mkstemp(dir=out.parent, suffix=".tmp")
    os.close(handle)
    try:
        # mtime=0 makes the file depend on its content only.
        with gzip.GzipFile(temporary, "wb", mtime=0) as raw:
            raw.write(("\n".join(header) + "\n").encode("utf-8"))
            for word in sorted(classes):
                counts = sorted(classes[word].items(), key=lambda item: (-item[1], item[0]))
                senses = ";".join(f"{noun_class}:{count}" for noun_class, count in counts)
                raw.write(f"{word}\tnoun\t{senses}\n".encode("utf-8"))
        os.chmod(temporary, 0o644)
        os.replace(temporary, out)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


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
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=sorted(SOURCES))
    parser.add_argument("path", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--oewn", type=Path, help="Open English WordNet, for synsets without a lexicographer file")
    args = parser.parse_args()
    if args.source != "oewn" and args.oewn is None:
        parser.error("--oewn is required for odenet and wolf")

    lexfiles = ili_lexfiles(args.oewn) if args.oewn else None
    classes = wordnet_classes(args.path, lexfiles)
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
        header.append("#   or, where it has none, from Open English WordNet's for the same ILI")
        header.append(f"#   (sha256 {sha256(args.oewn)}).")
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
