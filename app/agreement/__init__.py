"""Inflectors: they change a word outside a finding so that it agrees with
the alternative that replaces the flagged noun (app/sentence_fit.py).

Every table they use is a closed word class kept in the repository
(articles, endings); open-class word forms come from the rule database as it
is. A word an inflector cannot change returns ``None``, and the alternative
then needs a rewrite by the LLM."""

from typing import Protocol

from spacy.tokens import Token

from app.models import LangType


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
    ) -> str | None:
        """The form of ``site.token`` that agrees with ``alternative``
        (``Features``), where it agreed with ``replaced``; ``""`` to drop the
        word. ``repaired`` holds the new forms of the words before it, by
        token index; ``words`` are the alternative's words and ``forms`` the
        noun-table row of its noun. ``None`` when it cannot be inflected."""


class NoInflector:
    """For a language without inflection rules yet: every site needs the LLM."""

    async def inflect(
        self, site, replaced, alternative, repaired, head, words, forms
    ) -> None:
        return None


def inflectors(static_rules: dict) -> dict[LangType, Inflector]:
    from app.agreement.french import FrenchInflector
    from app.agreement.german import GermanInflector

    return {
        LangType.DE: GermanInflector(static_rules),
        LangType.EN: NoInflector(),
        LangType.FR: FrenchInflector(),
    }
