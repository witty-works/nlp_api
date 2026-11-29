"""A pair written short, `Fachmann/frau` or `Fachfrau/mann`, names both
genders: its second half is not a word of its own to flag (#1074). The
tokenizer splits it at the slash, unlike `Fachmann/-frau`."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_api import set_redis  # noqa: F401  (fixture)


def gender_findings(text: str) -> list[str]:
    """The flagged words of the gender-orientation findings; LanguageTool's
    own findings (casing, spelling) are not what this is about."""
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={"text": text},
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    assert response.status_code == 200
    return [
        text[result["start"] : result["end"]]
        for result in response.json()["results"]
        if result["category"] == "gender-orientation"
    ]


@pytest.mark.parametrize(
    "text, half",
    [
        ("Wir suchen eine ICT-Fachmann/frau (d/w/m).", "frau"),
        ("Wir suchen eine Fachfrau/mann (d/w/m).", "mann"),
        ("Wir suchen Fachmänner/frauen (d/w/m).", "frauen"),
        ("Wir suchen Fachfrauen/männer (d/w/m).", "männer"),
        ("Wir suchen eine Fachmann/Frau (d/w/m).", "frau"),
        ("Wir suchen eine Kaufmann/frau (d/w/m).", "frau"),
    ],
)
def test_the_second_half_of_a_short_pair_is_not_flagged(
    set_redis, text, half
):  # noqa: F811
    assert not any(half in found.lower() for found in gender_findings(text))


def test_a_half_after_a_slash_without_its_counterpart_is_still_flagged(
    set_redis,
):  # noqa: F811
    """Only the other form of the same word makes it a pair."""
    assert any(
        "frau" in found.lower()
        for found in gender_findings("Wir suchen eine Kollegin/frau.")
    )
