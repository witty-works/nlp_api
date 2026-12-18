import base64
import hashlib
import re
import pytest
import logging
import json
import sys
import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from app.main import (
    app,
    context,
)
from app.categories import get_category_keys
from app.routes.utility import SWAGGER_CSS, SWAGGER_JS
from app.prompt import Prompt
from app.settings import Settings
from app.config_manager import (
    debug_configs,
    fetch_configs_for_request,
    parse_term_replacements,
)
from app.auth_service import (
    fetch_user,
    AuthError,
    convert_to_pem,
    validate_scope_,
    get_token_,
    get_unverified_token_claims_,
    rsa_key_name,
)
from app.models import (
    Config,
    LangVariantType,
    LangWithAutoType,
    CheckRequestIn,
    LlmAccessType,
)

tokens = {
    "azureadbc_valid_expired": "eyJhbGciOiJSUzI1NiIsImtpZCI6IkN6d1lJSEUyNG5oRFNTdkhhT1pxaVNwTFV4UkFXZjluQ2kydEtnMXRCME0iLCJ0eXAiOiJKV1QifQ.eyJjdXJyZW50VGltZSI6MTY5NDU4OTkxMSwiZW1haWwiOiJsdWthcy5zbWl0aEB3aXR0eS53b3JrcyIsIm5hbWUiOiJmb28iLCJpZHAiOiJnb29nbGUuY29tIiwic3ViIjoiMjVlMDUwYTUtYTJmZC00MzZmLWE1YmUtM2I5NmZmZDAxOTU4Iiwib3RoZXJNYWlscyI6WyJsdWthcy5zbWl0aEB3aXR0eS53b3JrcyJdLCJleHRlbnNpb25fdGVybXNPZlVzZUNvbnNlbnREYXRlVGltZSI6MTY2Mjg5Mjk2OCwiZXh0ZW5zaW9uX01haWxpbmdDb25zZW50ZWQiOiJZZXMiLCJ0ZXJtc09mVXNlQ29uc2VudFJlcXVpcmVkIjpmYWxzZSwidGlkIjoiODE5MzJmZTEtZjI1ZS00M2ZjLWI2NzQtMDAyZmY4MjM1Mzg5Iiwic2NwIjoiYWNjZXNzX2FzX3VzZXIiLCJhenAiOiI3ZTA5MDMwOC01NzVhLTRlN2QtODRlNC03OGM4M2QwODNhYjYiLCJ2ZXIiOiIxLjAiLCJpYXQiOjE2OTQ1ODk5NjIsImF1ZCI6IjdlMDkwMzA4LTU3NWEtNGU3ZC04NGU0LTc4YzgzZDA4M2FiNiIsImV4cCI6MTY5NDY3NjM2MiwiaXNzIjoiaHR0cHM6Ly93aXR0eXdvcmtzZGV2LmIyY2xvZ2luLmNvbS84MTkzMmZlMS1mMjVlLTQzZmMtYjY3NC0wMDJmZjgyMzUzODkvdjIuMC8iLCJuYmYiOjE2OTQ1ODk5NjJ9.JtXTKr8pUEBQ5-hO1ak-L1IocXQdOW6rNaCS5DD1DAvt8ldo-n9APQVw8mqWlYmukrelqH48VwguYiCcD5-Lc8seWfX5lywXT4mnfsJscqGQr7iVL1s6GNBp2wsaRLNf6l8qzIVWa0UDREACdgUpJRmbvObILZa6z42E5ghOO9RxxVCsCKg6hwKKhtY2w6UEs1u26JF7BKHH7XFoX88CfG-kqVfhVw_zb_bOIhDrEGflWZzKdKx9LfaLS1VQjVY1I_IW1nL1EQaBo286MHpzLdxzeyLf6Jo9ASzgAeEqKD6v2PPEHrTbJDMkpNFtFw0XdQTT904vQNn8wml3Lck32w",
    "office_valid_expired": "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiIsImtpZCI6Ii1LSTNROW5OUjdiUm9meG1lWm9YcWJIWkdldyJ9.eyJhdWQiOiIzMTE3YmU1YS0zMzIzLTQ1M2YtODEwZC04Nzk1YmFjN2YzMWQiLCJpc3MiOiJodHRwczovL2xvZ2luLm1pY3Jvc29mdG9ubGluZS5jb20vN2JkMjJlODQtMzRiMS00YjdiLWI2ZjctNGNkN2RhMGE1ZTRhL3YyLjAiLCJpYXQiOjE2OTQ3ODQyMzcsIm5iZiI6MTY5NDc4NDIzNywiZXhwIjoxNjk0NzkyNzEyLCJhaW8iOiJBWFFBaS84VUFBQUFKNTlNcTk2UVBwYkZabUltNGtCRGRvRHZPaHJwREx3UDVzNlVNbklmcS9UNWR4R3BsZUIyTG9wVzZhVk5OYm4xbFlQTnFuOHRiMk5QS1A3NnNlRnc1ano3aktoMGppZDkzRXZFUFAzUzNhcTZ2c25JbFNJVmJGZzViUjNGZlgvKzNmdWNBZUJ3elo5aVRTckY1dk5YNkE9PSIsImF6cCI6ImQzNTkwZWQ2LTUyYjMtNDEwMi1hZWZmLWFhZDIyOTJhYjAxYyIsImF6cGFjciI6IjAiLCJuYW1lIjoiTHVrYXMgU21pdGgiLCJvaWQiOiJiMjNhOTc4My05NDdhLTRkMDgtYWMyYy02ZDE5ZjFlNTYwYWUiLCJwcmVmZXJyZWRfdXNlcm5hbWUiOiJsdWthcy5zbWl0aEB3aXR0eS53b3JrcyIsInJoIjoiMC5BWUVBaEM3U2U3RTBlMHUyOTB6WDJncGVTbHEtRnpFak16OUZnUTJIbGJySDh4MkJBSVUuIiwic2NwIjoiYWNjZXNzX2FzX3VzZXIiLCJzdWIiOiJtcnMzdGVZVVdXblFyX2syakxDd1pleXRpZUVlWHBZV0ZHaTBCRWx2blFJIiwidGlkIjoiN2JkMjJlODQtMzRiMS00YjdiLWI2ZjctNGNkN2RhMGE1ZTRhIiwidXRpIjoid0RXOUdRMTFaa0NsS2lFaTNBbVJBQSIsInZlciI6IjIuMCJ9.ZQ6LuAHdQALJO5Wq05eXlz19NUEUs9bOQ54l8DDwZ-_0hOKhc6-USvNMXYKl6TV_o20c2cC5UgR5zKMEbXoLPpdcgzngH-S46cQsCVZollIzeSV21NC-APEF2FreSw91xxeFI6Mq9sGYUsbCi9k08aPnEMM_dtciNbXtcTg7y7ChCOQE4NcKHfsU9XGlbHku1isBUmLNDG7dcDFISAU0Sufws1TKwN3NIAlZSr52HAiSPV926caGpIAtghAarGEkSOlS52qMlboNVw5zhCZKu-AgplQR5artgJDbCs-yVNwHgO2VVNUeQmL8H16IJlCeFxCtJvVOWM_DTBQTdzyZcQ",
    "other_valid_expired": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
    "third_party_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
}

logging.basicConfig(
    level="DEBUG", format="[%(asctime)s] %(name)s %(levelname)s - %(message)s"
)


def get_dirs(path):
    # id= keeps the test IDs stable when cases are added or removed;
    # without it pytest numbers the directories by position.
    return list(
        pytest.param(subpath, id=subpath.name)
        for subpath in sorted(Path(path).iterdir())
        if subpath.is_dir()
        and not subpath.name.startswith(".")
        and subpath.name != "__pycache__"
    )


def test_read_main():
    with TestClient(app) as client:
        response = client.get("/", follow_redirects=False)
        assert response.status_code == 200


def test_health():
    with TestClient(app) as client:
        response = client.get("/health", follow_redirects=False)
        assert response.status_code == 200


def test_health_without_languagetool(monkeypatch):
    """No LANGUAGETOOL_API is a deployment without it, not an unhealthy one."""
    monkeypatch.setattr(context.settings, "languagetool_api", "")
    with TestClient(app) as client:
        response = client.get("/health", params={"check_external": True})

    assert response.status_code == 200
    assert "spelling" not in response.json()
    assert response.json()["config"] is True


def test_content_security_policy_is_sent_whole():
    """Every directive reaches the header, not only the last one configured."""
    with TestClient(app) as client:
        csp = client.get("/health").headers["content-security-policy"]

    directives = {part.split()[0] for part in csp.split(";") if part.strip()}
    assert {"default-src", "script-src", "style-src", "img-src"} <= directives


def test_only_the_docs_may_load_from_the_cdn():
    """The allowance Swagger UI needs is on /docs alone, and covers its two
    files, pinned by hash, and its one inline script."""
    with TestClient(app) as client:
        api_csp = client.get("/health").headers["content-security-policy"]
        docs = client.get("/docs")

    assert "cdn.jsdelivr.net" not in api_csp
    assert "unsafe-inline" not in api_csp

    assert docs.status_code == 200
    page = docs.text
    for url, integrity in (SWAGGER_JS, SWAGGER_CSS):
        assert f'"{url}" integrity="{integrity}" crossorigin="anonymous"' in page
    assert "@5/" not in page

    docs_csp = docs.headers["content-security-policy"]
    script_src = next(
        part for part in docs_csp.split(";") if part.strip().startswith("script-src")
    )
    assert "unsafe-inline" not in script_src
    (inline,) = re.findall(r"<script>(.*?)</script>", page, re.DOTALL)
    digest = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
    assert f"'sha256-{digest}'" in script_src


