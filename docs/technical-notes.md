# Technical Notes

## Table of Contents

- [Configuration and management endpoints](#configuration-and-management-endpoints)
- [Framework and models](#framework-and-models)
- [POS tagging corrections](#pos-tagging-corrections)
- [LanguageTool integration](#languagetool-integration)
- [Context checker (false-positive reduction)](#context-checker-false-positive-reduction)
- [Data initialization and storage](#data-initialization-and-storage)
- [Privacy and logging](#privacy-and-logging)

---

## Configuration and management endpoints

- Store user/organization configs to customize behavior; see [Management Endpoints](./api.md#management-endpoints) and [Configuration](./configuration.md).
- Docs can be protected via HTTP Basic; see [API docs protection](./configuration.md#api-docs-protection). The endpoints that hand out or expose credentials are protected separately and by default; see [Protecting the management endpoints](./configuration.md#protecting-the-management-endpoints). Core endpoints use OAuth2 or API Keys; see [Authentication](./request-configuration.md#authentication).
- Relevant code: [app/middleware.py](../app/middleware.py), [app/auth_service.py](../app/auth_service.py).

### Authentication

Authentication and authorization are implemented in [app/auth_service.py](../app/auth_service.py) and rely on two mechanisms:

- OAuth2/JWT (primary): JWTs issued by configured identity providers are validated using the provider's JWKS. The implementation:
  - Fetches JWKS with a request timeout and retries using exponential backoff for transient network errors.
  - Parses `Cache-Control: max-age` from JWKS responses and caches the converted RSA public key in Redis with that TTL, keyed by the JWKS address and the `kid`, so one issuer's key never verifies another's token; a conservative default TTL is used when no max-age is provided. A `kid` the JWKS does not have is cached as unknown for a minute, so junk tokens do not each cause a fetch.
  - Validates tokens with algorithm `RS256`, requiring `exp` and checking `aud`, `exp`/`nbf` and, where the issuer defines one, `iss`; unverified claims are used only to select the right issuer/config, and final validation always verifies the signature and standard claims.
  - Selects the issuer by `aud` alone, then by what the token carries: a B2C policy, a plain JWKS url (the dashboard's Passport tokens), or a `tid` (Entra). Issuers with no client id configured are skipped, so an unset one cannot match a token with an empty audience.
  - Sanitizes and normalizes error responses so remote response bodies are not reflected to clients.

- API keys (fallback and service clients): API-key storage and lookup are centralized in [app/redis.py](../app/redis.py) via `get_api_key_email`, `set_api_key`, and `delete_api_key` helpers. Behavior:
  - When `API_KEY_HMAC_KEY` is configured, API keys are HMAC-SHA256 hashed before lookup/storage.
  - If no secret is configured, keys are stored and looked up as written; enabling hashing is recommended for production. With a secret configured, an entry stored as written does not resolve; `bin/api_key.py rehash` converts such entries to digests.

Testing / local development:

- When `settings.testing` is enabled, the app will map requests to a testing user only when an explicit `X-TESTING-AUTH` header is supplied. This prevents local `.env` values (such as `TESTING_EMAIL`) from silently altering auth behavior during test runs.

## Framework and models

- Built on FastAPI (https://fastapi.tiangolo.com) and spaCy (https://spacy.io).
  - Large spaCy models are recommended. Smaller models work but may increase false positives. Transformer models can help, but not all include NER; those code paths would need disabling or alternative NER solution needs to be integrated.
  - Change models via the `MODELS` setting and align `pyproject.toml`; see [Changing spaCy models](./configuration.md#changing-spacy-models) and [Core settings](./configuration.md#core-settings).

## Rule Engine Algorithm

The rule engine operates as follows:

- A shallow but strict check is performed via SQL on the in-memory SQLite database to find potential matching rules. This is handled in [app/db.py](../app/db.py) (`fetch_rules`).
- If no rules match, a less strict check is performed, also via SQL, to broaden the candidate set (see `fetch_rules` with `suffix_check=True` in [app/db.py](../app/db.py)).
- Once candidate rules are found, they are iterated over and evaluated for applicability in `RuleCheck.handle()` and related methods in [app/rule_check.py](../app/rule_check.py).
- The rule checks are performed by relevant logic in [app/rule_engine/matchers/pattern.py](../app/rule_engine/matchers/pattern.py), which includes pattern (`check_pattern`), phrase (`is_phrase_match`) and word (`is_word_match`) matching.
- When a rule matches, the involved tokens are skipped for subsequent checks, preventing overlapping rules from triggering multiple times (see `skip_token` returned by the rule checks)
- Additional rules are applied to ensure alternatives are grammatically correct and to generate appropriate gendered noun variations. This logic is found in [app/alternatives_engine/utils.py](../app/alternatives_engine/utils.py) (`build_french_adjective_alternatives`) and related helpers in [app/alternatives.py](../app/alternatives.py).
- However, it is also possible for the client to do an additional request to use an LLM to make alternatives grammatically correct via the route `POST /v1.0/rephrase` (see [app/routes/rephrase.py](../app/routes/rephrase.py)).

## Witty GPT Algorithm

Witty GPT is an input/output guardrail, see [Guardrails](./guardrails.md).

- Input: the inclusive-language guidance, with the gender forms the config asks for, goes into the system message ([app/guidance.py](../app/guidance.py), `guidance()` and `merge_guidance()`)
- Output: the model's answer is checked by the standard rule engine with the inclusive-language categories disabled; it fails when at least `threshold` findings have alternatives ([app/guardrail.py](../app/guardrail.py), `review()`)
- Reask: on a fail, `ReviewPrompt` ([app/review_prompt.py](../app/review_prompt.py)) writes the message that has the model apply the alternatives
- [app/routes/guardrail.py](../app/routes/guardrail.py) and [app/routes/guardrail_litellm.py](../app/routes/guardrail_litellm.py) expose these without calling a model; [app/routes/prompt.py](../app/routes/prompt.py) (`/v1.0/write`) runs all three with the model calls

## POS tagging corrections

- spaCy may misclassify POS for certain tokens. See [app/model.py](../app/model.py) (`_fetch_word_type()`) for heuristic fixes used by the rule engine.
  - Longer-term: consider (re)training/finetuning on project-specific vocabulary; see [training_data/](../training_data/).

## LanguageTool integration

- Works with public or self-hosted LanguageTool; configure via `LANGUAGETOOL_*`; see [LanguageTool](./configuration.md#languagetool).
  - Project-specific ignore words live in [languagetool/](../languagetool/). A historical update script exists and could be restored: https://github.com/witty-works/nlp_api/commit/125712651446308a27fee4d7c69c918f3e682ee5

## Context checker (false-positive reduction)

- Supports local SetFit models (CPU, shared memory) or a remote API; see [Context Checker](./configuration.md#context-checker).
  - Models reside under [models/context_aware_model/<lang>/](../models/context_aware_model/). Utilities: [bin/download_from_huggingface.py](../bin/download_from_huggingface.py), [bin/convert_to_cpu.py](../bin/convert_to_cpu.py), [bin/test_cpu.py](../bin/test_cpu.py).

## Data initialization and storage

- In-memory SQLite rules load at startup from [database/dump.sql](../database/dump.sql) (default) or [database/db.sqlite3](../database/db.sqlite3) based on `IMPORT_FROM_DUMP`; see [Core settings](./configuration.md#core-settings).
  - See [app/db.py](../app/db.py) and [app/startup.py](../app/startup.py) for initialization details.

## Privacy and logging

- Context is sanitized (emails/URLs/numbers) before logging and error reporting; see [Privacy and logging](#privacy-and-logging).
  - Optional request/response logging and metrics use Redis; see [Redis](./configuration.md#redis) and [Core settings](./configuration.md#core-settings). Relevant code: [app/privacy_filter.py](../app/privacy_filter.py), [app/redis.py](../app/redis.py).

---

## See Also

- [Configuration & Environment Variables](./configuration.md) - Configuration details and defaults
- [API Endpoints](./api.md) - Endpoint specifications
- [Database Seed (dump.sql)](./database-seed.md) - Rules database and initialization
- [Training Data & Lookups](./training-data.md) - Language resources and models
- [Gender-inclusive forms in German and French](./gender-forms.md) - Tokenizer adjustments and the gender format algorithms
- Back to [📋 Documentation Index](../README.md#documentation-index)
