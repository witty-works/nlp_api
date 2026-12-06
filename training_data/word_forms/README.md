# Word forms from Wiktionary

`en.tsv.gz` holds the forms of English nouns, verbs and adjectives and whether a noun is countable, for words missing from the rule data's tables ([app/english_forms.py](../../app/english_forms.py)). It comes from [Wiktionary](https://en.wiktionary.org/), by its contributors, as extracted by [kaikki.org](https://kaikki.org/dictionary/), and is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and the GFDL, as Wiktionary (see [NOTICE.md](../../NOTICE.md)).

## Format

After the `#` header lines, which name the extract and its SHA-256, one line per Wiktionary entry kept, separated by tabs. Wiktionary has an entry per origin of a word ("lead" the verb of guiding, "lead" the verb of covering with the metal); only the entry with the most senses is kept, or all of those with as many, and the API uses a form only where they agree.

| Column | Content |
| --- | --- |
| word | as Wiktionary writes it ("Muslim") |
| part of speech | `noun`, `verb` or `adj` |
| markers | comma-separated: `countable`, `uncountable`, `plural-only`, `singular-only`, `indeclinable`, `invariable`, and from the line that heads the entry, `usually-uncountable` and `not-comparable`; in French also the genders |
| forms | `form:tag.tag;form:tag` in Wiktionary's order, with Wiktionary's tags (`plural`, `past`, `participle`, `third-person`, `comparative`, `UK`, `US` …) |

Only single words are kept. Of their forms, those Wiktionary tags as alternative, variant, abbreviation, archaic, obsolete, dated, rare, dialectal, colloquial, nonstandard, proscribed, misspelling, pronunciation spelling or romanization are left out (`DROP_FORM_TAGS` in [bin/build_word_forms.py](../../bin/build_word_forms.py)), and so are entries that are not forms: text ('"Mohawks" in all other senses'), suffixes ("-s"), phrases other than "more"/"most" comparisons, and plurals that start with another letter than the noun ("fathers-to-be" listed for "parent-to-be"). This also leaves out some genuine plurals of loanwords formed with a prefix ("Basotho"); such a word stays as it is. Forms with a regional label (`US`, `Southern-US`) are kept; the API uses one only where no unlabelled form is listed.

