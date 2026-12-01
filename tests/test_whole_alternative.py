"""An alternative is declined as a whole, not only its article or its first
word (#1343): a German collective noun takes the case of the noun it
replaces."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_api import set_redis  # noqa: F401  (fixture)


def alternatives_for(text: str, flagged: str, config: dict | None = None) -> list[str]:
    body: dict = {"text": text}
    if config is not None:
        body["config"] = config
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json=body,
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
    assert response.status_code == 200
    for result in response.json()["results"]:
        if text[result["start"] : result["end"]] == flagged:
            return [alternative["text"] for alternative in result["alternatives"]]
    raise AssertionError(f"{flagged!r} not flagged in {text!r}")


@pytest.mark.parametrize(
    "text, flagged, expected, wrong",
    [
        # The genitive of a neuter collective noun ends in "-s".
        (
            "Dies ist das Ergebnis eines Mitarbeiters.",
            "eines Mitarbeiters",
            "eines Personals",
            "eines Personal",
        ),
        (
            "Das Ergebnis des Mitarbeiters ist gut.",
            "des Mitarbeiters",
            "des Personals",
            "des Personal",
        ),
    ],
)
def test_a_german_collective_noun_takes_the_case(
    set_redis, text, flagged, expected, wrong  # noqa: F811
):
    alternatives = alternatives_for(text, flagged)
    assert expected in alternatives
    assert wrong not in alternatives


def test_a_german_collective_noun_for_a_plural_stays_singular(
    set_redis,  # noqa: F811
):
    # "der Mitarbeiter" is a genitive plural; the collective noun is singular.
    alternatives = alternatives_for(
        "Die Arbeit der Mitarbeiter ist gut.", "Mitarbeiter"
    )
    assert "Personals" in alternatives
    assert "Personal" not in alternatives
