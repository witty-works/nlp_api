# API Endpoints

## Table of Contents

- [Core Endpoints](#core-endpoints)
- [LanguageTool-compatible API](#languagetool-compatible-api)
- [Management Endpoints](#management-endpoints)
  - [User Configuration](#user-configuration)
  - [Organization Configuration](#organization-configuration)
  - [API Key Management](#api-key-management)
- [Health & Utility Endpoints](#health--utility-endpoints)
- [Debug Endpoints](#debug-endpoints)
- [Slack Integration Endpoint](#slack-integration-endpoint)

---

The API provides several categories of endpoints for different purposes. All authenticated endpoints require either an API key (`x-key` header), OAuth2 Bearer token (`Authorization` header), or testing authentication (when `TESTING=true`). A request that carries an `x-key` is authenticated by it alone, whatever `Authorization` header comes with it: a gateway may forward its client's own token next to the key it adds for this API. More than one `x-key` header is refused with a `400`.

## Core Endpoints

These are the main endpoints for checking and rephrasing text.

| Endpoint         | Method | Auth Required | Description                                                   |
| ---------------- | ------ | ------------- | ------------------------------------------------------------- |
| `/v1.0/guardrail/input` | POST | Yes      | Add Witty's inclusive-language guidance to chat messages ([Guardrails](./guardrails.md)) |
| `/v1.0/guardrail/output` | POST | Yes     | Check a model's answer: verdict, findings and a reask message ([Guardrails](./guardrails.md)) |
| `/v1.0/guardrail/guidance` | GET | Yes | The bare guidance text, for a fixed system prompt ([Guardrails](./guardrails.md)) |
| `/v1.0/guardrail/litellm/beta/litellm_basic_guardrail_api` | POST | Yes | Both of the above in the format of LiteLLM's Generic Guardrail API ([Guardrails](./guardrails.md#litellm)) |
| `/v2.4/check`    | POST   | Yes           | Check text for inclusive language issues and get alternatives |
| `/v1.0/rephrase` | POST   | Yes           | Rephrase text using LLM (requires `llm_alternatives`)         |
| `/v1.0/write`    | POST   | Yes           | Write or change a text as a prompt says, then review it (requires `llm_alternatives`) |
| `/v2.0/auth`     | POST   | Yes           | Validate authentication and retrieve user configuration       |
| `/v2.0/categories` | GET  | No            | List the category keys `config.disabled_categories` accepts   |
| `/v2.0/config-options` | GET | No        | List the values the enumerated `config` fields accept         |
| `/v2.0/features` | GET    | Optional      | What this deployment offers, and with a key, what that key may use |

Example `/v2.4/check` request:

```bash
curl -X 'POST' \
  'http://127.0.0.1:8000/v2.4/check' \
  -H 'x-key: your-api-key' \
  -H 'Content-Type: application/json' \
  -d '{
  "text": "The chairman called the policeman.",
  "lang": "en"
}'
```

`text` is checked up to `TEXT_MAX_LENGTH` characters (1000 by default); the
rest is cut off at a word boundary and `limit_reached` says so. A `text` over
100000 characters is refused with a `422`, and so is a config list
(`disabled_categories`, `addons`) of more than 500 entries.

An alternative's `sentence_fit` says whether it fits the rest of the
sentence:

| `sentence_fit` | Meaning |
| --- | --- |
| `"fits"` | It fits as it is: no LLM call is needed |
| `"edit"` | It fits once `edit` is applied instead of `text`: no LLM call is needed |
| `"rewrite"` | Only a rewrite of the sentence by the LLM, through `/v1.0/rephrase`, makes it fit: a word outside the finding would no longer agree with it ("Les responsables" for "Le directeur" in "Le directeur est content"), it is a pronoun that would need another case ("they" in "We hired a businessman"), it is a singular that would need an article ("Fachkraft" in "Wir suchen Mitarbeiter"), or it is an alternative for an adjective that does not take the adjective's form (see below) |
| absent | Not checked: the result is about neither a noun nor an adjective, comes from a check that does not compare (French doublets, emoji, patterns), the alternative is a removal or an inspiration from the rule data, or `SENTENCE_FIT_CHECK` is off |

For a result about an adjective alone (not "Sehr geehrte"; an article may be part of it), only the alternative's own form is judged; the rules give it the adjective's form where they can, so most alternatives fit. A comparative or superlative needs one only where the sentence calls for it: before "than" or "als", after "am", or without a noun ("She is the fiercest"); "the preferred technology" for "the best technology" fits.

- German: in front of a noun every adjective of the alternative carries the ending ("pragmatische" for "zielorientierte"; "fokussiert und lösungsorientiert" is `"rewrite"`), except one that never takes one ("eine trans Frau", "ein rosa Kleid"). An adverb in the adjective table ("geradeheraus") keeps its form and is `"rewrite"` there.
- English: "more focused" or "livelier" for "fiercer than"; "focused" is `"rewrite"` there. In front of a noun a phrase is `"rewrite"` ("free of external control" for "autonomous engineers") unless the words before the adjective are adverbs ("highly independent").
- French: the adjective takes the gender and number of its noun or subject, or of the adjective it is coordinated with ("jeunes et dynamiques"); where the parse gives no gender, only the number is judged. A one-word alternative is put in that gender and number where its ending has a regular rule ("optimistes" for "confiants", "urgente" for "importante"); other words keep their form ("trans", "long", and infinitives such as "engager") and are `"rewrite"` where that form does not agree. After a feminine noun a pair is `"rewrite"` ("personnes compétents et compétentes", "personnes compétent·es"). A phrase is `"rewrite"` in front of a noun ("une jeune femme") and when it starts with "des" or "du"; a relative clause fits only after a singular noun ("une équipe qui a envie de progresser"), and a phrase starting with a word in "-ant", "se" or "ne" only after a noun ("des personnes atteignant des résultats"), not after "être"; one starting with a preposition fits ("à l'aise").

With `UNFIXED_ALTERNATIVES_AS_INSPIRATION` on, a request whose `llm_alternatives` is false gets a `"rewrite"` alternative as an inspiration (`inspiration: true`, 💡), since nothing will rewrite the sentence for it. It keeps `sentence_fit: "rewrite"`, so a client can tell it from an inspiration in the rule data and say that it fits only once the user rephrases the sentence.

`edit` is `{"start", "end", "text"}`: the change to the checked text for that
alternative, offsets in UTF-16 code units like the result's. It runs from the
first to the last word that changes, includes the alternative's `text`, and
copies the words in between ("eine erfahrene Fachkraft" for "Fachkraft" in
"Wir suchen einen erfahrenen Fachmann"). An edit never reaches into another
result; where it would, the alternative gets `"rewrite"` instead. The rules
repair:

- German: articles and adjectives in front of the noun, for an alternative
  that is a single noun already in the case the sentence needs; and verbs,
  relative pronouns and "er"/"sie"/"es" in a coordinated clause for any
  alternative ("Die Belegschaft entscheidet", "eine Fachkraft, die",
  "die Leitung … sie"). A verb's singular is made only where it is certain:
  from the verb table, a closed list of auxiliaries and modals, or the
  regular form where the stem vowel cannot change ("entscheidet", but not
  "gibt" or "fährt"). It stays a rewrite where a word would be left behind:
  a noun predicate or "als" complement ("ist Ingenieur", "arbeitet als
  Projektleiter"), a pronoun or possessive whose form does not suit the
  alternative ("sein" after "die Leitung"), a subject "sie" in another
  clause whose number changes, "alle", "zusammen" or "einander" for a
  singular, and a relative clause the parse may attach to the wrong noun.
- Any language: an alternative with a comma of its own ("Alle, die …")
  gets no edit, since the word after it would need one too.
- English: verbs in the alternative's number ("they decide", "they are",
  "they have"; past tenses and modals do not change) and the determiner
  ("The chairman" -> "They", "a chairman" -> "an officer", "this" ->
  "these", "a" dropped for a plural, "a" or "an" by the alternative's first
  sound). It stays a rewrite where a change of number would leave a word
  behind or land in a context the rules do not follow: a noun predicate,
  "there is", a partitive, a possessive "'s", other words before the noun
  ("The new chairman"), a noun after its verb, words tied to the old number
  ("its", "themselves", "each other", "in pairs", "many"), "every" or
  "each" before a plural, a collective noun, whose number varies, a
  contraction, and a first sound the spelling does not settle ("hour",
  "university", acronyms). A "he", "his" or "her" in the sentence that may
  refer to the noun keeps a rewrite too: whether it does would mean
  guessing a person's gender from the word.
- French: adjectives, participles and predicates in the alternative's gender
  and number ("La direction est contente"). For an alternative that names no
  gender ("les responsables", "spécialiste": the noun table lists it with
  both, and no article settles it) or a pair written with the user's
  separator ("la·le responsable"), they take both genders in the user's
  format: the inclusive form with the configured separator and suffix
  ("content·es", "content·e·s", "heureux·euse"), or with only binary forms
  configured both words in the plural ("contents et contentes"); with
  `gendered_roles_format` `none` they are left to a rewrite. Verbs take its
  number (regular "-er" verbs and the common irregular ones, in the present,
  imperfect, future and conditional); "il" and "elle"; a possessive that
  refers back ("prend sa décision" -> "prennent leur décision"); and an
  article outside the finding. Where a form is not certain, the alternative
  stays a rewrite: a feminine outside the regular endings ("seul", "long"),
  an inclusive form that is not settled ("vieux", "surpris"), a pair written
  out or with another separator, a verb next to an elision ("s'est",
  "n'est"), an inverted subject, a pronominal participle ("s'est lavé les
  mains"), "leur" before a consonant in the singular ("son" or "sa"), and
  any word that may refer to the noun but is not one the rules follow: a
  pronoun in another clause ("pense qu'il signera"), a stressed pronoun
  ("rentre chez lui"), "tous", a complement ("peut être content"), or a
  possessive another noun in the clause could own.

Only the words the parse links to the flagged noun are compared: its articles
and adjectives, a relative clause about it, its verb, a pronoun in a clause
coordinated with that verb, and in French the adjective or participle that
agrees with it ("est content", "s'est trompé", "semble content", "que nous
avons vus"). Words the parse does not link to the noun are not seen, so an
alternative can still need a change there: a possessive referring back
("Der Lehrer korrigiert seine Hefte"), a pronoun set off by commas ("Le
directeur, lui, décide"), or a participle the parse attaches elsewhere.

Every endpoint refuses a request body over `REQUEST_MAX_BYTES` (8 MiB by
default) with a `413`, before it is parsed.

A bearer token that is malformed, expired, for another audience or not
signed by its issuer is answered with `401` and
`WWW-Authenticate: Bearer error="invalid_token"`; a client may get a new token
and retry. `403` means the token is valid but its user is not let in: a
missing scope, a dashboard token without a verified email, or, at
`/v2.0/auth`, a user this deployment has no config for. `/v2.0/auth` answers
`401` to a request with no credential or an unknown `x-key`. `503` means the
token could not be verified, because the issuer's signing keys could not be
fetched or the API's Redis did not answer; it says nothing about the token,
so a client keeps it and retries after the `Retry-After` seconds (10).

Example `/v1.0/rephrase` request:

```bash
curl -X 'POST' \
  'http://127.0.0.1:8000/v1.0/rephrase' \
  -H 'x-key: your-api-key' \
  -H 'Content-Type: application/json' \
  -d '{
  "sentence": "The chairman called the policeman.",
  "text": "chairman",
  "start": 4,
  "alternatives": [{"text": "chair"}, {"text": "chairperson"}],
  "lang": "en",
  "config": {
    "llm_alternatives": true
  }
}'
```

`sentence` is at most 300 characters. `text`, the words the alternatives
replace from `start`, must be part of `sentence` and not empty, and `start`
within it. `start` counts UTF-16 code units, as JavaScript strings and the
check's offsets do.
At most 50 `alternatives` are accepted, each (and its `male_form` and
`female_form`) at most 300 characters; anything else is refused with a `422`.

The answer maps each alternative to its rephrased sentence in `results`, and
names in `model` the model that wrote them (as the provider reported it, else
`LLM_MODEL`).

Example `/v1.0/write` request:

```bash
curl -X 'POST' \
  'http://127.0.0.1:8000/v1.0/write' \
  -H 'x-key: your-api-key' \
  -H 'Content-Type: application/json' \
  -d '{
  "prompt": "Make it more formal.",
  "text": "Hey guys, the chairman wants the numbers by Friday."
}'
```

`/v1.0/write` is Witty GPT's managed loop, built on the [guardrail endpoints](./guardrails.md) and used by `/textarea`: Witty makes the model calls itself. It sends `prompt` and `text` to the LLM with the guidance of `/v1.0/guardrail/input` as its system prompt (an empty `text` asks for a new text from the prompt alone), checks the draft as `/v1.0/guardrail/output` does, and on a fail sends the LLM that check's reask. In the answer, `initial_response` is the draft, `reviewed_response` the reviewed text (absent when the check found nothing to fix), `check_results` what the check found in the draft, `model` the model that wrote the last of them (as the provider reported it, else `LLM_MODEL`), and `edits` a word diff from draft to reviewed text as a list of `{"op": "equal" | "insert" | "delete", "text": ...}` (joining the non-deleted parts gives the reviewed text, the non-inserted ones the draft). A `config` in the request applies to the check of the draft as it does to `/v2.4/check`, so `german_gender_ending` decides the format the review writes. `prompt` is limited to 1000 characters. `text` is limited to `TEXT_MAX_LENGTH` (1000 by default), what Witty checks at once: the result has to fit that too, so a longer text could only come back shortened, and is refused with a `422`. The model is asked to keep a draft within it; a draft is reviewed in full up to 20000 characters, and `limit_reached` says when it was longer and the rest went unchecked. An empty draft is the model failing and answered with `502`. Like `/v1.0/rephrase` it answers `403` unless the user's config has `llm_alternatives` and `LLM_ACCESS` allows them; the `/textarea` page uses it for its prompt field.

When the LLM call fails, both routes say what kind of failure it was: `503` with `Retry-After` when the provider is busy, rate limited or unreachable, `502` when its answer was cut off, and `422` when the provider refused the text. LLM providers, and gateways in front of them, can run guardrails of their own that refuse some texts, for example ones containing personal identifiers. Which texts they refuse depends on the deployment's provider, not on Witty. The `422` message is the deployment's `LLM_REFUSED_MESSAGE` if it sets one, otherwise the provider's reason if it gives one.

Example `/v2.0/categories` request:

```bash
curl 'http://127.0.0.1:8000/v2.0/categories?locale=de-DE'
```

```jsonc
{
  "categories": [
    {
      "key": "sexism",
      "label": "Sexismus",
      "parent": "gender-orientation",
      "advanced_key": "sexism_advanced",   // null where there is no variant
      "proficiency_level": "unconscious_bias"
    }
    // ...
  ],
  "groups": [{ "key": "gender-orientation", "label": "Gender + Orientation" }]
}
```

`/v2.0/auth` only reports the categories the dashboard synced into a user's
organization config, so this endpoint is how a deployment without a dashboard
tells clients what they may switch off. The list comes from the training data
and is therefore the same either way. `locale` accepts the same values as
`preferred_variants` and only affects the labels; keys and grouping do not
change. Labels are empty for categories that carry no translation.

**A category and its `advanced_key` are matched independently.** A result
comes back under whichever one fired, and disabling `sexism` leaves
`sexism_advanced` firing. One checkbox on an options page therefore has to
put **both** keys in `config.disabled_categories`:

```js
const off = [category.key, category.advanced_key].filter(Boolean);
```

Splitting them is what lets a deployment offer the stricter variant as its
own setting; the dashboard does exactly that.

No authentication: the answer is identical for everyone and says nothing about
any user. It is served with `Cache-Control: public, max-age=3600`, so clients
and any proxy can hold a copy instead of asking per user.

Example `/v2.0/config-options` request:

```bash
curl 'http://127.0.0.1:8000/v2.0/config-options'
```

```jsonc
{
  "options": {
    "german_gender_ending": {
      "values": ["/in", "/-in", "_in", "*in", ":in", "(-)", "()", "In"],
      "default": "*in",
      "labels": { "*in": "Genderstar, e.g. Expert*in" }   // one per value
    },
    "french_gender_separator": {
      "values": ["·", "·s", ".", ".s", "/", "/s"],
      "default": "·"
    },
    "french_gender_suffix": {
      "values": ["short", "full"],
      "default": "short"
    },
    "gendered_roles_format": {
      "values": ["none", "both", "inclusive_gender", "binary_gender"],
      "default": "both"
    }
  }
}
```

The `config` fields whose accepted values a client cannot guess — each is a
closed set of tokens rather than a boolean or free text. The values are read off
the request model itself, so the answer is what the running version accepts
rather than what was documented at some point. Unauthenticated and cacheable for
the same reason as the category list.

`labels` follows `locale`, and is the same wording the dashboard shows for the
same setting — both read
[training_data/config_options.json](../training_data/config_options.json),
which is copied from the dashboard's `resources/lang/*/guidelines.php`. A value
the dashboard has no wording for is returned without a label, and a client shows
the raw value.

See [Request Configuration](./request-configuration.md#gender-inclusive-formatting)
for what each value renders as.

Example `/v2.0/features` request:

```bash
curl 'http://127.0.0.1:8000/v2.0/features' -H 'x-key: your-api-key'
```

```jsonc
{
  "features": {
    "llm": { "available": true, "allowed": false, "mode": "on_demand" },
    "spelling_grammar": { "available": false },
    "languages": { "available": true, "values": ["de", "en", "fr"] }
  }
}
```

The features that differ between deployments, so a client can show or hide them instead of finding out from a refused request. `available` says whether the deployment has the feature at all. `allowed` says whether the key sent may use it; it is only there when a key was sent, and only for features some keys are refused. `values` lists what a feature offers where that is a list.

- `llm`: the language model behind `/v1.0/write`, `/v1.0/rephrase` and AI suggestions (`LLM_MODEL`). `allowed` is what `/v1.0/write` will do for the key: `LLM_ACCESS` and `LLM_ALLOWED_USERS` decide it, and so do the key's user and team configs, where a team can force `llm_alternatives` off, for a request that does not set `llm_alternatives` itself; the `/textarea` page disables its prompt and AI suggestions where it is false, and links to `TEXTAREA_CONTACT` to ask for access. `mode` says when a client asks `/v1.0/rephrase` for AI suggestions (`LLM_REPHRASE_MODE`): an alternative whose `sentence_fit` is `"fits"` or `"edit"` never needs one. With `on_demand`, a client asks when the popover opens only if none of its alternatives fits, and otherwise when the user hovers over or picks an alternative that needs a rewrite; with `on_open`, when the popover opens, for every alternative that does not fit; with `never`, not at all. A client marks the alternatives that need a rewrite, since picking one costs an LLM round trip.
- `spelling_grammar`: LanguageTool's spelling, grammar and style findings (`LANGUAGETOOL_API`); without it a check returns no orthography results.
- `languages`: the languages this server checks (`MODELS`).

Without a key the answer is the same for everyone: it is public, like the two lists above (in the default `PUBLIC_PATHS`), and served with `Cache-Control: public, max-age=300`. With a key it is `private, no-store`. A key that does not resolve is answered `401` rather than with the anonymous answer, so a client can tell a wrong key from none. The server enforces all of this on every request either way: the list is for clients to adapt, not a permission in itself. A new feature is added as a new key, so clients ignore what they do not know.

## LanguageTool-compatible API

The service also speaks the [LanguageTool HTTP API v2
protocol](https://languagetool.org/http-api/), so any LanguageTool client with
a custom-server setting — the desktop app, the browser add-on, editor plugins —
can be pointed at this API and get the Witty checks rendered as LanguageTool
matches.

The endpoints live under the `/lt` prefix so they stay apart from the
versioned native API. LanguageTool clients append `/v2/check` to the
configured server URL, so enter `https://<host>/lt` (or `https://<host>/lt/v2`
where the client expects the URL including `/v2`) as the custom server.

Some clients cannot be given a path at all. For those, set
`LANGUAGETOOL_COMPAT_ROOT=true` (off by default) and the same endpoints are
additionally served at the root, the exact path layout of a real LanguageTool
server: `/v2/check`, `/v2/languages`, and so on. This does not collide with
the native API, whose paths (`/v2.4/check`, `/v2.0/auth`) are distinct.

The desktop app's localhost mode is the strictest case: it offers no URL, path
or port input and expects a server at LanguageTool's standard local port 8081.
To serve it, enable `LANGUAGETOOL_COMPAT_ROOT` and run the API on that port —
`uvicorn app.main:app --port 8081`, or map the container port with
`8081:8000` — with nothing else (such as a real local LanguageTool server)
bound to 8081.

| Endpoint                | Method | Auth Required | Description                                          |
| ----------------------- | ------ | ------------- | ---------------------------------------------------- |
| `/lt/v2/check`          | POST   | Yes           | Check text, LanguageTool request/response format     |
| `/lt/v2/languages`      | GET    | No            | List supported languages                             |
| `/lt/v2/maxtextlength`  | GET    | No            | The check text length limit, as plain text           |
| `/lt/v2/info`           | GET    | No            | Software name and version                            |
| `/lt/v2/words`          | GET    | No            | Personal dictionary stub: always `{"words": []}`     |
| `/lt/v2/words/add`      | POST   | No            | Personal dictionary stub: always `{"added": false}`  |
| `/lt/v2/words/delete`   | POST   | No            | Personal dictionary stub: always `{"deleted": false}` |

(With `LANGUAGETOOL_COMPAT_ROOT` the same endpoints exist without the `/lt`
prefix.)

`/lt/v2/check` refuses a `text` over 100000 characters, or a `data` over
500000, with a `422`.

A LanguageTool match has one range for all its replacements. Where an
alternative has an `edit`, the match covers the finding and every edit, and
each replacement fills that whole range: an alternative with an edit gives the
edited text, any other its `text` with the words around it copied. The
underline is then wider than the flagged word. A match is never widened over
markup in `data`: an edit that would span markup is left out of the match.

Example request (form-encoded, as LanguageTool clients send it):

```bash
curl -X 'POST' \
  'http://127.0.0.1:8000/lt/v2/check' \
  --data-urlencode 'text=The chairman called.' \
  --data-urlencode 'language=en-US' \
  --data-urlencode 'apiKey=your-api-key'
```

Notes on how the protocol is mapped:

- **Authentication** uses the protocol's own `apiKey` form field (most clients
  offer a username/API-key setting next to the server URL), carrying the same
  key the `x-key` header takes on the native API; `username` is accepted but
  the key alone identifies the user. The `x-key` header and a Bearer token also
  work for clients that can send headers. An **invalid** key gets the same 401
  `AuthException` the LanguageTool server sends, so a mistyped key surfaces in
  the client; LanguageTool's `password` and `tokenV2` login styles are answered
  with a 401 explaining that only API keys are supported. A request without any
  credentials gets an empty match list rather than an error, as on the native
  endpoint. Where `REQUIRE_AUTH` is off, all of these check anonymously
  instead, mirroring LanguageTool's fall-back-to-anonymous behavior.
- `language` accepts the supported locales (`en-US`, `en-GB`, `de-DE`, `de-AT`,
  `de-CH`, `fr-FR`), bare codes (`en`, `de`, `fr`), and `auto` with optional
  `preferredVariants`. Unsupported codes get a 400; text whose language cannot
  be detected with `auto` gets an empty match list, since LanguageTool clients
  check on every edit and would surface an error each time.
- The `data` parameter (text-plus-markup JSON) is supported; markup is
  neutralized in place so returned offsets index into the original data
  stream, and matches inside markup are discarded. The desktop app's
  undocumented variants are also handled: a bare `{"text": ...}` document in
  `data` (with an empty `text` form field alongside), and `language=auto` on
  texts too short or misspelled to detect, which falls back to the first
  supported preferred variant instead of returning nothing.
- `motherTongue` maps to `config.primary_language`; `disabledCategories`
  accepts the Witty category keys (see `/v2.0/categories`), not LanguageTool's.
  The remaining rule-selection parameters (`enabledRules`, `disabledRules`,
  `enabledOnly`, `level`, `dicts`) are accepted and ignored. The
  personal-dictionary endpoints are stubs that store nothing.
- Offsets are UTF-16 code units, matching what LanguageTool's Java server
  produces and its clients expect.
- Matches carry synthetic rule IDs (`WITTY_<subcategory>`) and the Witty
  category as the rule category, so per-rule disabling in client UIs works per
  subcategory.

## Management Endpoints

These endpoints manage user and organization configurations. All require HTTP Basic authentication, on by default and configured via `MANAGEMENT_AUTH_ENABLED`, `API_DOCS_USERNAME` and `API_DOCS_PASSWORD` — see [Protecting the management endpoints](./configuration.md#protecting-the-management-endpoints).

### User Configuration

| Endpoint                             | Method | Description                                                                 |
| ------------------------------------ | ------ | --------------------------------------------------------------------------- |
| `POST /user/configs`                 | POST   | Create or update user configuration                                         |
| `GET /user/configs?email={email}`    | GET    | Retrieve user configuration by email                                        |
| `DELETE /user/configs?email={email}` | DELETE | Delete user configuration, and revoke the person's managed keys             |

Example: Store user configuration

```bash
curl -X 'POST' \
  'http://127.0.0.1:8000/user/configs' \
  -u 'admin:password' \
  -H 'Content-Type: application/json' \
  -d '{
  "email": "user@example.com",
  "organization_id": "org-123",
  "teams": ["org-123", "org-456"],
  "config": {
    "german_gender_ending": ":in",
    "preferred_variants": ["de-CH"]
  },
  "false_positives": ["DataOps", "DevOps"],
  "term_replacements": {
    "mankind": {
      "alternatives": ["humankind", "humanity"],
      "explanation": "Use gender-neutral alternatives"
    }
  }
}'
```

`organization_id` is the team whose settings apply to the person's requests. `teams` lists every team they belong to; a [managed key](#managed-api-keys) for a team works only while its team is listed and the team's own config is synced.

A term replacement's explanation is plain text. A finding from it carries the
text unchanged in `explanation.text` and HTML-escaped in
`explanation.long_text`, which clients render as HTML, so it shows as written.
Its `url` reaches clients only if it is an `http` or `https` address.

### Organization Configuration

| Endpoint                                            | Method | Description                                 |
| --------------------------------------------------- | ------ | ------------------------------------------- |
| `POST /organization/configs`                        | POST   | Create or update organization configuration |
| `GET /organization/configs?organization_id={id}`    | GET    | Retrieve organization configuration         |
| `DELETE /organization/configs?organization_id={id}` | DELETE | Delete organization configuration           |

Example: Store organization configuration

```bash
curl -X 'POST' \
  'http://127.0.0.1:8000/organization/configs' \
  -u 'admin:password' \
  -H 'Content-Type: application/json' \
  -d '{
  "id": "org-123",
  "name": "Acme Corp",
  "llm_requests_per_minute": 30,
  "config": {
    "gendered_roles_format": "inclusive_gender",
    "disabled_categories": ["age"]
  }
}'
```

`llm_requests_per_minute` is the team's share of the language model: LLM requests per minute for all its members and keys together. Past it, a request is refused with `503` and a `Retry-After`, as with `LLM_MAX_REQUESTS_PER_MINUTE`. Leave it out for no per-team limit; the deployment's own limit applies either way.

The config is stored in Redis under `dashboard-organization:{id}`, so an `id`
names an organisation and no other Redis key. One stored by an earlier version
under its bare `id` is still read, if it is a JSON object with that `id`, until
`uv run python -m bin.migrate_organization_keys` has moved it.

### API Key Management

Behind the management password (`MANAGEMENT_AUTH_ENABLED`). The key goes in the JSON body, never the URL, which access logs keep; no answer repeats it.

| Endpoint          | Body                       | Answers                                                                                                                          |
| ----------------- | -------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `POST /api_key`   | `{"api_key": …, "email": …}` | `204` once the key resolves to the email; `409` if it already belongs to another email; `422` for a key shorter than 20 characters (letters, digits, `-`, `_`) or no email |
| `DELETE /api_key` | `{"api_key": …}`           | `204` once the key is revoked; `404` if there is no such key                                                                     |

Example: Create API key

```bash
curl -X 'POST' 'http://127.0.0.1:8000/api_key' \
  -u 'admin:password' -H 'Content-Type: application/json' \
  -d '{"api_key": "'"$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"'", "email": "user@example.com"}'
```

### Managed API Keys

Keys the API mints for a client such as the dashboard, each for a person (an email) and, optionally, a team. Behind the management password too. Only the answers of creating and replacing a key contain the key itself; everywhere else a key is named by its `id`.

- **A key with a team** checks text with that team's settings and counts against the team's `llm_requests_per_minute`. It only works while the person's synced user config (`POST /user/configs`) lists the team in `teams` and the team's config (`POST /organization/configs`) is stored; without either it is refused.
- **Minting needs `API_KEY_HMAC_KEY`,** because only digests are stored. Changing that secret invalidates every managed key.
- **Several API servers must share one Redis** for managed keys and the per-team limit to hold.
- **A person may have at most 20 keys.** A replaced key counts until its grace period ends; replacing is never refused for the limit.

| Endpoint                              | Body or query                                                         | Answers                                                                                                   |
| ------------------------------------- | --------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| `POST /managed_keys`                  | `{"email", "team_id"?, "name", "source"?, "expires_at"?}`             | `201` `{"key", "details"}`; `409` with 20 keys already; `503` without `API_KEY_HMAC_KEY`; `422` for bad input |
| `GET /managed_keys`                   | `?email=` and/or `?team_id=`                                          | `200` the keys' details, never the keys                                                                   |
| `POST /managed_keys/{id}/replace`     | `{"grace_seconds": 0 \| 86400 \| 604800}`                             | `201` a new key with the same email, team, name and expiry; the old one works for the grace period, never past its own expiry; `404` if it is gone, expired or already replaced; `503` without `API_KEY_HMAC_KEY` |
| `DELETE /managed_keys/{id}`           |                                                                       | `204`, also when the key is already gone                                                                  |
| `POST /managed_keys/revoke`           | `{"email"?, "team_id"?}`, at least one                                | `200` `{"count"}` of keys revoked, including ones replaced meanwhile                                                                         |

## Health & Utility Endpoints

These endpoints provide health checks and utility functions. Most do not require authentication.

| Endpoint                      | Method | Auth Required | Description                                                                       |
| ----------------------------- | ------ | ------------- | --------------------------------------------------------------------------------- |
| `/health`                     | GET    | No            | Health check endpoint. Returns status of API and optionally external dependencies |
| `/health?check_external=true` | GET    | No            | Health check including LanguageTool connectivity                                  |
| `/`                           | GET    | No            | Root endpoint. In dev, redirects to `/docs`. In prod, returns API info            |
| `/docs`                       | GET    | Optional\*    | Interactive Swagger UI documentation                                              |
| `/openapi.json`               | GET    | No            | OpenAPI schema JSON                                                               |
| `/textarea`                   | GET    | No            | Opt-in page for checking and rewriting text by hand, see [textarea.md](./textarea.md) |

\* Requires HTTP Basic auth if `API_DOCS_AUTH_ENABLED=true`. `/openapi.json` is
served unguarded either way.

`/textarea` is off unless `TEXTAREA_ENABLED=true`; its editor script is installed separately. Setup, the LLM it can use and how its key is handled are in [textarea.md](./textarea.md).

Example health check:

```bash
curl 'http://127.0.0.1:8000/health?check_external=true'
```

Response:

```json
{
  "status": "healthy",
  "languagetool": "connected"
}
```

## Debug Endpoints

The development helpers answer `404` when `ENVIRONMENT_TYPE=production`, as
if they did not exist, and are left out of the schema there. Outside
production they are protected by `API_DOCS_AUTH_ENABLED`, which is **off** by
default. With `REQUIRE_API_KEY=true` and `API_DOCS_AUTH_ENABLED=false`, a
production request without a key gets the `401` that any other path gets
before it gets the `404`.

| Endpoint               | Method | Description                                                                    |
| ---------------------- | ------ | -------------------------------------------------------------------------------- |
| `/debug/check`         | POST   | Check text with additional debug information                                   |
| `/debug/rule`          | POST   | Test a specific rule against text                                              |
| `/debug/spacy`         | GET    | spaCy's tokens for `?text=&lang=`, with the API's own word types. `detailed=true` adds the raw tagger output |
| `/debug/displacy`      | GET    | The dependency parse of `?text=&lang=` rendered as an SVG                      |
| `/debug/german_noun`   | GET    | The declension and gendered forms the rule engine has for `?word=`             |
| `/lemmatize`           | GET    | Get lemma form of a word                                                       |
| `/tokenize`            | GET    | Tokenize text using spaCy                                                      |
| `/parse-word-types`    | GET    | Parse a `?word_types=` spec (`n\|~v\|=conj`) against `?text=`, as the rule format does |
| `/save_openapi_json`   | GET    | Export OpenAPI schema to file                                                  |

Protected by `MANAGEMENT_AUTH_ENABLED`, which is **on** by default, because both
report configuration back. Unlike the helpers above, they are served in
production too:

| Endpoint    | Method | Description                                                     |
| ----------- | ------ | ----------------------------------------------------------------- |
| `/settings` | GET    | The settings that help debug a deployment, without its secrets: `DEBUG_SETTINGS` in [app/settings.py](../app/settings.py) lists them, and URLs come without credentials or query |
| `/languagetool_api` | GET | View the LanguageTool backend URL (`LANGUAGETOOL_API`)     |

Example: Test a specific rule

```bash
curl -X 'POST' \
  'http://127.0.0.1:8000/debug/rule' \
  -u 'admin:password' \
  -H 'Content-Type: application/json' \
  -d '{
  "text": "The chairman is here.",
  "lang": "en",
  "rule": {
    "trigger": "chairman",
    "alternatives": ["chair", "chairperson"],
    "category": "gender"
  }
}'
```

Example: Lemmatize a word

```bash
curl 'http://127.0.0.1:8000/lemmatize?text=running&lang=en' \
  -u 'admin:password'
```

## Slack Integration Endpoint

Available only when `SLACK_ENABLED=true`.

| Endpoint          | Method | Auth Required   | Description                          |
| ----------------- | ------ | --------------- | ------------------------------------ |
| `/slack/commands` | POST   | Slack signature | Handles Slack `/witty` slash command |

The `/witty` command in Slack allows users to check text for inclusive language directly in Slack channels. Configure your Slack app to send slash commands to this endpoint.

---

## See Also

- [Request Configuration & Categories](./request-configuration.md) - Per-request configuration options
- [Configuration & Environment Variables](./configuration.md) - Server-side configuration and environment variables
- [Setup & Deployment](./setup.md) - Installation and deployment
- Back to [📋 Documentation Index](../README.md#documentation-index)
