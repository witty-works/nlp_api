# Third-party data and licences

The NLP API's code is under the [MIT License](LICENSE). Some of the data it ships and loads comes from third parties under other licences, which ask to be credited. This file lists that data. The libraries the API uses are under permissive licences; the direct ones are listed in [pyproject.toml](pyproject.toml), and each installed package carries its own licence file.

## Rule data: word-form tables (CC BY-SA 4.0)

The German word-form tables in [database/dump.sql](database/dump.sql) contain data from:

- **Netzverb** ([www.verbformen.de](https://www.verbformen.de/));
- **Wiktionary** ([de.wiktionary.org](https://de.wiktionary.org/));
- **german-nouns** (see below).

All three are under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Witty Works corrected and extended the data, and the result is under CC BY-SA 4.0 too. These files include data derived from the tables, so they are under CC BY-SA 4.0 as a whole:

- [training_data/lookup.json](training_data/lookup.json)
- [training_data/lemma_plural_lookup.json](training_data/lemma_plural_lookup.json)

[database/README.md](database/README.md) lists the tables and sources. The attribution is also written at the top of `dump.sql`.

## german-nouns (CC BY-SA 4.0)

The [german-nouns](https://github.com/gambolputty/german-nouns) package supplied German noun forms and genders, taken from Wiktionary, to the rule editor's German noun table as a last fallback, so the table holds data from it. Its data is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The API itself no longer uses the package: it takes German nouns from German Wiktionary (below).

## French spaCy model (LGPL-LR)

`fr_core_news_lg`, the spaCy model for French, is under the LGPL-LR, the Lesser General Public License For Linguistic Resources. The licence comes from one of its training sources, UD French Sequoia. The model is installed as a package of its own and loaded as it is. Its licence and sources are listed in the model's `meta.json`.

## fastText language identification model (CC BY-SA 3.0)

`training_data/lid.176.bin`, which detects a text's language, is the [fastText language identification model](https://fasttext.cc/docs/en/language-identification.html) by Facebook (Meta). It is "distributed under the Creative Commons Attribution-Share-Alike License 3.0" ([CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)). It is downloaded as it is (see [docs/setup.md](docs/setup.md)) and not changed.

## English word forms from Wiktionary (CC BY-SA 4.0)

[training_data/word_forms/en.tsv.gz](training_data/word_forms/en.tsv.gz) holds the forms of English nouns, verbs and adjectives (plurals, verb forms, comparatives) and whether a noun is countable. The API uses them for words missing from the rule data's tables. The data comes from [Wiktionary](https://en.wiktionary.org/), by its contributors, as extracted by [kaikki.org](https://kaikki.org/dictionary/) with wiktextract. It is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and the GFDL, as Wiktionary. Witty Works selected it and changed its format with [bin/build_word_forms.py](bin/build_word_forms.py): it keeps single words, the entry with the most senses of each (all of them where several have as many), and their forms except those Wiktionary tags as rare, archaic, dialectal or otherwise not standard. The file's header names the extract and its hash; [training_data/word_forms/README.md](training_data/word_forms/README.md) says how to rebuild it.

## German word forms from German Wiktionary (CC BY-SA 4.0)

[training_data/word_forms/de.tsv.gz](training_data/word_forms/de.tsv.gz) holds the forms of German nouns, verbs and adjectives and a noun's genders. The API uses them for words missing from the rule data's German tables. The data comes from [German Wiktionary](https://de.wiktionary.org/), by its contributors, as extracted by [kaikki.org](https://kaikki.org/dewiktionary/) with wiktextract. It is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and the GFDL, as Wiktionary. Witty Works selected it and changed its format with [bin/build_word_forms.py](bin/build_word_forms.py): it keeps single words and the forms the API uses, with the pronoun cut off a verb's forms, and leaves out forms Wiktionary tags as rare, archaic, dialectal or otherwise not standard. The file's header names the extract and its hash.

## French word forms from French Wiktionary (CC BY-SA 4.0)

[training_data/word_forms/fr.tsv.gz](training_data/word_forms/fr.tsv.gz) holds the forms of French nouns and adjectives (plurals, feminine forms) and their genders, and whether an adjective is invariable. The API uses them for nouns missing from the rule data's French table and for the feminine and plural of adjectives. The data comes from [French Wiktionary](https://fr.wiktionary.org/), by its contributors, as extracted by [kaikki.org](https://kaikki.org/frwiktionary/) with wiktextract. It is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and the GFDL, as Wiktionary. Witty Works selected it and changed its format with [bin/build_word_forms.py](bin/build_word_forms.py): it keeps single words and the forms the API uses, and leaves out forms Wiktionary tags as rare, archaic or otherwise not standard. The file's header names the extract and its hash.

## Noun classes from Open English WordNet (CC BY 4.0)

[training_data/word_forms/oewn/en.tsv.gz](training_data/word_forms/oewn/en.tsv.gz) holds, for each single-word English noun in [Open English WordNet](https://github.com/globalwordnet/english-wordnet), the number of its senses in each class (animal, person, group, location, abstract, thing). It is under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Witty Works derived it with [bin/build_noun_classes.py](bin/build_noun_classes.py) from the lexicographer file of each sense. The file's header names the release and its hash.

## Noun classes from OdeNet (CC BY-SA 4.0)

[training_data/word_forms/odenet/de.tsv.gz](training_data/word_forms/odenet/de.tsv.gz) holds the same for German nouns in [OdeNet](https://github.com/hdaSprachtechnologie/odenet), the Offenes Deutsches WordNet by Melanie Siegel and Francis Bond. It is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Where OdeNet gives a sense no lexicographer file, the file of the Open English WordNet sense with the same interlingual index is used. Senses of persons known by name are left out, as listed in Open English WordNet's plus edition.

## Wikidata lexemes (CC0)

[training_data/word_forms/wikidata/fr.tsv.gz](training_data/word_forms/wikidata/fr.tsv.gz) holds, for French noun lexemes in [Wikidata](https://www.wikidata.org/), the number of their senses that name a person, a group of humans or something else. It confirms frequent French person words when the person and group words are built. Wikidata's data is under [CC0](https://creativecommons.org/publicdomain/zero/1.0/).

## Person and group words from Wiktionary's definitions (CC BY-SA 4.0)

[training_data/word_forms/definitions/](training_data/word_forms/definitions/) holds, per language, the nouns whose Wiktionary definition names a person or a group of people. The data comes from [Wiktionary](https://en.wiktionary.org/), [German Wiktionary](https://de.wiktionary.org/) and [French Wiktionary](https://fr.wiktionary.org/), by their contributors, as extracted by [kaikki.org](https://kaikki.org/) with wiktextract, under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and the GFDL. Witty Works selected it with [bin/build_person_classes.py](bin/build_person_classes.py). Each file's header names the extract and its hash.

The selection uses word frequencies from [wordfreq](https://github.com/rspeer/wordfreq) by Robyn Speer (Robyn Speer. (2022). rspeer/wordfreq: v3.0 (v3.0.2). Zenodo. https://doi.org/10.5281/zenodo.7199437), whose code is under the Apache License 2.0 and whose data is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Its data credits SUBTLEX by Marc Brysbaert and colleagues, which is freely available data, OpenSubtitles and the Google Books Ngram Viewer. No frequency data is part of this repository; the build uses it only to decide which words need a second source.

## Noun classes from WOLF (CeCILL-C)

[training_data/word_forms/wolf/fr.tsv.gz](training_data/word_forms/wolf/fr.tsv.gz) holds the classes of French nouns in WOLF, the Wordnet Libre du Français by Benoît Sagot and Darja Fišer (Building a free French wordnet from multilingual resources, LREC 2008), as distributed by the [Open Multilingual Wordnet](https://github.com/omwn/omw-data). It is a modified version of WOLF, by Witty Works, governed by the CeCILL-C licence, whose text is in [training_data/word_forms/wolf/LICENSE.html](training_data/word_forms/wolf/LICENSE.html); its header states the modification and its date, and keeps the original notices. The licence limits the licensor's warranty and liability (Articles 8 and 9). Senses take the lexicographer file of the Open English WordNet sense with the same interlingual index.

## Distribution

The Docker image includes this file and [LICENSE](LICENSE) under `/code`.
