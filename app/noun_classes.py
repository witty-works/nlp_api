"""The class of a noun (animal, person, group, organization, location,
abstract, thing), merged from the class sources, corrections and Witty's
data when the word-data cache is built (app/word_forms.py).

Person and group come from Wiktionary's definitions (definitions/<lang>.tsv.gz,
built by bin/build_person_classes.py). The other classes come from a WordNet
(bin/build_noun_classes.py): Open English WordNet (English), OdeNet
(German), WOLF (French), which count the senses per class of each noun; a
WordNet no longer answers person or group, since a rare person sense made
things person words ("computer"). A source answers only where the one
before it gives no class. A correction of a class source sets or removes
that source's class of a word, and Witty's class takes precedence over all.
"""

import gzip
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

# In the order that decides a tie: an animal with a figurative person sense
# ("lion") is an animal. A WordNet whose senses tie person with another
# class gives the person, which it does not answer, so the noun is left to
# the definitions.
CLASSES = ("animal", "person", "group", "organization", "location", "abstract", "thing")
SOURCE_ORDER = {
    "en": ("definitions", "oewn"),
    "de": ("definitions", "odenet"),
    "fr": ("definitions", "wolf"),
}
# Sources that answer only with these classes; another result lets the
# next source answer.
_OTHER = {"animal", "organization", "location", "abstract", "thing"}
ONLY = {"definitions": {"person", "group"}, "oewn": _OTHER, "odenet": _OTHER, "wolf": _OTHER}


def class_files(lang: str, directory: Path) -> dict[str, Path]:
    """The class file of each source of ``lang``."""
    return {source: directory / source / f"{lang}.tsv.gz" for source in SOURCE_ORDER.get(lang, ())}


def read_classes(path: Path) -> dict[str, Counter]:
    """The senses per class of each noun in the class file at ``path``;
    none where the file does not exist."""
    if not path.exists():
        return {}
    classes = {}
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            if line.startswith("#"):
                continue
            word, _, senses = line.rstrip("\n").split("\t")
            classes[word] = Counter(
                {name: int(count) for name, count in (item.split(":") for item in senses.split(";"))}
            )
    return classes


def one_class(counts: Counter) -> str:
    """The class with the most senses; on a tie, the first in CLASSES:
    animal, then person, then group."""
    return max(counts, key=lambda name: (counts[name], -CLASSES.index(name)))


def _corrected(sources: dict[str, dict[str, Counter]], corrections: Iterable) -> dict[str, dict[str, Counter]]:
    """``sources`` with each class correction applied to its source: a
    set replaces the word's senses, a remove drops the word where the
    source gives it that class."""
    corrected = {source: dict(counts) for source, counts in sources.items()}
    for correction in corrections:
        own = corrected.setdefault(correction.source, {})
        if correction.action == "set":
            own[correction.word] = Counter({correction.value: 1})
        elif correction.word in own and one_class(own[correction.word]) == correction.value:
            del own[correction.word]
    return corrected


def merge(
    lang: str,
    sources: dict[str, dict[str, Counter]],
    corrections: Iterable,
    witty: dict[str, str],
) -> dict[str, tuple[str, str]]:
    """Each noun's class and the source that gave it: ``sources`` maps a
    source to its senses per class, ``corrections`` are class corrections
    (app/word_corrections.py), ``witty`` maps a word to Witty's class."""
    corrected = _corrected(sources, corrections)
    merged: dict[str, tuple[str, str]] = {}
    for source in SOURCE_ORDER.get(lang, ()):
        for word, counts in corrected.get(source, {}).items():
            if word in merged or not counts:
                continue
            name = one_class(counts)
            if name in ONLY.get(source, CLASSES):
                merged[word] = (name, source)
    for word, name in witty.items():
        merged[word] = (name, "witty")
    return merged
