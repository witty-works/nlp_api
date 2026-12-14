"""The French inclusive point form of a masculine and feminine pair
(`formatting.inclusive_alternative`): the masculine, the separator, and what
the feminine adds. A plural `s` the masculine has beyond what both share is
left out (`expérimentés`, `expérimentées` give `expérimenté·es`), but an `s`
of the word itself stays: `gros`, `grosse` give `gros·se` (#1366).
"""

import pytest
from fastapi.testclient import TestClient

from app.alternatives_engine import formatting
from app.main import app
from app.models import LangType
from tests.test_api import set_redis  # noqa: F401  (fixture)

STATIC_RULES = {LangType.FR: {"masculine_articles": {}}}


def point_form(male, female, separate_gender_plural=False):
    return formatting.inclusive_alternative(
        STATIC_RULES, LangType.FR, male, female, "", "·", "·", separate_gender_plural
    )


@pytest.mark.parametrize(
    "male, female, expected",
    [
        ("gros", "grosse", "gros·se"),
        ("gras", "grasse", "gras·se"),
        ("épais", "épaisse", "épais·se"),
        ("bon", "bonne", "bon·ne"),
        ("ancien", "ancienne", "ancien·ne"),
        ("gentil", "gentille", "gentil·le"),
        ("expérimenté", "expérimentée", "expérimenté·e"),
    ],
)
def test_the_singular_point_form_keeps_the_whole_masculine(male, female, expected):
    assert point_form(male, female) == expected


@pytest.mark.parametrize(
    "male, female, expected, separate",
    [
        ("gros", "grosses", "gros·ses", "gros·se·s"),
        ("épais", "épaisses", "épais·ses", "épais·se·s"),
        ("bons", "bonnes", "bon·nes", "bon·ne·s"),
        ("anciens", "anciennes", "ancien·nes", "ancien·ne·s"),
        ("expérimentés", "expérimentées", "expérimenté·es", "expérimenté·e·s"),
        ("utilisateurs", "utilisatrices", "utilisateur·rices", "utilisateur·rice·s"),
    ],
)
def test_the_plural_point_form_leaves_out_only_the_plural_s(
    male, female, expected, separate
):
    assert point_form(male, female) == expected
    assert point_form(male, female, separate_gender_plural=True) == separate


def test_corpulent_gets_gros_se(set_redis):  # noqa: F811
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={
                "text": "Il est corpulent.",
                "lang": "fr",
                "config": {
                    "french_gender_separator": "·",
                    "gendered_roles_format": "inclusive_gender",
                },
            },
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    assert response.status_code == 200
    alternatives = [
        alternative.get("text")
        for result in response.json()["results"]
        if "corpulent" in result["text"].lower()
        for alternative in result["alternatives"]
    ]

    assert "gros·se" in alternatives, alternatives
    assert "gro·se" not in alternatives, alternatives
