# Gender-inclusive forms in German and French

This document describes how the API splits text into words where gender-inclusive forms are involved, how it recognises those forms in German and French, and how it writes them: in suggestions for a generic masculine, and when it switches a text from one gender format to another. It is meant for contributors to the API, for maintainers of the libraries we build on (spaCy in particular) who want to know which cases matter to us, and for anyone who wants to implement the same behaviour elsewhere. It describes the code as it is on the development branch; the algorithms are in use and change when a new edge case is fixed, and the gaps we know of, including bugs not yet fixed, are listed in [Known gaps](#known-gaps).

## Table of Contents

- [Background on the formats](#background-on-the-formats)
- [Where the code lives](#where-the-code-lives)
- [How the tokenizer splits gendered forms](#how-the-tokenizer-splits-gendered-forms)
- [How German forms are read](#how-german-forms-are-read)
- [How German forms are written](#how-german-forms-are-written)
- [How French forms are read and written](#how-french-forms-are-read-and-written)
- [The gender format switch](#the-gender-format-switch)
- [Edge cases and how they are handled](#edge-cases-and-how-they-are-handled)
- [Known gaps](#known-gaps)
- [Using this code outside the API](#using-this-code-outside-the-api)
- [See Also](#see-also)

---

## Background on the formats

Our blog posts explain the formats and why Witty offers them:

- [How to write inclusively in gendered languages like German](https://www.witty.works/en/blog/gender-inclusive-writing-in-german) (English)
- [Gender-neutrale Sprache in Deutsch](https://www.witty.works/de/blog/inklusiv-schreiben-auf-deutsch) (German)
- [Écriture inclusive en français](https://www.witty.works/fr/blog/ecriture-inclusive-en-fran%C3%A7ais) (French, including the point médian)

A user picks one format per language in the config ([Gender-Inclusive Formatting](./request-configuration.md#gender-inclusive-formatting) lists the fields):

| Config field | Values | Example |
| --- | --- | --- |
| `german_gender_ending` | `*in` (default), `_in`, `:in`, `/in`, `/-in`, `In` (Binnen-I), `()`, `(-)`, `de-e` (Inklusivum) | `Lehrer*innen`, `Lehrer_innen`, `Lehrer:innen`, `Lehrer/innen`, `Lehrer/-innen`, `LehrerInnen`, `Lehrer(innen)`, `Lehrer(-innen)`, `Lehrerne` |
| `french_gender_separator` | `·` (point médian, default), `·s`, `.`, `.s`, `/`, `/s` | `enseignant·es`, `enseignant·e·s`, `enseignant.es`, `enseignant.e.s`, `enseignant/es`, `enseignant/e/s` |
| `french_gender_suffix` | `short` (default), `full` | `utilisateur·rice`, `utilisateur·trice` |

The values with an `s` write the plural `s` after a separator of its own. The Inklusivum is a declension system and has its own document, [Inklusivum (de-e)](./inklusivum.md); this document covers it only where it shares code with the separator formats.

## Where the code lives

| Concern | Location |
| --- | --- |
| Tokenizer adjustments | `tune_tokenizer` in [app/model.py](../app/model.py) |
| Part-of-speech fix for German gendered nouns | `load_nlp_model` in [app/model.py](../app/model.py) (the `attribute_ruler` pattern) |
| The patterns that recognise each German format | `_gendereddenom_ending`, `_gendereddenom_ending_article`, `GENDER_ENDING_PARTS` in [app/models.py](../app/models.py) |
| Reading and writing German and French forms, the switch | [app/gender_format.py](../app/gender_format.py) |
| Which rules run on a token | `german_gender_endings`, `french_gender_endings` in [app/rule_processors.py](../app/rule_processors.py) |
| Matching a rule against tokens, the noun lookup | `handle` in [app/regex_check.py](../app/regex_check.py) |
| Building a suggestion from a masculine and a feminine | `inclusive_alternative` in [app/alternatives_engine/formatting.py](../app/alternatives_engine/formatting.py), called from [app/alternatives.py](../app/alternatives.py) |
| German articles and pronouns in each format | [training_data/de/articles.csv](../training_data/de/articles.csv), `Alternative` column (`die~der`, `jede~r`) |

The tests that pin the behaviour described here:

- [tests/test_unit.py](../tests/test_unit.py): `test_german_tokenizer_keeps_gender_colon_forms_whole`, `test_german_tokenizer_drops_only_the_colon_rule`
- [tests/test_gender_format.py](../tests/test_gender_format.py): reading, writing and switching every German format, and the French conversion
- [tests/test_french_point_form.py](../tests/test_french_point_form.py) and [tests/test_french_gender_suffix.py](../tests/test_french_gender_suffix.py): writing French forms
- [tests/test_gender_ending/](../tests/test_gender_ending/): API cases for German forms, look-alikes included

## How the tokenizer splits gendered forms

Everything downstream works on spaCy tokens, so whether a form stays one token decides how it can be read. The API keeps the tokenizer that comes with each spaCy pipeline and changes its infix and suffix rules at startup (`tune_tokenizer`):

- **German: the colon between letters is never split.** spaCy's German infix rules split a colon between two letters. Since spaCy 3.8.20 they make an exception for a list of gender endings (`Kund:innen`, `jede:r`), but other colon forms are still split: the gender part inside a compound (`Lehrer:innenzimmer`), a capitalised ending (`Kund:Innen`), the Sinti and Rom endings (`Sinti:zze`, `Rom:nja`) and article or pronoun pairs (`der:die`). The API reads all of these as one form, so it drops the colon rule entirely: every infix pattern that splits the colon in `der:die` is removed, and the others stay. Because the rule set is replaced at runtime, this does not depend on the spaCy version or on what a packaged pipeline was trained with.
- **English and French: hyphen compounds stay whole.** The infix rule for hyphens is removed, so `porte-parole` is one token.
- **German, English and French: a trailing full stop is split off**, so `Lehrer:innen.` at the end of a sentence is `Lehrer:innen` and `.` ([spaCy discussion #12930](https://github.com/explosion/spaCy/discussions/12930)). Tokenizer exceptions keep theirs: abbreviations such as `z.B.` and single letters such as the `s.` in `enseignant/e/s.`.

With these adjustments the German and French formats come out of the tokenizer like this:

| Written | Tokens |
| --- | --- |
| `Lehrer*innen`, `Lehrer_innen`, `Lehrer:innen`, `Lehrer/-innen`, `LehrerInnen` | one token |
| `Mitarbeiter*innengespräch`, `Lehrer:innen-Team`, `Kund:Innen`, `Rom:nja`, `Sinti*zze` | one token |
| `die*der`, `die:der`, `jede/-r`, `Angestellte*r` | one token |
| `Lehrer/innen`, `Angestellte/r`, `die/der`, `jede/r` | `Lehrer` `/` `innen` |
| `Lehrer(innen)`, `jede(r)` | `Lehrer` `(` `innen` `)` |
| `Lehrer(-innen)`, `ein(-e)` | `Lehrer(-innen` `)` |
| `Mitarbeiter/-innengespräch`, `LehrerInnenzimmer` | one token |
| `Mitarbeiter/innengespräch`, `Mitarbeiter(innen)gespräch` | `Mitarbeiter` `/` `innengespräch`; `Mitarbeiter` `(` `innen` `)` `gespräch` |
| `enseignant·e·s`, `enseignant·es`, `enseignant.e.s`, `utilisateur·rice·s`, `la·le`, `un·e`, `un.e` | one token |
| `enseignant/e/s`, `enseignant/es`, `la/le` | `enseignant` `/` `e` `/` `s` |

Forms in one token are matched against the token's text. Forms the tokenizer split are put back together from the tokens around the separator.

The de 3.8.0 tagger reads some German gendered nouns as adjectives. An `attribute_ruler` pattern in `load_nlp_model` tags every token of the shape `Wort:in` or `Wort*innen` as a noun (`NOUN`, `NN`); the case it fixes is `tests/test_spacy_analysis/de_gender_colon`.

## How German forms are read

German forms come in these kinds, each with its own pattern per format:

- **A noun with a gender ending:** `Lehrer*innen`, `Kolleg:in`, `Angestellte_r`, `LehrerInnen`, `Lehrer(innen)`. What may follow the separator is one list, `GENDER_ENDING_PARTS` in [app/models.py](../app/models.py): `innen`, `in`, `r`, `nja`, `ze`, `zze`, `iza`, `eza`. The stem is one capitalised word and may contain `ß` (`Großhändler*innen`); a stem with a hyphen or a second capital (`IT-Berater*innen`) is not read ([#1412](https://github.com/witty-works/nlp_api/issues/1412)).
- **A compound with the gender part inside:** `Mitarbeiter*innengespräch`, `Lehrer:innen-Team`, `Sinti*zzegruppe`, `Rom*nja-Verband`. Only the plural endings start a compound. Compounds in one token are read only in the infix formats (`*`, `_`, `:`). With `()` the tokenizer splits a compound, and the noun rule reads its first tokens: `Mitarbeiter(innen)gespräch` is switched to `Mitarbeiter:innengespräch`. Compounds in the slash formats and the Binnen-I are not read (see [Known gaps](#known-gaps)).
- **An article or pronoun pair, or a word with a short ending:** `die*der`, `der/die`, `ihr*sein`, `jede*r`, `ein(-e)`. The pattern only checks the shape (a short word, the separator, another short word); whether it is a gendered form is decided against the `Alternative` column of [training_data/de/articles.csv](../training_data/de/articles.csv). That is why `Klasse/n` is left alone.

A Binnen-I after a separator, `Kund:Innen`, mixes two formats. It is read in every separator format, the configured one included, and written as the configured format would write it (`Kund:innen`).

Before any pattern runs, `german_gender_endings` checks whether the token or one of the next three has a marker at all (a separator, a bracket, a capital `I`, or a lowercase letter followed by `R`, `Nja`, `Ze` or `Zze`). Most tokens have none and skip the rules.

The rules run in these groups:

- **The configured format's own forms** (subcategory `d_and_i`) produce a result without alternatives, so the other rules do not read `Lehrer` in `Lehrer*innen` as a generic masculine.
- **Forms written in any other format** (subcategory `gendered_denominations_ending_advanced`) become alerts for the [gender format switch](#the-gender-format-switch). They run only where the config asks for inclusive forms (`gendered_roles_format` `inclusive_gender` or `both`) and the subcategory is enabled.

The switch only converts a noun when the noun lookup knows its feminine singular, and a Binnen-I form is only read when it does: `feminine_form` turns `Lehrer*innen` and `Lehrer/innengespräch` into `Lehrerin`, `Angestellte(r)` into `Angestellter` and `Sinti*zze` into `Sintiza`, and `german_noun_lookup` checks it against the declension table. This keeps look-alikes out of the switch: `Podcasts/in`, `LinkedIn`, `Check:In`, `Plug:In`, `Login/In`, `Frei*zeit`.

When the tokenizer has split a form (`Lehrer` `/` `innen`), the first token on its own looks like a masculine noun. `gendered_form_end` in [app/gender_format.py](../app/gender_format.py) recognises it as the start of a form, and `on_gendered_form` in [app/rule_processors.py](../app/rule_processors.py) drops the alerts that would offer to gender `Lehrer` again.

## How German forms are written

### Suggestions for a masculine or feminine role noun

A role noun with its article gets the same inclusive suggestion whichever gender it is written in: with `:in` configured, `Der Lehrer` and `Die Lehrerin` both get `Die:der Lehrer:in`, and `Ein Lehrer` and `Eine Lehrerin` both get `Ein:e Lehrer:in`. Only the masculine joins the [gender format switch](#the-gender-format-switch).

- **The article** comes from the `Alternative` column of [training_data/de/articles.csv](../training_data/de/articles.csv), one row per case: `die~der`, `ein~e`, `eine~n` (accusative). The same table gives pronouns (`jede~r`, `ihre~n`). [app/alternatives.py](../app/alternatives.py) builds the suggestion with a slash in place of `~`, and `write_slash_forms` in [app/gender_format.py](../app/gender_format.py) writes it in the configured format with the switch's own writers: a pair with the format's pair separator (`die:der`, `die/der` in the bracket formats), a short ending as the format writes endings (`ein:e`, `ein(e)`).
- **The noun** is built by `inclusive_alternative` in [app/alternatives_engine/formatting.py](../app/alternatives_engine/formatting.py) from its masculine and feminine forms in the declension table. The two forms are compared letter by letter. If the masculine has at most two letters beyond what both share, the shared part is followed by the rest of the longer form, written as the switch writes a noun ending (`render_noun_ending`): `Lehrer`, `Lehrerin` give `Lehrer*in`; `Angestellter`, `Angestellte` give `Angestellte*r`. If the masculine differs by more, or ends in `mann`, the two whole words are joined as a pair, feminine first (`render_pair`): `Arzt`, `Ärztin` give `Ärztin*Arzt`, or `Ärztin/Arzt` in the formats that join pairs with a slash; `Kaufmann`, `Kauffrau` give `Kauffrau*Kaufmann`.

So a suggestion is spelled exactly as the switch spells the same form, in every format: `Die/der Lehrer(in)` and `eine(n) Ärztin/Arzt` with `()`, `Die/der LehrerIn` and `Angestellte/r` with the Binnen-I. `test_suggestions_are_written_as_the_switch_writes_them` checks this for every separator format.

Callers that hold only the two surface forms, such as the rephrase endpoint, also get articles from `inclusive_alternative`, which writes them as a pair, feminine first (`die*der`). The Inklusivum never goes through a separator; see [Inklusivum (de-e)](./inklusivum.md).

### Converting a form to another format

The switch reads the parts of a form and writes them again in the configured format, using the `FormatSpec` of each format in [app/gender_format.py](../app/gender_format.py):

- **Noun endings** (`render_noun_ending`): `innen` becomes `*innen`, `_innen`, `:innen`, `/innen`, `/-innen`, `Innen`, `(innen)` or `(-innen)`. The Binnen-I capitalises every ending but `r`, which it writes with a slash (`Angestellte/r`), as Binnen-I texts do; it reads both spellings. `nja`, `ze` and `zze` get their own capital: `RomNja`, `SintiZze`.
- **Compounds:** only the gender part is marked, so brackets close before the rest of the word: `Mitarbeiter*innengespräch` becomes `Mitarbeiter(innen)gespräch`.
- **Pairs and short endings** (`convert_form`): `die*der` becomes `die/der`, `jede*r` becomes `jede(r)`. The infix formats join a pair with their own separator, the others with a slash. The writer's order and the case of the first letter are kept, so `Der/die` at the start of a sentence stays capitalised.
- **Into the Inklusivum:** articles come from the article table (`die*der` gives `de`) and nouns from the Inklusivum generator, which needs number and case: `Die Lehrer*innen` gives `Lehrerne`.

## How French forms are read and written

### Writing a form from a masculine and a feminine

`inclusive_alternative` joins the masculine, the separator and the part of the feminine that differs:

1. Articles and pronouns come from a table in [app/rules.py](../app/rules.py) that maps the masculine and the feminine to the same inclusive form: `le` and `la` give `la·le`, `un` and `une` give `un·e`, `du` and `de la` give `de la·du`, `il` and `elle` give `iel`, `celui` and `celle` give `cellui`. So `Le directeur` and `La directrice` get the same suggestions; only the masculine joins the [gender format switch](#the-gender-format-switch).
2. The two forms are compared letter by letter. The masculine is followed by the separator and the part of the feminine after what both share: `utilisateur`, `utilisatrice` give `utilisateur·rice`. Where the feminine is the shorter form, the two swap places.
3. A final `s` beyond what both forms share belongs to the plural and is left out of the stem: `enseignants`, `enseignantes` give `enseignant·es`, or `enseignant·e·s` in the formats with a separate plural `s`. An `s` both forms share belongs to the word: `gros`, `grosse` give `gros·se`.
4. A masculine ending in an unaccented `-es` is a plural, because no masculine singular ends that way: `maires`, `mairesses` give `maire·sses`.
5. If the forms share fewer than three letters, the two whole words are joined: `poète`, `poétesse` give `poète·poétesse`.

`french_suffix_form` then writes the feminine suffix as `french_gender_suffix` asks, where a role has two: `utilisateur·rice` or `utilisateur·trice`, `vendeur·se` or `vendeur·euse`, `heureux·se` or `heureux·euse`. Forms whose two suffixes do not differ (`enseignant·e`, `musicien·ne`) stay as written. The writer's capitals are kept (`Serveur·Se`, `UTILISATEUR·RICE`).

### Reading a form written in another format

Where the switch is enabled, `french_gender_endings` runs first on every French token, so the other rules do not read `enseignant` in `enseignant/e/s` as a masculine noun of its own. A form with `·` or `.` is one token; a slash form is put back together from the tokens (`enseignant` `/` `e` `/` `s`), leaving out a full stop the tokenizer kept on the last part at the end of a sentence.

`convert_french` accepts a form when:

- it is a word, a separator (`·`, `.` or `/`) and a suffix, optionally followed by the same separator and `s`;
- for an article, the two parts are the two genders of an article (`la/le`) or the masculine plus an ending that makes the feminine (`un.e`);
- for a noun or adjective, the suffix is one of `FRENCH_FEMININE_SUFFIXES`, the stem has at least three letters, and the spaCy model has a word vector for the stem.

`site.fr` is left alone because `fr` is no feminine suffix, `p.ex` because `p` is too short a stem. The vector check keeps out stems that are no French word; a model without vectors converts no French forms, and the API warns about it at startup. An address such as `contact.chanteur.se` or `www.chanteur.se` does not have the shape of a form, but `chanteur.se` on its own does and is converted.

When `french_suffix_form` rewrites the suffix of a whole text, such as an LLM suggestion, it leaves addresses alone under the `.` separator: a word with `@` or `://`, one starting with `www.`, or one with a dot before the role (`contact.chanteur.se`).

A doublet such as `les enseignants et les enseignantes` or `le directeur ou la directrice` is recognised by `french_doublet` and offered as one form: `les enseignant·es`.

## The gender format switch

Every alert for a form written in another format has exactly one alternative, the same form in the configured format, and is marked `bulk: "gender_format"`. Generic masculines that can be gendered in the configured format (`Der Lehrer` gives `Die:der Lehrer:in`) are added to the same group by `mark_masculines_for_bulk`. A client that accepts all alerts in the group switches the whole text.

Some alerts stay out of the switch so that accepting the group never leaves a half-converted or ungrammatical text:

- feminine forms (`Die Lehrerin` usually refers to one particular woman);
- a masculine that starts a pair formula the rules did not recognise, usually because of a typo (`Schüler und Schüllerinnen`): a conjunction followed by a word that starts like the masculine (its first three letters, umlauts aside) and ends in `in`, `innen` or the typo `inen`. `und ein`, `und sein` or a name such as `Martin` do not count;
- an alternative that only fits the sentence with further edits (`ein guter Lehrer*in`);
- Inklusivum nouns, because switching out of the Inklusivum is not supported.

## Edge cases and how they are handled

| Written | Configured | Result | Pinned by |
| --- | --- | --- | --- |
| `Lehrer:innenzimmer`, `Der:die`, `sie:er` | any | one token | `test_german_tokenizer_keeps_gender_colon_forms_whole` |
| `Schüler*innenvertretung`, `Lehrer*innen-Team` | `:in` | `Schüler:innenvertretung`, `Lehrer:innen-Team` | `test_title_case_pairs_and_compounds_switch_too` |
| `Kund:Innen` | `:in` | `Kund:innen` | `test_capital_i_after_separator` |
| `Sinti*zze`, `Rom*nja` | `In` | `SintiZze`, `RomNja` | `test_binnen_i_reads_and_writes_the_sinti_and_rom_endings` |
| `Sinti:ze` | `*in` | `Sinti*ze` | `test_sinti_and_rom_forms_switch` |
| `Großhändler*innen`, `GroßhändlerInnen` | `:in` | `Großhändler:innen` | `test_nouns_with_sharp_s_switch` |
| `Lehrer*innen-Team`, `Schüler*innenvertretung` | `()` | `Lehrer(innen)-Team`, `Schüler(innen)vertretung` | `test_title_case_pairs_and_compounds_switch_too` |
| `Podcasts/in`, `LinkedIn`, `Check:In`, `Login/In`, `Frei*zeit` | `:in` | left alone: not in the noun lookup | `test_switching_leaves_look_alikes_alone` |
| `Klasse/n`, `und/oder`, `km/h` | `:in` | left alone: not in the article table | `test_switching_leaves_look_alikes_alone` |
| `Der/die` at the start of a sentence | `:in` | `Der:die` | `test_convert_form_only_knows_the_article_table` |
| `Schüler und Schüllerinnen` | `:in` | the masculine is left out of the switch | `test_the_switch_also_genders_generic_masculines` |
| `enseignant/e/s` | `·` | `enseignant·es` | `test_convert_french_moves_the_plural` |
| `site.fr`, `p.ex.` | `·` | left alone: no feminine suffix, too short a stem | `test_french_look_alikes_are_left_alone` |
| `Il est corpulent.` (suggestion from `gros`, `grosse`) | `·` | `gros·se` | `test_corpulent_gets_gros_se` |
| `Les maires sont élus.` (suggestion from `maires`, `mairesses`) | `·` | `maire·sses` | `test_les_maires_get_maire_sses` |
| `contact.chanteur.se`, `www.chanteur.se` in a suggestion | `.` with `french_gender_suffix: full` | left alone: an address | `test_suffix_form_leaves_addresses_under_the_point_separator` |

## Known gaps

- **Nouns missing from the noun lookup are not converted.** For `Straßenfeger*innen` and `Außenministerin` neither the word nor a part the compound splitter finds is in the declension table, so their forms are not switched. Word forms from Wiktionary ([#1373](https://github.com/witty-works/nlp_api/issues/1373)) would add them.
- **Forms with `mann` and `frau` are not read** ([#1410](https://github.com/witty-works/nlp_api/issues/1410)). `Kaufmann:frau` is not switched; only the endings in `GENDER_ENDING_PARTS` are.
- **Compounds in the slash formats and the Binnen-I are not read** ([#1411](https://github.com/witty-works/nlp_api/issues/1411)), also where they stay one token (`Mitarbeiter/-innengespräch`, `LehrerInnenzimmer`). In `Mitarbeiter/innengespräch` the first part is flagged on its own and offered `Mitarbeiter:innen`, which gives `Mitarbeiter:innen/innengespräch`.
- **Stems with a hyphen or a second capital are not read** ([#1412](https://github.com/witty-works/nlp_api/issues/1412)): `E-Mail-Nutzer*innen`, `IT-Berater*innen` stay one token but are not switched.
- **Switching out of the Inklusivum is not supported**; see [Inklusivum (de-e)](./inklusivum.md).
- **French needs word vectors.** A French pipeline without vectors converts no forms.

## Using this code outside the API

The reading and writing rules here are mostly independent of the rest of the API. They need a tokenizer configured as above, the noun lookup and declension table, the article tables, word vectors for French, and the config model (`Config`) and category checks they import today. They could become a library of their own for other projects that handle gender-inclusive German or French. We are not doing this now, because a separate package would complicate development and releases, but we are willing to consider it if someone is interested. Please open an issue in this repository.

## See Also

- [Inklusivum (de-e)](./inklusivum.md) - The Inklusivum and its remaining work
- [Request Configuration & Categories](./request-configuration.md) - Config fields and categories
- [Technical Notes](./technical-notes.md) - Tokenizer, POS corrections and the rule engine
- [Tests](./tests.md) - How to run the tests
- Back to [📋 Documentation Index](../README.md#documentation-index)
