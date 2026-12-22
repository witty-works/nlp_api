"""Formatting helpers for gendered/inclusive alternatives."""

from app.models import LangType, INKLUSIVUM_SEPARATOR
from app.helper import upperfirst, find_common_prefix
from app.gender_format import render_noun_ending, render_pair
from app.alternatives_engine import inklusivum


def inklusivum_alternative(
    static_rules: dict, lang: LangType, male_form: str, female_form: str
) -> str | None:
    """Inklusivum form for a pair where only the surface forms are known.

    Reached from callers without declension data, the rephrase endpoint above
    all. It goes through the same rules as the main path rather than the bare
    noun ending, so that articles, adjectives used as nouns, the loanword
    classes and the words that take no ending are all handled here too.
    """
    rules = static_rules.get(lang, {})
    articles = rules.get("masculine_articles", {})
    entry = articles.get(male_form.lower())
    if entry:
        forms = {article.inklusivum for article in entry.values() if article.inklusivum}
        if len(forms) == 1:
            article_form = forms.pop()
            return upperfirst(article_form) if male_form[:1].isupper() else article_form
        return None

    return inklusivum.noun(
        male_form,
        female_form,
        None,
        "",
        inklusivum.Lexicon.from_static_rules(static_rules, lang),
    )


def inclusive_alternative(
    static_rules: dict,
    lang: LangType,
    male_form: str,
    female_form: str,
    prefix: str,
    separator: str,
    separate_gender_plural: bool,
):
    """The inclusive form of a masculine and a feminine. `separator` comes
    from Config.get_gender_separators: for German the format itself (a
    GermanGenderEndingType, which is a str), for French the separator."""
    if lang == LangType.DE:
        # Everything below assembles a word around a separator, which the
        # Inklusivum does not have. The main path builds these in
        # alternatives.py, where the declensions are available; callers that
        # only hold surface forms, such as the rephrase endpoint, land here.
        if separator == INKLUSIVUM_SEPARATOR:
            return inklusivum_alternative(static_rules, lang, male_form, female_form)

        if male_form.lower() in static_rules[lang]["masculine_articles"]:
            # At the start of a sentence both come capitalised; only the
            # first part of the pair keeps it: `Die*der`, not `Die*Der`.
            if female_form[:1].isupper():
                male_form = male_form[:1].lower() + male_form[1:]
            return render_pair(female_form, male_form, separator)

        common_prefix = (
            ""
            if male_form.endswith("mann")
            else find_common_prefix(male_form, female_form, False, False)
        )
        if len(male_form) - len(common_prefix) > 2:
            # Two whole words: Ärztin*Arzt, Kauffrau/Kaufmann.
            return _add_german_prefix(
                render_pair(
                    female_form, _add_german_prefix(male_form, prefix), separator
                ),
                prefix,
            )
        if len(female_form) >= len(male_form):
            # Mitarbeiterin + Mitarbeiter = Mitarbeiter*in
            suffix = female_form[len(common_prefix) :]
        else:
            # Vorgesetzte + Vorgesetzter = Vorgesetzte*r
            suffix = male_form[len(common_prefix) :]

        return _add_german_prefix(
            common_prefix + render_noun_ending(suffix, separator), prefix
        )

    if lang == LangType.FR:
        male_form_lower = male_form.lower()
        if male_form_lower in static_rules[lang]["masculine_articles"]:
            inclusive_form = static_rules[lang]["masculine_articles"][male_form_lower]
            if male_form != male_form_lower:
                inclusive_form = upperfirst(inclusive_form)
            return inclusive_form

        common_prefix = find_common_prefix(male_form, female_form, False, False)
        # Il est un poète
        if len(common_prefix) < 3:
            return prefix + male_form + separator + female_form.lower()

        if (
            male_form.endswith("es")
            and female_form.endswith("s")
            and len(female_form) > len(male_form)
            and female_form.startswith(male_form[:-1])
        ):
            # maires / mairesses => maire·sses: no masculine singular ends in
            # an unaccented -es, so its s is the plural's even where the
            # feminine repeats it.
            gender_prefix = male_form[:-1]
            suffix = female_form[len(gender_prefix) :]
        else:
            if len(female_form) >= len(male_form):
                suffix = female_form[len(common_prefix) :]
                gender_prefix = male_form
            else:
                suffix = male_form[len(common_prefix) :]
                gender_prefix = female_form

            # expérimentés / expérimentées => expérimenté·es: a final `s`
            # beyond what both forms share is the plural's. One they share
            # belongs to the word itself: gros / grosse => gros·se, not
            # gro·se (#1366).
            if gender_prefix.endswith("s") and len(gender_prefix) > len(common_prefix):
                gender_prefix = gender_prefix[0:-1]

        if separate_gender_plural and suffix.endswith("s"):
            suffix = suffix[0:-1] + separator + "s"

        return prefix + gender_prefix + separator + suffix

    return None


def _add_german_prefix(word: str, prefix: str) -> str:
    if len(prefix) == 0 or word.startswith(prefix):
        return word

    if not word.startswith("-") and not prefix.endswith("-"):
        word = word[0].lower() + word[1:]

    return prefix + word
