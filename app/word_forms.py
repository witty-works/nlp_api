"""Word forms from Wiktionary, for words missing from the rule data's tables.

The data is training_data/word_forms/<lang>.tsv.gz, built from a kaikki.org
extract by bin/build_word_forms.py and committed (CC BY-SA, see NOTICE.md).
Two hand-edited files apply over it (app/word_corrections.py):
corrections/<lang>.tsv, which overrides Wiktionary's entries until they are
fixed there, and witty/<lang>.tsv, Witty's own noun data. On first use, and
whenever any of these files changes, they are loaded into a SQLite file
next to them, which every worker process reads through the operating
system's file cache instead of holding its own copy. The Docker image
builds that file at build time:

    python -m app.word_forms en
"""

import gzip
import hashlib
import logging
import itertools
import json
import os
import sqlite3
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from app.noun_classes import CLASSES, class_files, merge, read_classes
from app.word_corrections import WittyNoun, apply_corrections, read_corrections, read_witty

DATA_DIR = Path(__file__).resolve().parents[1] / "training_data" / "word_forms"
# Changed whenever the build puts something else into the cache, so that an
# existing cache is rebuilt.
SCHEMA = "4"


@dataclass(frozen=True)
class Entry:
    """A Wiktionary entry of a word in one part of speech: its markers
    ("uncountable", "indeclinable") and its forms, each with its tags, in
    Wiktionary's order."""

    word: str
    pos: str
    markers: frozenset[str] = frozenset()
    forms: tuple[tuple[str, frozenset[str]], ...] = field(default_factory=tuple)


def _parse_forms(text: str) -> tuple[tuple[str, frozenset[str]], ...]:
    forms = []
    for item in text.split(";"):
        if not item:
            continue
        form, _, tags = item.rpartition(":")
        forms.append((form, frozenset(tag for tag in tags.split(".") if tag)))
    return tuple(forms)


def _encode_forms(forms: tuple[tuple[str, frozenset[str]], ...]) -> str:
    return ";".join(f"{form}:{'.'.join(sorted(tags))}" for form, tags in forms)


def inputs(lang: str, directory: Path = DATA_DIR) -> dict[str, Path]:
    """The files the cache of ``lang`` is built from; the hand-edited ones
    may not exist."""
    return {
        "wiktionary": directory / f"{lang}.tsv.gz",
        **{f"class {source}": path for source, path in class_files(lang, directory).items()},
        "corrections": directory / "corrections" / f"{lang}.tsv",
        "witty": directory / "witty" / f"{lang}.tsv",
    }


def _inputs_sha256(files: dict[str, Path]) -> str:
    digest = hashlib.sha256(f"{SCHEMA}\n".encode())
    for name, path in files.items():
        own = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "absent"
        digest.update(f"{name}\t{own}\n".encode())
    return digest.hexdigest()


def _is_current(path: Path, files: dict[str, Path]) -> bool:
    """Whether the SQLite file at ``path`` was built from ``files`` as they
    are now. The files' hashes decide, not file times, which a copy
    (``cp -p``, rsync) can carry over unchanged."""
    if not path.exists():
        return False
    try:
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            row = db.execute(
                "SELECT value FROM meta WHERE key = 'inputs_sha256'"
            ).fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return False
    return row is not None and row[0] == _inputs_sha256(files)


def _source_entries(path: Path):
    """The entries of the Wiktionary file at ``path``, grouped by word and
    part of speech in the file's order."""
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        rows = (line.rstrip("\n").split("\t") for line in lines if not line.startswith("#"))
        for (word, pos), group in itertools.groupby(rows, key=lambda row: tuple(row[:2])):
            entries = []
            for row in group:
                _, _, markers, forms = row
                entries.append(
                    Entry(
                        word,
                        pos,
                        frozenset(marker for marker in markers.split(",") if marker),
                        _parse_forms(forms),
                    )
                )
            yield word, pos, entries


def _insert(db: sqlite3.Connection, entries: list[Entry], removed: list[Entry] = ()) -> None:
    """Insert ``entries``, and index the forms corrections removed from
    them (``removed``, the uncorrected entries): a removed form is not
    suggested, but still read as what it is in a user's text."""
    kept = {(entry.word, entry.pos, form) for entry in entries for form in entry.forms}
    db.executemany(
        "INSERT INTO forms VALUES (?, ?, ?, ?)",
        [
            (form, entry.word, entry.pos, ".".join(sorted(tags)))
            for entry in removed
            for form, tags in entry.forms
            if form != entry.word and (entry.word, entry.pos, (form, tags)) not in kept
        ],
    )
    for entry in entries:
        forms = _encode_forms(entry.forms)
        db.execute(
            "INSERT INTO words VALUES (?, ?, ?, ?)",
            (entry.word, entry.pos, ",".join(sorted(entry.markers)), forms),
        )
        db.executemany(
            "INSERT INTO forms VALUES (?, ?, ?, ?)",
            [
                (form, entry.word, entry.pos, ".".join(sorted(tags)))
                for form, tags in entry.forms
                if form != entry.word
            ],
        )
        if entry.pos == "noun":
            # Nouns and their forms in lower case, for compound splitting
            # (app/german_compounds.py). A feminine or masculine counterpart
            # ("Kundin" of "Kunde") is a noun of its own, not a form.
            keys = [entry.word.lower()] + [
                form.lower()
                for form, tags in entry.forms
                if tags not in ({"feminine"}, {"masculine"})
            ]
            db.executemany(
                "INSERT INTO noun_keys VALUES (?, ?)",
                [(key, entry.word) for key in dict.fromkeys(keys)],
            )


