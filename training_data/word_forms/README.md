# Word forms from Wiktionary

`en.tsv.gz` holds the forms of English nouns, verbs and adjectives and whether a noun is countable, for words missing from the rule data's tables ([app/english_forms.py](../../app/english_forms.py)). It comes from [Wiktionary](https://en.wiktionary.org/), by its contributors, as extracted by [kaikki.org](https://kaikki.org/dictionary/), and is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and the GFDL, as Wiktionary (see [NOTICE.md](../../NOTICE.md)).

## Format

After the `#` header lines, which name the extract and its SHA-256, one line per Wiktionary entry kept, separated by tabs. Wiktionary has an entry per origin of a word ("lead" the verb of guiding, "lead" the verb of covering with the metal); only the entry with the most senses is kept, or all of those with as many, and the API uses a form only where they agree.

| Column | Content |
| --- | --- |
| word | as Wiktionary writes it ("Muslim") |
| part of speech | `noun`, `verb` or `adj` |
| markers | comma-separated: `countable`, `uncountable`, `plural-only`, `singular-only`, `indeclinable`, `invariable`, and from the line that heads the entry, `usually-uncountable` and `not-comparable` |
| forms | `form:tag.tag;form:tag` in Wiktionary's order, with Wiktionary's tags (`plural`, `past`, `participle`, `third-person`, `comparative`, `UK`, `US` …) |

Only single words are kept. Of their forms, those Wiktionary tags as alternative, variant, abbreviation, archaic, obsolete, dated, rare, dialectal, colloquial, nonstandard, proscribed, misspelling, pronunciation spelling or romanization are left out (`DROP_FORM_TAGS` in [bin/build_word_forms.py](../../bin/build_word_forms.py)), and so are entries that are not forms: text ('"Mohawks" in all other senses'), suffixes ("-s"), phrases other than "more"/"most" comparisons, and plurals that start with another letter than the noun ("fathers-to-be" listed for "parent-to-be"). This also leaves out some genuine plurals of loanwords formed with a prefix ("Basotho"); such a word stays as it is. Forms with a regional label (`US`, `Southern-US`) are kept; the API uses one only where no unlabelled form is listed.

At first use the API loads the file into `en.sqlite` next to it, which is not committed; the Docker image builds it at build time (`python -m app.word_forms en`).

## Rebuilding

1. Download the extract: https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz (about 530 MB compressed). Put it outside the repository.
2. Run:

   ```bash
   uv run python -m bin.build_word_forms en path/to/kaikki.org-dictionary-English.jsonl.gz \
       --source-url https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz
   ```

3. Review the diff of the forms that changed, and run `tests/test_english_forms.py`.

A correction to a form belongs in Wiktionary, from where it comes back with the next extract (see #1372), not in this file.
