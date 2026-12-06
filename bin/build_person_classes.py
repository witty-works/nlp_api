"""Build the person and group class of nouns from Wiktionary's definitions.

    uv run --group data python bin/build_person_classes.py LANG EXTRACT \\
        --source-url URL [--oewn english-wordnet-2025.xml.gz]

A noun is a person word where Wiktionary's first sense defines a person
("A person who …", "Person, die …", "Celui qui …"), or, in German and
French, where the head noun of that definition is a person noun ("ein
unwissender Mensch") or the noun is the regular counterpart of a person
noun ("Lehrerin"). It is not one where its first sense is an animal,
another entry of the same spelling means something else ("die Leiter"),
a sense names a device, company or language ("computer", "Drucker"), or
the definition covers things too ("one who, or that which"). A frequent
noun (Zipf 3.5 or more in wordfreq) needs a second source as well: a
strict person majority of its senses in the WordNet (English, German) or
in WOLF or Wikidata (French), its counterpart (German, French), or Open
English WordNet's first sense in noun.person (English). A group word is a noun
whose first sense is a group of people.

The rule and its precision were measured on samples of each language
before it was adopted. Writes training_data/word_forms/definitions/<lang>.tsv.gz
in the class-file format of bin/build_noun_classes.py.
"""

import argparse
import gzip
import json
import math
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bin.build_noun_classes import sha256, write_classes  # noqa: E402

DATA_DIR = Path(__file__).resolve().parents[1] / "training_data" / "word_forms"
DUMP = Path(__file__).resolve().parents[1] / "database" / "dump.sql"
TABLES = {"en": "rules_englishnoun", "de": "rules_germannoun", "fr": "rules_frenchnoun"}
# The class sources that confirm a frequent word: the WordNet, and for
# French also Wikidata.
CONFIRMING = {"en": ("oewn",), "de": ("odenet",), "fr": ("wolf", "wikidata")}
FREQUENT = 3.5

SKIP_SENSE_TAGS = {
    "form-of",
    "alt-of",
    "obsolete",
    "archaic",
    "historical",
    "misspelling",
    "abbreviation",
    "outdated",
    "rare",
    "dated",
}

