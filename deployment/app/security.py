"""Build-process secret boundaries; these are not a sandbox."""

from __future__ import annotations

import os
from typing import Any

from buildtools.config import flatten_config

from .configuration import schema_document


def build_environment() -> dict[str, str]:
    environment = os.environ.copy()
    # Bootstrap credentials belong to the API, not compilers/plugins/providers.
    environment.pop("VELES_INITIAL_PASSWORD", None)
    return environment


def profile_secrets(profile: dict[str, Any]) -> tuple[str, ...]:
    values = flatten_config(profile)
    return tuple(
        str(values[field["tomlPath"]])
        for field in schema_document()["fields"]
        if field["secret"] and values.get(field["tomlPath"]) is not None
    )
