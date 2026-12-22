from app.models import (
    Config,
    Client,
    GermanGenderEndingType,
    LangType,
    Rule,
    Alternative,
    ResultOut,
    Language,
)
from app.categories import is_sub_category_enabled
from app.alternatives_engine import inklusivum
from app.gender_format import (
    FORM_ARTICLE,
    FORM_COMPOUND,
    convert_form,
    form_span,
    mark_bulk,
    feminine_form,
    singular_part,
    inklusivum_pair,
    inklusivum_target_form,
    noun_ending,
    render_noun_ending,
)
from app.helper import upperfirst
from app.nouns import Nouns
from app.settings import Settings
from spacy.tokens import Doc
import re
from copy import deepcopy
from logging import Logger


class RegexCheck:
    settings: Settings
    logger: Logger
    static_rules: dict
    nouns: Nouns

    def __init__(
        self, settings: Settings, logger: Logger, static_rules: dict, nouns: Nouns
    ):
        self.settings = settings
        self.logger = logger
        self.static_rules = static_rules
        self.nouns = nouns

    async def inklusivum_form(
        self,
        rule: Rule,
        tokens: Doc,
        token_index: int,
        check_text: str,
        text: str,
        start: int,
    ) -> tuple[str, str, int] | None:
        """A separator form written in the Inklusivum: (form, span, start).

        Articles and pronouns from the article table (`die*der` -> `de`),
        nouns from the Inklusivum generator (`Lehrer*innen` -> `Lehrerne`),
        covering the whole word. None where that cannot be done reliably: a
        compound, a noun whose masculine is unknown, an unclear case.
        """
        articles = self.static_rules[LangType.DE]["inklusivum_article_pairs"]
        written, span_start, first = form_span(
            rule, tokens, token_index, check_text, text, start, whole_word=True
        )

        if getattr(rule, "form_kind", None) == FORM_ARTICLE:
            found = inklusivum_pair(written, articles)
            return None if found is None else (found[0], written, span_start)

        if getattr(rule, "form_kind", None) == FORM_COMPOUND:
            return None

        match = re.match(r"^(innen|in)$", noun_ending(text))
        feminine = feminine_form(written)
        if match is None or feminine is None:
            return None

        forms = await self.nouns.german_noun_lookup(feminine)
        masculine = forms.get("male_form") if forms else None
        if not masculine:
            return None

        plural = match.group(1) == "innen"
        target_form = inklusivum_target_form(tokens, first, plural, articles)
        if target_form is None:
            return None

        lexicon = inklusivum.Lexicon.from_static_rules(self.static_rules, LangType.DE)
        form = inklusivum.noun(masculine, feminine, target_form, "", lexicon, True)

        return None if not form else (form, written, span_start)

    async def is_gendered_noun(self, word: str) -> bool:
        """Whether the noun lookup knows `word` together with its other
        gender (`Lehrerin` and `Lehrer`, `Angestellter` and `Angestellte`).
        The word data also holds nouns that name no person (`Plugin`,
        `Freizeit`), so knowing the word alone does not make `Plug:In` a
        gendered form."""
        forms = await self.nouns.german_noun_lookup(word)

        return bool(forms and (forms.get("male_form") or forms.get("female_form")))

    async def handle(
        self,
        config: Config,
        client: Client,
        language: Language,
        full_text: str,
        token_index: int,
        tokens: Doc,
        offsets: dict,
        list_full: list,
        rules: list[Rule],
        check_case=None,
    ) -> list:
        token = tokens[token_index]

        for rule in rules:
            subcategory = is_sub_category_enabled(
                config.disabled_categories, rule.subcategories
            )
            if not subcategory:
                continue

            connector_string = rule.word_types[-1]
            start = token.idx

            # run regex on exactly the token
            if rule.word_types[0] is None:
                text = check_text = token.text
                if connector_string not in token.text:
                    continue

                start_token = token_index
            else:
                try:
                    text = check_text = ""
                    start_token = rule.word_types[0] + token_index
                    max_end_token = rule.word_types[1] + token_index

                    if start_token == max_end_token:
                        check_text = token.text
                        if connector_string == "I":
                            # The Binnen-I marks the ending with a capital that
                            # need not be an I (`RomNja`, `SintiZze`): the
                            # pattern's second group is where it starts.
                            found = re.match(rule.lemma, check_text)
                            connector_string_start = found.start(2) if found else -1
                        else:
                            connector_string_start = check_text.find(connector_string)
                        if connector_string_start == -1:
                            continue

                        text = check_text[connector_string_start:]
                        start += connector_string_start
                    else:
                        multi_part = max_end_token - start_token > 1
                        # "1,2,#" => "#forever"
                        if not multi_part:
                            if token.text != connector_string:
                                continue

                            text = check_text = connector_string
                        elif (
                            start_token + 1 >= len(tokens)
                            or tokens[start_token + 1].text != connector_string
                        ):
                            continue

                    while start_token < max_end_token:
                        offset_token = tokens[start_token]

                        check_text += offset_token.text
                        if start_token >= token_index:
                            text += offset_token.text

                        if offset_token.whitespace_ != "":
                            break

                        start_token += 1
                        if tokens[start_token].text != connector_string:
                            break

                        check_text += connector_string
                        if start_token >= token_index:
                            text += connector_string

                        if connector_string == "(":
                            connector_string = ")"

                        if (
                            connector_string == ")"
                            and tokens[start_token].text == connector_string
                        ):
                            break

                        start_token += 1
                except IndexError:
                    pass

            # handle "Noch besser x/f/m."
            text = text.rstrip(".")
            check_text = check_text.rstrip(".")

            if text == "" or not re.search(rule.lemma, check_text):
                continue

            if connector_string == "I":
                check_text_lower = upperfirst(check_text.lower())
                # A noun is looked up as the singular, like in the other
                # formats: `LehrerInnen` as `Lehrerin`, `SintiZze` as
                # `Sintiza`. The article rule has no groups.
                found = re.search(rule.lemma, check_text)
                singular = (
                    found.group(1) + singular_part(found.group(2).lower())
                    if found.re.groups >= 2
                    else check_text_lower
                )
                check_text = check_text_lower
                if not await self.is_gendered_noun(singular):
                    continue

            # handle "Kund(-innen)"
            if text == ")" and "(" in check_text:
                ending_start = check_text.find("(")
                text = check_text[ending_start:]
                start = tokens[token_index - 1].idx + ending_start

            alternatives = rule.alternatives
            explanation = rule.explanation
            url = rule.url
            icon = rule.icon

            if subcategory == "d_and_i":
                if check_case == "gender_denom" and check_text.islower():
                    text_split = text.split(connector_string)
                    if (
                        text_split[0]
                        not in self.static_rules[LangType.DE]["feminine_articles"]
                        or text_split[1]
                        not in self.static_rules[LangType.DE]["masculine_articles"]
                    ):
                        continue

            elif subcategory == "gendered_denominations_ending_advanced":
                # The same form in the configured format, written by
                # app/gender_format.py so every mismatch has exactly one
                # alternative and accepting them all is a format switch.
                target = config.german_gender_ending
                if target == GermanGenderEndingType.INKLUSIVUM:
                    written = await self.inklusivum_form(
                        rule, tokens, token_index, check_text, text, start
                    )
                    if written is None:
                        continue

                    converted, text, start = written
                elif getattr(rule, "form_kind", None) == FORM_ARTICLE:
                    # An article or pronoun: `die*der`, `Der/die`, `jede*r`;
                    # the article table decides, so `Klasse/n` is left alone.
                    # A split form (`die / der`) is covered whole, not "/der".
                    form, form_start, _ = form_span(
                        rule, tokens, token_index, check_text, text, start, False
                    )

                    converted = convert_form(
                        form,
                        target,
                        self.static_rules[LangType.DE]["inclusive_article_forms"],
                        self.static_rules[LangType.DE]["articles"],
                    )
                    # Unknown, or already written the configured way.
                    if converted is None or converted == form:
                        continue

                    text, start = form, form_start
                else:
                    # A noun ending: `*innen`, `/in`, `Innen`, `(innen)`, `*r`,
                    # on a word that is a person noun (Lehrerin, Angestellter),
                    # so a switch leaves `Podcasts/in` alone.
                    feminine = feminine_form(check_text)
                    if feminine is not None and not await self.is_gendered_noun(
                        feminine
                    ):
                        continue

                    converted = render_noun_ending(noun_ending(text), target)
                    if converted is None or converted == text:
                        continue

                alternatives = [Alternative(converted)]
            elif subcategory.startswith("gender_specific_abbreviation"):
                has_advanced = is_sub_category_enabled(
                    config.disabled_categories, "gender_specific_abbreviation_advanced"
                )

                parenthesis = (
                    token_index > 0
                    and tokens[token_index - 1].text == "("
                    and len(tokens) > token_index + len(text)
                    and tokens[token_index + len(text)].text == ")"
                )

                letters = text
                if parenthesis:
                    letters = letters[1:-1]

                letters = text.split("/")

                letters = list(map(lambda x: x.upper(), letters))
                is_lower = text[0].islower()

                all_letters = deepcopy(letters)

                veteran_letter = "V"
                diverse_letter = "D"
                if diverse_letter not in letters and "*" not in letters:
                    letters.append(diverse_letter)
                elif not has_advanced:
                    continue

                x_letter = "X"
                without_x = True
                if "X" in letters:
                    letters.remove("X")
                    without_x = False

                without_v = True
                if "V" in letters:
                    letters.remove("V")
                    without_v = False

                if "W" in letters:
                    for letter_index in range(len(letters)):
                        if letters[letter_index] == "W":
                            letters[letter_index] = "F"
                            break

                if has_advanced:
                    letters = sorted(letters)

                alternative = "/".join(letters)
                if is_lower:
                    alternative = alternative.lower()
                    diverse_letter = diverse_letter.lower()
                    veteran_letter = veteran_letter.lower()
                    x_letter = x_letter.lower()

                if parenthesis:
                    start -= 1
                    text = f"({text})"
                    alternative = f"({alternative})"

                context_v = "include veterans"
                context_d = language.translate("GENDERABBREVIATIONCONTEXT")
                context_remove = language.translate("GENDERABBREVIATIONCONTEXTREMOVE")
                explanation = language.translate("GENDERABBREVIATIONEXPLANATION")

                if language.lang == LangType.DE:
                    alternative = alternative.replace("f", "w")

                alternative_3 = None
                alternative = Alternative(alternative)
                if "*" in alternative.lemma:
                    alternative_2 = alternative.lemma.replace("*", diverse_letter)
                    alternative_v = alternative_2
                    alternative_2 = Alternative(alternative_2)
                    alternative_2.label = context_d
                    if not without_x:
                        alternative_3 = alternative.lemma.replace("*", x_letter)
                        alternative_3 = Alternative(alternative_3)
                else:
                    alternative_2 = alternative.lemma.replace(diverse_letter, "*")
                    alternative_2 = Alternative(alternative_2)
                    alternative_v = alternative.lemma
                    if not without_x:
                        alternative_3 = alternative.lemma.replace(
                            diverse_letter, x_letter
                        )
                        alternative_3 = Alternative(alternative_3)

                    alternative.label = context_d

                if language.lang == LangType.EN:
                    alternative_v = alternative_v.replace(
                        diverse_letter, diverse_letter + "/" + veteran_letter
                    )
                    alternative_v = Alternative(alternative_v)

                    if without_v is False:
                        alternative_v.label = context_d
                        alternative = alternative_v
                    else:
                        alternative_v.label = context_v

                remove_alternative = Alternative("-")
                remove_alternative.is_remove = True
                remove_alternative.label = context_remove
                alternatives = [
                    remove_alternative,
                    Alternative(language.translate("ALLGENDER")),
                ]

                # case "d/f/m/v" => do not suggest "d/v/f/m"
                if (
                    len(all_letters) < len(alternative.lemma.split("/"))
                    or (all_letters[0] != "d" and all_letters[0] != "*")
                    or all_letters[-1] != "m"
                ):
                    alternatives.append(alternative)

                if not has_advanced:
                    alternative_sorted = Alternative("/".join(sorted(letters)))
                    alternative_sorted.label = context_d

                    if parenthesis:
                        alternative_sorted.lemma = f"({alternative_sorted.lemma})"

                    if is_lower:
                        alternative_sorted.lemma = alternative_sorted.lemma.lower()

                    alternatives.append(alternative_sorted)

                if language.lang == LangType.EN and without_v:
                    alternatives.append(alternative_v)

                if language.lang == LangType.DE or "*" in alternative.lemma:
                    alternatives.append(alternative_2)

                if alternative_3 is not None:
                    alternatives.append(alternative_3)

            skip_token = start_token + 1

            result = ResultOut.factory(
                config,
                client,
                language,
                text,
                rule.text_id,
                full_text,
                offsets,
                subcategory,
                start,
                None,
                alternatives,
                None,
                explanation,
                url,
                icon,
            )
            if subcategory == "gendered_denominations_ending_advanced":
                mark_bulk(result, 0)
            list_full.append(result)

            return skip_token

        return token_index