PERSON_GLOSS = {
    "en": re.compile(
        r"^(?:\(.*?\)\s*)?(?:an?|any|the|one|some)?\s*(?:(?:young|old|adult|male|female|elderly|little|small|"
        r"skilled|professional|wealthy|poor|foolish|stupid|contemptible|lazy|annoying|unpleasant|silly|"
        r"rude|dishonest|unskilled|clumsy|naive|inexperienced|obnoxious|despicable)\s+|,\s*)*"
        r"(?:person|persons|people|man|woman|someone|somebody|inhabitant|resident|citizen|"
        # As nouns, not adjectives ("an individual headlight", "native salt").
        r"individual(?=\s+(?:who|whom|whose|that|of|with|from|in|member)\b|\s*[,.;(]|$)|"
        r"native(?=\s+(?:of|to|from|or|and|American|people|speaker|inhabitant)\b|\s*[,.;(]|$)|"
        r"child|boy|girl|baby|infant|adherent|follower|supporter|proponent|advocate|practitioner|specialist|"
        r"expert|worker|employee|officer|soldier|fan|lover|enthusiast|believer|student|scholar|"
        r"one\s+who|one\s+whose|those\s+who|he\s+who|she\s+who|guy|fellow|chap|"
        r"member\s+of\s+(?:a|an|the)\s+(?:group|team|tribe|people|sect|party|community|"
        r"profession|clergy|crew|staff|organization|organisation|movement|religious|social|ethnic|political|"
        r"military|armed|police|working|upper|lower|band|gang|nobility|aristocracy|royal|board|"
        r"committee|council|congregation|faith|church|cult|caste|club|union|guild|society))\b(?![\'’]s|-)",
        re.I,
    ),
    "de": re.compile(
        r"^(?:\(?(?:männlich|weiblich)e?\)?[\^☆()\s]*|eine?\s+|der\s+|die\s+|(?:junge|alte|ältere|kleine)[rs]?\s+)*"
        r"(?:Person|Personen|Mensch|Menschen|jemand|jemanden|Mann|Frau|Junge|Mädchen|Kind|Säugling|Baby|"
        r"Angehörige[rn]?|Mitglied|Bewohner(?:in)?|Einwohner(?:in)?|Staatsbürger(?:in)?|Anhänger(?:in)?|"
        r"Wissenschaftler(?:in)?|Handwerker(?:in)?|Sportler(?:in)?|Spieler(?:in)?|Arbeiter(?:in)?|"
        r"Arbeitnehmer(?:in)?|Mitarbeiter(?:in)?|Fachmann|Fachfrau|Experte|Expertin|Künstler(?:in)?|"
        r"Musiker(?:in)?|Schüler(?:in)?|Student(?:in)?|Beamter|Beamtin|Soldat(?:in)?|Offizier(?:in)?|"
        r"Inhaber(?:in)?|Besitzer(?:in)?|Leute|derjenige(?=,\s+(?:der|welcher)\b)|"
        r"diejenige(?=,\s+(?:die|welche)\b)|Bürger(?:in)?|Gläubige[r]?|"
        r"Kaufmann|Kauffrau|Angestellte[r]?|Bediensteter?|Beschäftigte[r]?|Fan|Liebhaber(?:in)?)\b"
    ),
    "fr": re.compile(
        r"^(?:\(.*?\)\s*)?(?:Un\s+|Une\s+|Le\s+|La\s+|Les\s+|Toute?\s+|Jeune\s+|Petite?\s+|Vieux\s+|Vieille\s+)*"
        r"(?:Personnes?|(?:Celui|Celle|Ceux|Celles)(?=(?:,?\s+(?:ou|et)\s+(?:celle|celui|celles|ceux))?,?\s+"
        r"(?:qui|que|qu’|qu'|dont|à\s+qui|chez\s+qui|pour\s+qui|avec\s+qui))|Homme|Hommes|Femme|Femmes|"
        r"Individu|Individus|Quelqu[’']un(?!\s+(?:des?|d[’']))|Habitante?s?|Enfant|Fille|Garçon|Partisane?|Adepte|"
        r"Spécialiste|Professionnel(?:le)?|Ouvrière?|Militaire|Soldat|Officier|Religieuse?|Artiste|"
        r"Fonctionnaire|Employée?|Membre\s+d|Natif|Native|Originaire|Citoyenne?|Ressortissante?|Élève|"
        r"Étudiante?|Amateur|Amatrice|Admirat(?:eur|rice)|Fan|Joueu(?:r|se)|Travailleu(?:r|se)|Gens|"
        r"Prostituée?|Médecin|Sportif|Sportive|Chef|Responsable|Disciple|Fidèle|Paysanne?|Marchande?|"
        r"Commerçante?|Serviteur|Servante|Domestique)\b"
    ),
}
GROUP_HEAD = {
    "en": re.compile(
        r"^(?:an?|any|the)?\s*(?:\w+\s+)?(?:group|body|team|band|association|collective|crowd|"
        r"crew|staff|community|organi[sz]ation|union|assembly|party)"
        r"\s+of\s+(?:\w+\s+){0,2}?(\w+)",
        re.I,
    ),
    "de": re.compile(
        r"^(?:die\s+|eine\s+)?(?:Gesamtheit|Gruppe|Kreis|Zusammenschluss|Gemeinschaft|"
        r"Vereinigung|Verband|Mannschaft|Menge|Ansammlung|Schar|Kollektiv|Organisationseinheit)\b"
        r"[^,;]*?\b(?:der|aller|von|mehrerer|aus|an|einiger)\s+(?:\w+\s+){0,2}?(\w+)"
    ),
    "fr": re.compile(
        r"^(?:L’|L'|Un\s+|Une\s+|Le\s+|La\s+)?(?:Ensemble|Groupe|Corps|Communauté|"
        r"Association|Assemblée|Équipe|Troupe|Foule|Collectivité|Bande|Totalité)\s+"
        r"(?:des|de|d’|d'|du)\s*(?:\w+\s+){0,2}?(\w+)"
    ),
}
PEOPLE_TOKENS = {
    "en": {
        "people", "persons", "men", "women", "individuals", "humans", "workers", "employees", "soldiers",
        "players", "musicians", "children", "members", "followers", "believers", "citizens", "inhabitants",
    },
    "de": {
        "Personen", "Menschen", "Leute", "Mitglieder", "Arbeitnehmer", "Mitarbeiter", "Mitarbeitenden",
        "Beschäftigten", "Angestellten", "Bürger", "Einwohner", "Bewohner", "Spieler", "Soldaten",
        "Schüler", "Studenten", "Studierenden", "Gläubigen", "Lehrkräfte", "Kinder", "Frauen", "Männer",
    },
    "fr": {
        "personnes", "gens", "hommes", "femmes", "individus", "membres", "travailleurs", "employés",
        "soldats", "joueurs", "habitants", "citoyens", "fidèles", "élèves", "enfants", "salariés",
        "sportifs", "ouvriers", "militaires", "musiciens", "fonctionnaires", "agents", "personnels",
    },
}
ANIMAL_GLOSS = {
    "en": re.compile(
        r"\b(animal|mammal|bird|fish|insect|reptile|amphibian|species|genus|breed|dog|horse|"
        r"cattle|sheep|pig|cat|fowl|duck|snake|spider|beetle|moth|butterfly|shark|whale)\b",
        re.I,
    ),
    "de": re.compile(
        r"\b(Tier|Tiere|Tieren|Säugetier|Vogel|Vögel|Fisch|Insekt|Reptil|Amphibie|Tierart|Art|"
        r"Gattung|Familie der|Rasse|Hund|Pferd|Rind|Schaf|Schwein|Katze|Huhn|Ente|Weibchen|"
        r"Männchen)\b"
    ),
    "fr": re.compile(
        r"\b(animal|animaux|[Mm]ammifère|[Oo]iseau|[Pp]oisson|[Ii]nsecte|[Rr]eptile|"
        r"[Aa]mphibien|espèce|genre|famille des|race|chien|cheval|bovin|ovin|porc|chat|"
        r"femelle|mâle)\b"
    ),
}
ANIMAL_TOPICS = {"zoology", "ornithology", "ichthyology", "entomology", "mammalogy", "herpetology", "biology", "botany"}
# A sense that names a device, a company, a program or a language: agent
# nouns that are also things ("monitor", "Drucker") and demonyms that also
# name a language.
THING_SENSE = {
    "en": re.compile(
        r"^(?:something\b|(?:an?|the|any)?\s*(?:of\s+(?:various|several|many)\s+)?"
        r"(?:(?:small|large|electronic|mechanical|electrical|computer|"
        r"hand-held|portable|software|kind\s+of|type\s+of)\s+)*(?:devices?|machines?|instruments?|"
        r"objects?|items?|things?|tools?|"
        r"apparatus|tool|implement|program|application|appliance|equipment|piece\s+of\s+equipment|"
        r"company|business|firm|corporation|organi[sz]ation|vehicle|container|substance|"
        r"mechanism|component|gadget|utensil|screen|display|motor|engine|"
        r"(?:\w+\s+)?language|dialect)\b)",
        re.I,
    ),
    "de": re.compile(
        r"^(?:ein|eine|der|die|das)?\s*(?:(?:kleine|kleines|elektronische|elektronisches|"
        r"technische|technisches|mechanische|mechanisches)[rsn]?\s+)*(?:Gerät|Vorrichtung|"
        r"Maschine|Werkzeug|Instrument|Apparat|Unternehmen|Firma|Programm|Software|Fahrzeug|"
        r"Behälter|Stoff|Bauteil|Einrichtung|Anlage|Sprache|Mundart|Dialekt)\b"
    ),
    "fr": re.compile(
        r"^(?:Un|Une|Le|La|L’|L')?\s*(?:(?:Petit|Petite|Grand|Grande)\s+)?(?:Appareil|Dispositif|"
        r"Machine|Instrument|Outil|Engin|Entreprise|Société|Logiciel|Programme|Véhicule|"
        r"Récipient|Substance|Mécanisme|Ustensile|Langue|Dialecte|Idiome|Navire|Bateau)\b"
    ),
}
# A definition that covers persons and things alike ("one who, or that
# which, inhibits").
OR_THING = re.compile(
    r"(or|,)\s+(that\s+which|something|thing|object|animal|machine|device|organi[sz]ation|"
    r"company)\b|\bsomething\s+(that|which)\b|\bou\s+(chose|quelque\s+chose|"
    r"objet|animal|machine|ce\s+qui)\b|\bce\s+qui\b|\boder\s+(etwas|Sache|Ding|Tier|"
    r"Gerät|Maschine|Einrichtung)\b|\b(etwas|Gegenstand|Gerät),\s+(das|der)\b",
    re.I,
)
GROUP_MIXED = re.compile(
    r"\b(ou|et|or|and|oder|und)\s+(de\s+|d’|d'|of\s+)?(choses|things|objects|animals|"
    r"animaux|Dingen|Sachen|Tieren|Tiere|Gegenständen)\b",
    re.I,
)
GROUP_ADJ = {
    "en": {
        "small", "large", "big", "young", "old", "related", "similar", "several", "many", "various", "two",
        "three", "four", "five", "six", "seven", "eight", "nine", "ten", "loosely", "closely", "armed",
        "trained", "skilled", "professional", "local", "wealthy", "elite", "unruly", "disorderly",
    },
    "de": set(),
    "fr": set(),
}
STOP_EN = {
    "of", "who", "whom", "whose", "that", "which", "with", "in", "on", "at", "for", "from", "to", "by",
    "or", "and", "as", "used", "employed", "having", "being", "considered", "regarded", "especially",
    "usually", "typically", "often", "such", "like", "known", "without", "under", "into",
}
EN_PREP = {
    "between", "about", "among", "after", "before", "during", "against", "around", "through", "within",
    "across", "over", "upon", "than", "but", "not", "is", "are", "was", "who's", "where", "when", "while",
}
DETS = {
    "en": {"a", "an", "the", "any", "one", "some", "each", "every", "someone's", "his", "her", "their"},
    "fr": {"un", "une", "le", "la", "les", "l", "tout", "toute", "tous", "toutes", "chaque", "certain", "certaine"},
}
# Heads that also head things or groups ("member of the genus", "agent").
GENERIC_HEADS = {
    "en": {
        "member", "agent", "player", "equivalent", "antagonist", "carrier", "host", "native", "subject",
        "party", "female", "male", "individual", "one", "type", "body", "head", "leader", "master", "guard",
        "runner", "keeper", "holder", "driver", "follower", "worker", "fighter", "dinosaur", "giant",
        "monster", "beast", "creature", "spirit", "character", "figure", "personification", "god",
        "goddess", "deity", "manufacturer", "producer", "supplier", "provider", "seller", "dealer",
        "publisher", "maker", "builder", "operator", "user", "consumer", "client", "customer", "receiver",
        "sender", "writer", "reader", "printer", "computer", "recorder", "tender", "attendant", "page",
    },
    "de": {
        "Mitglied", "Vertreter", "Vertreterin", "Angehöriger", "Angehörige", "Gott", "Göttin", "Wesen",
        "Figur", "Gestalt", "Hersteller", "Anbieter", "Träger", "Leiter", "Führer", "Halter", "Geber",
        "Empfänger", "Nutzer", "Benutzer", "Verbraucher", "Kunde", "Riese", "Ungeheuer", "Teil",
    },
    "fr": {
        "membre", "agent", "porteur", "porteuse", "fabricant", "fabricante", "personnage", "dieu",
        "déesse", "être", "créature", "esprit", "figure", "type", "sujet", "individu", "chef", "tête",
        "corps", "conducteur", "récepteur", "receveur", "lecteur", "lectrice", "joueur", "joueuse",
        "auteur", "autrice", "producteur", "productrice", "fournisseur", "client", "cliente", "usager",
        "utilisateur", "utilisatrice", "géant", "monstre", "bête", "maître", "maîtresse", "chacun",
        "chacune", "suivant", "suivante", "cinquième", "quatrième", "troisième", "deuxième", "sixième",
        "septième", "huitième", "neuvième", "dixième", "second", "seconde", "littéraire",
        # Persons that are also devices ("Avertisseur sonore", "Cuisinière à gaz").
        "avertisseur", "cuisinière", "compteur",
    },
}
# Nouns that name a person and nothing else, as definition heads.
BASE_HEADS = {
    "de": {"Mensch", "Person", "Mann", "Frau", "Kind", "Junge", "Mädchen", "Jugendlicher", "Jugendliche"},
    "fr": {"personne", "homme", "femme", "enfant", "individu", "garçon", "fille"},
    "en": {"person", "man", "woman", "child", "boy", "girl", "individual"},
}
FR_PRE_ADJ = {
    "petit", "petite", "grand", "grande", "ancien", "ancienne", "jeune", "vieux", "vieil", "vieille",
    "autre", "premier", "première", "bon", "bonne", "nouveau", "nouvel", "nouvelle", "gros", "grosse",
    "mauvais", "mauvaise", "haut", "haute", "seul", "seule", "simple", "véritable", "vrai", "vraie",
    "faux", "fausse", "pauvre", "sale", "beau", "bel", "belle", "dernier", "dernière", "sorte",
    "espèce", "genre", "titre", "personne", "proche", "plus", "moins", "très",
}
DE_STOP = {
    "von", "vom", "für", "mit", "in", "im", "aus", "zu", "zum", "zur", "bei", "beim", "an", "am", "auf",
    "über", "unter", "nach", "vor", "durch", "gegen", "ohne", "um", "und", "oder", "als", "wie", "der",
    "die", "das", "des", "dem", "den", "kurz", "siehe", "etwas", "jemand", "jemanden", "jemandem", "sich",
    "nicht", "kein", "keine", "eines", "einem", "einen", "einer", "dass", "wenn", "was", "wer",
}
TOKEN = re.compile(r"[^\W\d_][\w’'-]*|[,;:()]")
WORD = re.compile(r"[^\W\d_][\w'’-]*")
UMLAUT = str.maketrans("aouAOU", "äöüÄÖÜ")


