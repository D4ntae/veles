from __future__ import annotations

import struct
from dataclasses import replace
from pathlib import Path

from buildtools import ROOT
from buildtools.core.api import (
    DllCore,
    DllExportTrigger,
    DllMainTrigger,
    DllNamedExportContract,
    DllReferenceExportContract,
    ExeCore,
    NativeCoreType,
)
from buildtools.errors import VelesError
from buildtools.generated import write_text_if_changed


def _source(path: Path, label: str) -> Path:
    selected = path if path.is_absolute() else ROOT / path
    selected = selected.resolve()
    if not selected.is_file():
        raise VelesError(f"{label} source does not exist: {selected}")
    return selected


def _validate_filename(filename: str, suffix: str) -> None:
    if Path(filename).name != filename or filename in {"", ".", ".."}:
        raise VelesError(f"core artifact name must be a filename: {filename!r}")
    if Path(filename).suffix.lower() != suffix:
        raise VelesError(f"core artifact name must end in {suffix}: {filename!r}")


def _reference_exports(path: Path) -> tuple[str, ...]:
    reference = path if path.is_absolute() else ROOT / path
    reference = reference.resolve()
    if not reference.is_file():
        raise VelesError(f"DLL export-contract reference does not exist: {reference}")
    data = reference.read_bytes()

    def unpack(fmt: str, offset: int):
        size = struct.calcsize(fmt)
        if offset < 0 or offset + size > len(data):
            raise VelesError(f"invalid PE export-contract reference: {reference}")
        return struct.unpack_from(fmt, data, offset)

    if len(data) < 0x40 or data[:2] != b"MZ":
        raise VelesError(f"DLL export-contract reference is not a PE: {reference}")
    pe_offset = unpack("<I", 0x3C)[0]
    if pe_offset + 24 > len(data) or data[pe_offset : pe_offset + 4] != b"PE\0\0":
        raise VelesError(
            f"DLL export-contract reference has invalid PE headers: {reference}"
        )
    machine, section_count, _, _, _, optional_size, _ = unpack(
        "<HHIIIHH", pe_offset + 4
    )
    if machine != 0x8664:
        raise VelesError("DLL export-contract reference must be x86-64")
    optional = pe_offset + 24
    if unpack("<H", optional)[0] != 0x20B or optional_size < 120:
        raise VelesError(f"DLL export-contract reference is not PE32+: {reference}")
    export_rva, export_size = unpack("<II", optional + 112)
    if not export_rva or not export_size:
        raise VelesError(f"DLL export-contract reference has no exports: {reference}")

    sections: list[tuple[int, int, int, int]] = []
    sections_offset = optional + optional_size
    for index in range(section_count):
        section = sections_offset + index * 40
        virtual_size, virtual_address, raw_size, raw_offset = unpack(
            "<IIII", section + 8
        )
        sections.append(
            (virtual_address, max(virtual_size, raw_size), raw_offset, raw_size)
        )

    def rva_offset(rva: int) -> int:
        for virtual_address, mapped_size, raw_offset, raw_size in sections:
            if virtual_address <= rva < virtual_address + mapped_size:
                delta = rva - virtual_address
                if delta < raw_size:
                    return raw_offset + delta
                break
        raise VelesError(
            f"DLL export-contract reference contains an invalid RVA: {reference}"
        )

    directory = rva_offset(export_rva)
    number_of_functions = unpack("<I", directory + 20)[0]
    number_of_names = unpack("<I", directory + 24)[0]
    address_of_names = unpack("<I", directory + 32)[0]
    if number_of_functions != number_of_names:
        raise VelesError(
            "DLL export-contract reference contains ordinal-only exports; "
            "use an explicit named contract"
        )
    if number_of_names > 65535:
        raise VelesError(
            f"DLL export-contract reference has too many exports: {reference}"
        )

    names_offset = rva_offset(address_of_names)
    names: list[str] = []
    for index in range(number_of_names):
        name_offset = rva_offset(unpack("<I", names_offset + index * 4)[0])
        end = data.find(b"\0", name_offset)
        if end < 0:
            raise VelesError(
                f"DLL export-contract reference has an invalid name: {reference}"
            )
        try:
            names.append(data[name_offset:end].decode("ascii"))
        except UnicodeDecodeError as exc:
            raise VelesError(
                f"DLL export-contract reference has a non-ASCII export: {reference}"
            ) from exc
    if not names:
        raise VelesError(
            f"DLL export-contract reference has no named exports: {reference}"
        )
    return tuple(names)


