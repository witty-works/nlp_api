# Upgrading

What an operator has to change, or check, when moving a deployment to a newer
release of the API. Each release lists the changes that need action, with
what to set or run. Changes that need nothing from the operator are not
listed; the git history has them.

## 4.0.0

- **Dashboard 2.0.0 needs 4.0.0-rc4 or later** for its API keys (`/managed_keys`),
  the synced `teams`, `llm_requests_per_minute` and `french_gender_suffix`.
  Update this API soon after the dashboard (see below for the order): the
  dashboard retries key revocations for a day.
- **`DASHBOARD_CLIENT_ID` accepts several client ids,** comma-separated, so
  the tokens of the browser extension and of the dashboard's write page are
  both accepted. One id works as before.
- **`ENVIRONMENT_TYPE` defaults to `production`.** A deployment that never set
  it now hides the development helpers (`/debug/*`, `/lemmatize`, `/tokenize`,
  `/parse-word-types`, `/save_openapi_json` answer `404`) and `/` no longer
  redirects to `/docs`. Set `ENVIRONMENT_TYPE=development` where you want
  them, for local work only.
- **Office SSO needs a verified email domain.** The Word plugin's tokens are
  accepted only with `xms_edov: true`, and the user is taken from `email`, no
  longer from `preferred_username`. Add the optional claims `email` and
  `xms_edov` to the access token in the Entra app registration (**Token
  configuration**) before upgrading, or Office sign-in answers `403`. No
  change to the Word plugin is needed.
- **`ENVIRONMENT_TYPE` accepts only `production` or `development`.** Any
  other value (`prod`, `Production`) stops the start instead of being read as
  development, which switched production's safeguards off.
- **`LANGUAGETOOL_API` defaults to empty.** A deployment that never set it
  used LanguageTool's hosted API and sent it the text being checked; now it
  makes no spelling and grammar checks. To keep them, set `LANGUAGETOOL_API`
  to your LanguageTool server (or, knowing that it sends the text to
  LanguageTool, to `https://api.languagetoolplus.com/v2`).