def features(entry: dict, lang: str) -> dict | None:
    """What the rule reads of a Wiktionary noun entry of ``lang``: the word,
    its tags, its gender counterparts and its senses; ``None`` for another
    entry."""
    word = entry.get("word") or ""
    if entry.get("pos") != "noun" or entry.get("lang_code") != lang or " " in word:
        return None
    forms = [
        (form.get("form"), form.get("tags") or [])
        for form in entry.get("forms") or []
        if set(form.get("tags") or []) & {"feminine", "masculine"}
    ]
    senses = [
        {
            "g": (sense.get("glosses") or [""])[0] if sense.get("glosses") else "",
            "t": sense.get("tags") or [],
            "tp": sense.get("topics") or [],
            "fo": bool(sense.get("form_of")),
            "alt": bool(sense.get("alt_of")),
        }
        for sense in entry.get("senses") or []
    ]
    return {"w": word, "tags": entry.get("tags") or [], "forms": forms, "senses": senses}


def senses_of(entry: dict) -> list[dict]:
    return [s for s in entry["senses"] if not s["fo"] and not s["alt"] and not set(s["t"]) & SKIP_SENSE_TAGS]


def is_person_sense(sense: dict, lang: str) -> bool:
    gloss = sense["g"].strip()
    if OR_THING.search(gloss[:120]) or re.match(r"^\W*\w+\s+\w*(person|personne)['’]s", gloss, re.I):
        return False
    if re.match(r"^(?:an?\s+|the\s+)?(person|someone|somebody)['’]s\b", gloss, re.I):
        return False
    return bool(PERSON_GLOSS[lang].match(gloss))