@pytest.mark.parametrize(
    "review_prompt_dir",
    get_dirs("tests/test_review_prompt"),
)
def test_review_prompt_dir(review_prompt_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = json.loads(review_prompt_dir.joinpath("input.json").read_text())
        # The review prompt is what the output guardrail hands back to reask.
        response = client.post(
            "/v1.0/guardrail/output",
            json={
                "response": input_json["text"],
                **{k: input_json[k] for k in ("lang", "config") if k in input_json},
            },
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        output = json.dumps(
            response.json().get("reask"), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = review_prompt_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "highlight_position_dir",
    get_dirs("tests/test_highlight_position"),
)
def test_highlight_position(highlight_position_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = highlight_position_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = highlight_position_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "sentry_examples_dir",
    get_dirs("tests/test_sentry_examples"),
)
def test_sentry_examples(sentry_examples_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = sentry_examples_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = sentry_examples_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "spacy_model_dir",
    get_dirs("tests/test_spacy_model"),
)
def test_spacy_model(spacy_model_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = spacy_model_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = spacy_model_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "chunking_issues_dir",
    get_dirs("tests/test_chunking_issues"),
)
def test_chunking_issues_dir(chunking_issues_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = chunking_issues_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = chunking_issues_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "demo_wordings_english_dir",
    get_dirs("tests/test_demo_wordings_english"),
)
def test_demo_wordings_english(demo_wordings_english_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = demo_wordings_english_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = demo_wordings_english_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "demo_wordings_german_dir",
    get_dirs("tests/test_demo_wordings_german"),
)
def test_demo_wordings_german(demo_wordings_german_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = demo_wordings_german_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = demo_wordings_german_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "general_case_dir",
    get_dirs("tests/test_general_cases"),
)
def test_general_cases(general_case_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = general_case_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = general_case_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_witty_free_dir",
    get_dirs("tests/test_witty_free"),
)
def test_witty_free_json(test_witty_free_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = test_witty_free_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "free@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_witty_free_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "orthoraphy_case_dir",
    get_dirs("tests/test_languagetool"),
)
def test_orthoraphy(orthoraphy_case_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = orthoraphy_case_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = orthoraphy_case_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "ending_case_dir",
    get_dirs("tests/test_gender_ending"),
)
def test_gender_ending(ending_case_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = ending_case_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = ending_case_dir
        snapshot.assert_match(output, "output.json")


def test_inklusivum_logo_only_on_suggestions_in_the_inklusivum(set_redis):
    """The logo says "this suggestion is in your chosen system": on "De
    Lehrere" and "En", not on a neutral rewording such as Mannstunden ->
    Arbeitsstunden, although that is a gendered finding too."""
    logo = "https://www.witty.works/assets/media/vgd-icon-bunt.svg"
    with TestClient(app) as client:
        response = client.post(
            "/v2.4/check",
            json={
                "text": "Der Lehrer kam. Er plant 40 Mannstunden.",
                "config": {"german_gender_ending": "de-e"},
            },
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        icons = {
            result["text"]: result["explanation"].get("icon_image")
            for result in response.json()["results"]
        }

    assert icons["Der Lehrer"] == logo
    assert icons["Er"] == logo
    assert icons["Mannstunden"] != logo


def test_api_missing_data():
    with TestClient(app) as client:
        response = client.post("/v2.4/check")
        assert response.status_code == 422


@pytest.mark.parametrize(
    "detection_case_dir",
    get_dirs("tests/test_language_detection"),
)
def test_language_detection(detection_case_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = detection_case_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = detection_case_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "fails_case_dir",
    get_dirs("tests/test_fails"),
)
def test_fails(fails_case_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = fails_case_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 422

        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = fails_case_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "rephrase_dir",
    get_dirs("tests/test_rephrase"),
)
@pytest.mark.skipif(
    context.settings.llm_model in ("", "bedrock/test.model"),
    reason="Skipping rephrase tests: set LLM_MODEL (and LLM_API_BASE, LLM_API_KEY)"
    " to run them against a real LLM",
)
def test_rephrase(rephrase_dir, snapshot, set_redis):
    """Against the LLM in LLM_MODEL, which pytest.ini otherwise sets to a
    placeholder nothing answers. The snapshots record one model's wording, so
    another model is expected to differ in it."""
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = rephrase_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v1.0/rephrase",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
        assert response.status_code == 200

        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = rephrase_dir
        snapshot.assert_match(output, "output.json")


def test_lemmatize():
    with TestClient(app) as client:
        response = client.get("/lemmatize?lang=en&text=running")
        assert response.status_code == 200
        result = response.json()

        assert result == "run"

        response = client.get("/lemmatize?lang=en&text=I am running up the hills.")
        assert response.status_code == 200
        result = response.json()

        assert result == None

        response = client.get(
            "/lemmatize?lang=en&text=I am running up the hills.&all=true"
        )
        assert response.status_code == 200
        result = response.json()

        assert result == ["I", "be", "run", "up", "the", "hill", "."]


def test_tokenize():
    with TestClient(app) as client:
        response = client.get("/tokenize?lang=en&text=running23 is the best.")
        assert response.status_code == 200
        result = response.json()

        assert result == ["running23", "is", "the", "best", "."]


def test_parse_word_types():
    with TestClient(app) as client:
        url = "/parse-word-types?lang=en&text=over-the-hill&"

        response = client.get(url + "word_types=")
        result = response.json()

        assert result == [
            {"word_type": "", "lower_case": True, "lemmatize": True},
        ]

        url = "/parse-word-types?lang=en&text=running is the best&"
        response = client.get(url)
        assert response.status_code == 422

        response = client.get(url + "word_types=")
        assert response.status_code == 422

        response = client.get(url + "word_types=n")
        assert response.status_code == 422

        response = client.get(url + "word_types=n|~v|n|c")
        assert response.status_code == 422

        response = client.get(url + "word_types=n|~v|n|=conj")
        result = response.json()

        assert result == [
            {"word_type": "n", "lower_case": True, "lemmatize": True},
            {"word_type": "v", "lower_case": True, "lemmatize": False},
            {"word_type": "n", "lower_case": True, "lemmatize": True},
            {"word_type": "conj", "lower_case": False, "lemmatize": False},
        ]


def test_invalid_access_token():
    with TestClient(app) as client:
        input_json = '{"text": "Hello world."}'

        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"authorization": "bearer invalid"},
        )

        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'


def test_config_not_changed(set_redis):
    with TestClient(app) as client:
        input_json = '{"text": "Hello world.", "config_hash": "foobar", "organization_config_hash": "foobaz"}'

        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

        assert response.status_code == 200
        response_content = json.loads(response.content)
        assert "config_changed" not in response_content


def test_config_changed(set_redis):
    with TestClient(app) as client:
        input_json = '{"text": "Hello world.", "config_hash": "foo"}'

        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

        assert response.status_code == 200
        response_content = json.loads(response.content)
        assert response_content["config_changed"] is True


def test_config_organization_changed(set_redis):
    with TestClient(app) as client:
        input_json = '{"text": "Hello world.", "organization_config_hash": "bar"}'

        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

        assert response.status_code == 200
        response_content = json.loads(response.content)
        assert response_content["config_changed"] is True


@pytest.fixture
def set_redis():
    # test-missing-org@gmail.com
    user_object = {
        "id": "test-missing-org",
        "email": "test-missing-org@gmail.com",
        "plan": "none",
        "organization_id": "test-missing-org",
        "name": "Tests Missing Org",
        "config": {},
        "false_positives": [],
        "term_replacements": {},
        "domains": None,
        "config_hash": None,
        "notifications": 0,
    }

    user_object["term_replacements"] = parse_term_replacements(
        user_object["term_replacements"], context
    )
    context.redis.db.set(
        context.redis.get_user_id(user_object["email"]), json.dumps(user_object)
    )

    # 2_2@gmail.com
    user_object = {
        "id": "test-2_2",
        "email": "2_2@gmail.com",
        "plan": "witty_free",
        "organization_id": "test-2_2-org",
        "name": "Tests 2_2",
        "config": {},
        "false_positives": [],
        "term_replacements": {},
        "domains": None,
        "config_hash": None,
        "notifications": 0,
    }

    context.redis.db.set(
        context.redis.get_user_id(user_object["email"]), json.dumps(user_object)
    )

    organization_object = {
        "id": user_object["organization_id"],
        "name": "Team 2_2",
        "plan": "witty_free",
        "trial_ends_at": "2024-04-09 14:52:15",
        "config": {},
        "false_positives": [],
        "term_replacements": {},
        "domains": None,
        "config_hash": None,
    }

    context.redis.set_organization_configs(
        organization_object["id"], json.dumps(organization_object)
    )

    # free@gmail.com
    user_object = {
        "id": "test-free",
        "email": "free@gmail.com",
        "plan": "witty_free",
        "organization_id": "test-free-org",
        "name": "Tests Free",
        "config": {"categories": {}},
        "false_positives": [],
        "term_replacements": {},
        "domains": None,
        "config_hash": None,
        "notifications": 0,
    }

    context.redis.db.set(
        context.redis.get_user_id(user_object["email"]), json.dumps(user_object)
    )

    organization_object = {
        "id": user_object["organization_id"],
        "name": "Free",
        "plan": "witty_free",
        "trial_ends_at": "2024-04-09 14:52:15",
        "config": {"categories": {}},
        "false_positives": [],
        "term_replacements": {},
        "domains": None,
        "config_hash": None,
    }

    context.redis.set_organization_configs(
        organization_object["id"], json.dumps(organization_object)
    )

    # default@gmail.com
    user_object = {
        "id": "test-default",
        "email": "default@gmail.com",
        "plan": "witty_teams",
        "organization_id": "test-default-org",
        "name": "Tests Default",
        "config": {
            "categories": {
                "plain_language_advanced": {"value": False, "status": "force"},
            },
        },
        "false_positives": [],
        "term_replacements": {},
        "domains": None,
        "notifications": 0,
        "config_hash": None,
        "team_analytics": False,
    }

    context.redis.db.set(
        context.redis.get_user_id(user_object["email"]), json.dumps(user_object)
    )

    organization_object = {
        "id": user_object["organization_id"],
        "name": "Default",
        "plan": "witty_teams",
        "config": {"categories": {}},
        "false_positives": [],
        "term_replacements": {},
        "domains": None,
        "config_hash": None,
    }

    context.redis.set_organization_configs(
        organization_object["id"], json.dumps(organization_object)
    )

    # test@gmail.com
    user_object = {
        "id": "test-user",
        "email": "test@gmail.com",
        "plan": "witty_teams",
        "organization_id": "test-org",
        "name": "Tests User",
        "config": {
            "preferred_variants": {
                "value": ["en-GB"],
                "status": "force",
            },
            "german_gender_ending": {
                "value": "In",
                "status": "force",
            },
            "categories": {
                "plain_language_advanced": {"value": False, "status": "force"},
                "emotional_security": {"value": True, "status": "force"},
                "abbreviation": {"value": False, "status": "force"},
                "belief": {"value": True, "status": "force"},
            },
        },
        "false_positives": [
            "Führungskraft",
            "Führungskräfte",
            "Führungskräften",
        ],
        "term_replacements": {
            "foo bar|en": {
                "alternatives": ["ding ding"],
                "word_type": "=",
                "explanation": {
                    "text": "better ding",
                    "icon": None,
                    "url": "https://witty.works/foo bar",
                },
                "proficiency_level": "unconscious_bias",
            },
            "foo bar|de": {
                "alternatives": ["ding ding"],
                "word_type": "=",
                "explanation": {
                    "text": "better ding",
                    "icon": None,
                    "url": None,
                },
                "proficiency_level": "unconscious_bias",
            },
            "welt|de": {
                "alternatives": ["world"],
                "lang": "de",
                "explanation": {
                    "text": "better world",
                    "icon": "🥰",
                    "url": "https://witty.works/welt",
                },
                "proficiency_level": "unconscious_bias",
            },
            "deutsche Natur|de": {
                "alternatives": ["Deutsche Natur"],
                "word_type": "=",
                "explanation": {
                    "text": "capitalization",
                    "icon": None,
                    "url": None,
                },
                "lang": "de",
                "proficiency_level": "unconscious_bias",
            },
            "run": {
                "lang": "en",
                "word_type": "v",
                "alternatives": ["walk"],
                "explanation": {
                    "text": "better not run",
                    "icon": "💡",
                    "url": "https://witty.works/run",
                },
                "proficiency_level": "unconscious_bias",
            },
        },
        "domains": {
            "type": "deny",
            "list": ["foo.com", "bar.de"],
        },
        "config_hash": "foobar",
        "notifications": 5,
        "has_consented_to_mailing": True,
        "team_analytics": True,
    }

    user_object["term_replacements"] = parse_term_replacements(
        user_object["term_replacements"], context
    )
    context.redis.db.set(
        context.redis.get_user_id(user_object["email"]), json.dumps(user_object)
    )

    organization_object = {
        "id": user_object["organization_id"],
        "name": "Witty Works",
        "plan": "witty_teams",
        "config": {
            "store_context": {
                "value": True,
                "status": "force",
            },
            "llm_alternatives": {
                "value": True,
                "status": "force",
            },
            "preferred_variants": {
                "value": ["en-GB"],
                "status": "force",
            },
            "german_gender_ending": {
                "value": "*in",
                "status": "suggestion",
            },
            "gendered_roles_format": {
                "value": "binary_gender",
                "status": "force",
            },
            "categories": {
                "emotional_security": {"value": False, "status": "force"},
                "abbreviation": {"value": True, "status": "force"},
                "orthography": {"value": True, "status": "force"},
                "belief": {"value": False, "status": "force"},
            },
            "force_categories": ["social-motive"],
        },
        "false_positives": [
            "stark",
            "starke",
            "starkes",
            "starker",
        ],
        "term_replacements": {
            "dong|en": {
                "alternatives": ["ding"],
                "explanation": {
                    "text": "better dong",
                    "icon": "🥰",
                    "url": "https://witty.works",
                },
            },
            "dong|de": {
                "alternatives": ["ding"],
                "explanation": {
                    "text": "better dong",
                    "icon": "🥰",
                    "url": "https://witty.works",
                },
            },
            "welt|de": {
                "alternatives": ["globus (welt)"],
                "lang": "de",
                "explanation": {
                    "text": "better globus",
                    "icon": "🥰",
                    "url": "https://witty.works/welt",
                },
            },
        },
        "domains": {
            "type": "allow",
            "list": ["hello.com"],
        },
        "config_hash": "foobaz",
    }

    organization_object["term_replacements"] = parse_term_replacements(
        organization_object["term_replacements"], context
    )
    context.redis.set_organization_configs(
        organization_object["id"], json.dumps(organization_object)
    )


@pytest.mark.parametrize(
    "test_false_positive_dir",
    get_dirs("tests/test_false_positive"),
)
def test_false_positive(test_false_positive_dir, snapshot, set_redis):
    with TestClient(app) as client:
        input_json = test_false_positive_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_false_positive_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_witty_addons_dir",
    get_dirs("tests/test_witty_addons"),
)
def test_witty_addons(test_witty_addons_dir, snapshot, set_redis):
    with TestClient(app) as client:
        input_json = test_witty_addons_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_witty_addons_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_not_logged_in_dir",
    get_dirs("tests/test_not_logged_in"),
)
def test_not_logged_in(test_not_logged_in_dir, snapshot):
    with TestClient(app) as client:
        input_json = test_not_logged_in_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post("/v2.4/check", json=json.loads(input_json))
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_not_logged_in_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_logged_in_missing_org_dir",
    get_dirs("tests/test_logged_in_missing_org"),
)
def test_logged_in_missing_org(test_logged_in_missing_org_dir, snapshot, set_redis):
    with TestClient(app) as client:
        input_json = test_logged_in_missing_org_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test-missing-org@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_logged_in_missing_org_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_term_replacement_dir",
    get_dirs("tests/test_term_replacement"),
)
def test_term_replacement(test_term_replacement_dir, snapshot, set_redis):
    with TestClient(app) as client:
        input_json = test_term_replacement_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_term_replacement_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_auth_2_0_dir",
    get_dirs("tests/test_auth_2_0"),
)
def test_auth_2_0(test_auth_2_0_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # No credential at all; a user with no config is known but not let in.
        response = client.post("/v2.0/auth")
        assert response.status_code == 401

        response = client.post(
            "/v2.0/auth", headers={"X-TESTING-AUTH": "missing@gmail.com"}
        )
        assert response.status_code == 403

        response = client.post(
            "/v2.0/auth", headers={"X-TESTING-AUTH": "2_2@gmail.com"}
        )
        assert response.status_code == 200
        # A stored `trial_ends_at` is ignored rather than reported on: the
        # dashboard still syncs one, and nothing here acts on it.
        assert "organization_trial_ends_at" not in response.json()

        response = client.post(
            "/v2.0/auth", headers={"X-TESTING-AUTH": "test@gmail.com"}
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_auth_2_0_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_auth_2_0_team_analytics_opt_out_dir",
    get_dirs("tests/test_auth_2_0_team_analytics_opt_out"),
)
def test_auth_2_0_team_analytics_opt_out(
    test_auth_2_0_team_analytics_opt_out_dir, snapshot, set_redis
):
    with TestClient(app) as client:
        response = client.post(
            "/v2.0/auth", headers={"X-TESTING-AUTH": "default@gmail.com"}
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_auth_2_0_team_analytics_opt_out_dir
        snapshot.assert_match(output, "output.json")


def test_auth_token_validation():
    with TestClient(app) as client:
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"Authorization": "Bearer " + tokens["third_party_token"]},
        )
        assert response.status_code == 401


def test_api_key_validation(set_redis):
    with TestClient(app) as client:
        # Invalid API key on auth should be forbidden
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"x-key": "invalid"},
        )
        assert response.status_code == 401

        # Create a valid API key mapping via management endpoint
        api_key = "valid-api-key-0123456789-0123456789"
        email = "test@gmail.com"
        resp = client.post("/api_key", json={"api_key": api_key, "email": email})
        assert resp.status_code == 204

        # Valid API key on auth should pass
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"x-key": api_key},
        )
        assert response.status_code == 200

        # Invalid API key for check endpoint: unauthenticated is allowed -> 200
        response = client.post(
            "/v2.4/check",
            json={"text": "Hallo Kunde"},
            headers={"x-key": "invalid"},
        )
        assert response.status_code == 200

        # Valid API key for check endpoint should also return 200
        response = client.post(
            "/v2.4/check",
            json={"text": "Hallo Kunde"},
            headers={"x-key": api_key},
        )
        assert response.status_code == 200

        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"Authorization": "Bearer " + tokens["azureadbc_valid_expired"]},
        )
        assert response.status_code == 401

        response = client.post(
            "/v2.4/check",
            json={"text": "Hallo Kunde"},
            headers={"Authorization": "Bearer " + tokens["office_valid_expired"]},
        )
        assert response.status_code == 401


@pytest.mark.parametrize(
    "test_disable_categories_dir",
    get_dirs("tests/test_disable_categories"),
)
def test_disable_categories(test_disable_categories_dir, snapshot, set_redis):
    with TestClient(app) as client:
        input_json = test_disable_categories_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_disable_categories_dir
        snapshot.assert_match(output, "output.json")


def test_validate_scope(set_redis):
    try:
        claims = get_unverified_token_claims_(tokens["azureadbc_valid_expired"])
        valid = validate_scope_("access_as_user", claims)
    except:
        valid = False

    assert valid is not False

    try:
        claims = get_unverified_token_claims_(tokens["other_valid_expired"])
        valid = validate_scope_("access_as_user", claims)
    except:
        valid = False

    assert valid is False


def test_token(set_redis):
    try:
        token = get_token_("")
    except AuthError as e:
        token = False

    assert token is False

    try:
        token = get_token_("invalid")
    except AuthError as e:
        token = False

    assert token is False

    token = get_token_("bearer invalid")
    assert token == "invalid"

    token = get_token_("bearer " + tokens["azureadbc_valid_expired"])
    assert token == tokens["azureadbc_valid_expired"]


def test_token_claims(set_redis):
    claims = get_unverified_token_claims_(tokens["azureadbc_valid_expired"])

    assert claims is not False


