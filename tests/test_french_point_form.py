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
        ("bas", "basse", "bas·se"),
        ("précis", "précise", "précis·e"),
        ("mauvais", "mauvaise", "mauvais·e"),
        ("français", "française", "français·e"),
        ("gris", "grise", "gris·e"),
        ("assis", "assise", "assis·e"),
        ("bourgeois", "bourgeoise", "bourgeois·e"),
        ("Chinois", "Chinoise", "Chinois·e"),
        ("heureux", "heureuse", "heureux·se"),
        ("sportif", "sportive", "sportif·ve"),
        ("acteur", "actrice", "acteur·rice"),
        ("hôte", "hôtesse", "hôte·sse"),
        ("maire", "mairesse", "maire·sse"),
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
        ("acteurs", "actrices", "acteur·rices", "acteur·rice·s"),
        ("vendeurs", "vendeuses", "vendeur·ses", "vendeur·se·s"),
        ("Français", "Françaises", "Français·es", "Français·e·s"),
        ("gris", "grises", "gris·es", "gris·e·s"),
        ("tous", "toutes", "tou·tes", "tou·te·s"),
        ("abbés", "abbesses", "abbé·esses", "abbé·esse·s"),
        # A masculine plural in -es: its s is the plural's, even where the
        # feminine repeats it (#1403 review).
        ("maires", "mairesses", "maire·sses", "maire·sse·s"),
        ("hôtes", "hôtesses", "hôte·sses", "hôte·sse·s"),
        ("princes", "princesses", "prince·sses", "prince·sse·s"),
        ("maîtres", "maîtresses", "maître·sses", "maître·sse·s"),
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


def test_les_maires_get_maire_sses(set_redis):  # noqa: F811
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={
                "text": "Les maires sont élus.",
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
        alternative.get("text") or ""
        for result in response.json()["results"]
        for alternative in result["alternatives"]
    ]

    assert any("maire·sses" in a for a in alternatives), alternatives
    assert not any("maires·ses" in a or "maire·ses" in a for a in alternatives)