def is_animal_sense(sense: dict, lang: str) -> bool:
    return bool(set(sense["tp"]) & ANIMAL_TOPICS) or bool(ANIMAL_GLOSS[lang].search(sense["g"][:120]))


def _german_pair(word: str, other: str) -> bool:
    """``other`` is the regular feminine of ``word`` (Lehrer/Lehrerin,
    Kunde/Kundin, Arzt/Ärztin, Beamter/Beamtin, Angestellter/Angestellte)."""
    stems = {word, word[:-1] if word.endswith("e") else word}
    candidates = set()
    for stem in stems:
        candidates.add(stem + "in")
        for i in range(len(stem) - 1, -1, -1):
            if stem[i] in "aouAOU":
                candidates.add(stem[:i] + stem[i].translate(UMLAUT) + stem[i + 1 :] + "in")
                break
    if word.endswith("er") and word[0].isupper():
        candidates |= {word[:-2] + "in", word[:-1]}
    return other in candidates


def _shared_stem_pair(word: str, other: str) -> bool:
    """``other`` shares the stem of ``word`` (directeur/directrice,
    idiot/idiote); not frère/sœur, cheval/jument."""
    if not other or other == word or " " in other:
        return False
    common = 0
    for a, b in zip(word, other):
        if a != b:
            break
        common += 1
    return common >= 3 and common >= min(len(word), len(other)) - 3