# test overwriting user configuration by organization forced rules
@pytest.mark.asyncio
async def test_fetch_configs_for_request(set_redis):
    request_data = {
        "text": "Wir suchen Ninja Programmierer für unsere Kunden",
        "config": {
            "store_context": False,
            "llm_alternatives": False,
            "primary_language": "de-DE",
            "preferred_languages": "de",
            "preferred_variants": "de-DE",
            "german_gender_ending": "/in",
            "gendered_roles_format": "inclusive_gender",
        },
    }
    test_request = CheckRequestIn(**request_data)
    await fetch_configs_for_request(test_request, "test@gmail.com", context)
    assert hasattr(test_request.config, "store_context")
    assert test_request.config.store_context is True
    assert hasattr(test_request.config, "llm_alternatives")
    assert test_request.config.llm_alternatives is True
    assert test_request.config.preferred_variants == ["en-GB"]
    assert test_request.config.german_gender_ending == "In"
    assert test_request.config.gendered_roles_format == "binary_gender"


# test not overwriting user configuration by organization suggestion/default rules


@pytest.mark.asyncio
async def test_fetch_user_rules_suggestion(set_redis):
    request_data = {
        "text": "Wir suchen Ninja Programmierer für unsere Kunden",
        "config": {
            "primary_language": "de-DE",
            "preferred_languages": "de",
            "preferred_variants": "de-DE",
            "german_gender_ending": "/in",
            "gendered_roles_format": "inclusive_gender",
        },
    }
    test_request = CheckRequestIn(**request_data)
    await fetch_configs_for_request(test_request, "non_existant@gmail.com", context)
    assert test_request.config.store_context is True
    assert test_request.config.llm_alternatives is False
    assert test_request.config.primary_language == "de-DE"
    assert test_request.config.preferred_languages == ["de"]
    assert test_request.config.preferred_variants == ["de-DE"]
    assert test_request.config.german_gender_ending == "/in"
    assert test_request.config.gendered_roles_format == "inclusive_gender"


# test user not set any parameters, but organization did


@pytest.mark.asyncio
async def test_set_organization_rules(set_redis):
    request_data = {
        "text": "Wir suchen Ninja Programmierer für unsere Kunden",
    }
    test_request = CheckRequestIn(**request_data)
    await fetch_configs_for_request(test_request, "test@gmail.com", context)
    assert test_request.config.store_context is True
    assert test_request.config.llm_alternatives is True
    assert test_request.config.preferred_variants == ["en-GB"]
    assert test_request.config.german_gender_ending == "In"
    assert test_request.config.gendered_roles_format == "binary_gender"


# test user and organization didn't set any rules


@pytest.mark.asyncio
async def test_set_default_rules():
    request_data = {
        "text": "Wir suchen Ninja Programmierer für unsere Kunden",
    }
    test_request = CheckRequestIn(**request_data)

    await fetch_configs_for_request(test_request, "non_existant@gmail.com", context)
    assert test_request.config.store_context is True
    assert test_request.config.llm_alternatives is False
    assert test_request.config.primary_language is None
    assert test_request.config.preferred_languages == [
        LangWithAutoType.EN,
        LangWithAutoType.DE,
        LangWithAutoType.FR,
    ]
    assert test_request.config.preferred_variants == [
        LangWithAutoType.enUS,
        LangWithAutoType.deDE,
        LangWithAutoType.frFR,
    ]
    assert test_request.config.german_gender_ending == "*in"
    assert test_request.config.gendered_roles_format == "both"


def assert_rules(response, request_data, key_prefix=""):
    assert response.status_code == 200
    response_content = json.loads(response.content)
    assert (
        response_content[key_prefix + "config"]["gendered_roles_format"]
        == request_data["config"]["gendered_roles_format"]
    )
    assert (
        response_content[key_prefix + "config"]["german_gender_ending"]
        == request_data["config"]["german_gender_ending"]
    )
    assert (
        response_content[key_prefix + "false_positives"]
        == request_data["false_positives"]
    )
    assert (
        response_content[key_prefix + "term_replacements"]
        == request_data["term_replacements"]
    )


# test POST Redis endpoint
def test_store_get_delete_rules():
    user_request_data = {
        "id": "foo:123",
        "email": "foo@bar.com",
        "name": "Test User",
        "config_hash": "foobar",
        "organization_id": "TEST_organization",
        "config": {
            "preferred_variants": {
                "value": ["en-GB"],
                "status": "force",
            },
            "store_context": {
                "value": True,
                "status": "force",
            },
            "llm_alternatives": {
                "value": True,
                "status": "force",
            },
            "gendered_roles_format": {
                "value": "binary_gender",
                "status": "force",
            },
            "german_gender_ending": {
                "value": "In",
                "status": "suggestion",
            },
            "categories": {
                "emotional_security": {"value": True, "status": "force"},
            },
        },
        "false_positives": ["ding", "dong"],
        "term_replacements": {
            "hello|en": {
                "alternatives": ["world"],
                "explanation": {
                    "text": "better hello",
                    "icon": "🥰",
                    "url": "https://witty.works",
                },
                "proficiency_level": "unconscious_bias",
            },
            "hello|de": {
                "alternatives": ["world"],
                "explanation": {
                    "text": "better hello",
                    "icon": "🥰",
                    "url": "https://witty.works",
                },
                "proficiency_level": "unconscious_bias",
            },
            "bim|en": {
                "alternatives": ["bam"],
                "explanation": {
                    "text": "better bim",
                    "icon": "🥰",
                    "url": "https://witty.works",
                },
            },
            "bim|de": {
                "alternatives": ["bam"],
                "explanation": {
                    "text": "better bim",
                    "icon": "🥰",
                    "url": "https://witty.works",
                },
            },
        },
        "domains": {
            "type": "deny",
            "list": ["foo.bar"],
        },
    }

    organization_request_data = {
        "id": "TEST_organization",
        "name": "Witty Works",
        "plan": "witty_teams",
        "config_hash": "foobaz",
        "config": {
            "preferred_variants": {
                "value": ["en-GB"],
                "status": "force",
            },
            "store_context": {
                "value": True,
                "status": "force",
            },
            "llm_alternatives": {
                "value": True,
                "status": "force",
            },
            "gendered_roles_format": {
                "value": "binary_gender",
                "status": "force",
            },
            "german_gender_ending": {
                "value": "In",
                "status": "suggestion",
            },
            "categories": {
                "emotional_security": {"value": True, "status": "force"},
            },
        },
        "false_positives": ["hello", "world", "dong"],
        "term_replacements": {
            "hello|en": {
                "alternatives": ["world"],
                "explanation": {
                    "text": "better world",
                    "icon": "🥰",
                    "url": "https://witty.works/hello",
                },
                "proficiency_level": "unconscious_bias",
            },
            "hello|de": {
                "alternatives": ["world"],
                "explanation": {
                    "text": "better world",
                    "icon": "🥰",
                    "url": "https://witty.works/hello",
                },
                "proficiency_level": "unconscious_bias",
            },
            "foo|en": {
                "alternatives": ["bar"],
                "word_type": "=",
                "explanation": {
                    "text": "better bar",
                    "icon": "🥰",
                    "url": "https://witty.works/foo",
                },
            },
            "foo|de": {
                "alternatives": ["bar"],
                "word_type": "=",
                "explanation": {
                    "text": "better bar",
                    "icon": "🥰",
                    "url": "https://witty.works/foo",
                },
            },
        },
        "domains": {
            "type": "allow",
            "list": [
                "foo.bar",
                "hello.de",
            ],
        },
    }

    with TestClient(app) as client:
        # check user is missing
        response = client.get("/user/configs?email=" + user_request_data["email"])
        assert response.status_code == 404

        # create user rules
        response = client.post("/user/configs", json=user_request_data)
        assert response.status_code == 204

        # update user rules
        user_request_data["config"]["gendered_roles_format"]["value"] = "none"
        response = client.post("/user/configs", json=user_request_data)
        assert response.status_code == 204

        # check user is missing
        response = client.get("/user/configs?email=bar")
        assert response.status_code == 404

        # check user exists but org missing
        response = client.get("/user/configs?email=" + user_request_data["email"])
        assert response.status_code == 404
        assert response.content == b'{"detail":"Organization configs not found"}'

        # check organization is missing
        response = client.get(
            "/organization/configs?organization_id=" + organization_request_data["id"]
        )
        assert response.status_code == 404

        # check organization is created
        response = client.post("/organization/configs", json=organization_request_data)
        assert response.status_code == 204

        response = client.get(
            "/organization/configs?organization_id=" + organization_request_data["id"]
        )
        assert_rules(response, organization_request_data)

        # check user exists
        response = client.get("/user/configs?email=" + user_request_data["email"])
        assert_rules(response, user_request_data)

        # check user is missing can be deleted
        response = client.delete("/user/configs?email=foobar")
        assert response.status_code == 204

        # check user is deleted
        response = client.delete("/user/configs?email=" + user_request_data["email"])
        assert response.status_code == 204

        # check organization is updated
        organization_request_data["config"]["gendered_roles_format"]["value"] = "both"
        response = client.post("/organization/configs", json=organization_request_data)
        assert response.status_code == 204

        response = client.get(
            "/organization/configs?organization_id=" + organization_request_data["id"]
        )
        assert_rules(response, organization_request_data)

        # check user is missing
        response = client.get("/user/configs?email=bar")
        assert response.status_code == 404

        # check user is still missing
        response = client.get("/user/configs?email=" + user_request_data["email"])
        assert response.status_code == 404

        # check user is created
        response = client.post("/user/configs", json=user_request_data)
        assert response.status_code == 204

        # check user exists
        response = client.get("/user/configs?email=" + user_request_data["email"])
        assert_rules(response, user_request_data)
        assert_rules(response, organization_request_data, "organization_")

        # check organization missing can be deleted
        response = client.delete("/organization/configs?organization_id=foobar")
        assert response.status_code == 204

        # check organization deleted
        response = client.delete(
            "/organization/configs?organization_id=TEST_organization"
        )
        assert response.status_code == 204

        # check deleted organization reverts to user rules
        response = client.get("/user/configs?email=" + user_request_data["email"])
        assert response.content == b'{"detail":"Organization configs not found"}'


def test_user_config_sync_inklusivum(snapshot):
    """The dashboard sync path for the Inklusivum ending.

    The gender-ending fixtures pass the config inline with each check; the
    dashboard instead stores it via POST /user/configs. This covers that
    round-trip: a dashboard-shaped payload with german_gender_ending "de-e"
    is stored, and a subsequent check without any inline config must come
    back Inklusivum-formatted (Jedey Expertere, ensen - not Expert*in).
    """
    user_request_data = {
        "id": "test-config-sync-inklusivum",
        "email": "config-sync-inklusivum@gmail.com",
        "name": "Tests Config Sync Inklusivum",
        "organization_id": None,
        "config": {
            "german_gender_ending": {"value": "de-e", "status": "force"},
            "gendered_roles_format": {"value": "inclusive_gender", "status": "force"},
            "preferred_variants": {"value": ["de-DE", "en-US"], "status": "suggestion"},
            "french_gender_separator": {"value": "·", "status": "suggestion"},
            "show_inspiration_alternatives": {"value": True, "status": "suggestion"},
            "categories": {},
        },
        "false_positives": [],
        "domains": {"list": [], "type": "deny"},
        "notifications": 5,
        "config_hash": "test-config-sync-inklusivum-hash",
        "sync_date": "2026-08-07 12:00:00",
    }

    with TestClient(app) as client:
        response = client.post("/user/configs", json=user_request_data)
        assert response.status_code == 204

        response = client.post(
            "/v2.4/check",
            json={
                "text": "Jeder Experte weiß das. Die Lehrerin gibt dem Schüler"
                " den Stift. Wir suchen einen Mitarbeiter und seinen Kollegen."
            },
            headers={"X-TESTING-AUTH": user_request_data["email"]},
        )
        assert response.status_code == 200

        # The stored ending formats the suggestions; nothing may fall back to
        # a separator ending like Expert*in.
        body = response.json()
        texts = [
            alternative["text"]
            for result in body["results"]
            for alternative in result["alternatives"]
        ]
        assert not any("*" in text for text in texts)

        # Gendered findings carry the Inklusivum logo from
        # config_options.json; findings from other categories keep theirs.
        logo = "https://www.witty.works/assets/media/vgd-icon-bunt.svg"
        by_subcategory = {result["subcategory"]: result for result in body["results"]}
        assert by_subcategory["titles"]["explanation"]["icon_image"] == logo
        assert by_subcategory["function"]["explanation"]["icon_image"] == logo
        assert (
            by_subcategory["anglicism_advanced"]["explanation"].get("icon_image")
            != logo
        )

        # output must be string
        output = json.dumps(body, sort_keys=True, indent=4, ensure_ascii=False)
        # Snapshot the return value.
        snapshot.snapshot_dir = "tests/test_user_config_sync/test_inklusivum"
        snapshot.assert_match(output, "output.json")


MINTED_KEY = "minted-key-0123456789-0123456789-x"


def test_api_key_create_and_delete(set_redis):
    """POST and DELETE /api_key take the key in the body, never the URL: a
    query string ends up in access logs."""
    with TestClient(app) as client:
        resp = client.post(
            "/api_key", json={"api_key": MINTED_KEY, "email": "test@gmail.com"}
        )
        assert resp.status_code == 204
        assert context.redis.get_api_key_email(MINTED_KEY) == "test@gmail.com"

        # The same mapping again changes nothing.
        resp = client.post(
            "/api_key", json={"api_key": MINTED_KEY, "email": "test@gmail.com"}
        )
        assert resp.status_code == 204

        resp = client.request("DELETE", "/api_key", json={"api_key": MINTED_KEY})
        assert resp.status_code == 204
        assert context.redis.get_api_key_email(MINTED_KEY) is None

        resp = client.request("DELETE", "/api_key", json={"api_key": MINTED_KEY})
        assert resp.status_code == 404


def test_api_key_cannot_take_over_another_emails_key(set_redis):
    with TestClient(app) as client:
        context.redis.set_api_key(MINTED_KEY, "owner@example.org")
        resp = client.post(
            "/api_key", json={"api_key": MINTED_KEY, "email": "thief@example.org"}
        )

        assert resp.status_code == 409
        assert MINTED_KEY not in resp.text
        assert context.redis.get_api_key_email(MINTED_KEY) == "owner@example.org"
        context.redis.delete_api_key(MINTED_KEY)


@pytest.mark.parametrize(
    "body",
    [
        {"api_key": "short-key-0123", "email": "a@b.example"},
        {"api_key": MINTED_KEY, "email": "not-an-email"},
        {"api_key": MINTED_KEY},
    ],
)
def test_api_key_refuses_a_bad_request_without_echoing_the_key(body, set_redis):
    with TestClient(app) as client:
        resp = client.post("/api_key", json=body)

        assert resp.status_code == 422
        assert body["api_key"] not in resp.text
        assert context.redis.get_api_key_email(body["api_key"]) is None


