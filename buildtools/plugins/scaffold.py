from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from buildtools import ROOT
from buildtools.errors import VelesError
from buildtools.plugins.api import PAYLOAD_TYPES
from buildtools.plugins.catalog import PLUGIN_CATEGORIES

TEMPLATE_ROOT = Path(__file__).parent / "templates"


@dataclass(frozen=True)
class ScaffoldResult:
    plugin_id: str
    path: Path
    files: tuple[Path, ...]
    selection: str
    dry_run: bool


def _class_name(name: str) -> str:
    return "".join(part.capitalize() for part in name.split("_"))


def _selection(category: str, name: str) -> str:
    if category == "arsenal":
        return f'[plugins]\narsenal = ["{name}"]'
    if category == "pipeline":
        return f'[plugins]\npipeline = ["{name}"]'
    return f'[plugins]\n{category} = "{name}"'


def _render(template: str, values: Mapping[str, str], source: Path) -> str:
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace(f"__{key}__", value)
    unresolved = [key for key in values if f"__{key}__" in rendered]
    if unresolved:
        raise VelesError(f"unresolved placeholder in plugin template: {source}")
    return rendered


def scaffold_plugin(
    category: str,
    name: str,
    *,
    display_name: str | None = None,
    core_output: str | None = None,
    payload_types: tuple[str, ...] = (),
    dry_run: bool = False,
    plugins_root: Path | None = None,
) -> ScaffoldResult:
    if category not in PLUGIN_CATEGORIES:
        choices = ", ".join(PLUGIN_CATEGORIES)
        raise VelesError(f"unsupported plugin category {category!r}; choose: {choices}")
    if not name.isascii() or not name.isidentifier():
        raise VelesError("plugin name must be an ASCII identifier")
    if display_name is not None and not display_name.strip():
        raise VelesError("plugin display name must not be empty")
    if category == "output" and core_output not in {"exe", "dll", "shellcode"}:
        raise VelesError(
            "output plugins require --core-output with exe, dll, or shellcode"
        )
    if category != "output" and core_output is not None:
        raise VelesError("--core-output is only valid for output plugins")
    if category == "processor":
        if not payload_types:
            raise VelesError("processor plugins require at least one --payload-type")
        unknown = sorted(set(payload_types) - set(PAYLOAD_TYPES))
        if unknown:
            raise VelesError(
                "unsupported processor payload type(s): " + ", ".join(unknown)
            )
        if len(payload_types) != len(set(payload_types)):
            raise VelesError("processor payload types must not contain duplicates")
    elif payload_types:
        raise VelesError("--payload-type is only valid for processor plugins")

    root = (plugins_root or ROOT / "plugins").resolve()
    target = root / category / name
    if target.exists():
        raise VelesError(f"plugin package already exists: {target}")

    template_dir = TEMPLATE_ROOT / category
    templates = tuple(sorted(template_dir.rglob("*.tmpl")))
    if not templates:
        raise VelesError(f"plugin scaffold template is missing: {template_dir}")

    resolved_display_name = display_name or name.replace("_", " ").title()
    values = MappingProxyType(
        {
            "PLUGIN_ID": f"{category}.{name}",
            "PLUGIN_MACRO": f"VELES_PLUGIN_{category}_{name}".upper(),
            "PLUGIN_NAME": name,
            "DISPLAY_NAME_LITERAL": json.dumps(resolved_display_name),
            "CLASS_NAME": _class_name(name),
            "CORE_OUTPUT": core_output or "",
            "PAYLOAD_TYPES": repr(payload_types),
        }
    )
    rendered: dict[Path, str] = {}
    for template in templates:
        relative = template.relative_to(template_dir).with_suffix("")
        rendered_relative = _render(relative.as_posix(), values, template)
        destination = target / rendered_relative
        rendered[destination] = _render(template.read_text(), values, template)

    files = tuple(rendered)
    result = ScaffoldResult(
        plugin_id=f"{category}.{name}",
        path=target,
        files=files,
        selection=_selection(category, name),
        dry_run=dry_run,
    )
    if dry_run:
        return result

    try:
        for destination, content in rendered.items():
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content)
    except OSError as exc:
        if target.exists():
            shutil.rmtree(target)
        raise VelesError(f"could not create plugin package: {exc}") from exc
    return result