def is_pair(lang: str, word: str, other: str) -> bool:
    return _german_pair(word, other) if lang == "de" else _shared_stem_pair(word, other)


def genus(gloss: str, lang: str, adjectives: set[str], nouns) -> str | None:
    """The head noun of a definition: German, its first capitalised word;
    French, its first word after articles and adjectives; English, the last
    word of the opening noun phrase."""
    if OR_THING.search(gloss[:120]):
        return None
    tokens = TOKEN.findall(re.sub(r"\(.*?\)|\[.*?\]|\^\S*", " ", gloss).strip())
    if lang == "de":
        for token in tokens:
            if token in ";:()":
                return None
            if token == ",":
                continue
            if token[0].isupper():
                return token if token in nouns else None
            if token.lower() in DE_STOP:
                return None
        return None
    tokens = [token.replace("’", "'") for token in tokens]
    i = 0
    while i < len(tokens) and tokens[i].lower() in DETS[lang]:
        i += 1
    if lang == "fr":
        while i < len(tokens) and (
            tokens[i].lower() in FR_PRE_ADJ or (tokens[i].lower() in adjectives and tokens[i].lower() not in nouns)
        ):
            i += 1
        if i < len(tokens) and tokens[i].lower().startswith(("l'", "d'")):
            return tokens[i][2:].lower()
        return tokens[i].lower() if i < len(tokens) else None
    run = []
    ended = False
    for token in tokens[i : i + 4]:
        lower = token.lower()
        if token in ",;:()" or lower in STOP_EN or lower in EN_PREP:
            ended = True
            break
        run.append(token)
    if not run or not (ended or i + len(run) == len(tokens)):
        return None
    head = run[-1]
    return head if all(r.lower() in adjectives for r in run[:-1]) else None


