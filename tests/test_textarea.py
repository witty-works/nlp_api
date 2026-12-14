"""The /textarea page as this API hosts it.

The editor component the page loads is tested where it is built (the
browser-extension repository, packages/editor); these cover what is decided
here: that the page is opt-in, how it sits behind the key gate, what it serves
without its script, and the page's own contract with the API.
"""

import base64
import hashlib
import importlib.util
import io
import json
import re
import tarfile
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app, context
from app.route_table import registered_routes
from app.routes.textarea import PAGE, PAGE_SCRIPT
from app.settings import Settings

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def textarea(monkeypatch, tmp_path):
    """Turn the page on, with a stand-in for the editor script."""
    bundle = tmp_path / "witty-editor.js"
    bundle.write_text("window.WittyEditor = {mount() {}};")
    monkeypatch.setattr("app.routes.textarea.EDITOR_BUNDLE", bundle)
    monkeypatch.setattr(context.settings, "textarea_enabled", True)

    return bundle


@pytest.fixture
def key_gate(monkeypatch):
    context.redis.set_api_key("textarea-key", "default@gmail.com")
    monkeypatch.setattr(context.settings, "require_api_key", True)


def test_off_by_default():
    """A deployment that did not ask for the page does not serve it."""
    assert context.settings.textarea_enabled is False

    with TestClient(app) as client:
        assert client.get("/textarea").status_code == 404
        assert client.get("/textarea/witty-editor.js").status_code == 404


def test_off_is_not_public(key_gate):
    """Behind the gate a disabled page is closed like any unknown path."""
    with TestClient(app) as client:
        assert client.get("/textarea").status_code == 401
        assert client.get("/textarea/witty-editor.js").status_code == 401


def test_page_and_script(textarea):
    with TestClient(app) as client:
        response = client.get("/textarea")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert '<script src="/textarea/witty-editor.js"></script>' in response.text

        response = client.get("/textarea/witty-editor.js")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/javascript")
        assert response.text == textarea.read_text()


def test_public_when_on_and_checks_still_gated(textarea, key_gate):
    """On is enough: the page loads without a key or a PUBLIC_PATHS entry."""
    body = {"text": "Hey guys, the chairman will be late."}
    assert "/textarea" not in context.settings.public_paths

    with TestClient(app) as client:
        assert client.get("/textarea").status_code == 200
        assert client.get("/textarea/witty-editor.js").status_code == 200

        # The page is open, the checks it makes are not.
        assert client.post("/v2.4/check", json=body).status_code == 401
        response = client.post(
            "/v2.4/check", json=body, headers={"x-key": "textarea-key"}
        )
        assert response.status_code == 200

        # Exact paths only, as for PUBLIC_PATHS.
        assert client.get("/textarea/other.js").status_code == 401


def test_missing_script_says_how_to_install_it(textarea):
    """Enabled without the script: an explanation, not a broken editor."""
    textarea.unlink()

    with TestClient(app) as client:
        response = client.get("/textarea")
        assert response.status_code == 503
        assert "bin/fetch_editor.py" in response.text

        assert client.get("/textarea/witty-editor.js").status_code == 404


def test_csp_lets_the_page_run_and_nothing_else(textarea):
    """No inline or third-party script, requests only to this server, not
    framed."""
    with TestClient(app) as client:
        csp = client.get("/textarea").headers["content-security-policy"]
        api_csp = client.get("/health").headers["content-security-policy"]

    directives = dict(
        (part.split()[0], part.split()[1:]) for part in csp.split(";") if part.strip()
    )
    assert directives["script-src"] == ["'self'"]
    assert directives["connect-src"] == ["'self'"]
    assert directives["frame-ancestors"] == ["'none'"]
    # The editor injects its styles; the popover shows its inline logo and
    # the learning-bite pictures.
    assert "'unsafe-inline'" in directives["style-src"]
    assert {"data:", "https://www.witty.works"} <= set(directives["img-src"])
    # The page has no inline script left to allow.
    assert "<script>" not in PAGE
    # The API's own policy allows no inline script either; only /docs has
    # one of its own.
    assert "'unsafe-inline'" not in api_csp.split("script-src")[1].split(";")[0]