def test_api_key_is_not_taken_from_the_url(set_redis):
    with TestClient(app) as client:
        resp = client.post(
            "/api_key", params={"api_key": MINTED_KEY, "email": "a@b.example"}
        )
        assert resp.status_code == 422
        assert context.redis.get_api_key_email(MINTED_KEY) is None

        # No lookup by key either: it would need the key in the URL.
        assert client.get("/api_key", params={"api_key": MINTED_KEY}).status_code == 405


def test_rule_debug():
    with TestClient(app) as client:
        request_data = {
            "text": "She has special needs",
            "lang": "en",
            "lemma": "have special need",
            "subcategories": ["corporate_rules"],
            "word_types": [
                {"word_type": "v", "lower_case": True, "lemmatize": True},
                {"word_type": "a", "lower_case": True, "lemmatize": True},
                {"word_type": "n", "lower_case": True, "lemmatize": True},
            ],
            "alternatives": [
                {
                    "lemma": "foo",
                    "words": ("foo",),
                },
                {
                    "lemma": "bar",
                    "words": ("bar",),
                },
                {
                    "lemma": "ding",
                    "words": ("ding",),
                    "label": "dong",
                },
            ],
        }
        response = client.post("/debug/rule", json=request_data)
        assert response.status_code == 200
        response_content = json.loads(response.content)

        expected = [
            {
                "text": "has special needs",
                "text_id": "test",
                "context": "She has special needs",
                "category": "corporate_rules",
                "subcategory": "corporate_rules",
                "start": 4,
                "end": 21,
                "alternatives": [
                    {"text": "foo"},
                    {"text": "bar"},
                    {"text": "ding", "context": "dong"},
                ],
                "label": "Dictionary",
                "explanation": {
                    "text": "",
                    "long_text": "",
                    "icon": "❗",
                },
                "gravity": 0.9,
            }
        ]

        assert response_content == expected


def test_rule_patterns():
    with TestClient(app) as client:
        request_data = {
            "text": "Du arbeitest sehr sehr langsam",
            "lang": "de",
            "lemma": "langsam",
            "pattern": "v|a*|l",
            "label": "bar",
            "subcategories": ["corporate_rules"],
            "word_types": [
                {"word_type": "a", "lower_case": True, "lemmatize": True},
            ],
            "alternatives": [
                {
                    "lemma": "foo",
                    "words": ("foo",),
                }
            ],
        }
        response = client.post("/debug/rule", json=request_data)
        assert response.status_code == 200
        response_content = json.loads(response.content)

        expected = [
            {
                "text": "langsam",
                "text_id": "test",
                "context": "Du arbeitest sehr sehr langsam",
                "category": "corporate_rules",
                "subcategory": "corporate_rules",
                "start": 23,
                "end": 30,
                "alternatives": [{"text": "foo", "sentence_fit": "fits"}],
                "label": "Wörterbuch",
                "explanation": {
                    "text": "",
                    "long_text": "",
                    "icon": "❗",
                    "context": "bar",
                },
                "gravity": 0.9,
            }
        ]

        assert response_content == expected

        request_data = {
            "text": "Wir suchen super schnelle Entwickler unter 30",
            "lang": "de",
            "lemma": "unter",
            "pattern": "a*|n|l|card",
            "is_pattern_match": 1,
            "label": "bar",
            "subcategories": ["corporate_rules"],
            "word_types": [
                {"word_type": "", "lower_case": True, "lemmatize": True},
            ],
            "alternatives": [],
        }
        response = client.post("/debug/rule", json=request_data)
        assert response.status_code == 200
        response_content = json.loads(response.content)

        expected = [
            {
                "text": "super schnelle Entwickler unter 30",
                "text_id": "test",
                "context": "Wir suchen super schnelle Entwickler unter <NUMBER>",
                "category": "corporate_rules",
                "subcategory": "corporate_rules",
                "start": 11,
                "end": 45,
                "alternatives": [],
                "label": "Wörterbuch",
                "explanation": {
                    "text": "",
                    "long_text": "",
                    "icon": "❗",
                    "context": "bar",
                },
                "gravity": 0.9,
            }
        ]

        assert response_content == expected


def test_rule_debug_gendered_declension_fallback():
    # Gendered pairs whose declensions the nouns DB does not carry are
    # synthesized for the regular patterns (app.nouns.synthesize_gendered_pair)
    # instead of bailing with "Declension ... missing" and no alternatives.
    with TestClient(app) as client:
        # Weak masculine n-declension: masculine oblique forms end in -n.
        request_data = {
            "text": "Der Guatemalteke kam am Morgen.",
            "lang": "de",
            "lemma": "Guatemalteke",
            "subcategories": ["titles"],
            "word_types": [
                {"word_type": "n", "lower_case": False, "lemmatize": True},
            ],
            "alternatives": [
                {
                    "lemma": "Guatemalteke~Guatemaltekin",
                    "is_gendered_noun": True,
                    "word_types": [
                        {"word_type": "n", "lower_case": False, "lemmatize": True},
                    ],
                },
            ],
        }
        response = client.post("/debug/rule", json=request_data)
        assert response.status_code == 200
        response_content = json.loads(response.content)

        assert len(response_content) == 1
        finding = response_content[0]
        assert finding["text"] == "Guatemalteke"
        assert finding["subcategory"] == "titles"
        # "Der" stays outside the finding, so both need the sentence rewritten.
        assert finding["alternatives"] == [
            {
                "text": "Guatemaltek*in",
                "male_form": "Guatemalteken",
                "female_form": "Guatemaltekin",
                "gender_role": "inclusive_gender",
                "sentence_fit": "rewrite",
            },
            {
                "text": "Guatemaltekin/Guatemalteken",
                "male_form": "Guatemalteken",
                "female_form": "Guatemaltekin",
                "gender_role": "binary_gender",
                "sentence_fit": "rewrite",
            },
        ]

        # -er class: masculine plural equals the base form.
        request_data = {
            "text": "Die Temposünder werden verwarnt.",
            "lang": "de",
            "lemma": "Temposünder",
            "subcategories": ["titles"],
            "word_types": [
                {"word_type": "n", "lower_case": False, "lemmatize": True},
            ],
            "alternatives": [
                {
                    "lemma": "Temposünder~Temposünderin",
                    "is_gendered_noun": True,
                    "word_types": [
                        {"word_type": "n", "lower_case": False, "lemmatize": True},
                    ],
                },
            ],
        }
        response = client.post("/debug/rule", json=request_data)
        assert response.status_code == 200
        response_content = json.loads(response.content)

        assert len(response_content) == 1
        finding = response_content[0]
        assert finding["text"] == "Temposünder"
        # Plural, so "Die" and "werden" fit whatever the gender.
        assert finding["alternatives"] == [
            {
                "text": "Temposünder*innen",
                "male_form": "Temposünder",
                "female_form": "Temposünderinnen",
                "gender_role": "inclusive_gender",
                "sentence_fit": "fits",
            },
            {
                "text": "Temposünderinnen und Temposünder",
                "male_form": "Temposünder",
                "female_form": "Temposünderinnen",
                "gender_role": "binary_gender",
                "sentence_fit": "fits",
            },
        ]


def test_rule_debug_gendered_declension_fallback_keeps_the_prefix_lowercase():
    """A suffix rule on a compound is where synthesis meets a prefix.

    The synthesized forms stay unprefixed so that add_german_prefix can join
    them, because that is what lowercases the second half. Prefixing them
    where they are built produced "CyberHacktivist", and the later call could
    not undo it: it skips a word that already starts with the prefix.
    """
    with TestClient(app) as client:
        request_data = {
            "text": "Der Cyberhacktivist kam.",
            "lang": "de",
            "lemma": "Hacktivist",
            "type": "suffix",
            "subcategories": ["titles"],
            "word_types": [
                {"word_type": "n", "lower_case": False, "lemmatize": True},
            ],
            "alternatives": [
                {
                    "lemma": "Hacktivist~Hacktivistin",
                    "is_gendered_noun": True,
                    "word_types": [
                        {"word_type": "n", "lower_case": False, "lemmatize": True},
                    ],
                },
            ],
        }
        response = client.post("/debug/rule", json=request_data)
        assert response.status_code == 200
        response_content = json.loads(response.content)

        assert len(response_content) == 1
        texts = [alt["text"] for alt in response_content[0]["alternatives"]]
        assert texts == [
            "Die*der Cyberhacktivist*in",
            "Die/der Cyberhacktivistin/Cyberhacktivist",
        ]
        assert not any("CyberH" in text for text in texts)


@pytest.mark.parametrize(
    "spacy_analysis_dir",
    get_dirs("tests/test_spacy_analysis"),
)
def test_spacy_analysis(spacy_analysis_dir, snapshot):
    """Token-level snapshot of the spaCy analysis (docs/spacy-review.md, Phase 0).

    Captures word_type, lemma, is_singular plus the raw tag/pos/morph/dep per
    token, so changes to models or the analysis pipeline show up as reviewable
    token diffs instead of only opaque end-to-end rule changes.
    """
    with TestClient(app) as client:
        input_json = json.loads(spacy_analysis_dir.joinpath("input.json").read_text())
        response = client.get("/debug/spacy", params=input_json)
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = spacy_analysis_dir
        snapshot.assert_match(output, "output.json")


def test_spacy():
    with TestClient(app) as client:
        request_data = {
            "text": "👩🏻‍🚒 Das ist sehr ehrgeizig Herr Müller in London 😃",
            "lang": "de",
        }

        response = client.get("/debug/spacy", params=request_data)
        assert response.status_code == 200
        response_content = json.loads(response.content)

        expected = [
            {"auto-detected word type": "emoji|~pron|~|adv|a|n||||emoji"},
            {
                "text": "👩🏻‍🚒",
                "lemma": "👩🏻‍🚒",
                "word_type": "emoji",
                "is_singular": True,
                "ner": "",
            },
            {
                "text": "Das",
                "lemma": "der",
                "word_type": "pron",
                "is_singular": True,
                "ner": "",
            },
            {
                "text": "ist",
                "lemma": "sein",
                "word_type": "",
                "is_singular": True,
                "ner": "",
            },
            {
                "text": "sehr",
                "lemma": "sehr",
                "word_type": "adv",
                "is_singular": None,
                "ner": "",
            },
            {
                "text": "ehrgeizig",
                "lemma": "ehrgeizig",
                "word_type": "a",
                "is_singular": None,
                "ner": "",
            },
            {
                "text": "Herr",
                "lemma": "Herr",
                "word_type": "n",
                "is_singular": True,
                "ner": "PER",
            },
            {
                "text": "Müller",
                "lemma": "Müller",
                "word_type": "",
                "is_singular": True,
                "ner": "PER",
            },
            {
                "text": "in",
                "lemma": "in",
                "word_type": "",
                "is_singular": None,
                "ner": "",
            },
            {
                "text": "London",
                "lemma": "London",
                "word_type": "",
                "is_singular": True,
                "ner": "LOC",
            },
            {
                "text": "😃",
                "lemma": "😃",
                "word_type": "emoji",
                "is_singular": False,
                "ner": "",
            },
        ]

        assert response_content == expected

        request_data["detailed"] = True

        response = client.get("/debug/spacy", params=request_data)
        assert response.status_code == 200
        response_content = json.loads(response.content)

        expected = [
            {"auto-detected word type": "emoji|~pron|~|adv|a|n||||emoji"},
            {
                "noun chunks": [
                    {"text": "👩🏻‍🚒", "start": 0, "end": 1},
                    {"text": "Das", "start": 1, "end": 2},
                    {"text": "Herr Müller", "start": 5, "end": 7},
                    {"text": "London", "start": 8, "end": 9},
                    {"text": "😃", "start": 9, "end": 10},
                ]
            },
            {
                "text": "👩🏻‍🚒",
                "lemma": "👩🏻‍🚒",
                "word_type": "emoji",
                "is_singular": True,
                "ner": "",
                "start": 0,
                "whitespace": " ",
                "emoji_desc": "woman firefighter light skin tone",
                "is_emoji": True,
                "morph": {"Case": "Nom", "Gender": "Fem", "Number": "Sing"},
                "tag": "NE",
                "pos": "PROPN",
                "dep": "ROOT",
                "head": "👩🏻‍🚒",
                "dependent": None,
                "children": [],
            },
            {
                "text": "Das",
                "lemma": "der",
                "word_type": "pron",
                "is_singular": True,
                "ner": "",
                "start": 5,
                "whitespace": " ",
                "emoji_desc": None,
                "is_emoji": False,
                "morph": {
                    "Case": "Nom",
                    "Gender": "Neut",
                    "Number": "Sing",
                    "PronType": "Dem",
                },
                "tag": "PDS",
                "pos": "PRON",
                "dep": "sb",
                "head": "ist",
                "dependent": None,
                "children": [
                    {"dep": "sb", "token": "Das", "ner": ""},
                    {"dep": "pd", "token": "ehrgeizig", "ner": ""},
                    {"dep": "pd", "token": "Herr", "ner": "PER"},
                    {"dep": "mo", "token": "in", "ner": ""},
                    {"dep": "pd", "token": "😃", "ner": ""},
                ],
            },
            {
                "text": "ist",
                "lemma": "sein",
                "word_type": "",
                "is_singular": True,
                "ner": "",
                "start": 9,
                "whitespace": " ",
                "emoji_desc": None,
                "is_emoji": False,
                "morph": {
                    "Mood": "Ind",
                    "Number": "Sing",
                    "Person": "3",
                    "Tense": "Pres",
                    "VerbForm": "Fin",
                },
                "tag": "VAFIN",
                "pos": "AUX",
                "dep": "ROOT",
                "head": "ist",
                "dependent": None,
                "children": [],
            },
            {
                "text": "sehr",
                "lemma": "sehr",
                "word_type": "adv",
                "is_singular": None,
                "ner": "",
                "start": 13,
                "whitespace": " ",
                "emoji_desc": None,
                "is_emoji": False,
                "morph": {},
                "tag": "ADV",
                "pos": "ADV",
                "dep": "mo",
                "head": "ehrgeizig",
                "dependent": None,
                "children": [
                    {"dep": "mo", "token": "sehr", "ner": ""},
                    {"dep": "sb", "token": "Das", "ner": ""},
                    {"dep": "pd", "token": "ehrgeizig", "ner": ""},
                    {"dep": "pd", "token": "Herr", "ner": "PER"},
                    {"dep": "mo", "token": "in", "ner": ""},
                    {"dep": "pd", "token": "😃", "ner": ""},
                ],
            },
            {
                "text": "ehrgeizig",
                "lemma": "ehrgeizig",
                "word_type": "a",
                "is_singular": None,
                "ner": "",
                "start": 18,
                "whitespace": " ",
                "emoji_desc": None,
                "is_emoji": False,
                "morph": {"Degree": "Pos"},
                "tag": "ADJD",
                "pos": "ADV",
                "dep": "pd",
                "head": "ist",
                "dependent": None,
                "children": [
                    {"dep": "sb", "token": "Das", "ner": ""},
                    {"dep": "pd", "token": "ehrgeizig", "ner": ""},
                    {"dep": "pd", "token": "Herr", "ner": "PER"},
                    {"dep": "mo", "token": "in", "ner": ""},
                    {"dep": "pd", "token": "😃", "ner": ""},
                ],
            },
            {
                "text": "Herr",
                "lemma": "Herr",
                "word_type": "n",
                "is_singular": True,
                "ner": "PER",
                "start": 28,
                "whitespace": " ",
                "emoji_desc": None,
                "is_emoji": False,
                "morph": {"Case": "Nom", "Gender": "Masc", "Number": "Sing"},
                "tag": "NN",
                "pos": "NOUN",
                "dep": "pd",
                "head": "ist",
                "dependent": None,
                "children": [
                    {"dep": "sb", "token": "Das", "ner": ""},
                    {"dep": "pd", "token": "ehrgeizig", "ner": ""},
                    {"dep": "pd", "token": "Herr", "ner": "PER"},
                    {"dep": "mo", "token": "in", "ner": ""},
                    {"dep": "pd", "token": "😃", "ner": ""},
                ],
            },
            {
                "text": "Müller",
                "lemma": "Müller",
                "word_type": "",
                "is_singular": True,
                "ner": "PER",
                "start": 33,
                "whitespace": " ",
                "emoji_desc": None,
                "is_emoji": False,
                "morph": {"Case": "Nom", "Gender": "Masc", "Number": "Sing"},
                "tag": "NE",
                "pos": "PROPN",
                "dep": "nk",
                "head": "Herr",
                "dependent": None,
                "children": [
                    {"dep": "nk", "token": "Müller", "ner": "PER"},
                    {"dep": "sb", "token": "Das", "ner": ""},
                    {"dep": "pd", "token": "ehrgeizig", "ner": ""},
                    {"dep": "pd", "token": "Herr", "ner": "PER"},
                    {"dep": "mo", "token": "in", "ner": ""},
                    {"dep": "pd", "token": "😃", "ner": ""},
                ],
            },
            {
                "text": "in",
                "lemma": "in",
                "word_type": "",
                "is_singular": None,
                "ner": "",
                "start": 40,
                "whitespace": " ",
                "emoji_desc": None,
                "is_emoji": False,
                "morph": {},
                "tag": "APPR",
                "pos": "ADP",
                "dep": "mo",
                "head": "ist",
                "dependent": None,
                "children": [
                    {"dep": "sb", "token": "Das", "ner": ""},
                    {"dep": "pd", "token": "ehrgeizig", "ner": ""},
                    {"dep": "pd", "token": "Herr", "ner": "PER"},
                    {"dep": "mo", "token": "in", "ner": ""},
                    {"dep": "pd", "token": "😃", "ner": ""},
                ],
            },
            {
                "text": "London",
                "lemma": "London",
                "word_type": "",
                "is_singular": True,
                "ner": "LOC",
                "start": 43,
                "whitespace": " ",
                "emoji_desc": None,
                "is_emoji": False,
                "morph": {"Case": "Dat", "Gender": "Neut", "Number": "Sing"},
                "tag": "NE",
                "pos": "PROPN",
                "dep": "nk",
                "head": "in",
                "dependent": None,
                "children": [
                    {"dep": "nk", "token": "London", "ner": "LOC"},
                    {"dep": "sb", "token": "Das", "ner": ""},
                    {"dep": "pd", "token": "ehrgeizig", "ner": ""},
                    {"dep": "pd", "token": "Herr", "ner": "PER"},
                    {"dep": "mo", "token": "in", "ner": ""},
                    {"dep": "pd", "token": "😃", "ner": ""},
                ],
            },
            {
                "text": "😃",
                "lemma": "😃",
                "word_type": "emoji",
                "is_singular": False,
                "ner": "",
                "start": 50,
                "whitespace": "",
                "emoji_desc": "grinning face with big eyes",
                "is_emoji": True,
                "morph": {"Case": "Acc", "Gender": "Neut", "Number": "Plur"},
                "tag": "NN",
                "pos": "NOUN",
                "dep": "pd",
                "head": "ist",
                "dependent": None,
                "children": [
                    {"dep": "sb", "token": "Das", "ner": ""},
                    {"dep": "pd", "token": "ehrgeizig", "ner": ""},
                    {"dep": "pd", "token": "Herr", "ner": "PER"},
                    {"dep": "mo", "token": "in", "ner": ""},
                    {"dep": "pd", "token": "😃", "ner": ""},
                ],
            },
        ]

        assert response_content == expected