`de.tsv.gz` holds the forms of German nouns, verbs and adjectives, and a noun's genders, for words missing from the rule data's German tables ([app/german_forms.py](../../app/german_forms.py)). It comes from [German Wiktionary](https://de.wiktionary.org/), by its contributors, as extracted by [kaikki.org](https://kaikki.org/dewiktionary/), under the same licences.

At first use the API loads each file into `<lang>.sqlite` next to it, which is not committed; the Docker image builds them at build time (`python -m app.word_forms en de`).

## German forms come from German Wiktionary

German Wiktionary writes a verb's forms in its conjugation table with the pronoun ("ich arbeite"). The build cuts the pronoun off and keeps the forms the rule data's German tables have columns for:

- **nouns:** the four cases in both numbers, the genders, and the feminine or masculine form of a person noun ("Kundin" for "Kunde");
- **verbs:** the active present and past by person, the subjunctive II, the imperative, the past participle, the helping verb, and the infinitive with "zu" ("zu arbeiten", "aufzustehen"), with separable verbs in main-clause order ("stehe auf");
- **adjectives:** the comparative and the superlative, without "am" ("schnellsten"). An adjective without either is kept, as one that is not compared ("absolut").

German nouns of the same spelling often differ in gender and kind ("der Kunde", the customer, and "die Kunde", news), so every noun entry is kept, the one with the most senses first; `app/german_forms.py` prefers the person noun.

## French forms come from French Wiktionary

French Wiktionary lists a noun's plural and its feminine or masculine form, and an adjective's forms by gender and number. The build keeps nouns and adjectives only, since the API does not inflect French verbs, with:

- **nouns:** the plural, the genders, the feminine or masculine form of a person noun ("collaboratrice" for "collaborateur"), in Wiktionary's order, and the marker `invariable` for a noun of both numbers ("corps");
- **adjectives:** the feminine and the plurals ("active", "actifs", "actives"), the genders, and the marker `invariable` where Wiktionary sets it ("chic"). An adjective without any form is kept too, with its genders ("disponible"). A table's cell for the word itself, which the extract keeps from [wiktextract #1753](https://github.com/tatuylonen/wiktextract/pull/1753) on, gives only its markers: `invariable` ("trans" in the table "Invariable"), and both genders where they come together.

Neuter forms Wiktionary proposes ("ingéniaire") and forms of several words are left out. Words of the same spelling differ in gender and kind ("chef" with and without "cheffe") and adjectives in whether they change ("marron", the colour, does not; "marron" in "un médecin marron" does), so every entry is kept, the one with the most senses first.

`app/french_forms.py` gives these forms to the API:

- **nouns** the rule data's French table lacks, in its columns. A person noun is preferred to its homonym, and of several feminines the first listed wins ("autrice" before "auteure"), which matches the table's choice more often than preferring word + "e". Only person nouns fill the table: nouns with a counterpart, or marked for both genders ("libraire"); a noun that names no person ("la démarche", "le sérieux") would give a gendered alternative a row without its feminine.
- **an adjective's feminine and plural.** The entry with the most senses decides. An adjective marked `invariable` does not change; one marked for both genders has one form for both ("disponible", "kaki"), whatever feminine Wiktionary also proposes ("kakie"). An entry without forms is not taken as invariable: the API's ending rules and `pluralizefr` answer for it, as for words Wiktionary lacks. Most such adjectives have no inflection table on Wiktionary ("enseignant"); those with the invariable table lose its marker in extracts made before [wiktextract #1753](https://github.com/tatuylonen/wiktextract/pull/1753) ("trans", [wiktextract #1755](https://github.com/tatuylonen/wiktextract/issues/1755)), and need a correction where an alternative uses them until the data is rebuilt. A word that is also the feminine of another adjective is read as that feminine unless its own entry lists forms: "marine" agrees as the feminine of "marin", not as the invariable colour. Where Wiktionary lists the reformed spelling of 1990 first ("sure" for "sûr"), the form spelled like the word wins ("sûre").
- Superscript abbreviations ("1ʳᵉ") and forms with a capital the word does not have ("Cᵉ" for "ce") are left out by the build.

## Noun classes come from Wiktionary's definitions and WordNets

The API needs to know whether a noun names a person or a group, so that a rule that is not for people fires when a sentence is about one ("the teacher is a vegetable"), and which nouns are abstract, so that the person check passes over them ([app/db.py](../../app/db.py), `check_person_noun` in [app/rule_check.py](../../app/rule_check.py)). A wrong person word makes such a rule fire on a thing ("The computer is too slow."), so person and group come only from a source precise enough for that; the other classes come from a WordNet.

| File | Classes | Source | Licence | Corrections go to |
| --- | --- | --- | --- | --- |
| `definitions/<lang>.tsv.gz` | person, group | Wiktionary's definitions, with [bin/build_person_classes.py](../../bin/build_person_classes.py) | CC BY-SA 4.0 and GFDL | the entry or its discussion page |
| `oewn/en.tsv.gz` | the others | [Open English WordNet](https://github.com/globalwordnet/english-wordnet), 2025 edition | CC BY 4.0 | a pull request on GitHub |
| `odenet/de.tsv.gz` | the others | [OdeNet](https://github.com/hdaSprachtechnologie/odenet) | CC BY-SA 4.0 | an [issue on GitHub](https://github.com/hdaSprachtechnologie/odenet/issues) |
| `wolf/fr.tsv.gz` | the others; confirms frequent French person words | WOLF, as distributed by the [Open Multilingual Wordnet](https://github.com/omwn/omw-data) | CeCILL-C, in `wolf/LICENSE.html` | none |
| `wikidata/fr.tsv.gz` | none; confirms frequent French person words | [Wikidata](https://www.wikidata.org/) lexemes | CC0 | an edit of the lexeme or of the item its sense names |

WOLF has no correction channel: OMW, which distributes it, declines to maintain it ([omwn/omw-data#28](https://github.com/omwn/omw-data/issues/28)). A correction of a WOLF class links a standing tracking issue as its report.

**Person and group words** ([bin/build_person_classes.py](../../bin/build_person_classes.py)). A noun is a person word where Wiktionary's first sense defines a person ("A person who …", "Person, die …", "Celui qui …"), or, in German and French, where the head noun of that definition is a person noun ("ein unwissender Mensch") or the noun is the regular counterpart of a person noun ("Lehrerin"). It is none where its first sense is an animal, another entry of the same spelling means something else ("die Leiter"), a sense names a device, company or language ("Drucker"), or the definition covers things too ("one who, or that which"). A frequent noun (Zipf 3.5 or more in [wordfreq](https://github.com/rspeer/wordfreq)) also needs a second source: a strict person majority of its senses in Open English WordNet or OdeNet, or for French in WOLF or Wikidata; its regular counterpart; or, in English, Open English WordNet's first sense in `noun.person`. A noun whose first sense is a group of people is a group word. Judged on samples of the added words, weighted by how often they occur, fewer than 5 in 100 are wrong in each language.

**The other classes, in the WordNets,** come from a sense's lexicographer file: `noun.location` is `location`, `noun.animal` `animal`; acts, attributes, cognition, communication, events, feelings, states, time, processes and phenomena are `abstract`; every other noun file is `thing` (`LEXFILE_CLASS`). Open English WordNet gives every synset its file. OdeNet gives about half; WOLF none. A synset without one takes the file of the Open English WordNet synset with the same interlingual index (ILI). A sense of a person or place known by name counts nothing: OdeNet lists L. Frank Baum under "Baum", where case cannot tell the name from the tree. Such senses are the instances of Open English WordNet's plus edition. A WordNet's file counts persons and groups too, but they are not used: a rare person sense made things person words ("computer").

**Wikidata,** from the item a sense names: a person (Q215627) or an instance of an occupation (Q12737077) is `person`, a group of humans (Q16334295) is `group`, anything else `thing`.

One class per noun ([app/noun_classes.py](../../app/noun_classes.py)): the definitions answer first, with person or group; the WordNet answers where they do not, with its class with the most senses, but not with person or group. On a tie, animal comes first, so that an animal with a figurative person sense ("lion") is no person word. Corrections (field `class`, source `definitions` or a WordNet) and Witty's rows take precedence, as for forms.

The API keeps reading the rule data's tables first. For a noun the table does not have, a `person` or `group` makes it a person word, and an `abstract` noun a misc word; other classes (animals, places, things) leave it out of both, as the tables do with things and places. A person word also gets the Inklusivum article in German.

## Rebuilding

1. Download the extract: https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz (about 530 MB compressed). Put it outside the repository.
2. Run:

   ```bash
   uv run python -m bin.build_word_forms en path/to/kaikki.org-dictionary-English.jsonl.gz \
       --source-url https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz
   ```

   For German: `uv run python -m bin.build_word_forms de path/to/raw-wiktextract-data.jsonl.gz --source-url https://kaikki.org/dewiktionary/raw-wiktextract-data.jsonl.gz` (about 310 MB compressed, from the same address).

   For French: `uv run python -m bin.build_word_forms fr path/to/raw-wiktextract-data.jsonl.gz --source-url https://kaikki.org/frwiktionary/raw-wiktextract-data.jsonl.gz` (about 740 MB compressed, from the same address).

   The noun classes, from downloads kept outside the repository. The Open English WordNet file also gives OdeNet and WOLF the lexicographer files they lack, and its plus edition (`english-wordnet-2025-plus.xml.gz`, from the same release) the persons known by name:

   ```bash
   uv run python bin/build_noun_classes.py oewn path/to/english-wordnet-2025.xml.gz training_data/word_forms/oewn/en.tsv.gz \
       --source-url https://github.com/globalwordnet/english-wordnet/releases/download/2025-edition/english-wordnet-2025.xml.gz
   uv run python bin/build_noun_classes.py odenet path/to/deWordNet.xml training_data/word_forms/odenet/de.tsv.gz \
       --oewn path/to/english-wordnet-2025.xml.gz --oewn-plus path/to/english-wordnet-2025-plus.xml.gz --source-url <the raw URL of deWordNet.xml at the commit used>
   uv run python bin/build_noun_classes.py wolf path/to/omw-fr.xml training_data/word_forms/wolf/fr.tsv.gz \
       --oewn path/to/english-wordnet-2025.xml.gz --oewn-plus path/to/english-wordnet-2025-plus.xml.gz --source-url "https://github.com/omwn/omw-data/releases/download/v2.0/omw-fr-2.0.tar.xz (omw-fr/omw-fr.xml)"
   uv run python bin/build_noun_classes.py wikidata training_data/word_forms/wikidata/fr.tsv.gz --cache path/to/wikidata-batches
   ```

   The Wikidata build sends its fixed queries to the Wikidata query service and keeps each answer in the cache directory, so that a rerun after an error resumes; it writes the file only when every query has succeeded.

   The person and group words, after the files above (they read the WordNet and Wikidata files, the word forms' adjectives and the rule tables in `database/dump.sql`), with the `data` dependency group for wordfreq:

   ```bash
   uv run --group data python -I bin/build_person_classes.py en path/to/kaikki.org-dictionary-English.jsonl.gz \
       --source-url https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz --oewn path/to/english-wordnet-2025.xml.gz
   uv run --group data python -I bin/build_person_classes.py de path/to/raw-wiktextract-data.jsonl.gz \
       --source-url https://kaikki.org/dewiktionary/raw-wiktextract-data.jsonl.gz
   uv run --group data python -I bin/build_person_classes.py fr path/to/raw-wiktextract-data.jsonl.gz \
       --source-url https://kaikki.org/frwiktionary/raw-wiktextract-data.jsonl.gz
   ```

   Definitions change between extracts, so review the frequent words that a rebuild adds or drops.

3. Review the diff of the forms that changed, and run `tests/test_english_forms.py` and `tests/test_word_data_files.py`. Remove the corrections the second reports as stale.

Do not edit the `.tsv.gz` files by hand. A wrong form is corrected in Wiktionary, from where it comes back with the next extract, and overridden in `corrections/` until then.

## Corrections override Wiktionary until the entry is fixed there

`corrections/<lang>.tsv` changes Wiktionary's entries when the API builds its cache ([app/word_corrections.py](../../app/word_corrections.py)). Each row is one change, raised where the error is as well: with Wiktionary, on the entry or its discussion page, with a source; or with [wiktextract](https://github.com/tatuylonen/wiktextract/issues), the extractor kaikki.org uses, where Wiktionary is right and the extract is not.

| Column | Content |
| --- | --- |
| source | `wiktionary` for forms and markers; `oewn`, `odenet`, `wikidata` or `wolf` for a noun's class |
| word, pos | the entry, with the word as Wiktionary writes it ("Muslim") and the part of speech as above |
| field | `marker`, or the tags of the forms changed, sorted and joined with dots as in the forms column (`comparative`, `participle.past`); `class` for a class source |
| action | `remove` takes out that marker, or stops the API from suggesting that form (it still reads the form in a user's text as what it is); `set` adds the marker, or replaces all forms with exactly those tags by the value (in the place of the first) |
| value | the marker or form |
| report | the URL where the change was raised with Wiktionary or wiktextract, or `pending` and the URL of our tracking issue while it is not raised yet |
| reason | why, with a source for the claim where there is one |

A class correction sets the class a source gives the noun (`set`), or removes it where the source gives that class (`remove`), so that the next source answers. The check of a class correction compares it with the source's class, uncorrected. Every other change applies to every entry of the word kept for that part of speech, so a `set` gives every sense the same form. A `set` on a word Wiktionary does not have adds an entry. The API looks a capitalised word up in lower case first, so a change to "Black" only takes effect where Wiktionary has no "black"; a change to "black" also applies to "Black" written at the start of a sentence. A field takes one `set`; to keep a second form, remove the others instead. Cells have no spaces around them; a form of several words is only a "more"/"most" comparison.

`tests/test_word_data_files.py` checks the file:

- **Every row still changes something.** A row whose change Wiktionary has made in the meantime fails the test; remove it.
- **A word in another case than Wiktionary's fails**, since it would add a second entry instead of correcting one.
- **A change the API never reaches fails:** one to a capitalised word that Wiktionary also has in lower case.
- **Tags and markers Wiktionary never uses for that part of speech fail**, so that a misspelling ("comparitive") does not pass as a change.
- **Pending rows and added entries are listed** in the warnings at the end of the test run, so that none is forgotten.

Rows are sorted by word, part of speech, field and value, so that changes to the file stay readable.

## Noun data decided by Witty

`witty/<lang>.tsv` holds what Witty decides about a noun itself, one row per noun, sorted by word. An empty cell leaves the value to the sources.

| Column | Content |
| --- | --- |
| word | the noun as written |
| class | `animal`, `person`, `group`, `organization`, `location`, `abstract` or `thing` |
| collective | collective or neutral nouns offered for it, separated by `;` |
| feminine, masculine | its gender pair, where no source has it or Witty chooses another form |
| genders | its grammatical genders, separated by `;`: `masculine`, `feminine`, `neuter` |
| note | why the row exists |

Witty's data takes precedence over corrections, and corrections over the sources.

The collective nouns of the rule editor's tables are copied into these files unchanged, with the note "Sammelbegriffe aus der Tabelle des Regeleditors" or "noms collectifs repris de la table de l’éditeur de règles"; the English table has none. While the API still reads the tables, a table row is used for any noun the table has, and these files only fill the rows of nouns it lacks.

## Comparing the rule editor's tables with this data

`bin/compare_rule_tables.py` compares every noun table value the API reads with what this data gives for the same noun: the forms the API would build for a noun the table lacks, and the table's `ner` with the noun's merged class. It writes one TSV per language with each difference to the directory it is given, and prints counts per column. Its output is not committed; it is what the tables' values are sorted by before the API stops reading them.

```sh
uv run python -m bin.compare_rule_tables OUT_DIR
```