def test_page_structure_for_assistive_technology():
    """What axe and a screen reader need from the page's own markup; the
    editor and its popover are checked where they are built."""
    assert '<html lang="en">' in PAGE
    assert PAGE.count("<main>") == 1

    # Every field has a visible label pointing at it.
    for field in re.findall(r"<(?:input|textarea|select)\b[^>]*>", PAGE):
        field_id = re.search(r'id="([^"]+)"', field).group(1)
        assert f'<label for="{field_id}">' in PAGE, field_id

    # Results are announced rather than only drawn.
    for region in ("status", "write-status"):
        assert f'<output id="{region}" aria-live="polite">' in PAGE

    # Strike-through and colour are spoken as words, new tabs are announced.
    script = page_script()
    assert 'hidden(op === "insert" ? "added: " : "removed: ")' in script
    assert 'hidden(" (opens in a new tab)")' in script


def test_page_explains_itself_and_where_to_get_a_key(textarea):
    """What a first-time visitor needs: what it is for, how the key is
    handled, and whom to ask for one."""
    with TestClient(app) as client:
        page = client.get("/textarea").text

    assert '<a href="https://witty.works">Witty Works</a>' in page
    assert "What you can use it for" in page
    assert '<a href="#get-a-key">Request one</a>' in page
    assert (
        '<a href="mailto:api@witty.works?subject=API%20key%20request">'
        "api@witty.works</a>"
    ) in page
    # The hints are tied to their fields for screen readers.
    for hint in ("api-key-help", "prompt-help"):
        assert re.search(rf'aria-describedby="[^"]*\b{hint}\b[^"]*"', page)
        assert f'id="{hint}"' in page


def test_the_contact_is_the_deployments(textarea, monkeypatch):
    """A self-hosted page names its own contact, or none."""
    monkeypatch.setattr(context.settings, "textarea_contact", 'keys@example.org"><b>')
    with TestClient(app) as client:
        page = client.get("/textarea").text
    assert "api@witty.works" not in page
    assert "keys@example.org&quot;&gt;&lt;b&gt;" in page
    assert "<b>" not in page

    monkeypatch.setattr(context.settings, "textarea_contact", "")
    with TestClient(app) as client:
        page = client.get("/textarea").text
    assert "get-a-key" not in page
    assert "mailto:" not in page


def page_script() -> str:
    return PAGE_SCRIPT.read_text(encoding="utf-8")


def test_the_key_goes_only_into_x_key():
    """The key is typed into a password field and sent as a header, and the
    page itself keeps it nowhere else."""
    field = re.search(r'<input\s[^>]*id="api-key"[^>]*>', PAGE).group(0)
    assert 'type="password"' in field
    assert 'autocomplete="off"' in field
    assert "value=" not in field

    script = page_script()
    for storage in ("localStorage", "sessionStorage", "document.cookie", "indexedDB"):
        assert storage not in script

    # Read from the field for each request and passed on as the header; the
    # editor component gets it through setApiKey.
    assert '"x-key": apiKey.value' in script
    assert "editor.setApiKey(apiKey.value)" in script


def test_the_page_calls_routes_that_exist():
    """Every API path the page fetches is a route of this API, with the
    method the page uses (GET where a fetch names none)."""
    calls = re.findall(r'fetch\("(/[^"]+)"(, \{[^}]*\})?', page_script())
    assert calls, "the page fetches nothing"

    methods = {}
    for prefix, route in registered_routes(app):
        methods.setdefault(prefix + route.path, set()).update(
            getattr(route, "methods", set())
        )
    for path, options in calls:
        method = "POST" if 'method: "POST"' in options else "GET"
        assert method in methods.get(path, set()), (path, method)