@pytest.mark.parametrize(
    "lemma_case_dir",
    get_dirs("tests/test_lemmatizers"),
)
def test_lemmatizer(lemma_case_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = lemma_case_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = lemma_case_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "grammatical_alternatives_case_dir",
    get_dirs("tests/test_grammatically_correct_alternatives"),
)
def test_grammatically_correct_alternatives(
    grammatical_alternatives_case_dir, snapshot, set_redis
):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = grammatical_alternatives_case_dir.joinpath(
            "input.json"
        ).read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = grammatical_alternatives_case_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "abbr_case_dir",
    get_dirs("tests/test_abbreviation"),
)
def test_abbreviation(abbr_case_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = abbr_case_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = abbr_case_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_sing_or_plur_dir",
    get_dirs("tests/test_sing_or_plur"),
)
def test_sing_or_plur(test_sing_or_plur_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = test_sing_or_plur_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_sing_or_plur_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "test_not_for_people_dir",
    get_dirs("tests/test_not_for_people"),
)
def test_not_for_people(test_not_for_people_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = test_not_for_people_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = test_not_for_people_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "uberlegen_word_type_dir",
    get_dirs("tests/test_uberlegen_word_type"),
)
def test_uberlegen_word_type(uberlegen_word_type_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = uberlegen_word_type_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = uberlegen_word_type_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "english_false_pos_pattern_case_dir",
    get_dirs("tests/test_english_false_positives_pattern"),
)
def test_english_false_positive_pattern(
    english_false_pos_pattern_case_dir, snapshot, set_redis
):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = english_false_pos_pattern_case_dir.joinpath(
            "input.json"
        ).read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = english_false_pos_pattern_case_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "english_upper_case_multiterms_dir",
    get_dirs("tests/test_english_upper_case_multiterms"),
)
def test_english_upper_case_multiterms(
    english_upper_case_multiterms_dir, snapshot, set_redis
):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = english_upper_case_multiterms_dir.joinpath(
            "input.json"
        ).read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = english_upper_case_multiterms_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "context_checker_dir",
    get_dirs("tests/test_context_checker"),
)
@pytest.mark.skipif(
    not context.settings.context_checker_local,
    reason="Skipping context checker tests: local models are not enabled",
)
def test_context_checker(context_checker_dir, snapshot, set_redis):
    """
    Test that context checker correctly identifies false positives vs genuine matches.

    The context checker uses SetFit models (or remote API) to analyze whether
    flagged words are used in problematic contexts or are false positives.

    Examples:
    - "fossil fuel industry" - false positive (scientific/technical context)
    - "you are such a fossil" - genuine match (ageist insult)
    - "Die Firma ist unabhängig" - false positive (company independence)
    - "Sie ist sehr unabhängig" - genuine match (gender stereotype)
    """
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = context_checker_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "default@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = context_checker_dir
        snapshot.assert_match(output, "output.json")


@pytest.mark.parametrize(
    "plain_language_dir",
    get_dirs("tests/test_plain_language"),
)
def test_plain_language(plain_language_dir, snapshot, set_redis):
    with TestClient(app) as client:
        # Read input files from the case directory.
        input_json = plain_language_dir.joinpath("input.json").read_text()
        # Call the tested endpoint.
        response = client.post(
            "/v2.4/check",
            json=json.loads(input_json),
            headers={"X-TESTING-AUTH": "free@gmail.com"},
        )
        assert response.status_code == 200
        # output must be string
        output = json.dumps(
            response.json(), sort_keys=True, indent=4, ensure_ascii=False
        )
        # Snapshot the return value.
        snapshot.snapshot_dir = plain_language_dir
        snapshot.assert_match(output, "output.json")


@pytest.fixture
def dashboard_sso(request):
    """Register a dashboard issuer and pre-seed its verification key.

    The RSA PEM is written straight into the cache `get_rsa_key` reads, so the
    test never reaches out for the JWKS document — the fetch path itself is
    shared with the Microsoft issuers and covered by their tests.
    """
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = private_key.public_key().public_numbers()

    def to_base64_url(value: int) -> str:
        raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    kid = "test-dashboard-kid"
    jwks_url = "https://dashboard.example.com/.well-known/jwks.json"
    context.redis.db.set(
        rsa_key_name(jwks_url, kid),
        convert_to_pem(to_base64_url(numbers.n), to_base64_url(numbers.e)),
    )

    previous = context.settings.sso_configs.get("dashboard")
    context.settings.sso_configs["dashboard"] = {
        "client_id": "1",
        "jwks_url": jwks_url,
        "issuer": "https://dashboard.example.com",
        "expected_scope": None,
    }

    def issue(**overrides) -> str:
        now = int(time.time())
        claims = {
            "aud": "1",
            "jti": "1234",
            "iat": now,
            "nbf": now,
            "exp": now + 3600,
            "sub": "1",
            "scopes": [],
            "email": "test@gmail.com",
            "email_verified": True,
            "preferred_username": "test@gmail.com",
            "iss": "https://dashboard.example.com",
        }
        claims.update(overrides)
        # None leaves a claim out.
        claims = {name: value for name, value in claims.items() if value is not None}

        return jwt.encode(
            claims,
            private_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode(),
            algorithm="RS256",
            headers={"kid": kid},
        )

    yield issue

    context.redis.db.delete(rsa_key_name(jwks_url, kid))
    if previous is None:
        del context.settings.sso_configs["dashboard"]
    else:  # pragma: no cover
        context.settings.sso_configs["dashboard"] = previous


def test_dashboard_token(dashboard_sso, set_redis):
    """A Passport access token maps to the user it names."""
    with TestClient(app) as client:
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"Authorization": "Bearer " + dashboard_sso()},
        )
        assert response.status_code == 200
        assert response.json()["id"] == "test-user"


@pytest.fixture
def two_dashboard_clients(dashboard_sso, monkeypatch):
    """The dashboard configs as Settings builds them for DASHBOARD_CLIENT_ID
    "1, 2", against the fixture's keys."""
    monkeypatch.setenv("DASHBOARD_CLIENT_ID", "1, 2")
    monkeypatch.setenv("DASHBOARD_URL", "https://dashboard.example.com")
    monkeypatch.setenv("DASHBOARD_ISSUER", "https://dashboard.example.com")
    built = Settings.factory().sso_configs
    configs = {
        name: config for name, config in built.items() if name.startswith("dashboard")
    }
    monkeypatch.setattr(
        context.settings,
        "sso_configs",
        {**context.settings.sso_configs, **configs},
    )
    return dashboard_sso


def test_a_token_of_the_second_dashboard_client_is_accepted(
    two_dashboard_clients, set_redis
):
    with TestClient(app) as client:
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"Authorization": "Bearer " + two_dashboard_clients(aud="2")},
        )
    assert response.status_code == 200
    assert response.json()["id"] == "test-user"


def test_a_token_of_an_unlisted_client_is_refused(two_dashboard_clients, set_redis):
    with TestClient(app) as client:
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"Authorization": "Bearer " + two_dashboard_clients(aud="3")},
        )
    assert response.status_code == 401


def test_dashboard_token_rejections(dashboard_sso, set_redis):
    """Expired, wrong-audience and unsigned variants are all refused."""
    with TestClient(app) as client:
        expired = dashboard_sso(iat=1, nbf=1, exp=2)
        response = client.post(
            "/v2.0/auth", json={}, headers={"Authorization": "Bearer " + expired}
        )
        assert response.status_code == 401
        assert response.json()["detail"] == "Token error: The token has expired"
        assert response.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'

        # A different client id belongs to no configured issuer at all.
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"Authorization": "Bearer " + dashboard_sso(aud="2")},
        )
        assert response.status_code == 401
        assert (
            response.json()["detail"]
            == "Token provided did not map to a valid client ID"
        )

        # Same claims, signed with a key the issuer does not publish.
        tampered = jwt.encode(
            get_unverified_token_claims_(dashboard_sso()),
            "secret",
            algorithm="HS256",
            headers={"kid": "test-dashboard-kid"},
        )
        response = client.post(
            "/v2.0/auth", json={}, headers={"Authorization": "Bearer " + tampered}
        )
        assert response.status_code == 401


def test_dashboard_token_issuer_enforced(dashboard_sso, set_redis):
    """Every dashboard token must name the dashboard as its issuer."""
    with TestClient(app) as client:
        for iss in (None, "https://other.example.com"):
            response = client.post(
                "/v2.0/auth",
                json={},
                headers={"Authorization": "Bearer " + dashboard_sso(iss=iss)},
            )
            assert response.status_code == 401


@pytest.mark.parametrize("email_verified", [None, False, "true", 1])
def test_dashboard_token_needs_a_verified_email(
    dashboard_sso, set_redis, email_verified
):
    """The email names the user, so only one its owner confirmed counts."""
    with TestClient(app) as client:
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={
                "Authorization": "Bearer "
                + dashboard_sso(email_verified=email_verified)
            },
        )

    assert response.status_code == 403
    assert response.json()["detail"] == "Token error: The email is not verified"


@pytest.fixture
def standalone_settings():
    """Run the API the way a deployment without a dashboard would."""
    previous = (
        context.settings.default_user_config_enabled,
        context.settings.client_config_enabled,
    )
    context.settings.default_user_config_enabled = True
    context.settings.client_config_enabled = True

    yield context.settings

    (
        context.settings.default_user_config_enabled,
        context.settings.client_config_enabled,
    ) = previous


def test_auth_without_dashboard_config(standalone_settings):
    """An API key for an unsynced user still resolves to a usable config."""
    api_key = "standalone-api-key"
    email = "nobody-synced-me@example.com"

    with TestClient(app) as client:
        context.redis.set_api_key(api_key, email)

        response = client.post("/v2.0/auth", json={}, headers={"x-key": api_key})
        assert response.status_code == 200

        config = response.json()
        # No organisation exists to belong to, and nulls are stripped from the
        # response, so the key is absent rather than null.
        assert "organization_id" not in config
        assert config["config_hash"]

        # Stable across calls, so a client can tell a stale copy from a fresh one.
        again = client.post("/v2.0/auth", json={}, headers={"x-key": api_key})
        assert again.json()["config_hash"] == config["config_hash"]

        # And the check endpoint works for the same key.
        response = client.post(
            "/v2.4/check",
            json={"text": "Wir suchen einen Ninja Programmierer."},
            headers={"x-key": api_key},
        )
        assert response.status_code == 200
        assert len(response.json()["results"])

        context.redis.delete_api_key(api_key)