def _prepare_sideload(core: DllCore, build_dir: Path) -> DllCore:
    plan = core.sideload
    assert plan is not None
    if plan.contract is None:
        names = ()
    elif isinstance(plan.contract, DllReferenceExportContract):
        names = _reference_exports(plan.contract.reference)
    elif isinstance(plan.contract, DllNamedExportContract):
        names = plan.contract.names
    else:
        raise VelesError(
            f"unsupported DLL export contract: {type(plan.contract).__name__}"
        )
    if plan.contract is not None and (not names or len(names) != len(set(names))):
        raise VelesError("DLL sideload export contract must contain unique names")
    if plan.forward_unhandled_exports and plan.contract is None:
        raise VelesError("DLL sideload forwarding requires an export contract")
    for name in names:
        if not name or any(character in name for character in "=\r\n"):
            raise VelesError(f"invalid DLL export name: {name!r}")
    trigger = plan.trigger
    trigger_source = _source(trigger.source, "DLL sideload trigger")
    if isinstance(trigger, DllExportTrigger):
        if trigger.export_name not in names:
            raise VelesError(
                "DLL sideload trigger export is absent from the contract: "
                f"{trigger.export_name}"
            )
        if not trigger.local_symbol or any(
            character in trigger.local_symbol for character in "=\r\n"
        ):
            raise VelesError(f"invalid DLL trigger symbol: {trigger.local_symbol!r}")
    elif not isinstance(trigger, DllMainTrigger):
        raise VelesError(f"unsupported DLL sideload trigger: {type(trigger).__name__}")
    if plan.forward_unhandled_exports and plan.original_module is None:
        raise VelesError("DLL sideload forwarding requires an original module")
    if plan.original_module is not None and (
        not plan.original_module
        or any(character in plan.original_module for character in "=\r\n/\\")
    ):
        raise VelesError(f"invalid original DLL module: {plan.original_module!r}")

    lines = ["EXPORTS"]
    for name in names:
        if isinstance(trigger, DllExportTrigger) and name == trigger.export_name:
            lines.append(f"    {name}={trigger.local_symbol}")
        elif plan.forward_unhandled_exports:
            lines.append(f"    {name}={plan.original_module}.{name}")
    link_inputs = core.link_inputs
    if len(lines) > 1:
        output = build_dir.resolve() / "generated" / "core" / "exports.def"
        content = "\n".join(lines) + "\n"
        write_text_if_changed(output, content)
        link_inputs = (*link_inputs, output)
    entry_source = (
        trigger_source
        if isinstance(trigger, DllMainTrigger)
        else _source(core.entry_source, "DLL entry")
    )
    additional_sources = (
        core.additional_sources
        if isinstance(trigger, DllMainTrigger)
        else (*core.additional_sources, trigger_source)
    )
    return replace(
        core,
        entry_source=entry_source,
        additional_sources=additional_sources,
        link_inputs=link_inputs,
    )


def prepare_core(core: NativeCoreType, build_dir: Path) -> NativeCoreType:
    if isinstance(core, ExeCore):
        _validate_filename(core.filename, ".exe")
        return replace(core, entry_source=_source(core.entry_source, "EXE entry"))
    _validate_filename(core.filename, ".dll")
    if core.sideload is not None:
        return _prepare_sideload(core, build_dir)
    return replace(core, entry_source=_source(core.entry_source, "DLL entry"))