def load_fetch_editor():
    spec = importlib.util.spec_from_file_location(
        "fetch_editor", ROOT / "bin" / "fetch_editor.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def tarball(files: dict[str, bytes]) -> bytes:
    """An npm package tarball: everything under package/."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(f"package/{name}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))

    return buffer.getvalue()


def integrity(data: bytes) -> str:
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()


def fake_registry(data: bytes):
    requested = []

    @contextmanager
    def opener(url, timeout):
        # Always bounded, so a stalled registry cannot hang a Docker build.
        assert timeout
        requested.append(url)
        yield io.BytesIO(data)

    opener.requested = requested
    return opener


def test_fetch_editor_installs_the_pinned_package(tmp_path):
    fetch_editor = load_fetch_editor()
    package = tarball(
        {
            "dist/witty-editor.js": b"editor",
            "LICENSE": b"MIT",
            "README.md": b"not installed",
        }
    )
    registry = fake_registry(package)

    fetch_editor.download(
        "@witty-works/editor", "2.0.0", integrity(package), tmp_path, registry
    )
    assert registry.requested == [
        "https://registry.npmjs.org/@witty-works/editor/-/editor-2.0.0.tgz"
    ]
    assert (tmp_path / "witty-editor.js").read_bytes() == b"editor"
    # The package's licence stands in for notices it does not ship yet.
    assert (tmp_path / "witty-editor.js.LICENSE.txt").read_bytes() == b"MIT"
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "witty-editor.js",
        "witty-editor.js.LICENSE.txt",
    ]


def test_fetch_editor_prefers_the_bundled_notices(tmp_path):
    fetch_editor = load_fetch_editor()
    package = tarball(
        {
            "dist/witty-editor.js": b"editor",
            "dist/witty-editor.js.LICENSE.txt": b"all bundled notices",
            "LICENSE": b"MIT",
        }
    )

    fetch_editor.download(
        "@witty-works/editor",
        "2.0.1",
        integrity(package),
        tmp_path,
        fake_registry(package),
    )
    notices = tmp_path / "witty-editor.js.LICENSE.txt"
    assert notices.read_bytes() == b"all bundled notices"


def test_fetch_editor_refuses_anything_but_the_pin(tmp_path):
    fetch_editor = load_fetch_editor()
    package = tarball({"dist/witty-editor.js": b"editor", "LICENSE": b"MIT"})
    tampered = tarball({"dist/witty-editor.js": b"something else", "LICENSE": b"MIT"})

    with pytest.raises(fetch_editor.FetchError, match="does not match"):
        fetch_editor.download(
            "@witty-works/editor",
            "2.0.0",
            integrity(package),
            tmp_path,
            fake_registry(tampered),
        )
    assert not any(tmp_path.iterdir())

    # A package without the script is refused too, however it hashes.
    empty = tarball({"LICENSE": b"MIT"})
    with pytest.raises(fetch_editor.FetchError, match="dist/witty-editor.js"):
        fetch_editor.download(
            "@witty-works/editor",
            "2.0.0",
            integrity(empty),
            tmp_path,
            fake_registry(empty),
        )
    assert not any(tmp_path.iterdir())


def test_fetch_editor_is_pinned():
    """The pin file names an exact version and its sha512, not a range or tag.
    A beta, the editor's release candidate, is an exact version too."""
    fetch_editor = load_fetch_editor()
    assert re.fullmatch(r"\d+\.\d+\.\d+(-beta\.\d+)?", fetch_editor.VERSION)
    assert fetch_editor.INTEGRITY.startswith("sha512-")


def test_editor_versions_order_betas_before_their_release():
    """A beta comes before the release it names, which `sort -V` gets wrong."""
    key = load_fetch_editor().version_key
    ordered = [
        "2.8.0",
        "2.9.0-beta.1",
        "2.9.0-beta.2",
        "2.9.0-beta.10",
        "2.9.0",
        "2.10.0",
    ]
    assert sorted(reversed(ordered), key=key) == ordered


@pytest.mark.parametrize("version", ["2.9", "2.9.0-rc.1", "v2.9.0", "2.9.0-beta"])
def test_editor_version_key_refuses_other_forms(version):
    with pytest.raises(ValueError):
        load_fetch_editor().version_key(version)


@pytest.mark.parametrize(
    "candidate, newer",
    [
        ("2.9.0", True),
        ("2.9.0-beta.2", True),
        ("2.9.0-beta.1", False),
        ("2.8.0", False),
    ],
)
def test_fetch_editor_newer_compares_with_the_pin(monkeypatch, candidate, newer):
    """`--newer` exits 0 only for a version after the pinned one, so the editor
    pin workflow moves from a beta on to its release, and never back."""
    fetch_editor = load_fetch_editor()
    monkeypatch.setattr(fetch_editor, "VERSION", "2.9.0-beta.1")
    assert (fetch_editor.main(["--newer", candidate]) == 0) is newer


def audit_result(repository, path, ref, predicate="https://slsa.dev/provenance/v1"):
    """What `npm audit signatures --json --include-attestations` reports."""
    statement = {
        "predicate": {
            "buildDefinition": {
                "externalParameters": {
                    "workflow": {"repository": repository, "path": path, "ref": ref}
                },
                "resolvedDependencies": [{"digest": {"gitCommit": "abc123"}}],
            }
        }
    }
    payload = base64.b64encode(json.dumps(statement).encode()).decode()

    return {
        "invalid": [],
        "missing": [],
        "verified": [
            {
                "name": "@witty-works/editor",
                "version": "2.0.2",
                "attestationBundles": [
                    {
                        "predicateType": predicate,
                        "bundle": {"dsseEnvelope": {"payload": payload}},
                    }
                ],
            }
        ],
    }


def test_pin_accepts_only_our_publish_workflow():
    """Signed and attested is not enough: built by the browser-extension's
    publish workflow, from the version's own tag."""
    fetch_editor = load_fetch_editor()
    repository = "https://github.com/witty-works/browser-extension"
    workflow = ".github/workflows/publish-editor.yaml"

    def check(audit):
        return fetch_editor.check_provenance(audit, "@witty-works/editor", "2.0.2")

    assert check(audit_result(repository, workflow, "refs/tags/2.0.2")) == "abc123"

    for audit in (
        audit_result("https://github.com/someone/fork", workflow, "refs/tags/2.0.2"),
        audit_result(repository, ".github/workflows/other.yaml", "refs/tags/2.0.2"),
        audit_result(repository, workflow, "refs/heads/main"),
    ):
        with pytest.raises(fetch_editor.FetchError, match="was built by"):
            check(audit)

    # A publish attestation alone, no provenance.
    only_publish = audit_result(
        repository,
        workflow,
        "refs/tags/2.0.2",
        predicate="https://github.com/npm/attestation/tree/main/specs/publish/v0.1",
    )
    with pytest.raises(fetch_editor.FetchError, match="no verified provenance"):
        check(only_publish)

    failed = {**audit_result(repository, workflow, "refs/tags/2.0.2"), "invalid": [{}]}
    with pytest.raises(fetch_editor.FetchError, match="invalid or missing"):
        check(failed)

    # What npm 10 answers for a package it verified.
    with pytest.raises(fetch_editor.FetchError, match="needs npm 11"):
        check({"invalid": [], "missing": []})


def test_pin_writes_the_pin_file(tmp_path):
    fetch_editor = load_fetch_editor()
    path = tmp_path / "editor-pin.json"
    integrity = "sha512-" + "A" * 86 + "=="

    fetch_editor.write_pin("2.0.2", integrity, path)

    assert fetch_editor.load_pin(path) == ("2.0.2", integrity)


def test_an_unexpected_audit_answer_is_an_error_not_a_traceback():
    fetch_editor = load_fetch_editor()
    audit = audit_result(
        "https://github.com/witty-works/browser-extension",
        ".github/workflows/publish-editor.yaml",
        "refs/tags/2.0.2",
    )
    del audit["verified"][0]["attestationBundles"][0]["bundle"]["dsseEnvelope"]

    with pytest.raises(fetch_editor.FetchError, match="unexpected npm audit"):
        fetch_editor.check_provenance(audit, "@witty-works/editor", "2.0.2")


def test_an_interrupted_install_leaves_the_previous_one_whole(tmp_path):
    """Files are written aside first and moved into place together."""
    fetch_editor = load_fetch_editor()
    (tmp_path / "witty-editor.js").write_bytes(b"old script")
    (tmp_path / "witty-editor.js.LICENSE.txt").write_bytes(b"old notices")

    class Interrupted(Exception):
        pass

    real_replace = fetch_editor.os.replace

    def replace_then_fail(source, target):
        raise Interrupted

    fetch_editor.os.replace = replace_then_fail
    try:
        with pytest.raises(Interrupted):
            fetch_editor.install_atomically(
                tmp_path,
                {
                    "witty-editor.js": b"new script",
                    "witty-editor.js.LICENSE.txt": b"new",
                },
            )
    finally:
        fetch_editor.os.replace = real_replace

    assert (tmp_path / "witty-editor.js").read_bytes() == b"old script"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "witty-editor.js",
        "witty-editor.js.LICENSE.txt",
    ]


