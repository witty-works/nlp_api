import sqlite3
import argparse
import os
import json
import shutil

from app.query_definitions import declensions_config
from app.models import LangType

# Written at the top of dump.sql, which is shipped on its own (in the Docker
# image, for instance), so the attribution travels with the data. See
# database/README.md.
ATTRIBUTION = """\
-- Rules of the Witty Works NLP API, exported from the rule editor
-- (https://github.com/witty-works/rule-editor).
--
-- The German word-form tables rules_germannoun, rules_germanverb and
-- rules_germanadjective contain data taken from and extended beyond these
-- sources, under CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/):
--   Netzverb (www.verbformen.de), https://www.verbformen.de/
--   Wiktionary (de.wiktionary.org), https://de.wiktionary.org/
--   german-nouns, https://github.com/gambolputty/german-nouns
-- As adapted by Witty Works these tables are licensed under CC BY-SA 4.0.
-- The rest of this file is under the MIT License of the repository.
"""


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-f",
        "--file",
        help="File to compare",
    )
    return parser.parse_args()


def is_file(path_to_file):
    if os.path.isfile(path_to_file):
        return True
    return False


args = parse_args()
if not is_file(args.file):
    raise FileNotFoundError("File %s cannot be found." % args.file)

# Not through a shell: the file name would be run as part of the command.
shutil.copy(args.file, "./database/db.sqlite3")
source = sqlite3.connect("./database/db.sqlite3")

tables_to_keep = [
    "rules_germanverb",
    "rules_germanadjective",
    "rules_germannoun",
    "rules_englishverb",
    "rules_englishadjective",
    "rules_englishnoun",
    "rules_frenchnoun",
    "rules_falsepositive",
    "rules_alternative",
    "rules_rule",
    "rules_source",
    "rules_lemmatization",
]
columns = ["created_at", "updated_at", "comment"]

for table in tables_to_keep:
    for column in columns:
        source.execute(f"ALTER TABLE {table} DROP COLUMN {column}")

query = "SELECT name FROM sqlite_master WHERE type='table' and name NOT LIKE 'sqlite_%'"
for table in source.execute(query).fetchall():
    if table[0] not in tables_to_keep:
        source.execute(f"DROP table IF EXISTS {table[0]}")

source.execute(
    "DELETE FROM rules_alternative WHERE is_active = 0 OR rule_id IN (SELECT id FROM rules_rule WHERE is_active = 0)"
)
source.execute("DELETE FROM rules_rule WHERE is_active = 0")

lookup = {}
lemma_plural_lookup = {}
langs = [LangType.EN, LangType.DE, LangType.FR]
for lang in langs:
    query = "SELECT text, lemma, is_plural FROM rules_lemmatization WHERE word_type = '' and language = ?"

    if lang == LangType.FR:
        query += " UNION SELECT base_form, male_form, 0 FROM rules_frenchnoun WHERE male_form IS NOT NULL"
    parameters = [lang]
    lookup[lang] = {}
    lemma_plural_lookup[lang] = []
    rows = source.execute(query, parameters).fetchall()
    for row in rows:
        lookup[lang][row[0]] = row[1]
        if row[2]:
            lemma_plural_lookup[lang].append(row[0])

    if lang in [LangType.DE, LangType.FR]:
        table_name = declensions_config[lang]["n"]["name"]

        columns = declensions_config[lang]["n"]["columns"]
        columns.remove("gender_1")
        if lang == LangType.FR:
            columns.remove("gender_2")

        column_count = len(columns)
        column_filter = ", ".join(columns)
        base_form_i = columns.index("base_form")
        male_form_i = columns.index("male_form")

        query = f"SELECT {column_filter} FROM {table_name}"
        rows = source.execute(query).fetchall()
        for row in rows:
            target = row[male_form_i] if row[male_form_i] else row[base_form_i]
            for i in range(column_count):
                if columns[i].startswith("collective_noun"):
                    # Collective nouns refer to a group but are grammatically
                    # singular ("die Kollegschaft"); the lookup answers "is
                    # this string a plural form?", so they do not belong in
                    # it. Listing them forced plural agreement onto their
                    # articles ("seinen Kollegschaft").
                    continue
                if row[i] and row[i] != target and row[i] != row[base_form_i]:
                    lookup[lang][row[i]] = target
                    if columns[i].startswith("pl_") or columns[i].startswith("plural"):
                        lemma_plural_lookup[lang].append(row[i])

source.execute("DELETE FROM rules_lemmatization WHERE word_type = ''")

with open("./training_data/lookup.json", "w") as fp:
    json.dump(lookup, fp, indent=2)

with open("./training_data/lemma_plural_lookup.json", "w") as fp:
    json.dump(lemma_plural_lookup, fp, indent=2)

with open("./database/dump.sql", "w") as f:
    f.write(ATTRIBUTION)
    for line in source.iterdump():
        f.write("%s\n" % line)
