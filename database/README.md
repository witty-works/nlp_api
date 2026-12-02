# Rule data: sources and licences

[dump.sql](dump.sql) holds the rules the NLP API loads at start-up, exported from the [rule editor](https://github.com/witty-works/rule-editor). This page says where its word-form data comes from and under which licence it may be reused. How the file is used and regenerated is in [docs/database-seed.md](../docs/database-seed.md).

## Word-form tables: CC BY-SA 4.0

These tables give the declined and conjugated forms of German words:

- `rules_germannoun`
- `rules_germanverb`
- `rules_germanadjective`

The rule editor filled them from the sources below. Witty Works then corrected and extended them, so source and own data are mixed in the same rows:

- **Netzverb ([www.verbformen.de](https://www.verbformen.de/)):** German noun declensions. The site's content is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and is credited as "Netzverb (www.verbformen.de)".
- **Wiktionary ([de.wiktionary.org](https://de.wiktionary.org/)):** German nouns, verbs and adjectives. The text is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); older revisions are also under CC BY-SA 3.0 and the GFDL.
- **[german-nouns](https://github.com/gambolputty/german-nouns):** German nouns, where neither site has the noun. Its data comes from Wiktionary and is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

As adapted by Witty Works, these tables are licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Anyone may reuse them under the same licence, crediting the sources above. These files include data derived from the tables, so they are under CC BY-SA 4.0 as a whole:

- [training_data/lookup.json](../training_data/lookup.json)
- [training_data/lemma_plural_lookup.json](../training_data/lemma_plural_lookup.json)

The other word-form tables were filled by libraries rather than taken from a website:

- `rules_englishnoun`, `rules_englishverb` and `rules_englishadjective`, filled with the inflex library (the rule editor's Wiktionary lookup for English adjectives looks for English Wiktionary's page layout on German Wiktionary and never saves a result);
- `rules_frenchnoun`, filled with pluralizefr.

## Everything else: MIT

The rules, alternatives, false positives and the other tables are Witty Works' own work, under the [MIT License](../LICENSE) of this repository.

## Keeping the attribution with the data

`dump.sql` is often shipped on its own, for example in the Docker image. So [bin/sync_sqlite_data.py](../bin/sync_sqlite_data.py) writes a short version of this attribution as a comment at the top of the file each time it regenerates it.