def test_script_is_revalidated_not_redownloaded(textarea):
    """no-cache so a new install is picked up, an ETag so an unchanged one
    costs a 304 rather than the whole script."""
    with TestClient(app) as client:
        response = client.get("/textarea/witty-editor.js")
        etag = response.headers["etag"]
        assert response.headers["cache-control"] == "no-cache"

        again = client.get("/textarea/witty-editor.js", headers={"If-None-Match": etag})
        assert again.status_code == 304
        assert again.content == b""

        # A weak or listed ETag, as proxies send them, counts too.
        for sent in (f"W/{etag}", f'"other", {etag}'):
            listed = client.get(
                "/textarea/witty-editor.js", headers={"If-None-Match": sent}
            )
            assert listed.status_code == 304, sent

        # The page's own script is revalidated the same way.
        page_js = client.get("/textarea/page.js")
        assert page_js.status_code == 200
        assert page_js.headers["cache-control"] == "no-cache"
        page_js_again = client.get(
            "/textarea/page.js", headers={"If-None-Match": page_js.headers["etag"]}
        )
        assert page_js_again.status_code == 304

        # A reinstall changes the ETag, and the new script is sent.
        textarea.write_text("window.WittyEditor = {mount() {}, v: 2};")
        response = client.get(
            "/textarea/witty-editor.js", headers={"If-None-Match": etag}
        )
        assert response.status_code == 200
        assert response.headers["etag"] != etag


