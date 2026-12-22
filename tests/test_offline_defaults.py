"""The API makes no connection its operator has not configured: the libraries
that would fetch something on their own start offline (docs/configuration.md,
"Outbound connections")."""

import json
import os
import subprocess
import sys
from pathlib import Path

OFFLINE = {
    "HF_HUB_OFFLINE": "1",
    "USE_HUB_KERNELS": "0",
    "LITELLM_OFFLINE_MODE": "true",
}

PROBE = """
import json, os
import app  # noqa: F401
import litellm
from litellm.litellm_core_utils.get_model_cost_map import get_model_cost_map_source_info
print(json.dumps({
    "env": {name: os.environ.get(name) for name in %r},
    "cost_map": get_model_cost_map_source_info()["source"],
}))
"""


def run_probe(env: dict) -> dict:
    """Import the API in a fresh process, as gunicorn does, with `env`."""
    result = subprocess.run(
        [sys.executable, "-c", PROBE % list(OFFLINE)],
        env=env,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
        timeout=300,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


def clean_env() -> dict:
    return {name: value for name, value in os.environ.items() if name not in OFFLINE}


def test_libraries_start_offline():
    probe = run_probe(clean_env())

    assert probe["env"] == OFFLINE
    # LiteLLM uses its bundled table instead of downloading it from GitHub.
    assert probe["cost_map"] == "local"


def test_an_operator_can_switch_them_back_on():
    env = clean_env() | {
        "HF_HUB_OFFLINE": "0",
        "USE_HUB_KERNELS": "1",
        "LITELLM_OFFLINE_MODE": "false",
        # Keeps the probe itself from downloading the table.
        "LITELLM_LOCAL_MODEL_COST_MAP": "true",
    }

    probe = run_probe(env)

    assert probe["env"] == {
        "HF_HUB_OFFLINE": "0",
        "USE_HUB_KERNELS": "1",
        "LITELLM_OFFLINE_MODE": "false",
    }
