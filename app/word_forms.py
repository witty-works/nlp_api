"""Word forms from Wiktionary, for words missing from the rule data's tables.

The data is training_data/word_forms/<lang>.tsv.gz, built from a kaikki.org
extract by bin/build_word_forms.py and committed (CC BY-SA, see NOTICE.md).
On first use, and whenever the data changes, it is loaded into a SQLite
file next to it, which every worker process reads through the operating
system's file cache instead of holding its own copy. The Docker image
builds that file at build time:

    python -m app.word_forms en
"""

import gzip
import hashlib
import logging
import os
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "training_data" / "word_forms"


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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_current(path: Path, source: Path) -> bool:
    """Whether the SQLite file at ``path`` was built from ``source`` as it
    is now. The data's hash decides, not file times, which a copy (``cp -p``,
    rsync) can carry over unchanged."""
    if not path.exists():
        return False
    try:
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            row = db.execute(
                "SELECT value FROM meta WHERE key = 'source_sha256'"
            ).fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return False
    return row is not None and row[0] == _sha256(source)


def build(lang: str, source: Path | None = None, target: Path | None = None) -> Path:
    """Build the SQLite file of ``lang`` from its TSV, atomically."""
    source = source or DATA_DIR / f"{lang}.tsv.gz"
    target = target or DATA_DIR / f"{lang}.sqlite"
    handle, temporary = tempfile.mkstemp(dir=target.parent, suffix=".sqlite")
    os.close(handle)
    db = None
    try:
        db = sqlite3.connect(temporary)
        # A word can have several entries of as many senses
        # (bin/build_word_forms.py); they keep the data's order.
        db.execute("CREATE TABLE words (word TEXT, pos TEXT, markers TEXT, forms TEXT)")
        db.execute("CREATE TABLE forms (form TEXT, word TEXT, pos TEXT, tags TEXT)")
        db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO meta VALUES ('source_sha256', ?)", (_sha256(source),))
        with gzip.open(source, "rt", encoding="utf-8") as lines:
            for line in lines:
                if line.startswith("#"):
                    continue
                word, pos, markers, forms = line.rstrip("\n").split("\t")
                db.execute(
                    "INSERT INTO words VALUES (?, ?, ?, ?)",
                    (word, pos, markers, forms),
                )
                db.executemany(
                    "INSERT INTO forms VALUES (?, ?, ?, ?)",
                    [
                        (form, word, pos, ".".join(sorted(tags)))
                        for form, tags in _parse_forms(forms)
                        if form != word
                    ],
                )
        db.execute("CREATE INDEX words_by_word ON words (word, pos)")
        db.execute("CREATE INDEX forms_by_form ON forms (form)")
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
        source = directory / f"{lang}.tsv.gz"
        path = directory / f"{lang}.sqlite"
        if not _is_current(path, source):
            build(lang, source, path)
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