def test_page_limits_match_the_api(textarea):
    """The page refuses what /v1.0/write would, before sending it: a prompt up
    to its limit, a text up to what Witty checks at once."""
    from app.models import WRITE_PROMPT_MAX_LENGTH

    with TestClient(app) as client:
        page = client.get("/textarea").text

    assert f'maxlength="{WRITE_PROMPT_MAX_LENGTH}"' in page
    config = json.loads(
        re.search(
            r'<script id="page-config" type="application/json">(.*?)</script>', page
        ).group(1)
    )
    # The editor splits long texts into requests the API checks whole, and a
    # prompt can rewrite as much as one of them.
    assert config["checkMax"] == context.settings.text_max_length
    assert config["textMax"] == context.settings.text_max_length
    # An example text per language the switcher offers, each short enough to
    # be checked in one request and rewritten by a prompt.
    assert set(config["examples"]) == {"de", "en", "fr"}
    for example in config["examples"].values():
        assert 0 < len(example) <= context.settings.text_max_length
    assert re.findall(r'<option value="([a-z]+)"', page) == ["auto", "de", "en", "fr"]
    script = page_script()
    assert "maxRequestLength: CONFIG.checkMax," in script
    assert "const TEXT_MAX = CONFIG.textMax;" in script
    assert "__" not in page


def page_config(page):
    return json.loads(
        re.search(
            r'<script id="page-config" type="application/json">(.*?)</script>', page
        ).group(1)
    )


def test_a_refused_key_is_told_where_to_ask(textarea, monkeypatch):
    """LLM_ALLOWED_USERS keeps a key from the language model; the page then
    says whom to ask, but only where the server has a model to grant."""
    monkeypatch.setattr(context.settings, "textarea_contact", "lukas.smith@bfh.ch")

    with TestClient(app) as client:
        config = page_config(client.get("/textarea").text)
        assert config["llmAccessRequest"] == (
            "mailto:lukas.smith@bfh.ch?subject=Access%20to%20the%20language%20model"
        )

        monkeypatch.setattr(context.settings, "textarea_contact", "")
        assert page_config(client.get("/textarea").text)["llmAccessRequest"] == ""

    script = page_script()
    # What the key may do comes from /v2.0/features, not from inferring it.
    assert 'fetch("/v2.0/features", { headers })' in script
    assert "(await features.json()).features?.llm ?? capability" in script
    assert "if (llm.available && CONFIG.llmAccessRequest) {" in script
    # Both the checkbox and the prompt say so, before anything is run, next
    # to their labels and read out with them.
    assert "for (const note of [aiNote, promptNote]) {" in script
    assert "llmRefusal(note);" in script
    checkbox = re.search(r'<span class="checkbox">.*?</span>\s*</span>', PAGE, re.S).group(0)
    assert 'id="ai-suggestions-note"' in checkbox
    assert 'aria-describedby="ai-suggestions-note ai-suggestions-help"' in PAGE
    label_row = re.search(r'<span class="label-row">.*?</span>\s*</span>', PAGE, re.S).group(0)
    assert '<label for="prompt">' in label_row
    assert 'id="prompt-note"' in label_row
    assert 'aria-describedby="prompt-note prompt-help"' in PAGE
    # Refused anyway (access changed since): the key is checked again.
    assert "if (response.status === 403) await checkApiKey();" in script


