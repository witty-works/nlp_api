"""English words outside a finding that the rules change so that they agree
with the alternative (app/agreement/english.py): verbs, determiners and
pronouns."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Alternative, LangType
from app.sentence_fit import Fit
from tests.test_api import set_redis  # noqa: F401  (fixture)

# The verdicts rest on how the English model parses each sentence.
pytestmark = pytest.mark.model_dependent


def judge(text: str, flagged: str, alternative: str):
    """The verdict for ``alternative`` replacing ``flagged`` in ``text``,
    and its changes as {original word: new form}."""
    from app.sentence_fit import judge_alternatives

    start = text.index(flagged)
    with TestClient(app):
        context = app.state.context
        doc = context.model.fetch_tokens(LangType.EN, text)
        [verdict] = asyncio.run(
            judge_alternatives(
                LangType.EN,
                doc,
                start,
                start + len(flagged),
                [Alternative(alternative, alternative.split())],
                context.rule_check.alternative_features,
                context.rule_check.inflectors[LangType.EN],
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
        # "they" brings its own number and takes no article.
        (
            "The chairman decides today.",
            "chairman",
            "they",
            {"The": "", "decides": "decide"},
        ),
        ("The chairman is happy.", "chairman", "they", {"The": "", "is": "are"}),
        ("The chairman has decided.", "chairman", "they", {"The": "", "has": "have"}),
        ("The chairman was helpful.", "chairman", "they", {"The": "", "was": "were"}),
        (
            "The chairman reads and signs the letters.",
            "chairman",
            "they",
            {"The": "", "reads": "read", "signs": "sign"},
        ),
        # A past tense or a modal does not change.
        ("The chairman decided.", "chairman", "they", {"The": ""}),
        ("The chairman will decide.", "chairman", "they", {"The": ""}),
        # A plural alternative.
        (
            "The salesman visits the client.",
            "salesman",
            "sales representatives",
            {"visits": "visit"},
        ),
        (
            "This salesman visits the client.",
            "salesman",
            "sales representatives",
            {"This": "These", "visits": "visit"},
        ),
        (
            "A salesman visits the client.",
            "salesman",
            "sales representatives",
            {"A": "", "visits": "visit"},
        ),
        # Back to the singular.
        (
            "The firemen are trained.",
            "firemen",
            "firefighter",
            {"are": "is"},
        ),
        (
            "The firemen watch the fire.",
            "firemen",
            "firefighter",
            {"watch": "watches"},
        ),
        # "a" or "an" by the alternative's first sound.
        (
            "We hired a chairman yesterday.",
            "chairman",
            "officer",
            {"a": "an"},
        ),
        # A relative clause: "who" stays, its verb follows the number.
        (
            "We need a salesman who knows the clients.",
            "salesman",
            "sales representatives",
            {"a": "", "knows": "know"},
        ),
        # An adjective after "seem" agrees with either number.
        (
            "The chairman seems happy.",
            "chairman",
            "they",
            {"The": "", "seems": "seem"},
        ),
        # "needs" as an ordinary verb.
        (
            "The chairman needs a break.",
            "chairman",
            "they",
            {"The": "", "needs": "need"},
        ),
        # A demonstrative back to the singular.
        (
            "These firemen arrive early.",
            "firemen",
            "firefighter",
            {"These": "This", "arrive": "arrives"},
        ),
        # An alternative with its own article takes the noun's place
        # ("an an officer").
        (
            "We hired a chairman yesterday.",
            "chairman",
            "an officer",
            {"a": ""},
        ),
        # A verb in "-o" takes "-es".
        (
            "The firemen veto the plan.",
            "firemen",
            "firefighter",
            {"veto": "vetoes"},
        ),
        (
            "We thanked the chairman.",
            "chairman",
            "the chair",
            {"the": ""},
        ),
    ],
)
def test_english_edits(set_redis, text, flagged, alternative, changes):  # noqa: F811
    fit, made = judge(text, flagged, alternative)
    assert fit == Fit.EDIT
    assert made == changes


@pytest.mark.parametrize(
    "text, flagged, alternative",
    [
        # A verb the parse reads as a noun ("decides and signs").
        ("The chairman decides and signs.", "chairman", "they"),
        # "every" and "each" take no plural.
        ("Every fireman is trained.", "fireman", "firefighters"),
        # A sound the first letter does not settle ("an hour", "a house";
        # "a university", "an umbrella").
        ("We hired a chairman yesterday.", "chairman", "honorary chair"),
        ("We hired a chairman yesterday.", "chairman", "university head"),
        # A pronoun that may refer to the noun, which the rules do not follow.
        ("The chairman signs his letters.", "chairman", "chair"),
        ("The chairman says that he will sign.", "chairman", "chair"),
        ("We asked the chairman to bring her notes.", "chairman", "chair"),
        # "she" after "chairman" is most likely someone else.
        ("The chairman decides, and she agrees.", "chairman", "chair"),
        # "he" or "she" in a coordinated clause: whether it refers to the
        # noun would mean guessing a person's gender from the word.
        ("The chairman decides, and he signs the letters.", "chairman", "chair"),
        ("The waitress arrives, and she serves the food.", "waitress", "server"),
        # "it" left singular ("Human beings … the planet it lives on").
        ("Mankind is destroying the planet it lives on.", "Mankind", "human beings"),
        ("The chairman lies about it.", "chairman", "they"),
        # "a single", "hardly a".
        ("Not a single salesman came.", "salesman", "sales representatives"),
        ("Hardly a salesman came.", "salesman", "sales representatives"),
        # Words that need a plural subject.
        ("The firemen are equal.", "firemen", "firefighter"),
        ("The firemen visit the site jointly.", "firemen", "firefighter"),
        ("The firemen arrive in pairs.", "firemen", "firefighter"),
        ("The firemen are between 20 and 40 years old.", "firemen", "firefighter"),
        ("The firemen form a team.", "firemen", "firefighter"),
        ("The firemen make up the crew.", "firemen", "firefighter"),
        ("The firemen work side by side.", "firemen", "firefighter"),
        ("The firemen take turns.", "firemen", "firefighter"),
        ("The firemen are paid volunteers.", "firemen", "firefighter"),
        # An alternative whose noun is not its last word ("member of
        # Congresses" would make "arrives").
        ("The congressmen arrive at nine.", "congressmen", "member of Congresses"),
        # "some" back to the singular changes the meaning.
        ("Some firemen arrive early.", "firemen", "firefighter"),
        # A contraction ("'s" is "is" or "has").
        ("The chairman decides, and he's happy.", "chairman", "chair"),
        # "they" cannot keep the noun's other words ("New they decide").
        ("The new chairman decides.", "chairman", "they"),
        ("The company chairman signs the letter.", "chairman", "they"),
        ("The chairman of the board decides.", "chairman", "they"),
        ("One salesman visits the client.", "salesman", "they"),
        ("No chairman would accept this.", "chairman", "they"),
        ("Which chairman decides?", "chairman", "they"),
        ("Every policeman carries a badge.", "policeman", "they"),
        # "they" after its verb ("Here come they").
        ("Here comes the chairman.", "chairman", "they"),
        # A number change where the noun is a predicate, after "there", in a
        # partitive, with a possessive or after "all".
        ("John is a salesman.", "salesman", "sales representatives"),
        ("There is a salesman outside.", "salesman", "sales representatives"),
        ("The salesman is a good worker.", "salesman", "sales representatives"),
        ("One of the firemen is tired.", "firemen", "firefighter"),
        ("A chairman's job is hard.", "chairman", "chairs"),
        ("All the firemen are tired.", "firemen", "firefighter"),
        # "he" after a plural noun is someone else.
        ("The chairmen meet, and he presides.", "chairmen", "chairs"),
        # Coordination inside coordination.
        (
            "The chairman reads the letter and signs it and files it.",
            "chairman",
            "they",
        ),
        # A number before the noun ("One sales representatives").
        ("One salesman visits the client.", "salesman", "sales representatives"),
        # "they" with a noun predicate ("they are a good man").
        ("The chairman decides, and he is a good man.", "chairman", "chair"),
        # Capitals ("An officer DECIDES").
        ("A CHAIRMAN DECIDES.", "CHAIRMAN", "officer"),
        # Words tied to the old number ("Human beings have made its mark").
        ("Mankind has made its mark on the planet.", "Mankind", "human beings"),
        ("The firemen wash themselves.", "firemen", "firefighter"),
        ("The firemen help each other.", "firemen", "firefighter"),
        ("The firemen work together.", "firemen", "firefighter"),
        ("The firemen are all tired.", "firemen", "firefighter"),
        # A noun predicate under another verb, in an "as" phrase or in a
        # relative clause.
        ("The chairman becomes a member.", "chairman", "chairs"),
        ("The chairman serves as a mentor.", "chairman", "chairs"),
        ("The salesman who is a volunteer helps.", "salesman", "sales representatives"),
        ("The firemen seem friends.", "firemen", "firefighter"),
        ("The salesman feels like a winner.", "salesman", "sales representatives"),
        # Verbs and adjectives that need more than one subject.
        ("The firemen meet in the hall.", "firemen", "firefighter"),
        ("The firemen scatter.", "firemen", "firefighter"),
        ("The firemen are many.", "firemen", "firefighter"),
        ("The firemen look alike.", "firemen", "firefighter"),
        # An apposition of the noun.
        ("The chairman, a lawyer, decides.", "chairman", "chairs"),
        # Modal "need".
        ("The firemen need not come.", "firemen", "firefighter"),
        # A verb neither the verb table nor Wiktionary has: its singular is
        # unknown ("This firefighter frobulate" would not be English).
        ("These firemen frobulate early.", "firemen", "firefighter"),
        # Past and present spelled the same ("put").
        ("The firemen put the hose away.", "firemen", "firefighter"),
        # An acronym ("a MP").
        ("We hired an alderman yesterday.", "alderman", "MP"),
        # "they who" is not English any more.
        ("The businessman who called is waiting.", "businessman", "they"),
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
        # "a" or "an" goes with the word after it, not with the noun.
        ("We elected an interim chairman.", "chairman", "chair"),
        ("We hired a new chairman.", "chairman", "officer"),
        # "a" before most "h" words ("a homemaker").
        ("We hired a chairman yesterday.", "chairman", "homemaker"),
        # A gendered pronoun that cannot be the noun: the subject of the
        # noun's own clause, or a possessive of another noun.
        ("He hired a new salesman.", "salesman", "sales representative"),
        ("His brother became a salesman.", "salesman", "sales representative"),
        ("She thanked the chairman for the invitation.", "chairman", "chair"),
        # "today" is no noun predicate.
        ("The chairman was here today.", "chairman", "chair"),
    ],
)
def test_no_change_needed(set_redis, text, flagged, alternative):  # noqa: F811
    fit, made = judge(text, flagged, alternative)
    assert fit == Fit.FITS
    assert made == {}