@pytest.mark.asyncio
async def test_default_user_config_flags(standalone_settings):
    """The configured defaults take effect whether or not clients may set them."""
    email = "nobody-synced-me@example.com"
    standalone_settings.default_user_llm_alternatives = True

    try:
        # Clients may set the flags, so the default is only a starting point.
        request_in = CheckRequestIn(text="Hello world.")
        await fetch_configs_for_request(request_in, email, context)
        assert request_in.config.llm_alternatives is True

        request_in = CheckRequestIn(
            text="Hello world.", config={"llm_alternatives": False}
        )
        await fetch_configs_for_request(request_in, email, context)
        assert request_in.config.llm_alternatives is False

        # Clients may not, so the default is the last word.
        standalone_settings.client_config_enabled = False

        request_in = CheckRequestIn(
            text="Hello world.", config={"llm_alternatives": False}
        )
        await fetch_configs_for_request(request_in, email, context)
        assert request_in.config.llm_alternatives is True
    finally:
        standalone_settings.default_user_llm_alternatives = False


def test_auth_without_dashboard_config_disabled():
    """Without the flag an unsynced user keeps being rejected."""
    api_key = "standalone-api-key-off"
    email = "nobody-synced-me@example.com"

    with TestClient(app) as client:
        context.redis.set_api_key(api_key, email)

        response = client.post("/v2.0/auth", json={}, headers={"x-key": api_key})
        assert response.status_code == 403

        context.redis.delete_api_key(api_key)


@pytest.mark.asyncio
async def test_client_settable_config(standalone_settings, set_redis):
    """`store_context` and `llm_alternatives` follow the request when allowed."""
    request_in = CheckRequestIn(
        text="Hello world.",
        config={"store_context": False, "llm_alternatives": True},
    )
    # default@gmail.com's organisation forces neither of the two.
    await fetch_configs_for_request(request_in, "default@gmail.com", context)

    assert request_in.config.store_context is False
    assert request_in.config.llm_alternatives is True

    # An organisation that does force them keeps the last word.
    request_in = CheckRequestIn(
        text="Hello world.",
        config={"store_context": False, "llm_alternatives": False},
    )
    await fetch_configs_for_request(request_in, "test@gmail.com", context)

    assert request_in.config.store_context is True
    assert request_in.config.llm_alternatives is True


@pytest.mark.asyncio
async def test_client_settable_config_disabled(set_redis):
    """With the flag off the server keeps deciding both."""
    request_in = CheckRequestIn(
        text="Hello world.",
        config={"store_context": False, "llm_alternatives": True},
    )
    await fetch_configs_for_request(request_in, "default@gmail.com", context)

    assert request_in.config.store_context is True
    assert request_in.config.llm_alternatives is False


def test_categories():
    """The category list is public and cacheable."""
    with TestClient(app) as client:
        response = client.get("/v2.0/categories")
        assert response.status_code == 200
        # The security middleware must not have clobbered this with no-cache.
        assert response.headers["Cache-Control"] == "public, max-age=3600"

        payload = response.json()
        categories = {category["key"]: category for category in payload["categories"]}

        # Every reported key is one the check endpoint accepts as disabled.
        assert set(categories) <= set(get_category_keys())

        assert categories["sexism"]["parent"] == "gender-orientation"
        assert categories["sexism"]["advanced_key"] == "sexism_advanced"
        assert categories["orthography"]["advanced_key"] is None
        assert categories["sexism"]["label"] == "Sexism"

        groups = {group["key"]: group for group in payload["groups"]}
        assert set(category["parent"] for category in categories.values()) == set(
            groups
        )
        assert groups["gender-orientation"]["label"] == "Gender + Orientation"

        response = client.get("/v2.0/categories", params={"locale": "de-DE"})
        assert response.status_code == 200

        german = {
            category["key"]: category for category in response.json()["categories"]
        }
        assert set(german) == set(categories)
        assert german["sexism"]["label"] not in (
            None,
            "",
            categories["sexism"]["label"],
        )


def test_require_auth_off():
    """A deployment can choose to check text for anyone who asks."""
    text = {"text": "Wir suchen einen Ninja Programmierer."}

    with TestClient(app) as client:
        # The default: no user, no results, but still a 200 so a client that has
        # been signed out keeps working.
        response = client.post("/v2.4/check", json=text)
        assert response.status_code == 200
        assert response.json()["results"] == []

        context.settings.require_auth = False
        try:
            response = client.post("/v2.4/check", json=text)
            assert response.status_code == 200
            assert len(response.json()["results"])
        finally:
            context.settings.require_auth = True


def test_management_auth():
    """The endpoints that mint credentials are closed unless told otherwise."""
    with TestClient(app) as client:
        context.settings.management_auth_enabled = True
        try:
            response = client.post(
                "/api_key", json={"api_key": MINTED_KEY, "email": "a@b.example"}
            )
            assert response.status_code == 401

            # The settings show how the deployment is configured.
            assert client.get("/settings").status_code == 401

            # The docs switch is a separate decision and stays where it was.
            assert context.settings.api_docs_auth_enabled is False
        finally:
            context.settings.management_auth_enabled = False

        assert context.redis.get_api_key_email("should-not-exist") is None


def test_require_api_key():
    """With the switch on, only the public paths answer without a credential."""
    body = {"text": "Der Lehrer gibt dem Schüler den Stift."}

    with TestClient(app) as client:
        context.redis.set_api_key("gate-key", "default@gmail.com")
        context.settings.require_api_key = True
        try:
            # The routes a client needs before it has been given a key.
            assert client.get("/health").status_code == 200
            assert client.get("/v2.0/categories").status_code == 200
            assert client.get("/v2.0/config-options").status_code == 200

            # Everything else is closed, including routes that merely describe
            # the deployment rather than checking anything.
            assert client.post("/v2.4/check", json=body).status_code == 401
            assert client.get("/version").status_code == 401

            # A key that resolves to nobody is no better than no key. The
            # lenient path answers both of these with 200 and no results, so
            # this is the difference the switch makes.
            response = client.post(
                "/v2.4/check", json=body, headers={"x-key": "not-a-key"}
            )
            assert response.status_code == 401

            response = client.post(
                "/v2.4/check", json=body, headers={"x-key": "gate-key"}
            )
            assert response.status_code == 200

            # A path that does not exist is refused before it is routed, so
            # the gate cannot be probed for which routes are there.
            assert client.get("/no-such-route").status_code == 401

            # Matching is exact: a path that merely starts with a public one
            # is not itself public.
            assert client.get("/health-internal").status_code == 401

            # CORS preflight carries no credentials, so refusing it would break
            # the browser clients before they send the real request.
            response = client.options(
                "/v2.4/check",
                headers={
                    "Origin": "https://example.test",
                    "Access-Control-Request-Method": "POST",
                },
            )
            assert response.status_code == 200
        finally:
            context.settings.require_api_key = False

        # Off is the default, and leaves the lenient behaviour untouched: an
        # unauthenticated check is answered, just with nothing in it.
        response = client.post("/v2.4/check", json=body)
        assert response.status_code == 200
        assert response.json()["results"] == []


def test_x_key_wins_over_a_forwarded_bearer_token(set_redis):
    """Gateways such as agentgateway forward the client's own headers, its
    `Authorization: Bearer <LLM key>` included, next to the x-key they add for
    Witty. The x-key decides; the token is not looked at."""
    context.redis.set_api_key("forwarded-key", "default@gmail.com")
    headers = {"x-key": "forwarded-key", "Authorization": "Bearer sk-not-for-witty"}

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/guardrail/output",
            json={"response": "The chairman called.", "lang": "en"},
            headers=headers,
        )

    assert response.status_code == 200
    assert response.json()["verdict"] == "fail"


def test_two_x_keys_are_refused(set_redis):
    """Behind a gateway that forwards its client's headers, a client's own
    x-key could otherwise come first and pick the configuration."""
    context.redis.set_api_key("forwarded-key", "default@gmail.com")
    headers = [("x-key", "forwarded-key"), ("x-key", "forwarded-key")]

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/guardrail/output",
            json={"response": "The chairman called.", "lang": "en"},
            headers=headers,
        )

    assert response.status_code == 400


def test_an_invalid_x_key_does_not_fall_back_to_bearer(set_redis):
    """An x-key present decides, as the browser extension's own headers do:
    a wrong one is a wrong key, not a reason to try the token instead."""
    headers = {"x-key": "not-a-key", "Authorization": "Bearer sk-not-for-witty"}

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/guardrail/output",
            json={"response": "The chairman called.", "lang": "en"},
            headers=headers,
        )

    assert response.status_code == 401


def test_require_api_key_leaves_password_protected_routes_to_their_password():
    """An endpoint that asks for a username and password needs no key on top,
    while that password is asked for."""
    login = {"Authorization": "Basic " + base64.b64encode(b"admin:secret").decode()}
    settings = context.settings
    previous = (settings.api_docs_username, settings.api_docs_password)

    with TestClient(app) as client:
        settings.require_api_key = True
        settings.management_auth_enabled = True
        settings.api_docs_username, settings.api_docs_password = "admin", "secret"
        try:
            # With the login: through, without a key.
            response = client.get(
                "/user/configs?email=nobody@example.org", headers=login
            )
            assert response.status_code == 404
            response = client.put(
                "/api_keys",
                params={"allow_empty": True},
                json={"entries": []},
                headers=login,
            )
            assert response.status_code == 200

            # Without it: the route's own refusal, not the key gate's.
            response = client.get("/user/configs?email=nobody@example.org")
            assert response.status_code == 401
            assert response.headers["WWW-Authenticate"] == "Basic"

            # Everything else still needs a key, login or not.
            response = client.post("/v2.4/check", json={"text": "Hallo"}, headers=login)
            assert response.status_code == 401

            # With management auth off those routes check nothing, so the
            # key gate stays in front of them.
            settings.management_auth_enabled = False
            response = client.get("/user/configs?email=nobody@example.org")
            assert response.status_code == 401
            assert "x-key" in response.json()["detail"]
        finally:
            settings.require_api_key = False
            settings.management_auth_enabled = False
            settings.api_docs_username, settings.api_docs_password = previous


def test_the_rules_database_stays_in_memory():
    """Without uri=True SQLite takes "file:db?mode=memory..." for a file name:
    the rules land in a file of that name in the working directory, and the
    next start finds them there instead of loading the dump."""
    with TestClient(app):
        pass

    assert not Path("file:db?mode=memory&cache=shared&uri=true").exists()
    assert not Path("file:db?mode=memory&cache=shared").exists()


def test_keys_required_but_stored_in_clear_says_so(monkeypatch, caplog):
    """With REQUIRE_API_KEY on, keys are the credentials that matter; without
    API_KEY_HMAC_KEY, Redis holds them as written."""
    monkeypatch.setattr(context.settings, "require_api_key", True)
    monkeypatch.setattr(context.settings, "api_key_hmac_key", "")

    with caplog.at_level(logging.WARNING, "nlp_api"), TestClient(app):
        pass

    assert "API_KEY_HMAC_KEY" in caplog.text


def test_profiling_without_blackfire_says_so(monkeypatch, caplog):
    """Blackfire is not in the image: asked for continuous profiling without
    it installed, the start says so rather than doing nothing."""
    monkeypatch.setenv("BLACKFIRE_ENABLE_CONTINUOUS_PROFILING", "1")
    monkeypatch.setitem(sys.modules, "blackfire_conprof", None)
    monkeypatch.setitem(sys.modules, "blackfire_conprof.profiler", None)

    with caplog.at_level(logging.WARNING, "nlp_api"), TestClient(app):
        pass

    assert "BLACKFIRE_ENABLE_CONTINUOUS_PROFILING" in caplog.text
    assert "profiling" in caplog.text


def test_version_reports_the_rules_file(tmp_path, monkeypatch):
    """A dump mounted over the image's own changes every finding, so /version
    says which file was loaded and whether it is the one the image carries."""
    with open("./database/dump.sql", "rb") as f:
        expected = hashlib.sha256(f.read()).hexdigest()

    with TestClient(app) as client:
        rules = client.get("/version").json()["rules"]
        assert rules == {
            "file": "./database/dump.sql",
            "sha256": expected,
            # Outside an image there is nothing to compare with.
            "bundled": None,
        }

        bundled = tmp_path / "dump.sql.sha256"
        monkeypatch.setattr("app.db.BUNDLED_DUMP_SHA256_FILE", str(bundled))

        bundled.write_text(expected + "\n")
        assert client.get("/version").json()["rules"]["bundled"] is True

        bundled.write_text("0" * 64 + "\n")
        assert client.get("/version").json()["rules"]["bundled"] is False


def test_features_without_a_key_say_what_the_deployment_offers(monkeypatch):
    """The same for everyone, so public and cacheable; no `allowed`."""
    monkeypatch.setattr(context.settings, "llm_model", "")
    monkeypatch.setattr(context.settings, "languagetool_api", "")

    with TestClient(app) as client:
        response = client.get("/v2.0/features")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "public, max-age=300"
        assert response.json() == {
            "features": {
                "llm": {"available": False},
                "spelling_grammar": {"available": False},
                "languages": {
                    "available": True,
                    "values": sorted(context.model.models),
                },
            }
        }

        monkeypatch.setattr(context.settings, "llm_model", "openai/gemma-4-26b")
        monkeypatch.setattr(context.settings, "languagetool_api", "http://lt:8010/v2")
        features = client.get("/v2.0/features").json()["features"]
        assert features["llm"] == {"available": True, "mode": "on_demand"}
        assert features["spelling_grammar"] == {"available": True}


def test_features_say_when_to_ask_for_a_rewrite(monkeypatch):
    """`llm.mode` (LLM_REPHRASE_MODE) tells clients when to call
    /v1.0/rephrase: the alternatives that fit or carry an edit need no call,
    so a deployment decides how eagerly the others are rewritten."""
    monkeypatch.setattr(context.settings, "llm_model", "openai/gemma-4-26b")
    with TestClient(app) as client:
        assert client.get("/v2.0/features").json()["features"]["llm"]["mode"] == (
            "on_demand"
        )
        monkeypatch.setattr(context.settings, "llm_rephrase_mode", "on_open")
        assert client.get("/v2.0/features").json()["features"]["llm"]["mode"] == (
            "on_open"
        )
        # Without a language model there is nothing to ask.
        monkeypatch.setattr(context.settings, "llm_model", "")
        assert "mode" not in client.get("/v2.0/features").json()["features"]["llm"]


def test_features_vary_on_the_credential():
    """The answer without a key is cacheable and the same URL answers per key:
    without Vary, a browser serves the cached keyless answer, which has no
    `allowed`, to a request with a key (as /textarea makes both on load)."""
    context.redis.set_api_key("features-key", "default@gmail.com")

    with TestClient(app) as client:
        for headers in ({}, {"x-key": "features-key"}):
            response = client.get("/v2.0/features", headers=headers)
            vary = {v.strip().lower() for v in response.headers["vary"].split(",")}
            assert {"x-key", "authorization"} <= vary


