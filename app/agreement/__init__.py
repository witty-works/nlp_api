"""Inflectors: they change a word outside a finding so that it agrees with
the alternative that replaces the flagged noun (app/sentence_fit.py).

Every table they use is a closed word class kept in the repository
(articles, endings); open-class word forms come from the rule database as it
is. A word an inflector cannot change returns ``None``, and the alternative
then needs a rewrite by the LLM."""

from dataclasses import dataclass
from typing import Protocol

from spacy.tokens import Token

from app.models import Config, GenderedRolesFormatType, LangType


@dataclass(frozen=True)
class GenderFormat:
    """How the user writes both genders, from their config: the form of a
    word that has to agree with an alternative that names no gender ("les
    responsables") or both ("la·le responsable"). Inclusive forms take the
    configured separator, a second one before the plural "s" where the
    separator asks for it ("content·e·s"), and the full or short suffix;
    binary forms join both words ("contents et contentes")."""

    inclusive: bool
    binary: bool
    separator: str
    separate_plural: bool
    suffix: str


def gender_format(config: Config, lang: LangType) -> GenderFormat | None:
    """The user's format; None for a language without gendered agreement or
    a user who wants neither inclusive nor binary forms."""
    if lang != LangType.FR:
        return None
    inclusive = Config.gendered_roles_format_inclusive(config.gendered_roles_format)
    binary = config.gendered_roles_format == GenderedRolesFormatType.BINARY_GENDER
    if not inclusive and not binary:
        return None
    separator, _, separate_plural = config.get_gender_separators_from_config(lang)
    return GenderFormat(
        inclusive, binary, separator, separate_plural, config.french_gender_suffix
    )


class Inflector(Protocol):
    async def inflect(
        self,
        site,
        replaced,
        alternative,
        repaired: dict[int, str],
        head: Token,
        words: list[str],
        forms: dict | None,
        gender_format: GenderFormat | None = None,
    ) -> str | None:
        """The form of ``site.token`` that agrees with ``alternative``
        (``Features``), where it agreed with ``replaced``; ``""`` to drop the
        word. ``repaired`` holds the new forms of the words before it, by
        token index; ``words`` are the alternative's words and ``forms`` the
        noun-table row of its noun; ``gender_format`` is the user's way of
        writing both genders. ``None`` when it cannot be inflected."""


class NoInflector:
    """For a language without inflection rules yet: every site needs the LLM."""

    async def inflect(
        self,
        site,
        replaced,
        alternative,
        repaired,
        head,
        words,
        forms,
        gender_format=None,
    ) -> None:
        return None


def inflectors(static_rules: dict, db=None) -> dict[LangType, Inflector]:
    from app.agreement.english import EnglishInflector
    from app.agreement.french import FrenchInflector
    from app.agreement.german import GermanInflector

    return {
        LangType.DE: GermanInflector(static_rules, db),
        LangType.EN: EnglishInflector(),
        LangType.FR: FrenchInflector(),
    }
