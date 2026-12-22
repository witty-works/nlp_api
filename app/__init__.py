import os

# The API connects only to what its operator configures (docs/configuration.md,
# "Outbound connections"). These libraries would otherwise fetch something on
# their own: the Hugging Face Hub (SetFit asks it about a model's base model;
# transformers loads compute kernels from it once the `kernels` package is
# installed) and LiteLLM (its table of model prices from GitHub, among others).
# Set before any of them is imported, which is why it is here; a value in the
# process environment is kept.
OFFLINE_DEFAULTS = {
    "HF_HUB_OFFLINE": "1",
    "USE_HUB_KERNELS": "0",
    "LITELLM_OFFLINE_MODE": "true",
}

for name, value in OFFLINE_DEFAULTS.items():
    os.environ.setdefault(name, value)