def test_features_with_a_key_say_what_it_may_use(monkeypatch, set_redis):
    """`allowed` follows LLM_ALLOWED_USERS, so a client can offer the prompt
    and AI suggestions only where the server will not refuse them. The user's
    team turns LLM alternatives on; one that does not is refused too (below)."""
    context.redis.set_api_key("features-key", "test@gmail.com")
    monkeypatch.setattr(context.settings, "llm_model", "openai/gemma-4-26b")

    def llm():
        response = client.get("/v2.0/features", headers={"x-key": "features-key"})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        return response.json()["features"]["llm"]

    with TestClient(app) as client:
        assert llm() == {"available": True, "allowed": True, "mode": "on_demand"}

        monkeypatch.setattr(
            context.settings, "llm_allowed_users", ["other@example.com"]
        )
        assert llm() == {"available": True, "allowed": False, "mode": "on_demand"}

        monkeypatch.setattr(
            context.settings, "llm_allowed_users", ["Test@Gmail.com"]
        )
        assert llm() == {"available": True, "allowed": True, "mode": "on_demand"}

        monkeypatch.setattr(context.settings, "llm_model", "")
        assert llm() == {"available": False, "allowed": False}


def test_features_allowed_follows_the_team_setting(llm_access, set_redis):
    """`allowed` is what /v1.0/write will do: a team whose synced config forces
    LLM alternatives off is refused there, so it is not allowed here either,
    and a client does not offer a prompt that would be refused."""
    llm_access(LlmAccessType.EVERYONE)
    context.redis.set_api_key("features-team-key", "test@gmail.com")
    auth = {"x-key": "features-team-key"}
    key = context.redis.get_organization_key("test-org")
    stored = json.loads(context.redis.db.get(key))

    def allowed():
        with TestClient(app) as client:
            response = client.get("/v2.0/features", headers=auth)
            assert response.status_code == 200
            return response.json()["features"]["llm"]["allowed"]

    try:
        assert allowed() is True

        off = json.loads(json.dumps(stored))
        off["config"]["llm_alternatives"] = {"value": False, "status": "force"}
        context.redis.set_organization_configs("test-org", json.dumps(off))
        assert allowed() is False

        with TestClient(app) as client:
            response = client.post(
                "/v1.0/write", json={"prompt": "Greet the team."}, headers=auth
            )
        assert response.status_code == 403
    finally:
        context.redis.set_organization_configs("test-org", json.dumps(stored))


def test_features_refuse_a_key_that_does_not_work(monkeypatch):
    """A wrong key is a 401, not the anonymous answer, so a client can tell
    it from none; and the endpoint stays public behind REQUIRE_API_KEY."""
    monkeypatch.setattr(context.settings, "require_api_key", True)

    with TestClient(app) as client:
        assert client.get("/v2.0/features").status_code == 200
        response = client.get("/v2.0/features", headers={"x-key": "no-such-key"})
        assert response.status_code == 401


def test_root_redirect(monkeypatch):
    """ROOT_REDIRECT picks the landing page; "/" then needs no key, its
    target still does."""
    with TestClient(app) as client:
        monkeypatch.setattr(context.settings, "root_redirect", "/textarea")
        monkeypatch.setattr(context.settings, "require_api_key", True)
        response = client.get("/", follow_redirects=False)
        assert response.status_code == 302
        assert response.headers["location"] == "/textarea"

        monkeypatch.setattr(context.settings, "root_redirect", "/docs")
        response = client.get("/", follow_redirects=False)
        assert response.headers["location"] == "/docs"
        assert client.get("/docs").status_code == 401

        monkeypatch.setattr(context.settings, "root_redirect", "")
        assert client.get("/", follow_redirects=False).status_code == 401


@pytest.mark.parametrize(
    "target",
    [
        "//evil.example",
        "/\\evil.example",
        "/\t/evil.example",
        "/\n/evil.example",
        "https://evil.example",
        "textarea",
    ],
)
def test_root_redirect_stays_on_this_host(monkeypatch, target):
    monkeypatch.setenv("ROOT_REDIRECT", target)
    with pytest.raises(ValueError, match="ROOT_REDIRECT"):
        Settings.factory()


def test_require_api_key_public_paths_are_configurable():
    """A deployment can open a route that authenticates itself."""
    with TestClient(app) as client:
        context.settings.require_api_key = True
        previous = context.settings.public_paths
        context.settings.public_paths = ["/health", "/version"]
        try:
            assert client.get("/version").status_code == 200
            # Dropped from the list, so no longer public.
            assert client.get("/v2.0/categories").status_code == 401
        finally:
            context.settings.public_paths = previous
            context.settings.require_api_key = False


@pytest.fixture
def llm_access():
    """Set the LLM access policy for one test and put it back afterwards."""
    previous = (
        context.settings.llm_access,
        context.settings.llm_allowed_users,
        context.settings.llm_model,
    )

    def set_access(access, allowed_users=None):
        context.settings.llm_access = access
        context.settings.llm_allowed_users = allowed_users or []
        # A deployment with no model configured has no LLM whatever the policy
        # says, so naming one is what makes the policy observable at all.
        context.settings.llm_model = "bedrock/some.model"

        return context.settings

    yield set_access

    (
        context.settings.llm_access,
        context.settings.llm_allowed_users,
        context.settings.llm_model,
    ) = previous


@pytest.mark.asyncio
async def test_llm_access_disabled(llm_access, standalone_settings, set_redis):
    """Nothing turns LLM alternatives on once the operator says no."""
    llm_access(LlmAccessType.DISABLED)

    # Not the client...
    request_in = CheckRequestIn(text="Hello world.", config={"llm_alternatives": True})
    await fetch_configs_for_request(request_in, "default@gmail.com", context)
    assert request_in.config.llm_alternatives is False

    # ...and not an organisation that forces them on either.
    request_in = CheckRequestIn(text="Hello world.")
    await fetch_configs_for_request(request_in, "test@gmail.com", context)
    assert request_in.config.llm_alternatives is False

    # Nor the debug routes, which resolve no user at all.
    assert (
        debug_configs(CheckRequestIn(text="Hello world."), context.settings)[
            "llm_alternatives"
        ]["value"]
        is False
    )


@pytest.mark.asyncio
async def test_llm_access_users(llm_access, standalone_settings, set_redis):
    """`users` allows whoever the request resolved to, or only the named ones."""
    settings = llm_access(LlmAccessType.USERS)

    request_in = CheckRequestIn(text="Hello world.", config={"llm_alternatives": True})
    await fetch_configs_for_request(request_in, "default@gmail.com", context)
    assert request_in.config.llm_alternatives is True

    # No user resolved, so there is nobody to allow.
    request_in = CheckRequestIn(text="Hello world.", config={"llm_alternatives": True})
    await fetch_configs_for_request(request_in, None, context)
    assert request_in.config.llm_alternatives is False

    # An allowlist narrows it to the named emails, matched case-insensitively.
    llm_access(LlmAccessType.USERS, ["Default@Gmail.com"])

    request_in = CheckRequestIn(text="Hello world.", config={"llm_alternatives": True})
    await fetch_configs_for_request(request_in, "default@gmail.com", context)
    assert request_in.config.llm_alternatives is True

    # test@gmail.com's organisation forces them on, and still does not get them.
    request_in = CheckRequestIn(text="Hello world.")
    await fetch_configs_for_request(request_in, "test@gmail.com", context)
    assert request_in.config.llm_alternatives is False

    assert settings.llm_allowed_users == ["Default@Gmail.com"]


@pytest.mark.asyncio
async def test_llm_access_everyone(llm_access, standalone_settings):
    """`everyone` covers requests that resolved to no user at all."""
    llm_access(LlmAccessType.EVERYONE)

    request_in = CheckRequestIn(text="Hello world.", config={"llm_alternatives": True})
    await fetch_configs_for_request(request_in, None, context)
    assert request_in.config.llm_alternatives is True

    # Still opt-in: the policy permits the spend, it does not ask for it.
    request_in = CheckRequestIn(text="Hello world.")
    await fetch_configs_for_request(request_in, None, context)
    assert request_in.config.llm_alternatives is False


def test_llm_access_rephrase(llm_access, set_redis):
    """The policy reaches the endpoint that actually spends the tokens."""
    llm_access(LlmAccessType.DISABLED)

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/rephrase",
            json={
                "sentence": "The chairman called.",
                "text": "The chairman called.",
                "start": 0,
                "alternatives": [],
                "lang": "en",
            },
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
        # test@gmail.com's organisation forces llm_alternatives on, so without
        # the policy this would have reached the LLM.
        assert response.status_code == 403


def test_write(llm_access, set_redis, monkeypatch):
    """A prompt rewrites the text, and the draft gets Witty's review."""
    calls = []
    replies = [
        # The draft, quoted the way models like to answer.
        '"The chairman will call the guys tomorrow."',
        # The review of it, braces and all.
        "The chair will call everyone tomorrow {as agreed}.",
    ]

    class Response:
        def __init__(self, content):
            message = type("Message", (), {"content": content})
            self.choices = [
                type("Choice", (), {"message": message, "finish_reason": "stop"})
            ]

    async def acompletion(**kwargs):
        calls.append(kwargs)
        return Response(replies[len(calls) - 1])

    monkeypatch.setattr("app.prompt.litellm.acompletion", acompletion)
    llm_access(LlmAccessType.USERS)
    body = {"prompt": "Make it more formal.", "text": "Chairman calls guys tmrw."}
    auth = {"X-TESTING-AUTH": "test@gmail.com"}

    with TestClient(app) as client:
        # Whoever the credential resolves to; without one there is nobody.
        assert client.post("/v1.0/write", json=body).status_code == 401

        response = client.post("/v1.0/write", json=body, headers=auth)
        assert response.status_code == 200
        result = response.json()

        prompt = calls[0]["messages"][1]["content"]
        assert "Make it more formal." in prompt
        assert "Chairman calls guys tmrw." in prompt
        # Room for a whole text rather than LLM_MAX_TOKENS alone,
        # and asked to stay within what Witty checks at once.
        assert calls[0]["max_tokens"] > 300
        assert f"under {context.settings.text_max_length} characters" in prompt

        assert result["initial_response"] == "The chairman will call the guys tomorrow."
        flagged = {alert["text"] for alert in result["check_results"]}
        assert "chairman" in flagged
        # The review goes back to the model, whose answer is taken as the text.
        assert len(calls) == 2
        assert "The chairman will call the guys tomorrow." in (
            calls[1]["messages"][1]["content"]
        )
        assert result["reviewed_response"] == (
            "The chair will call everyone tomorrow {as agreed}."
        )

        # A word diff from the draft to the review, as the dashboard shows it.
        edits = result["edits"]
        assert {"op": "delete", "text": "chairman"} in edits
        assert {"op": "insert", "text": "chair"} in edits
        assert "".join(e["text"] for e in edits if e["op"] != "insert") == (
            result["initial_response"]
        )
        assert "".join(e["text"] for e in edits if e["op"] != "delete") == (
            result["reviewed_response"]
        )

        # An empty editor is a request for a new text from the prompt alone.
        calls.clear()
        replies[0] = "Welcome, everyone."
        response = client.post(
            "/v1.0/write", json={"prompt": "Greet the team."}, headers=auth
        )
        assert response.status_code == 200
        assert calls[0]["messages"][1]["content"].startswith("Greet the team.")

        # The operator's policy still has the last word.
        llm_access(LlmAccessType.DISABLED)
        calls.clear()
        response = client.post("/v1.0/write", json=body, headers=auth)
        assert response.status_code == 403
        assert calls == []


def scripted_llm(monkeypatch, replies):
    """Answer each LLM call with the next of `replies`; the calls are returned."""
    calls = []

    class Response:
        def __init__(self, content):
            message = type("Message", (), {"content": content})
            self.choices = [
                type("Choice", (), {"message": message, "finish_reason": "stop"})
            ]

    async def acompletion(**kwargs):
        calls.append(kwargs)
        return Response(replies[len(calls) - 1])

    monkeypatch.setattr("app.prompt.litellm.acompletion", acompletion)
    return calls


def test_write_with_an_empty_draft_is_the_models_failure(
    llm_access, set_redis, monkeypatch
):
    """An empty answer is the model failing, not the request: 502 at once,
    without reviewing nothing."""
    calls = scripted_llm(monkeypatch, ["  "])
    llm_access(LlmAccessType.USERS)

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/write",
            json={"prompt": "Greet the team."},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

    assert response.status_code == 502
    assert len(calls) == 1


def test_write_system_prompt_is_the_guardrail_guidance(
    llm_access, set_redis, monkeypatch
):
    """The managed loop puts the same guidance in front of the model as
    /v1.0/guardrail/input, plus the request for the bare text."""
    calls = scripted_llm(monkeypatch, ["The chair called.", "The chair called."])
    llm_access(LlmAccessType.USERS)

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/write",
            json={"prompt": "Write one sentence."},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

    assert response.status_code == 200
    system = calls[0]["messages"][0]["content"]
    assert "Do not make biased assumptions." in system
    assert "When writing German" in system
    assert '"Here is .."' in system


def test_write_system_prompt_follows_the_config(llm_access, set_redis, monkeypatch):
    """The gender format the resolved config asks for reaches the model's
    guidance: test@gmail.com's organization forces "In", so the request's
    ":in" gives way to it."""
    calls = scripted_llm(monkeypatch, ["Die Leitung ruft.", "Die Leitung ruft."])
    llm_access(LlmAccessType.USERS)

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/write",
            json={
                "prompt": "Schreib einen Satz.",
                "lang": "de",
                "config": {"german_gender_ending": ":in"},
            },
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

    assert response.status_code == 200
    system = calls[0]["messages"][0]["content"]
    assert '"LehrerIn"' in system
    assert '"Lehrer:in"' not in system
    assert "When writing French" not in system


def test_write_refuses_a_draft_in_no_language(llm_access, set_redis, monkeypatch):
    """A draft whose language cannot be told cannot be reviewed."""
    calls = scripted_llm(monkeypatch, ["12345 67890 !!! ???"])
    llm_access(LlmAccessType.USERS)

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/write",
            json={"prompt": "Write some numbers."},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

    assert response.status_code == 422
    assert len(calls) == 1


@pytest.mark.parametrize(
    "path", ["/v1.0/prompt", "/debug/prompt", "/debug/review_prompt"]
)
def test_prompt_route_is_gone(path):
    """/v1.0/write and the guardrail endpoints took their place."""
    with TestClient(app) as client:
        response = client.post(
            path, json={"text": "Hello."}, headers={"X-TESTING-AUTH": "test@gmail.com"}
        )

    assert response.status_code == 404


