"""German nouns and compound splitting on German Wiktionary's nouns
(training_data/word_forms/de.tsv.gz, app/word_forms.py).

A compound's last part is the longest known noun the word ends in, written
as Wiktionary writes it ("Vermögensbildung" ends in "Bildung"). What comes
before it is split the same way, after a linking sound ("Vermögen-s-").
"""

from app.word_forms import word_forms

# Linking sounds between the parts of a compound ("Fugenlaute"), longest
# first.
LINKING_SOUNDS = ("ens", "es", "en", "er", "e", "n", "s")
# Pronouns that are also noun forms ("Sie", "Er") are not parts.
PRONOUNS = {"ich", "du", "er", "sie", "es", "wir", "ihr"}
# The shortest part.
SHORTEST_PART = 3
# Longer words are not split: no German noun is this long, and the work
# grows with the square of the length.
LONGEST_WORD = 64


def _is_part(lemma: str) -> bool:
    """Whether a noun can be a part of a compound: not one of two letters
    ("Ri", a Japanese measure; "En"), nor an acronym ("EM", "OSS"), which
    end many words by chance."""
    return len(lemma) > 2 and sum(char.isupper() for char in lemma) <= 1


class GermanNouns:
    """German Wiktionary's nouns: whether a word is a noun or one of its
    forms, and how a compound splits."""

    def __init__(self):
        self._data = word_forms("de")

    def lemmas(self, word: str) -> list[str]:
        """The nouns ``word`` is, or is a form of, ignoring case; a noun's
        feminine or masculine counterpart is a noun of its own, not a form."""
        return self._data.noun_lemmas(word.lower())

    def __contains__(self, word: str) -> bool:
        return bool(self.lemmas(word))

    def _names_a_person(self, lemma: str) -> bool:
        """Whether the noun has a feminine or masculine counterpart."""
        return any(
            tags in ({"feminine"}, {"masculine"})
            for entry in self._data.entries(lemma, "noun")
            for _, tags in entry.forms
        )

    def _part(self, text: str) -> str | None:
        """The noun ``text`` (lower case) is, or is a form of, as a part. A
        noun of three letters is a part only if it names a person ("Rat",
        "Opa"): the others ("Sin", "Tet") end many words by chance."""
        if text in PRONOUNS:
            return None
        for lemma in self._data.noun_lemmas(text):
            if _is_part(lemma) and (len(lemma) > SHORTEST_PART or self._names_a_person(lemma)):
                return lemma
        return None

    def _without_linking_sound(self, text: str) -> str:
        if self._part(text):
            return text
        for sound in LINKING_SOUNDS:
            shorter = text.removesuffix(sound)
            if shorter != text and self._part(shorter):
                return shorter
        return text

    def _split(
        self, text: str, whole: str, strict: bool, known: dict | None = None
    ) -> list[str] | None:
        """The parts of ``text``, the start of ``whole``, all known nouns;
        unless ``strict``, the longest known noun ``text`` ends in also
        stands alone, whatever comes before it ("Be-arbeiterin"). ``None``
        where no such split exists. ``known`` remembers the strict splits
        of this word's beginnings, so that each is worked out once."""
        if known is None:
            known = {}
        if strict and text in known:
            return known[text]
        result = self._first_split(text, whole, strict, known)
        if strict:
            known[text] = result
        return result

    def _first_split(self, text: str, whole: str, strict: bool, known: dict) -> list[str] | None:
        for start in range(len(text) - SHORTEST_PART + 1):
            tail = text[start:]
            if tail == whole:
                continue
            lemma = self._part(tail)
            if lemma is None:
                continue
            rest = self._without_linking_sound(text[:start])
            if not rest:
                return [lemma]
            before = self._split(rest, whole, True, known)
            if before is not None:
                return before + [lemma]
        if strict:
            return None
        # No split into known nouns: the longest known noun at the end.
        for start in range(1, len(text) - SHORTEST_PART + 1):
            lemma = self._part(text[start:])
            if lemma is not None:
                return [lemma]
        return None

    def parse_compound(self, word: str) -> list[str]:
        """The parts of the compound ``word``, left to right, each a noun
        as Wiktionary writes it ("Vermögensbildung" -> ["Vermögen",
        "Bildung"]).

        A noun the data knows splits only into known nouns, and else is
        returned as itself: "Sekunde" does not end in "Kunde", nor "Angriff"
        in "Riff". A word the data lacks ends in the longest known noun it
        ends in, which gives its forms ("Bearbeiterin" -> ["Arbeiterin"]);
        ``[]`` where it ends in none."""
        whole = word.lower()
        if len(whole) > LONGEST_WORD:
            return []
        own = self._part(whole)
        parts = self._split(whole, whole, strict=own is not None)
        if parts:
            return parts
        return [own] if own else []