def _group_noun(lang: str, gloss: str, start: int) -> str | None:
    """The noun after "of" in a group definition, adjectives skipped."""
    rest = TOKEN.findall(gloss[start:])
    if lang == "en":
        run = []
        for token in rest[:4]:
            if token in ",;:()" or token.lower() in STOP_EN or token.lower() in EN_PREP:
                break
            run.append(token)
        return run[-1] if run else None
    return next(
        (
            t
            for t in rest[:4]
            if not (t.lower() in FR_PRE_ADJ or t in GROUP_ADJ[lang] or (lang == "de" and t[0].islower()))
        ),
        None,
    )


def signals(lang: str, entries: dict[str, list[dict]], adjectives: set[str], non_person: set[str]) -> dict[str, dict]:
    """Per lower-cased noun: the word as written, its first gloss and the
    signals the rule reads (``wk_first``, ``wk_homonym_nonperson``,
    ``wk_pair``, ``wk_pairform``, ``wk_genus``, ``wk_group``,
    ``wk_thing_sense``, ``wk_animal``)."""
    out: dict[str, dict] = {}
    first_person, pair_forms, firsts, group_tokens = set(), {}, {}, {}
    for word, word_entries in entries.items():
        found = set()
        first = senses_of(word_entries[0])[0]
        all_senses = [s for e in word_entries for s in senses_of(e)]
        animal_first = is_animal_sense(first, lang)
        if is_person_sense(first, lang) and not animal_first:
            found.add("wk_first")
        if any(not is_person_sense(senses_of(e)[0], lang) for e in word_entries[1:]):
            found.add("wk_homonym_nonperson")
        for e in word_entries:
            for form, tags in e["forms"]:
                if "plural" not in tags and form and (is_pair(lang, word, form) or is_pair(lang, form, word)):
                    found.add("wk_pair")
                    pair_forms.setdefault(form, word)
        if any(THING_SENSE[lang].match(s["g"].strip()) for s in all_senses):
            found.add("wk_thing_sense")
        if animal_first or any(is_animal_sense(senses_of(e)[0], lang) for e in word_entries):
            found.add("wk_animal")
        match = GROUP_HEAD[lang].match(first["g"].strip())
        if match and not OR_THING.search(first["g"][:120]) and not GROUP_MIXED.search(first["g"][:120]):
            noun = _group_noun(lang, first["g"], match.start(1))
            if noun:
                group_tokens[word] = noun
        key = word.lower()
        record = {"w": word, "g": first["g"][:160], "s": found}
        previous = out.get(key)
        # Of two words of another case, the German noun and the French or
        # English lower-case word.
        if previous is None or (word[0].isupper() if lang == "de" else word[0].islower()):
            out[key] = record
        if "wk_first" in found:
            first_person.add(word)
        if not animal_first:
            firsts[word] = (first["g"], "wk_homonym_nonperson" in found)
    # The head noun of the definition is a person noun.
    known = (
        {w for w, (_, homonym) in firsts.items() if w in first_person and not homonym}
        - non_person
        - GENERIC_HEADS[lang]
    ) | BASE_HEADS[lang]
    for word, (gloss, _) in firsts.items():
        head = genus(gloss, lang, adjectives, entries)
        if head and (head in known or (lang == "fr" and head.lower() in known)):
            record = out.get(word.lower())
            if record and record["w"] == word:
                record["s"].add("wk_genus")
    # The regular counterpart of a person noun is a person noun.
    for form, base in pair_forms.items():
        record = out.get(base.lower())
        if record and record["s"] & {"wk_first", "wk_genus"} and "wk_animal" not in record["s"]:
            other = out.setdefault(form.lower(), {"w": form, "g": f"(counterpart of {base})", "s": set()})
            other["s"].add("wk_pairform")
    # A group of people.
    for word, token in group_tokens.items():
        ok = token in PEOPLE_TOKENS[lang] or token.lower() in PEOPLE_TOKENS[lang]
        for cut in ("", "s", "es", "en", "n", "e", "er", "innen"):
            if ok or (cut and not token.endswith(cut)):
                continue
            base = token[: len(token) - len(cut)] if cut else token
            ok = base in known or (lang != "de" and base.lower() in known)
        record = out.get(word.lower())
        if ok and record and record["w"] == word:
            record["s"].add("wk_group")
    return out