def test_write_refuses_a_text_it_could_only_shorten(llm_access, set_redis):
    """A prompt's result has to fit what Witty checks at once, so a longer text
    would come back cut; it is refused instead, before any LLM call."""
    llm_access(LlmAccessType.USERS)
    too_long = "Die Lehrer kommen. " * (context.settings.text_max_length // 19 + 1)

    with TestClient(app) as client:
        response = client.post(
            "/v1.0/write",
            json={"prompt": "Fix the typos.", "text": too_long},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

    assert response.status_code == 422
    assert "longer than" in response.json()["detail"][0]["msg"]


def test_write_failures_reach_the_log(llm_access, set_redis, monkeypatch, caplog):
    """A provider error is a generic 500 for the caller and a traceback for
    the operator."""

    async def acompletion(**kwargs):
        raise ConnectionError("provider unreachable")

    monkeypatch.setattr("app.prompt.litellm.acompletion", acompletion)
    llm_access(LlmAccessType.USERS)

    with TestClient(app) as client, caplog.at_level(logging.ERROR, "nlp_api"):
        response = client.post(
            "/v1.0/write",
            json={"prompt": "Greet the team."},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )

    assert response.status_code == 500
    assert "provider unreachable" not in response.text
    assert "/v1.0/write failed" in caplog.text
    assert "provider unreachable" in caplog.text


def test_write_and_guardrail_metrics_are_counted(monkeypatch):
    """Each has its own counter."""
    from starlette.requests import Request

    monkeypatch.setattr(context.settings, "log_metrics", True)
    request = Request({"type": "http", "headers": []})
    configs = {"id": "metrics-user"}

    for endpoint in ("write", "guardrail_input", "guardrail_output"):
        before = int(
            context.redis.db.hget(f"{endpoint}_counts", "1.0 - metrics-user") or 0
        )
        context.redis.store_metrics(request, configs, "1.0", endpoint)
        after = int(context.redis.db.hget(f"{endpoint}_counts", "1.0 - metrics-user"))
        assert after == before + 1


def test_auth_reports_llm_suggestions_the_server_refuses(set_redis, monkeypatch):
    """A client reading /v2.0/auth learns that AI suggestions would be refused
    (LLM_ACCESS, LLM_ALLOWED_USERS, no model), so it need not offer them."""

    def llm_alternatives():
        with TestClient(app) as client:
            response = client.post(
                "/v2.0/auth", headers={"X-TESTING-AUTH": "default@gmail.com"}
            )
        return response.json()["config"].get("llm_alternatives")

    assert llm_alternatives() != {"value": False, "status": "force"}

    monkeypatch.setattr(context.settings, "llm_access", LlmAccessType.DISABLED)
    assert llm_alternatives() == {"value": False, "status": "force"}


@pytest.fixture
def llm_calls(monkeypatch):
    """Capture what would have been sent to a provider, without calling one."""
    calls = []

    class Message:
        content = "a reply"

    class Choice:
        message = Message()
        finish_reason = "stop"

    class Response:
        choices = [Choice()]

    async def acompletion(**kwargs):
        calls.append(kwargs)
        return Response()

    monkeypatch.setattr("app.prompt.litellm.acompletion", acompletion)

    return calls


@pytest.mark.asyncio
async def test_llm_bedrock_credentials(llm_calls, monkeypatch):
    """Bedrock gets no credentials of ours: LiteLLM finds the AWS ones."""
    monkeypatch.setattr(context.settings, "llm_model", "bedrock/some.model")
    monkeypatch.setattr(context.settings, "llm_api_key", "not-for-bedrock")

    prompt = Prompt(context.settings)
    result = await prompt.handle("say something", "be brief")
    assert result == "a reply"

    call = llm_calls[0]
    assert call["model"] == "bedrock/some.model"
    assert call["messages"] == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "say something"},
    ]
    # Nothing is derived from the model id: the same parameters as for any
    # model, and no AWS key pair of ours.
    assert call["api_key"] == "not-for-bedrock"
    assert "aws_access_key_id" not in call
    assert "aws_secret_access_key" not in call


@pytest.mark.asyncio
async def test_llm_unconfigured_model(set_redis, monkeypatch):
    """No model configured is no LLM, rather than a call that fails."""
    monkeypatch.setattr(context.settings, "llm_model", "")

    # test@gmail.com's organisation forces llm_alternatives on.
    request_in = CheckRequestIn(text="Hello world.")
    await fetch_configs_for_request(request_in, "test@gmail.com", context)
    assert request_in.config.llm_alternatives is False

    assert (
        debug_configs(CheckRequestIn(text="Hello world."), context.settings)[
            "llm_alternatives"
        ]["value"]
        is False
    )


@pytest.mark.asyncio
async def test_llm_provider_switch(llm_calls, monkeypatch):
    """Pointing at another provider is a config change and nothing else."""
    monkeypatch.setattr(context.settings, "llm_model", "openrouter/some/model")
    monkeypatch.setattr(context.settings, "llm_api_key", "a-key")
    monkeypatch.setattr(context.settings, "llm_api_base", "https://example.com/v1")

    await Prompt(context.settings).handle("say something")

    call = llm_calls[0]
    assert call["model"] == "openrouter/some/model"
    assert call["api_key"] == "a-key"
    assert call["api_base"] == "https://example.com/v1"
    # The AWS key pair is not offered to a provider that cannot use it.
    assert "aws_access_key_id" not in call
    # An omitted system prompt still gets the inclusive-language default.
    assert "inclusive language" in call["messages"][0]["content"]


def test_config_options_accept_a_language_code():
    """`de` as well as `de-DE`: a client that only knows the language gets
    the translated labels instead of a 422."""
    with TestClient(app) as client:
        for locale in ("de", "de-CH"):
            response = client.get("/v2.0/config-options", params={"locale": locale})
            assert response.status_code == 200
            labels = response.json()["options"]["german_gender_ending"]["labels"]
            assert labels["de-e"].startswith("Inklusivum, z.B.")

        assert (
            client.get("/v2.0/categories", params={"locale": "fr"}).status_code == 200
        )
        assert (
            client.get("/v2.0/config-options", params={"locale": "xx"}).status_code
            == 422
        )


def test_config_options():
    """Every reported value is one a check request is allowed to send."""
    with TestClient(app) as client:
        response = client.get("/v2.0/config-options")
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "public, max-age=3600"

        options = response.json()["options"]
        assert set(options) == {
            "german_gender_ending",
            "french_gender_separator",
            "french_gender_suffix",
            "gendered_roles_format",
        }

        for field, option in options.items():
            assert option["default"] in option["values"]

            for value in option["values"]:
                # The model is the same one /v2.4/check validates against, so a
                # reported value that it rejects would be a contradiction.
                assert Config(**{field: value})

            rejected = client.post(
                "/v2.4/check", json={"text": "Hello.", "config": {field: "not-a-value"}}
            )
            assert rejected.status_code == 422

        assert "*in" in options["german_gender_ending"]["values"]
        assert options["gendered_roles_format"]["default"] == "both"

        # Every value carries a label, in every locale the API serves. An
        # unlabelled one would leave an options page showing a bare `(-)`.
        for locale in LangVariantType:
            response = client.get(
                "/v2.0/config-options", params={"locale": locale.value}
            )
            assert response.status_code == 200

            for field, option in response.json()["options"].items():
                assert set(option["labels"]) == set(option["values"]), (locale, field)

        german = client.get("/v2.0/config-options", params={"locale": "de-DE"}).json()[
            "options"
        ]["german_gender_ending"]["labels"]
        assert german["(-)"] != options["german_gender_ending"]["labels"]["(-)"]


def test_api_key_mode_options_page(standalone_settings):
    """The sequence an extension in API-key mode makes from its options page.

    The options page is where a key gets entered in the first place, so the two
    lists it renders have to come back before there is a key to send.
    """
    api_key = "options-page-key"

    with TestClient(app) as client:
        context.redis.set_api_key(api_key, "options@example.com")

        # 1. Both lists, with no credential of any kind.
        categories = client.get("/v2.0/categories").json()
        assert categories["categories"]
        options = client.get("/v2.0/config-options").json()["options"]

        # 2. Signed in with the key the user just pasted in.
        auth = client.post("/v2.0/auth", json={}, headers={"x-key": api_key})
        assert auth.status_code == 200

        text = {"text": "Wir suchen einen Ninja Programmierer für unsere Kunden."}
        results = client.post(
            "/v2.4/check", json=text, headers={"x-key": api_key}
        ).json()["results"]

        # A result's `subcategory` is one of the reported keys, or the
        # `advanced_key` of one: that is what lets a toggle line up with what
        # the user sees flagged.
        keys = {}
        for category in categories["categories"]:
            keys[category["key"]] = category
            if category["advanced_key"]:
                keys[category["advanced_key"]] = category

        reported = {result["subcategory"] for result in results}
        assert reported
        assert reported <= set(keys)
        # The text is chosen to flag an advanced variant, since that is the
        # case a client gets wrong by assuming one key per toggle.
        assert any(key.endswith("_advanced") for key in reported)

        # 3. A category switched off on the options page is gone from the next
        # check, without any dashboard having said so. One toggle means both
        # keys: the base and the advanced one are matched independently.
        category = keys[sorted(reported)[0]]
        off = [key for key in (category["key"], category["advanced_key"]) if key]

        results = client.post(
            "/v2.4/check",
            json={**text, "config": {"disabled_categories": off}},
            headers={"x-key": api_key},
        ).json()["results"]
        assert not set(off) & {result["subcategory"] for result in results}

        # 4. A gender ending picked from /v2.0/config-options is honoured.
        for ending in options["german_gender_ending"]["values"]:
            response = client.post(
                "/v2.4/check",
                json={
                    "text": "Wir suchen einen Programmierer.",
                    "config": {"german_gender_ending": ending},
                },
                headers={"x-key": api_key},
            )
            assert response.status_code == 200

        context.redis.delete_api_key(api_key)


def test_fetch_user_reuses_the_user_the_key_gate_resolved():
    """The gate resolves the user once; the handler gets the same answer
    without a second Redis lookup or token check."""
    import asyncio

    from starlette.requests import Request

    request = Request({"type": "http", "headers": [], "state": {}})
    request.state.resolved_user = "gate@example.org"

    assert asyncio.run(fetch_user(request, context.settings, None, None)) == (
        "gate@example.org"
    )


def test_settings_shows_only_the_allow_list():
    with TestClient(app) as client:
        response = client.get("/settings")

    assert response.status_code == 200
    assert set(response.json()) == set(context.settings.debug_view())
    assert "llm_api_key" not in response.json()
    assert "api_key_hmac_key" not in response.json()


def test_dashboard_token_without_expiry(dashboard_sso, set_redis):
    """A token without `exp` would be valid for ever."""
    with TestClient(app) as client:
        response = client.post(
            "/v2.0/auth",
            json={},
            headers={"Authorization": "Bearer " + dashboard_sso(exp=None)},
        )

    assert response.status_code == 401
    assert response.json()["detail"] == "Token error: The exp claim is missing"


def test_no_request_log():
    """The per-user request log, which kept the raw text and the
    Authorization header, is gone, and with it its route."""
    with TestClient(app) as client:
        response = client.get("/user/logs", params={"email": "a@b.example"})

    assert response.status_code == 404


@pytest.mark.parametrize("login", ["admin:secret", "admin:sécret", "ädmin:geheim✓"])
def test_a_password_with_non_ascii_characters_is_checked(login):
    """A configured password with non-ASCII characters refuses a wrong login
    with a 401, not a 500. (FastAPI reads Basic credentials as ASCII, so a
    non-ASCII login is refused before it is compared.)"""
    settings = context.settings
    previous = (settings.api_docs_username, settings.api_docs_password)
    header = {
        "Authorization": "Basic " + base64.b64encode(login.encode("utf-8")).decode()
    }

    with TestClient(app) as client:
        settings.management_auth_enabled = True
        settings.api_docs_username, settings.api_docs_password = "ädmin", "geheim✓"
        try:
            response = client.get(
                "/user/configs?email=nobody@example.org", headers=header
            )
        finally:
            settings.management_auth_enabled = False
            settings.api_docs_username, settings.api_docs_password = previous

    assert response.status_code == 401


def reply_from(monkeypatch, content, model="served-model"):
    """The provider answers `content`, naming `model` as the one that did."""

    class Response:
        def __init__(self):
            message = type("Message", (), {"content": content})
            self.choices = [
                type("Choice", (), {"message": message, "finish_reason": "stop"})
            ]
            self.model = model

    async def acompletion(**kwargs):
        return Response()

    monkeypatch.setattr("app.prompt.litellm.acompletion", acompletion)


def test_rephrase_names_the_model(llm_access, set_redis, monkeypatch):
    reply_from(monkeypatch, '{"chair": "The chair called."}')
    llm_access(LlmAccessType.USERS)
    body = {
        "sentence": "The chairman called.",
        "text": "chairman",
        "start": 4,
        "alternatives": [{"text": "chair"}],
        "lang": "en",
    }
    with TestClient(app) as client:
        response = client.post(
            "/v1.0/rephrase", json=body, headers={"X-TESTING-AUTH": "test@gmail.com"}
        )
    assert response.status_code == 200
    assert response.json()["model"] == "served-model"


def test_write_names_the_model(llm_access, set_redis, monkeypatch):
    reply_from(monkeypatch, "The chair will call everyone tomorrow.")
    llm_access(LlmAccessType.USERS)
    with TestClient(app) as client:
        response = client.post(
            "/v1.0/write",
            json={"prompt": "Make it formal.", "text": "Chair calls everyone."},
            headers={"X-TESTING-AUTH": "test@gmail.com"},
        )
    assert response.status_code == 200
    assert response.json()["model"] == "served-model"


def test_health_reports_the_llm_without_failing(monkeypatch):
    monkeypatch.setattr(context.settings, "llm_model", "openai/test")
    with TestClient(app) as client:
        monkeypatch.setattr(context.prompt, "last_served_model", "other")
        monkeypatch.setattr(context.prompt, "last_model_matched", False)
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["llm"] == {
        "configured": "openai/test",
        "served": "other",
        "matched": False,
    }


def test_health_stays_ok_before_any_llm_call(monkeypatch):
    monkeypatch.setattr(context.settings, "llm_model", "openai/test")
    monkeypatch.setattr(context.settings, "llm_expected_model", "openai/test")
    with TestClient(app) as client:
        monkeypatch.setattr(context.prompt, "last_served_model", None)
        monkeypatch.setattr(context.prompt, "last_model_matched", None)
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["llm"]["served"] is None


def test_health_does_not_show_an_aws_account(monkeypatch):
    monkeypatch.setattr(
        context.settings,
        "llm_model",
        "bedrock/arn:aws:bedrock:eu-central-1:123456789012:inference-profile/x",
    )
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert "123456789012" not in response.text


def test_languagetool_api_is_shown_without_credentials(monkeypatch):
    """The URL can carry a user, a password or a key; like /settings, the
    endpoint shows it without them."""
    monkeypatch.setattr(
        context.settings,
        "languagetool_api",
        "https://lt-user:lt-secret@lt.example:8010/v2?key=q-secret",
    )
    with TestClient(app) as client:
        response = client.get("/languagetool_api")
    assert response.status_code == 200
    assert response.json() == "https://lt.example:8010/v2"