def test_the_page_says_what_this_server_offers():
    """Asked without a key, so it shows before one is entered; hidden until
    the server has answered."""
    block = re.search(r'<div id="server-features".*?</div>', PAGE, re.S).group(0)
    assert "hidden" in block
    assert "<ul></ul>" in block
    assert ".help[hidden] {" in PAGE

    script = page_script()
    assert 'fetch("/v2.0/features")\n' in script
    # Every language the menu offers is listed, missing ones too, by the
    # names the menu shows; then spelling and grammar, and the model.
    assert "[...langSelect.options]" in script
    assert 'option.value !== "auto"' in script
    assert "loaded.includes(option.value)" in script
    for wording in ('"Spelling and grammar"', '"AI suggestions and prompts"'):
        assert wording in script
    assert '(available ? "available" + mark : "not available")' in script
    # The model is marked: available here does not mean for every key.
    assert '["AI suggestions and prompts", features.llm.available, "*"]' in script
    assert 'id="server-features-note" hidden' in PAGE
    assert "depends on its permissions" in PAGE
    # The checkbox sits right below the list it belongs to.
    assert PAGE.index('id="server-features"') < PAGE.index('id="ai-suggestions"')
    assert PAGE.index('id="ai-suggestions"') < PAGE.index('id="api-key"')


def test_a_prompt_run_is_one_at_a_time_and_keeps_the_editor_still():
    script = page_script()
    # Ctrl/Cmd+Enter submits past a disabled button, so the handler checks.
    assert "if (run.disabled || !prompt.value.trim()) return;" in script
    # Typing during a run would be overwritten by the answer.
    assert "editor.editor.setEditable(keyValid && !running);" in script
    assert "running = true;" in script
    # The draft is checked with the editor's own settings.
    assert "editor.getSettings().config" in script
    # The help text is added to the editor's own hint, not put in its place.
    assert 'describedBy: "editor-help"' in script
    assert "aria-describedby" not in script


def test_imprint_link_is_the_deployments(textarea, monkeypatch):
    """No imprint unless configured; a web address only."""
    with TestClient(app) as client:
        assert "Imprint" not in client.get("/textarea").text

        monkeypatch.setattr(
            context.settings,
            "textarea_imprint_url",
            "https://www.witty.works/impressum",
        )
        page = client.get("/textarea").text
        assert '<a href="https://www.witty.works/impressum">Imprint</a>' in page

        monkeypatch.setattr(
            context.settings, "textarea_imprint_url", "javascript:alert(1)"
        )
        page = client.get("/textarea").text
        assert "Imprint" not in page
        assert "javascript:" not in page


