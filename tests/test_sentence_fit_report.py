"""The summary bin/sentence_fit_report.py prints: how many findings need no
LLM call, and what the sentence-fit check costs."""

import importlib.util
import pathlib

import pytest

from app.sentence_fit import Fit, Role, Site, Verdict

REPORT = pathlib.Path(__file__).parents[1] / "bin" / "sentence_fit_report.py"


@pytest.fixture(scope="module")
def report():
    spec = importlib.util.spec_from_file_location("sentence_fit_report", REPORT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeToken:
    i = 0


def test_summarize_counts_and_times(report):
    verb = Site(FakeToken(), Role.VERB)
    checks = [
        (
            "de",
            [[Verdict(Fit.FITS), Verdict(Fit.NEEDS_REPHRASE, [verb]), None]],
            0.010,
            0.0001,
        ),
        ("de", [[Verdict(Fit.REPAIRED)]], 0.030, 0.0003),
    ]
    assert report.summarize(checks) == {
        "de": {
            "findings": 2,
            "findings_without_llm": 1,
            "alternatives": 3,
            "with_edit": 1,
            "needs_rephrase": 1,
            "roles": {"verb": 1},
            "check_median_ms": 20.0,
            "judge_median_ms": 0.2,
            "judge_share": 0.01,
        }
    }


def test_a_finding_without_verdicts_is_not_counted(report):
    # A finding about a verb: the check did not apply.
    summary = report.summarize([("en", [[None, None]], 0.01, 0.0)])
    assert summary["en"]["findings"] == 0


def test_the_report_refuses_to_run_outside_tests(report, monkeypatch):
    monkeypatch.delenv("TESTING", raising=False)
    with pytest.raises(SystemExit):
        report.main()


def test_the_corpus_has_enough_sentences():
    for lang in ("de", "en", "fr"):
        lines = (
            (REPORT.parents[1] / "tests" / "data" / "sentence_fit" / f"{lang}.txt")
            .read_text()
            .splitlines()
        )
        assert len([line for line in lines if line.strip()]) >= 50