def classify(
    lang: str,
    found: dict[str, dict],
    zipf,
    strict: set[str],
    oewn_first_person: set[str],
) -> dict[str, str]:
    """The class (``person`` or ``group``) of each noun the rule admits,
    keyed by the word as written: ``zipf(word)`` its frequency, ``strict``
    the lower-cased nouns the confirming source gives a strict person
    majority, ``oewn_first_person`` those whose first Open English WordNet
    sense is a person."""
    classes = {}
    for key, record in found.items():
        s = record["s"]
        animal, homonym = "wk_animal" in s, "wk_homonym_nonperson" in s
        first = "wk_first" in s and not animal
        definition = first and not homonym
        head = "wk_genus" in s and not animal and not homonym
        counterpart = (
            "wk_pairform" in s and not animal and (record["g"].startswith("(counterpart") or "wk_first" in s)
        )
        pair = "wk_pair" in s and not animal
        person = (definition or (lang != "en" and (head or counterpart))) and "wk_thing_sense" not in s
        if person and (
            zipf(key) < FREQUENT
            or key in strict
            or (pair and (definition or head))
            or key in oewn_first_person
        ):
            classes[record["w"]] = "person"
        elif not person and "wk_group" in s and not homonym and "wk_thing_sense" not in s and not animal:
            classes[record["w"]] = "group"
    return classes


def read_entries(path: Path, lang: str) -> dict[str, list[dict]]:
    """The noun entries of ``lang`` in the extract at ``path`` that have a
    sense, per word in the extract's order."""
    entries: dict[str, list[dict]] = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            if '"noun"' not in line:
                continue
            entry = features(json.loads(line), lang)
            if entry is None or "form-of" in entry["tags"]:
                continue
            word = entry["w"]
            if len(word) < 3 or not WORD.fullmatch(word) or (lang == "de" and not word[0].isupper()):
                continue
            if senses_of(entry):
                entries[word].append(entry)
    return entries


def adjectives_of(lang: str) -> set[str]:
    with gzip.open(DATA_DIR / f"{lang}.tsv.gz", "rt", encoding="utf-8") as lines:
        return {line.split("\t")[0] for line in lines if line.count("\t") > 1 and line.split("\t")[1] == "adj"}