def _insert_entries(db: sqlite3.Connection, wiktionary: Path, corrections: list) -> dict[str, Counter]:
    """Insert Wiktionary's entries with ``corrections`` applied, and the
    entries only corrections add; Wiktionary's person marker (French) per
    noun, as a class source."""
    by_key: dict[tuple[str, str], list] = {}
    for correction in corrections:
        by_key.setdefault((correction.word, correction.pos), []).append(correction)
    persons: dict[str, Counter] = {}

    def insert(entries: list[Entry], removed: list[Entry] = ()) -> None:
        _insert(db, entries, removed)
        for entry in entries:
            if entry.pos == "noun" and "person" in entry.markers:
                persons[entry.word] = Counter({"person": 1})

    for word, pos, entries in _source_entries(wiktionary):
        insert(apply_corrections(word, pos, entries, by_key.pop((word, pos), [])), entries)
    # Entries the source does not have.
    for (word, pos), rows in by_key.items():
        insert(apply_corrections(word, pos, [], rows))
    return persons


def _insert_witty(db: sqlite3.Connection, witty: dict) -> None:
    """Insert Witty's nouns, each as its JSON data."""
    for noun in witty.values():
        data = {
            "class": noun.noun_class,
            "collective": list(noun.collective),
            "feminine": noun.feminine,
            "masculine": noun.masculine,
            "genders": sorted(noun.genders),
            "note": noun.note,
        }
        db.execute(
            "INSERT INTO witty_nouns VALUES (?, ?)",
            (noun.word, json.dumps(data, ensure_ascii=False)),
        )


def build(lang: str, directory: Path = DATA_DIR, target: Path | None = None) -> Path:
    """Build the SQLite file of ``lang`` from its files (``inputs``),
    atomically: Wiktionary's entries with the corrections applied, and
    Witty's nouns."""
    files = inputs(lang, directory)
    target = target or directory / f"{lang}.sqlite"
    handle, temporary = tempfile.mkstemp(dir=target.parent, suffix=".sqlite")
    os.close(handle)
    db = None
    try:
        db = sqlite3.connect(temporary)
        # A word can have several entries of as many senses
        # (bin/build_word_forms.py); they keep the data's order.
        db.execute("CREATE TABLE words (word TEXT, pos TEXT, markers TEXT, forms TEXT)")
        db.execute("CREATE TABLE forms (form TEXT, word TEXT, pos TEXT, tags TEXT)")
        db.execute("CREATE TABLE noun_keys (key TEXT, word TEXT)")
        db.execute("CREATE TABLE witty_nouns (word TEXT PRIMARY KEY, data TEXT)")
        db.execute("CREATE TABLE noun_classes (word TEXT PRIMARY KEY, class TEXT, source TEXT)")
        db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO meta VALUES ('inputs_sha256', ?)", (_inputs_sha256(files),))
        corrections = read_corrections(files["corrections"])
        # Class corrections change a class source, never Wiktionary's entries.
        class_corrections = [c for c in corrections if c.is_class]
        persons = _insert_entries(db, files["wiktionary"], [c for c in corrections if not c.is_class])
        witty = read_witty(files["witty"])
        sources = {"wiktionary": persons}
        sources.update(
            {source: read_classes(path) for source, path in class_files(lang, directory).items()}
        )
        classes = merge(
            lang,
            sources,
            class_corrections,
            {noun.word: noun.noun_class for noun in witty.values() if noun.noun_class},
        )
        db.executemany(
            "INSERT INTO noun_classes VALUES (?, ?, ?)",
            [(word, name, source) for word, (name, source) in sorted(classes.items())],
        )
        _insert_witty(db, witty)
        db.execute("CREATE INDEX words_by_word ON words (word, pos)")
        db.execute("CREATE INDEX forms_by_form ON forms (form)")
        db.execute("CREATE INDEX noun_keys_by_key ON noun_keys (key)")
        db.commit()
        db.close()
        db = None
        # mkstemp creates the file for its owner only. The Dockerfile builds
        # it as appuser, the user the image runs the API as.
        os.replace(temporary, target)
    finally:
        if db is not None:
            db.close()
        for leftover in (temporary, temporary + "-journal"):
            if os.path.exists(leftover):
                os.remove(leftover)
    return target


