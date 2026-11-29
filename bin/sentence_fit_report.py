"""How many findings need no LLM call, and what the sentence-fit check costs.

Checks the corpus in tests/data/sentence_fit/ in-process, with LanguageTool
off, twice: the first pass with cold caches, the second warm. Prints JSON:
per pass and language the findings the check applied to, the share of them
none of whose alternatives needs a rewrite, the alternatives with an edit or
needing a rewrite, the roles of the words that made them need one, and the
median time of the whole check and of the sentence-fit part. "paragraph"
times the German paragraph that starts de.txt, about 300 characters like
the paragraph docs/deployment-sizing.md measures, though not the same text:
its first check, cold, and the median of 20 more.

Alternatives are counted before cleaning, so duplicates and alternatives
beyond ALTERNATIVES_MAX_COUNT count too.

Runs only with TESTING and ENVIRONMENT_TYPE=development, as the test suite
does. It starts the app as the tests do, so it reads the same settings,
including a local .env: whatever Redis or error reporting those name, it
connects to. It writes no files and sends nothing of its own.

    TESTING=True ENVIRONMENT_TYPE=development .venv/bin/python bin/sentence_fit_report.py
"""

import asyncio
import json
import os
import pathlib
import statistics
import sys
import time
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "data" / "sentence_fit"
LANGS = ("de", "en", "fr")


def summarize(checks: list[tuple[str, list[list], float, float]]) -> dict[str, dict]:
    """``checks`` holds per checked text its language, the verdicts of each
    finding (app/sentence_fit.py), the seconds the whole check took and the
    seconds the sentence-fit part of it took."""
    summary = {}
    for lang in dict.fromkeys(check[0] for check in checks):
        own = [check for check in checks if check[0] == lang]
        findings = [
            [verdict for verdict in verdicts if verdict is not None]
            for _, findings_verdicts, _, _ in own
            for verdicts in findings_verdicts
        ]
        findings = [verdicts for verdicts in findings if verdicts]
        verdicts = [verdict for finding in findings for verdict in finding]
        needing = [verdict for verdict in verdicts if verdict.fit == "needs_rephrase"]
        roles = Counter(
            str(role)
            for verdict in needing
            for role in dict.fromkeys(site.role for site in verdict.sites)
        )
        check_ms = statistics.median(check[2] for check in own) * 1000
        judge_ms = statistics.median(check[3] for check in own) * 1000
        summary[lang] = {
            "findings": len(findings),
            "findings_without_llm": sum(
                1
                for finding in findings
                if not any(verdict.fit == "needs_rephrase" for verdict in finding)
            ),
            "alternatives": len(verdicts),
            "with_edit": sum(1 for verdict in verdicts if verdict.fit == "repaired"),
            "needs_rephrase": len(needing),
            "roles": dict(roles.most_common()),
            "check_median_ms": round(check_ms, 3),
            "judge_median_ms": round(judge_ms, 3),
            "judge_share": round(judge_ms / check_ms, 4) if check_ms else 0.0,
        }

    return summary


async def run_pass(context, texts: dict[str, list[str]]) -> list:
    import app.rule_check as rule_check
    from app.language_processor import apply_language_rules, fetch_text
    from app.models import CheckRequestIn
    from app.version_validators import Client

    real = rule_check.judge_alternatives
    calls = []

    async def timed(*args, **kwargs):
        started = time.perf_counter()
        verdicts = await real(*args, **kwargs)
        calls.append((verdicts, time.perf_counter() - started))
        return verdicts

    rule_check.judge_alternatives = timed
    checks = []
    try:
        for lang, lines in texts.items():
            for line in lines:
                check_in = CheckRequestIn(text=line, lang=lang, client="string")
                text, language, _ = fetch_text(check_in, context.langs, context)
                calls.clear()
                started = time.perf_counter()
                await apply_language_rules(
                    Client.parse("string"),
                    check_in.config,
                    {},
                    language,
                    text,
                    context,
                    languagetool=False,
                )
                elapsed = time.perf_counter() - started
                checks.append(
                    (
                        lang,
                        [verdicts for verdicts, _ in calls],
                        elapsed,
                        sum(seconds for _, seconds in calls),
                    )
                )
    finally:
        rule_check.judge_alternatives = real

    return checks


def paragraph_timing(checks: list) -> dict:
    """The check and sentence-fit times of repeated checks of one text."""
    check_ms = statistics.median(check[2] for check in checks) * 1000
    judge_ms = statistics.median(check[3] for check in checks) * 1000
    return {
        "check_ms": round(check_ms, 3),
        "judge_ms": round(judge_ms, 3),
        "judge_share": round(judge_ms / check_ms, 4) if check_ms else 0.0,
    }


def main() -> None:
    if os.environ.get("TESTING", "").lower() not in ("1", "true") or (
        os.environ.get("ENVIRONMENT_TYPE") != "development"
    ):
        sys.exit("Run with TESTING=True ENVIRONMENT_TYPE=development, as the tests do.")

    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient

    from app.main import app

    texts = {
        lang: [
            line
            for line in (CORPUS / f"{lang}.txt").read_text().splitlines()
            if line.strip()
        ]
        for lang in LANGS
    }
    paragraph = {"de": texts["de"][:1]}
    with TestClient(app):
        context = app.state.context
        cold_paragraph = asyncio.run(run_pass(context, paragraph))
        cold = asyncio.run(run_pass(context, texts))
        warm = asyncio.run(run_pass(context, texts))
        repeated = [
            check
            for _ in range(20)
            for check in asyncio.run(run_pass(context, paragraph))
        ]
        report = {
            "paragraph": {
                "cold": paragraph_timing(cold_paragraph),
                "warm": paragraph_timing(repeated),
            },
            "cold": summarize(cold),
            "warm": summarize(warm),
        }

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