def non_person_table_nouns(lang: str) -> set[str]:
    db = sqlite3.connect(":memory:")
    db.executescript(DUMP.read_text(encoding="utf-8"))
    return {word for (word,) in db.execute(f"SELECT base_form FROM {TABLES[lang]} WHERE ner != 'person'")}


def strict_person(lang: str) -> set[str]:
    """The lower-cased nouns a confirming source gives a strict person
    majority of their senses."""
    words = set()
    for source in CONFIRMING[lang]:
        with gzip.open(DATA_DIR / source / f"{lang}.tsv.gz", "rt", encoding="utf-8") as lines:
            for line in lines:
                if line.startswith("#"):
                    continue
                word, _, senses = line.rstrip("\n").split("\t")
                counts = Counter({k: int(v) for k, v in (item.split(":") for item in senses.split(";"))})
                if counts["person"] * 2 > sum(counts.values()):
                    words.add(word.lower())
    return words


def oewn_first_persons(path: Path) -> set[str]:
    """The lower-cased single-word nouns whose first sense in Open English
    WordNet (senses are listed by tagged frequency) is in noun.person."""
    with gzip.open(path, "rb") as f:
        if b"<!ENTITY" in f.read(1 << 16):
            raise ValueError(f"{path}: entity declarations are not read")
    first, lexfile = {}, {}
    with gzip.open(path, "rb") as f:
        for _, element in ET.iterparse(f):
            if element.tag == "LexicalEntry":
                lemma = element.find("Lemma")
                if lemma is not None and lemma.get("partOfSpeech") == "n":
                    word = lemma.get("writtenForm")
                    senses = [s.get("synset") for s in element.iter("Sense")]
                    if word and " " not in word and senses and word.lower() not in first:
                        first[word.lower()] = senses[0]
                element.clear()
            elif element.tag == "Synset":
                lexfile[element.get("id")] = element.get("lexfile") or ""
                element.clear()
    return {word for word, synset in first.items() if lexfile.get(synset) == "noun.person"}


def main() -> None:
    from wordfreq import word_frequency

    parser = argparse.ArgumentParser()
    parser.add_argument("lang", choices=sorted(TABLES))
    parser.add_argument("extract", type=Path)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--oewn", type=Path, help="Open English WordNet, for English")
    args = parser.parse_args()
    if (args.lang == "en") != (args.oewn is not None):
        parser.error("--oewn is required for en, and only for en")
    entries = read_entries(args.extract, args.lang)
    found = signals(args.lang, entries, adjectives_of(args.lang), non_person_table_nouns(args.lang))

    def zipf(word):
        frequency = word_frequency(word, args.lang)
        return math.log10(frequency * 1e9) if frequency else 0

    first = oewn_first_persons(args.oewn) if args.oewn else set()
    classes = classify(args.lang, found, zipf, strict_person(args.lang), first)
    from importlib.metadata import version

    confirming = {"en": "Open English WordNet", "de": "OdeNet", "fr": "WOLF or Wikidata"}[args.lang]
    header = [
        "# Classes of the single-word nouns in Wiktionary's definitions: person or group.",
        "# Source: Wiktionary contributors, extracted by kaikki.org (wiktextract):",
        f"#   {args.source_url}",
        f"#   sha256 {sha256(args.extract)}",
        "# License: CC BY-SA 4.0 and GFDL, as Wiktionary.",
        "#   Selected by Witty Works with bin/build_person_classes.py: a noun whose first sense",
        "#   defines a person or a group of people, or whose definition's head noun is a person",
        "#   noun or which is a person noun's regular counterpart (German, French); a frequent",
        f"#   word (wordfreq {version('wordfreq')}, Zipf >= {FREQUENT}) also needs a strict person",
        f"#   majority in {confirming}"
        + (", a regular counterpart, or Open English WordNet's first sense in noun.person."
           if args.lang == "en" else ", or a regular counterpart."),
    ]
    out = DATA_DIR / "definitions" / f"{args.lang}.tsv.gz"
    write_classes(out, {word: Counter({name: 1}) for word, name in classes.items()}, header)
    counts = Counter(classes.values())
    print(f"{out}: {counts['person']} person, {counts['group']} group")


if __name__ == "__main__":
    main()