@pytest.fixture
def imprint_file(textarea, monkeypatch, tmp_path):
    imprint = tmp_path / "imprint.md"
    imprint.write_text(
        "# Impressum\n\nBerner Fachhochschule, [Kontakt](mailto:dsl@bfh.ch)\n\n"
        '<script>alert(1)</script>\n\n[click](javascript:alert(1))\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(context.settings, "textarea_imprint_file", str(imprint))

    return imprint


def test_imprint_from_a_markdown_file(imprint_file):
    """A deployment with no imprint page of its own gets one rendered here,
    linked from the footer."""
    with TestClient(app) as client:
        page = client.get("/textarea").text
        assert '<a href="/textarea/imprint">Imprint</a>' in page

        response = client.get("/textarea/imprint")
        assert response.status_code == 200
        assert '<html lang="en">' in response.text
        assert "<h1>Impressum</h1>" in response.text
        assert '<a href="mailto:dsl@bfh.ch">Kontakt</a>' in response.text
        assert response.headers["content-security-policy"].startswith(
            "default-src 'self'"
        )


def test_imprint_file_cannot_put_a_script_on_the_page(imprint_file):
    with TestClient(app) as client:
        imprint = client.get("/textarea/imprint").text
        assert "<script>" not in imprint
        assert "&lt;script&gt;" in imprint
        assert 'href="javascript:' not in imprint


def test_imprint_is_public_only_where_there_is_one(textarea, key_gate, monkeypatch, tmp_path):
    with TestClient(app) as client:
        # Without a file it is an unknown path, closed like any other.
        assert client.get("/textarea/imprint").status_code == 401

        imprint = tmp_path / "imprint.md"
        imprint.write_text("Imprint", encoding="utf-8")
        monkeypatch.setattr(context.settings, "textarea_imprint_file", str(imprint))
        assert client.get("/textarea/imprint").status_code == 200


def test_imprint_without_a_file_is_not_found(textarea):
    with TestClient(app) as client:
        assert client.get("/textarea/imprint").status_code == 404


def test_imprint_misconfiguration_stops_the_start(monkeypatch, tmp_path):
    """Both an address and a file, or a file that is not there."""
    imprint = tmp_path / "imprint.md"
    imprint.write_text("Imprint", encoding="utf-8")

    monkeypatch.setenv("TEXTAREA_IMPRINT_FILE", str(imprint))
    monkeypatch.setenv("TEXTAREA_IMPRINT_URL", "https://www.witty.works/impressum")
    with pytest.raises(ValueError, match="both set"):
        Settings.factory()

    monkeypatch.delenv("TEXTAREA_IMPRINT_URL")
    monkeypatch.setenv("TEXTAREA_IMPRINT_FILE", str(tmp_path / "missing.md"))
    with pytest.raises(ValueError, match="cannot be read"):
        Settings.factory()


def test_ai_suggestions_are_off_until_ticked():
    """Each AI suggestion is an LLM request, so the editor starts without
    them; the page's own checkbox turns them on, kept in step with the
    editor's settings panel, and only for a key the server lets use the LLM."""
    script = page_script()

    assert "llmAlternatives: false" in script
    assert "editor.updateSettings({ llmAlternatives: aiSuggestions.checked })" in script
    assert "aiSuggestions.checked = next.llmAlternatives" in script
    # The server reports what the key may do with the language model.
    assert 'fetch("/v2.0/auth"' in script

    box = re.search(r'<input\s[^>]*id="ai-suggestions"[^>]*>', PAGE).group(0)
    assert 'type="checkbox"' in box
    assert "disabled" in box


def test_nothing_can_be_typed_or_run_without_a_working_key():
    """The editor, the prompt and its button stay disabled until /v2.0/auth
    accepts the key, and are disabled again when it is changed to one that
    does not work. The prompt and AI suggestions also need the key to be
    allowed the language model."""
    script = page_script()

    assert "const llmUsable = keyValid && llm.allowed;" in script
    assert "prompt.disabled = !llmUsable;" in script
    assert "run.disabled = !llmUsable || running;" in script
    assert "aiSuggestions.disabled = !llmUsable;" in script
    # Applied once before any key is checked, so the page starts disabled.
    startup = "// Disabled until a key is checked and works.\napplyInputState();"
    assert script.index(startup) > script.index("const TEXT_MAX")


def test_a_missing_key_is_said_where_it_cannot_be_missed(textarea):
    """The introduction says a key is needed, and a notice above the editor
    says so until a working one is entered, with where to get one."""
    with TestClient(app) as client:
        page = client.get("/textarea").text

    assert "Using it needs an API key." in page
    notice = re.search(r'<output id="key-required".*?</output>', page, re.S).group(0)
    assert "Enter your API key above to use this" in notice
    assert 'href="#get-a-key"' in notice

    script = page_script()
    assert "keyRequired.hidden = keyValid;" in script


def test_a_placeholder_left_unfilled_stops_the_page(monkeypatch):
    """A new placeholder that render_page does not fill in would show as text
    on the page; it fails instead."""
    from app.routes import textarea as module

    monkeypatch.setattr(module, "PAGE", module.PAGE + "__NEW_LIMIT__")
    module._render_page.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="__NEW_LIMIT__"):
            module.render_page(context.settings)
    finally:
        module._render_page.cache_clear()


@pytest.mark.parametrize(
    "accept_language,selected",
    [
        (None, "en"),
        ("de-CH,de;q=0.9,en;q=0.8", "de"),
        ("fr-FR,fr;q=0.9", "fr"),
        ("en-US,en;q=0.9,de;q=0.8", "en"),
        # The first the page offers, by weight; others are passed over.
        ("it,de;q=0.5", "de"),
        ("de;q=0,fr;q=0.2", "fr"),
        ("es", "en"),
    ],
)
def test_the_text_language_follows_the_browser(textarea, accept_language, selected):
    """English unless the browser prefers German or French; the page opens with
    that language chosen, so its example is the one shown."""
    headers = {"accept-language": accept_language} if accept_language else {}
    with TestClient(app) as client:
        response = client.get("/textarea", headers=headers)

    # Contains rather than equals: the CORS middleware adds Origin.
    assert "Accept-Language" in response.headers["vary"].split(", ")
    chosen = re.findall(r'<option value="([a-z]+)" selected>', response.text)
    assert chosen == [selected]