class WordForms:
    """Read access to the word forms of one language."""

    def __init__(self, lang: str, directory: Path = DATA_DIR):
        self.lang = lang
        path = directory / f"{lang}.sqlite"
        if not _is_current(path, inputs(lang, directory)):
            build(lang, directory, path)
        # One connection for the process's threads: read-only, and safe
        # with SQLite's default serialized threading mode.
        self._db = sqlite3.connect(
            f"{path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False
        )

    def entries(self, word: str, pos: str) -> tuple[Entry, ...]:
        """The entries of ``word`` as written, else in lower case, else
        capitalised ("Muslim"); none where Wiktionary does not have it.
        Usually one: the one with the most senses. A capitalised word is
        looked up in lower case first: at the start of a sentence, "Staff"
        is the common noun, not the proper one."""
        capitalised = word[:1].upper() + word[1:].lower()
        order = (
            (word.lower(), word)
            if word == capitalised
            else (word, word.lower(), capitalised)
        )
        for candidate in dict.fromkeys(order):
            rows = self._db.execute(
                "SELECT markers, forms FROM words WHERE word = ? AND pos = ?"
                " ORDER BY rowid",
                (candidate, pos),
            ).fetchall()
            if rows:
                return tuple(
                    Entry(
                        candidate,
                        pos,
                        frozenset(marker for marker in markers.split(",") if marker),
                        _parse_forms(forms),
                    )
                    for markers, forms in rows
                )
        return ()

    def lemmas_of(self, form: str, pos: str) -> list[tuple[str, frozenset[str]]]:
        """The words ``form`` is a form of, each with the form's tags."""
        rows = self._db.execute(
            "SELECT word, tags FROM forms WHERE form IN (?, ?) AND pos = ?"
            " GROUP BY word, tags ORDER BY MIN(rowid)",
            (form, form.lower(), pos),
        ).fetchall()
        return [(word, frozenset(tags.split("."))) for word, tags in rows]


    def noun_lemmas(self, key: str) -> list[str]:
        """The nouns whose lower-cased spelling, or that of one of their
        forms, is ``key``; in the data's order."""
        rows = self._db.execute(
            "SELECT word FROM noun_keys WHERE key = ? GROUP BY word ORDER BY MIN(rowid)",
            (key,),
        ).fetchall()
        return [word for (word,) in rows]

    def noun_class(self, word: str) -> str | None:
        """The class of the noun ``word`` as written (app/noun_classes.py);
        ``None`` where no source, correction or Witty row gives one."""
        row = self._db.execute("SELECT class FROM noun_classes WHERE word = ?", (word,)).fetchone()
        return row[0] if row else None

    def noun_classes(self) -> dict[str, str]:
        """Every noun's class, keyed as the person check looks nouns up.
        English and French: the words written in lower case, so that a name
        ("Bush") does not class a common noun ("bush"). German: every noun,
        in lower case; where two become the same key, the class first in
        CLASSES wins, as on a tie."""
        rows = self._db.execute("SELECT word, class FROM noun_classes").fetchall()
        if self.lang != "de":
            return {word: name for word, name in rows if word == word.lower()}
        classes: dict[str, str] = {}
        for word, name in rows:
            key = word.lower()
            if key not in classes or CLASSES.index(name) < CLASSES.index(classes[key]):
                classes[key] = name
        return classes

    def witty_noun(self, word: str) -> WittyNoun | None:
        """Witty's own data on the noun ``word``, as written; ``None`` where
        there is none."""
        row = self._db.execute(
            "SELECT data FROM witty_nouns WHERE word = ?", (word,)
        ).fetchone()
        if row is None:
            return None
        data = json.loads(row[0])
        return WittyNoun(
            word=word,
            noun_class=data["class"],
            collective=tuple(data["collective"]),
            feminine=data["feminine"],
            masculine=data["masculine"],
            genders=frozenset(data["genders"]),
            note=data["note"],
        )


class _NoRows:
    def fetchall(self) -> list:
        return []

    def fetchone(self) -> None:
        return None

    def __iter__(self):
        return iter(())


class _NoData:
    """A connection that has no rows for any query."""

    def execute(self, *args, **kwargs) -> _NoRows:
        return _NoRows()


class _Unavailable(WordForms):
    """The word forms of a language whose data could not be built or
    opened: none, so the rule tables and the ending rules answer alone."""

    def __init__(self, lang: str):
        self.lang = lang
        self._db = _NoData()


_LOADED: dict[str, WordForms] = {}


def word_forms(lang: str) -> WordForms:
    """The word forms of ``lang``, opened once per process. Holds only the
    committed data, never text from a request."""
    if lang not in _LOADED:
        try:
            _LOADED[lang] = WordForms(lang)
        except (OSError, sqlite3.Error) as error:
            # A container run as another user than the image's, or a
            # read-only data directory. Said once; the process carries on
            # without the data rather than failing each request.
            logging.getLogger("nlp_api").error(
                "word forms for %s unavailable (%s): %s", lang, type(error).__name__, error
            )
            _LOADED[lang] = _Unavailable(lang)
    return _LOADED[lang]


if __name__ == "__main__":
    for language in sys.argv[1:]:
        print(build(language))
