"""French words outside a finding that the rules change so that they agree
with the alternative (app/agreement/french.py): adjectives, predicates,
verbs and pronouns."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import (
    Alternative,
    Config,
    FrenchGenderSeparatorType,
    GenderedRolesFormatType,
    LangType,
)
from app.sentence_fit import Fit
from tests.test_api import set_redis  # noqa: F401  (fixture)


def judge(text: str, flagged: str, alternative: str, config: Config | None = None):
    """The verdict for ``alternative`` replacing ``flagged`` in ``text``,
    and its changes as {original word: new form}, for a user with
    ``config`` (the default settings unless given)."""
    from app.agreement import gender_format
    from app.sentence_fit import judge_alternatives

    start = text.index(flagged)
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType.FR, text)
        [verdict] = asyncio.run(
            judge_alternatives(
                LangType.FR,
                doc,
                start,
                start + len(flagged),
                [Alternative(alternative, alternative.split())],
                context.rule_check.alternative_features,
                context.rule_check.inflectors[LangType.FR],
                gender_format(config or Config(), LangType.FR),
            )
        )
    changes = {
        text[change_start:change_end]: form
        for (change_start, change_end), form in verdict.replacements.items()
    }
    return verdict.fit, changes


@pytest.mark.parametrize(
    "text, flagged, alternative, changes",
    [
        # A feminine alternative: the predicate and adjective become feminine.
        (
            "Le directeur est content.",
            "Le directeur",
            "la direction",
            {"content": "contente"},
        ),
        (
            "Le directeur est parti.",
            "Le directeur",
            "la direction",
            {"parti": "partie"},
        ),
        (
            "Le directeur général a signé.",
            "Le directeur",
            "la direction",
            {"général": "générale"},
        ),
        (
            "Un collaborateur motivé arrive.",
            "Un collaborateur",
            "une équipe",
            {"motivé": "motivée"},
        ),
        (
            "Les clients sont satisfaits.",
            "Les clients",
            "les clientèles",
            {"satisfaits": "satisfaites"},
        ),
        (
            "Chaque candidat est convoqué.",
            "candidat",
            "candidature",
            {"convoqué": "convoquée"},
        ),
        # A pair with a separator: the inclusive form, with the same one.
        (
            "Le directeur est content.",
            "Le directeur",
            "la·le responsable",
            {"content": "content·e"},
        ),
        (
            "Un collaborateur motivé arrive.",
            "Un collaborateur",
            "un·e collaborateur·rice",
            {"motivé": "motivé·e"},
        ),
        # A plural: the verb, in the present, imperfect and future.
        (
            "Le directeur décide.",
            "Le directeur",
            "les responsables",
            {"décide": "décident"},
        ),
        (
            "Le directeur a décidé.",
            "Le directeur",
            "les responsables",
            {"a": "ont"},
        ),
        (
            "Le directeur décidait vite.",
            "Le directeur",
            "les responsables",
            {"décidait": "décidaient"},
        ),
        (
            "Le directeur décidera demain.",
            "Le directeur",
            "les responsables",
            {"décidera": "décideront"},
        ),
        (
            "Le participant s'inscrit.",
            "Le participant",
            "les membres",
            {"inscrit": "inscrivent"},
        ),
        # And back to the singular, with a possessive that refers back;
        # "leur" becomes "son" for certain only before a vowel.
        (
            "Les candidats envoient leur avis.",
            "Les candidats",
            "la candidature",
            {"envoient": "envoie", "leur": "son"},
        ),
        (
            "Le directeur prend sa décision.",
            "Le directeur",
            "les équipes",
            {"prend": "prennent", "sa": "leur"},
        ),
        # A possessive the model gives no gender ("Mon").
        (
            "Mon directeur est content.",
            "directeur",
            "direction",
            {"Mon": "Ma", "content": "contente"},
        ),
        # With "ou" the verb agrees with the nearer noun; the possessive is
        # the noun's.
        (
            "Le directeur ou son adjoint est content.",
            "Le directeur",
            "les équipes",
            {"son": "leur"},
        ),
        # A possessive in an apposition is the subject's.
        (
            "Le directeur, son dossier à la main, arrive.",
            "Le directeur",
            "les équipes",
            {"son": "leur", "arrive": "arrivent"},
        ),
        # A plain infinitive after a modal, and "tout" as an object.
        (
            "Le directeur doit signer le contrat.",
            "Le directeur",
            "les équipes",
            {"doit": "doivent"},
        ),
        (
            "Le directeur décide de tout.",
            "Le directeur",
            "les responsables",
            {"décide": "décident"},
        ),
        # A relative clause about the noun, with a subject of its own.
        (
            "Le directeur dont je parle est venu.",
            "Le directeur",
            "la direction",
            {"venu": "venue"},
        ),
        # A pronoun in a coordinated clause that refers back to the noun.
        (
            "Le directeur arrive et il signe.",
            "Le directeur",
            "la direction",
            {"il": "elle"},
        ),
    ],
)
def test_french_edits(set_redis, text, flagged, alternative, changes):  # noqa: F811
    fit, made = judge(text, flagged, alternative)
    assert fit == Fit.EDIT
    assert made == changes


@pytest.mark.parametrize(
    "text, flagged, alternative",
    [
        # A pair written out has no separator to use.
        (
            "Le directeur est content.",
            "Le directeur",
            "le responsable ou la responsable",
        ),
        # Coordinated adjectives would all have to change.
        (
            "Un collaborateur motivé et compétent arrive.",
            "Un collaborateur",
            "une équipe",
        ),
        # Endings the feminine rules get wrong ("gentile", "longe").
        ("Le directeur est gentil.", "Le directeur", "la direction"),
        # A verb outside the regular -er verbs and the known ones.
        ("Le directeur conduit.", "Le directeur", "les responsables"),
        # A pronoun for a plural that names no gender.
        ("Le directeur arrive et il signe.", "Le directeur", "les responsables"),
        # Elision: "s'est" and "n'est" do not become "s'sont", "n'sont".
        ("Le directeur s'est trompé.", "Le directeur", "les équipes"),
        ("Le directeur n'est pas venu.", "Le directeur", "les équipes"),
        ("Les directeurs se sont trompés.", "Les directeurs", "la direction"),
        ("Les directeurs ne sont pas contents.", "Les directeurs", "la direction"),
        # A pronominal verb's participle agrees only with a direct object.
        ("Le directeur s'est lavé les mains.", "Le directeur", "la direction"),
        ("Les directeurs se sont parlé.", "Les directeurs", "les équipes"),
        (
            "Le directeur s'est rendu compte du problème.",
            "Le directeur",
            "la direction",
        ),
        ("Le directeur s'est permis une remarque.", "Le directeur", "la direction"),
        ("Le directeur s'est fait licencier.", "Le directeur", "la direction"),
        # A parse without a verb: the verb is read as an adjective.
        ("Les directeurs président la séance.", "Les directeurs", "la direction"),
        ("Le directeur ferme le bureau.", "Le directeur", "les équipes"),
        ("Le directeur décrit le projet en détail.", "Le directeur", "les équipes"),
        ("Le directeur rit.", "Le directeur", "les équipes"),
        ("Le directeur contrôle tout.", "Le directeur", "les équipes"),
        # Inversion: "ont-t-il" is not "ont-ils".
        ("Le directeur a-t-il décidé ?", "Le directeur", "les responsables"),
        ("Le directeur décide-t-il ?", "Le directeur", "les responsables"),
        # A pronoun parsed as an expletive subject is still about the noun.
        ("Le directeur arrive et il est content.", "Le directeur", "les équipes"),
        # Predicates in a coordinated clause.
        (
            "Le directeur arrive mais il n'est pas content.",
            "Le directeur",
            "la direction",
        ),
        (
            "Les directeurs arrivent et ils sont contents.",
            "Les directeurs",
            "la direction",
        ),
        # Words that agree but are not sites.
        ("Le directeur peut être content.", "Le directeur", "les équipes"),
        ("Le directeur s'est montré ouvert.", "Le directeur", "la direction"),
        ("Le directeur est considéré comme compétent.", "Le directeur", "la direction"),
        ("Le directeur devient directeur.", "Le directeur", "les responsables"),
        ("Les directeurs sont des experts.", "Les directeurs", "la direction"),
        ("Le directeur est le meilleur.", "Le directeur", "la direction"),
        ("Les directeurs décident tous.", "Les directeurs", "la direction"),
        ("Les directeurs eux-mêmes décident.", "Les directeurs", "la direction"),
        ("Les directeurs eux-mêmes décident.", "Les directeurs", "les équipes"),
        ("Le directeur lui-même est content.", "Le directeur", "la direction"),
        ("Le directeur, lui, décide.", "Le directeur", "les responsables"),
        ("Tout le directeur est là.", "le directeur", "la direction"),
        # "leur" -> "son" or "sa" depends on the word after it.
        ("Les candidats envoient leur dossier.", "Les candidats", "la candidature"),
        (
            "Les directeurs gèrent leur nouvelle équipe.",
            "Les directeurs",
            "la direction",
        ),
        ("Les directeurs gèrent leur hache.", "Les directeurs", "la direction"),
        # A possessive that may refer to the object instead.
        (
            "Le directeur félicite l'employée pour son travail.",
            "Le directeur",
            "les équipes",
        ),
        (
            "Les directeurs remercient les clients pour leur fidélité.",
            "Les directeurs",
            "la direction",
        ),
        # A participle the parse reads as finite ("n'a rien dit").
        ("Le directeur n'a rien dit.", "Le directeur", "les équipes"),
        ("Le directeur n'a rien fait.", "Le directeur", "les équipes"),
        # Pronouns that may refer back, in a phrase or another clause.
        ("Le directeur rentre chez lui.", "Le directeur", "les équipes"),
        ("Les directeurs rentrent chez eux.", "Les directeurs", "la direction"),
        ("Le directeur pense qu'il signera.", "Le directeur", "les équipes"),
        ("Le directeur espère qu'on le nommera.", "Le directeur", "les équipes"),
        (
            "Le directeur parle avec un client qui le connaît.",
            "Le directeur",
            "les équipes",
        ),
        (
            "Le directeur appelle le client qui l'attend.",
            "Le directeur",
            "les équipes",
        ),
        # "fait" read as an imperfect ("faient").
        ("Le directeur fait tout.", "Le directeur", "les équipes"),
        # The infinitive's object could own the possessive.
        (
            "Le directeur doit féliciter l'employée pour son travail.",
            "Le directeur",
            "les équipes",
        ),
        # An adjective in an apposition, which the parse calls a noun.
        ("Les directeurs, contents, signent.", "Les directeurs", "la direction"),
        ("Le directeur travaille tout seul.", "Le directeur", "les équipes"),
        # Coordination inside coordination.
        ("Le directeur vient, voit et signe.", "Le directeur", "les équipes"),
        # A contracted article ("du", "au").
        ("Je parle du directeur général.", "directeur", "direction"),
        # An adjective the model reads as a verb.
        ("Un directeur mécontent arrive.", "Un directeur", "des équipes"),
        ("Le directeur est fou.", "Le directeur", "la direction"),
        # Feminines the ending rules get wrong ("mentrice", "seulle", "sote",
        # "maline", "favorie", "coole") and words that do not change.
        ("Le directeur est menteur.", "Le directeur", "la direction"),
        ("Le directeur est seul.", "Le directeur", "la direction"),
        ("Le directeur est sot.", "Le directeur", "la direction"),
        ("Le directeur est malin.", "Le directeur", "la direction"),
        ("Le directeur est favori.", "Le directeur", "la direction"),
        ("Le directeur est cool.", "Le directeur", "la direction"),
        ("Les directeurs sont orange.", "Les directeurs", "la direction"),
        ("Les directeurs sont inclus.", "Les directeurs", "la direction"),
        # Tenses the model gets wrong: "défait" and "tait" are presents,
        # "montra" a simple past.
        ("Le directeur défait le noeud.", "Le directeur", "les responsables"),
        ("Le directeur se tait.", "Le directeur", "les responsables"),
        ("Le directeur montra le plan.", "Le directeur", "les responsables"),
    ],
)
def test_what_the_rules_leave_to_a_rewrite(
    set_redis, text, flagged, alternative  # noqa: F811
):
    fit, made = judge(text, flagged, alternative)
    assert fit == Fit.REWRITE
    assert made == {}


@pytest.mark.parametrize(
    "text, flagged, alternative",
    [
        # A coordinated subject: the plural predicate stays as it is.
        ("Le directeur et son adjoint sont contents.", "Le directeur", "la direction"),
    ],
)
def test_a_coordinated_subject_keeps_its_agreement(
    set_redis, text, flagged, alternative  # noqa: F811
):
    fit, made = judge(text, flagged, alternative)
    assert fit == Fit.FITS
    assert made == {}


def config(separator=None, roles=None) -> Config:
    settings = {}
    if separator is not None:
        settings["french_gender_separator"] = FrenchGenderSeparatorType(separator)
    if roles is not None:
        settings["gendered_roles_format"] = GenderedRolesFormatType(roles)
    return Config(**settings)


@pytest.mark.parametrize(
    "text, flagged, alternative, settings, changes",
    [
        # An alternative that names no gender: the words that agree with it
        # take both, in the user's format.
        (
            "Le directeur est content.",
            "Le directeur",
            "les responsables",
            config(),
            {"est": "sont", "content": "content·es"},
        ),
        (
            "Le directeur est content.",
            "Le directeur",
            "les responsables",
            config("·s"),
            {"est": "sont", "content": "content·e·s"},
        ),
        (
            "Le directeur est content.",
            "Le directeur",
            "les responsables",
            config("/"),
            {"est": "sont", "content": "content/es"},
        ),
        (
            "Le directeur est heureux.",
            "Le directeur",
            "les responsables",
            config(),
            {"est": "sont", "heureux": "heureux·ses"},
        ),
        (
            "Chaque expert est arrivé.",
            "expert",
            "spécialiste",
            config(),
            {"arrivé": "arrivé·e"},
        ),
        # An article that names the gender settles it ("la responsable").
        (
            "Le directeur est content.",
            "Le directeur",
            "la responsable",
            config(),
            {"content": "contente"},
        ),
        (
            "Le directeur est content.",
            "Le directeur",
            "une collègue",
            config(),
            {"content": "contente"},
        ),
        # Determiners that name the gender.
        (
            "Le directeur est content.",
            "Le directeur",
            "aucune responsable",
            config(),
            {"content": "contente"},
        ),
        (
            "Le directeur est content.",
            "Le directeur",
            "toutes les responsables",
            config(),
            {"est": "sont", "content": "contentes"},
        ),
        (
            "Le directeur est surpris.",
            "Le directeur",
            "la·le responsable",
            config(),
            {"surpris": "surpris·e"},
        ),
        # Short stems keep the masculine whole ("fier·ère", "né·es").
        (
            "Le directeur est fier.",
            "Le directeur",
            "les responsables",
            config(),
            {"est": "sont", "fier": "fier·ères"},
        ),
        (
            "Le directeur est né à Paris.",
            "Le directeur",
            "les responsables",
            config("·s"),
            {"est": "sont", "né": "né·e·s"},
        ),
        (
            "Le directeur est vif.",
            "Le directeur",
            "la·le responsable",
            config(),
            {"vif": "vif·ve"},
        ),
        # Only the binary format: both words, in the plural.
        (
            "Le directeur est content.",
            "Le directeur",
            "les responsables",
            config(roles="binary_gender"),
            {"est": "sont", "content": "contents et contentes"},
        ),
        (
            "Le directeur est nu.",
            "Le directeur",
            "les responsables",
            config(roles="binary_gender"),
            {"est": "sont", "nu": "nus et nues"},
        ),
        # A pair follows the user's format too.
        (
            "Les experts sont intelligents.",
            "Les experts",
            "les expert·e·s",
            config("·s"),
            {"intelligents": "intelligent·e·s"},
        ),
    ],
)
def test_the_users_gender_format(
    set_redis, text, flagged, alternative, settings, changes  # noqa: F811
):
    fit, made = judge(text, flagged, alternative, settings)
    assert fit == Fit.EDIT
    assert made == changes


@pytest.mark.parametrize(
    "text, flagged, alternative, settings",
    [
        # No gendered forms wanted: the choice is left to a rewrite.
        (
            "Le directeur est content.",
            "Le directeur",
            "les responsables",
            config(roles="none"),
        ),
        # Both words in the singular ("content et contente") would read as two
        # people.
        (
            "Chaque expert est arrivé.",
            "expert",
            "spécialiste",
            config(roles="binary_gender"),
        ),
        # A gender the rules do not know is not "no gender": "l'équipe" is
        # feminine ("contente"), though the noun table has no row for it.
        ("Le directeur est content.", "Le directeur", "l'équipe", config()),
        # A feminine that differs by more than an ending ("vieux", "vieille").
        ("Le directeur est vieux.", "Le directeur", "les responsables", config()),
        # The gender comes from a word before the noun only where it is the
        # noun's own article ("la plupart des responsables" is not feminine).
        (
            "Le directeur est content.",
            "Le directeur",
            "la plupart des responsables",
            config(),
        ),
        (
            "Le directeur est content.",
            "Le directeur",
            "le reste des responsables",
            config(),
        ),
        # Words before the noun that name a gender ("nouvelles").
        (
            "Le directeur est content.",
            "Le directeur",
            "les nouvelles responsables",
            config(),
        ),
        # An elided article before the finding ("L'auteur" -> "L'dramaturge").
        ("L'auteur est arrivé.", "auteur", "dramaturge", config()),
        # A pair written with a separator, for a user who writes both words
        # out instead.
        (
            "Les experts sont contents.",
            "Les experts",
            "les expert·es",
            config(roles="binary_gender"),
        ),
        # A pair written with another separator than the user's.
        ("Le directeur est content.", "Le directeur", "la/le responsable", config()),
        # A coordinated alternative names both genders in full.
        ("Ce directeur est content.", "Ce directeur", "les chefs et cheffes", config()),
        # A masculine plural in "-aux" or "-als" is not certain.
        (
            "Le directeur est loyal.",
            "Le directeur",
            "les responsables",
            config(),
        ),
    ],
)
def test_where_the_format_gives_no_form(
    set_redis, text, flagged, alternative, settings  # noqa: F811
):
    fit, made = judge(text, flagged, alternative, settings)
    assert fit == Fit.REWRITE
    assert made == {}


def test_an_article_that_names_the_gender_needs_no_change(set_redis):  # noqa: F811
    fit, made = judge(
        "Le directeur est content.", "Le directeur", "le responsable", config()
    )
    assert fit == Fit.FITS
    assert made == {}
