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

The [german-nouns](https://github.com/gambolputty/german-nouns) package supplies German noun forms and genders, taken from Wiktionary, to the API and, as a last fallback, to the rule editor's German noun table. Its data is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). It is installed as a package of its own and loaded as it is.

## French spaCy model (LGPL-LR)

`fr_core_news_lg`, the spaCy model for French, is under the LGPL-LR, the Lesser General Public License For Linguistic Resources. The licence comes from one of its training sources, UD French Sequoia. The model is installed as a package of its own and loaded as it is. Its licence and sources are listed in the model's `meta.json`.

## fastText language identification model (CC BY-SA 3.0)

`training_data/lid.176.bin`, which detects a text's language, is the [fastText language identification model](https://fasttext.cc/docs/en/language-identification.html) by Facebook (Meta). It is "distributed under the Creative Commons Attribution-Share-Alike License 3.0" ([CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)). It is downloaded as it is (see [docs/setup.md](docs/setup.md)) and not changed.

## Distribution

The Docker image includes this file and [LICENSE](LICENSE) under `/code`.