- **Production refuses to start with API keys stored as written.** If Redis
  holds an API key as written (any key minted, synced or set as
  `DEFAULT_API_KEY` while `API_KEY_HMAC_KEY` was empty), a production start
  stops with a message saying how many. Set `API_KEY_HMAC_KEY` to a random
  secret, run `uv run python -m bin.api_key rehash` against the deployment's
  Redis with it, then start; see [API keys](./setup.md#api-keys). The
  commands in `bin/` are not in the image: run them from a checkout of the
  release, see [Running the commands in bin](./setup.md#running-the-commands-in-bin).
- **Production refuses to start with `TESTING` on or
  `MANAGEMENT_AUTH_ENABLED` off.** Both are for tests and local work: the
  first lets a request name its user, the second opens the management
  endpoints. Change them back, or set `ENVIRONMENT_TYPE=development` where you
  run tests.
- **`SLACK_ENABLED` needs its credentials.** With Slack on and
  `SLACK_SIGNING_SECRET` or `SLACK_BOT_TOKEN` empty, the start is refused;
  it used to serve `/slack/commands` with a placeholder signing secret.
- **Dashboard tokens need an issuer and a verified email.** With
  `DASHBOARD_CLIENT_ID` set, `DASHBOARD_ISSUER` is required (the start is
  refused without it) and every dashboard token is checked for that `iss`. A
  dashboard token is accepted only with `email_verified: true`. Deploy, in
  this order: first dashboard 2.0.0, which puts `iss` and
  `email_verified` in its tokens, then this API with `DASHBOARD_ISSUER` set.
  Tokens the dashboard issued before carry neither and are refused, so users
  sign in again.
- **Refused tokens are answered with `401`, not `403`.** An invalid or
  expired token, an unknown `x-key` at `/v2.0/auth` and a request there
  with no credential now get `401` (with
  `WWW-Authenticate: Bearer error="invalid_token"` for a token); a failure
  to fetch the issuer's keys, or Redis not answering while a token is
  verified, gets `503` with `Retry-After: 10`, where it got `400` or `403`.
  `403` is left
  for a valid credential whose user is not let in. Clients that only
  refreshed a token on `403` need to do so on `401`; the browser extension
  already does.
- **Requests have size limits.** Every endpoint refuses a body over
  `REQUEST_MAX_BYTES` (8 MiB by default) with `413`. A check refuses a
  `text` over 100000 characters, and a config list (`disabled_categories`,
  `addons`) of more than 500 entries, with `422`; `/lt/v2/check` refuses a
  `text` over 100000 characters or a `data` over 500000. `/v1.0/rephrase`
  refuses a `sentence` over 300 characters, an empty `text`, a `text` that
  is not part of the sentence and more than 50 alternatives with `422`. See
  [API](./api.md).
- **`/v1.0/rephrase` reads `start` in UTF-16 code units,** as browsers and
  the check's offsets count. Clients need no change: they already sent it
  that way, and a sentence with an emoji or another character outside the
  Basic Multilingual Plane before the flagged words is now rephrased at the
  right place.
- **`GET /settings` shows only what helps debugging.** It used to return
  the whole settings object, secrets included; now it returns the settings
  listed in `DEBUG_SETTINGS` (`app/settings.py`), with URLs shown without
  credentials, query or fragment. `GET /languagetool_api` shows its URL the
  same way. Tooling that read other fields there no longer gets them.
- **A stricter Content-Security-Policy.** Every response now allows
  scripts, styles and images from the API itself only, no inline code, and
  no framing (`frame-ancestors 'none'`). `/docs` and `/textarea` send policies
  of their own; the Swagger UI assets are pinned with Subresource Integrity
  and load from the CDN on `/docs` only.
- **An organisation's explanation is plain text.** HTML in a term
  replacement's explanation now shows as written, escaped, instead of being
  rendered, and its `url` reaches clients only if it is an `http` or `https`
  address. Remove markup from explanations before upgrading.
- **The per-user request log is gone.** `REDIS_LOG_EMAILS` and
  `GET /user/logs` no longer exist; the API no longer stores the text and
  `Authorization` header of requests from the listed emails. What earlier
  versions stored stays in Redis until deleted, with no expiry:

  ```bash
  redis-cli DEL debug_emails
  redis-cli --scan --pattern 'log-dashboard-user-email:*' | xargs -r redis-cli DEL
  ```

- **Organisation configs move to a prefixed Redis key.** They are stored
  under `dashboard-organization:<id>` instead of the bare id. Configs stored
  under the bare id are still read, so nothing breaks on upgrade; move them
  once with the migration, which touches only JSON objects naming their own
  key as `id`:

  ```bash
  uv run python -m bin.migrate_organization_keys --dry-run
  uv run python -m bin.migrate_organization_keys
  ```
- **LLM provider adapters (`LLM_PROVIDER`).** Nothing changes without it:
  the default `openai-compatible` behaves as before, including the `422`
  for a LiteLLM proxy's guardrail refusals. Behind a LiteLLM proxy, set
  `LLM_PROVIDER=litellm-proxy` so the API learns which model answered. New
  optional settings: `LLM_TASK_EXTRA_BODY`, `LLM_SERVED_MODEL_HEADER`,
  `LLM_EXPECTED_MODEL` and `LLM_MODEL_MISMATCH` (`warn` by default); an
  unknown `LLM_PROVIDER` stops the start. See
  [Choosing a language model](./llm-models.md).
- **Rephrasings are checked before they reach the user.** A rephrasing that
  undoes the swap, brings the flagged words back, changes another
  occurrence of them, rewrites the sentence or adds a word Witty flags is
  dropped, and the client offers the plain alternative. Drops are logged by
  the check's name and counted in `rephrase_dropped` with `LOG_METRICS`.
  `bin/llm_check.py` tests the configured model on known cases.
- **Rephrase and write answers name the model.** `/v1.0/rephrase` and
  `/v1.0/write` answers carry `model`: the model that answered, as the
  provider reported it, else `LLM_MODEL`. `/health` reports the same under
  `llm`, for information only; it never makes `/health` fail. Clients that
  ignore unknown fields need no change.
- **Bedrock credentials use the standard AWS names.** `AWS_KEY` and
  `AWS_SECRET_KEY` are no longer read, and setting either stops the start.
  Set `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` instead, or use an AWS
  profile or instance role; LiteLLM finds them itself. `AWS_REGION_NAME` is
  unchanged.
- **The Hugging Face libraries and LiteLLM start offline.** Unless the
  process environment sets them, the API sets `HF_HUB_OFFLINE=1`,
  `USE_HUB_KERNELS=0` and `LITELLM_OFFLINE_MODE=true`: SetFit no longer asks
  the Hugging Face Hub about a local model's base model, transformers
  downloads no GPU kernels, and LiteLLM uses the model price table, Anthropic
  beta headers and tokenizers it ships with instead of downloading them. The
  models in the image load as before. To switch one back on, set it in the
  process environment (compose `environment` or `env_file`, `docker run -e`,
  `uv run --env-file`); a plain `.env` read by the API's settings does not
  reach these libraries. See
  [Outbound connections](./configuration.md#outbound-connections).
- **`OFFICE_SSO_TENANT_ID` limits Office sign-in to the listed tenants.** It
  was ignored before. It takes directory (tenant) ids, comma-separated GUIDs;
  a token from another tenant gets `403`. Empty accepts any tenant whose email
  domain is verified, as before. If it is set, check that it lists every
  tenant whose users sign in. A value with anything but GUIDs in it
  (`common`, a domain name) or only commas stops the start: remove it, or set
  the tenant ids.
- **`SENTRY_PROFILES_SAMPLE_RATE` is the share of server processes that
  profile.** With Sentry SDK 3 it sets `profile_session_sample_rate`: a
  process it selects profiles every traced `/check` request. It used to be
  the share of traced requests profiled. Where profiling is on, check the
  value against your Sentry quota; `.env.example` sets `1.0`, every process.

---

## See Also

- [Configuration & Environment Variables](./configuration.md)
- [Setup & Deployment](./setup.md)
- Back to [📋 Documentation Index](../README.md#documentation-index)
