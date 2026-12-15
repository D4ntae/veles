from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from buildtools import ROOT
from buildtools.core.api import NativeCoreType
from buildtools.generated import write_text_if_changed
from buildtools.graph import BuildGraph, _object_path
from buildtools.schema import ResolvedConfig
from buildtools.tools import ToolInfo, xwin_dir

TARGET = "--target=x86_64-pc-windows-msvc"


@dataclass(frozen=True)
class CompileUnit:
    source: Path
    object: Path
    commands: tuple[tuple[str, ...], ...]
    editor_command: tuple[str, ...] | None
    depfile: Path | None = None


@dataclass(frozen=True)
class NativeBuild:
    root: Path
    makefile: Path
    make: str
    artifact: Path
    compile_units: tuple[CompileUnit, ...]
    assembly_units: tuple[CompileUnit, ...]
    link_command: tuple[str, ...]
    link_inputs: tuple[Path, ...]
    editor_flags: tuple[str, ...]


def _tool(tools: Mapping[str, ToolInfo], name: str) -> str:
    info = tools.get(name)
    return str(info.path) if info is not None and info.path is not None else name


def _c_flags(
    include_dirs: tuple[Path, ...], generated: Path, mode: str
) -> tuple[str, ...]:
    xwin = xwin_dir().resolve()
    flags = [
        TARGET,
        f"/I{generated}",
        f"/I{ROOT / 'include'}",
        *(f"/I{path}" for path in include_dirs),
        "-imsvc",
        str(xwin / "crt" / "include"),
        "-imsvc",
        str(xwin / "sdk" / "include" / "um"),
        "-imsvc",
        str(xwin / "sdk" / "include" / "shared"),
        "-imsvc",
        str(xwin / "sdk" / "include" / "ucrt"),
        "/W4",
        "/WX",
        "/GS-",
        "/Zc:wchar_t",
        "/utf-8",
        "/TC",
        "-Wno-unused-parameter",
        "-Wno-deprecated-non-prototype",
        "-Werror=implicit-function-declaration",
        "-Wundef",
        "-fms-extensions",
    ]
    if mode == "debug":
        flags.extend(("/Od", "/Zi", "/D_DEBUG"))
    else:
        flags.extend(("/O2", "/GS-", "-fno-builtin"))
    return tuple(flags)


def _bc_flags(
    include_dirs: tuple[Path, ...], generated: Path, mode: str
) -> tuple[str, ...]:
    xwin = xwin_dir().resolve()
    flags = [
        TARGET,
        "-x",
        "c",
        "-emit-llvm",
        "-c",
        f"-I{generated}",
        f"-I{ROOT / 'include'}",
        *(f"-I{path}" for path in include_dirs),
        "-isystem",
        str(xwin / "crt" / "include"),
        "-isystem",
        str(xwin / "sdk" / "include" / "um"),
        "-isystem",
        str(xwin / "sdk" / "include" / "shared"),
        "-isystem",
        str(xwin / "sdk" / "include" / "ucrt"),
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wno-unused-parameter",
        "-Wno-deprecated-non-prototype",
        "-Wundef",
        "-fms-extensions",
        "-fno-stack-protector",
    ]
    flags.extend(
        ("-O0", "-g", "-D_DEBUG") if mode == "debug" else ("-O2", "-fno-builtin")
    )
    return tuple(flags)


def _link_flags(
    mode: str,
    core_output: str,
    subsystem: str,
    entry_point: str,
    libraries: tuple[str, ...],
    linker_options: tuple[str, ...],
    build_dir: Path,
) -> tuple[str, ...]:
    xwin = xwin_dir().resolve()
    output_type = "exe" if core_output == "exe" else "dll"
    flags = [
        f"/LIBPATH:{xwin / 'crt' / 'lib' / 'x86_64'}",
        f"/LIBPATH:{xwin / 'sdk' / 'lib' / 'um' / 'x86_64'}",
        f"/LIBPATH:{xwin / 'sdk' / 'lib' / 'ucrt' / 'x86_64'}",
        "kernel32.lib",
        "ntdll.lib",
        "bcrypt.lib",
        *libraries,
        *linker_options,
    ]
    if mode == "debug":
        flags.extend(("user32.lib", "/DEBUG", "/ignore:4099", "/NODEFAULTLIB"))
        if output_type == "exe" and entry_point == "main":
            flags.append("/ENTRY:mainCRTStartup")
        elif entry_point != "DllMain":
            flags.append(f"/ENTRY:{entry_point}")
        flags.extend(("libcmt.lib", "libvcruntime.lib", "libucrt.lib"))
    else:
        flags.extend(
            (
                "/OPT:REF",
                "/OPT:ICF",
                f"/ENTRY:{entry_point}",
                "/NODEFAULTLIB",
                "/ALTERNATENAME:memcpy=mem_cpy",
                "/ALTERNATENAME:memset=mem_set",
                "/ALTERNATENAME:strlen=str_len",
            )
        )
    if output_type == "exe":
        flags.append(f"/SUBSYSTEM:{subsystem.upper()}")
    else:
        flags.extend(
            (
                "/DLL",
                "/SUBSYSTEM:WINDOWS",
                f"/IMPLIB:{build_dir / 'veles.lib'}",
            )
        )
    return tuple(flags)


def _source_object(
    graph: BuildGraph,
    source: Path,
    index: int,
    build_dir: Path,
) -> Path:
    source = source.resolve()
    for plugin_id, plugin_dir, plugin_source in graph.plugin_sources:
        if source == plugin_source.resolve():
            return _object_path(plugin_id, plugin_dir, source, index, build_dir)
    try:
        relative = source.relative_to((ROOT / "src").resolve())
        return (build_dir / relative).with_suffix(".obj")
    except ValueError:
        pass
    return build_dir / "objects" / f"external_{index}_{source.stem}.obj"


def _clang_depfile_flags(depfile: Path, target: Path) -> tuple[str, ...]:
    return ("-MMD", "-MP", "-MF", str(depfile), "-MT", str(target))


def _clang_cl_depfile_flags(depfile: Path, target: Path) -> tuple[str, ...]:
    # clang-cl only forwards GCC-style dependency options through /clang:.
    return (
        "/clang:-MMD",
        "/clang:-MP",
        "/clang:-MF",
        f"/clang:{depfile}",
        "/clang:-MT",
        f"/clang:{target}",
    )


def create_native_build(
    graph: BuildGraph,
    config: ResolvedConfig,
    core: NativeCoreType,
    build_dir: Path,
    tools: Mapping[str, ToolInfo],
    passes: tuple[str, ...],
    extra_link_inputs: tuple[Path, ...],
) -> NativeBuild:
    build_dir = build_dir.resolve()
    generated = build_dir / "generated" / "include"
    mode = config.get("build.mode", str)
    c_flags = _c_flags(graph.include_dirs, generated, mode)
    bc_flags = _bc_flags(graph.include_dirs, generated, mode)
    cc = _tool(tools, "clang-cl")
    clang = _tool(tools, "clang")
    opt = _tool(tools, "opt")
    compile_units: list[CompileUnit] = []

    plugin_flags = tuple(
        f"--load-pass-plugin={ROOT / 'llvm-passes' / f'{name}.so'}" for name in passes
    )
    pass_list = ",".join(name.replace("_", "-") for name in passes)
    for index, source in enumerate(graph.sources):
        source = source.resolve()
        obj = _source_object(graph, source, index, build_dir)
        depfile = obj.with_suffix(".d")
        if passes:
            bc = obj.with_suffix(".bc")
            optimized = obj.with_suffix(".opt.bc")
            editor_command = (
                clang,
                *bc_flags,
                *_clang_depfile_flags(depfile, obj),
                str(source),
                "-o",
                str(bc),
            )
            commands = (
                editor_command,
                (
                    opt,
                    *plugin_flags,
                    f"--passes={pass_list}",
                    str(bc),
                    "-o",
                    str(optimized),
                ),
                # clang-cl treats Unix paths beginning with option-like names
                # (for example /work, which matches /W) as switches. Put the
                # input after `--` so container workspace paths stay positional.
                (cc, TARGET, "/GS-", "/c", f"/Fo{obj}", "--", str(optimized)),
                ("rm", "-f", str(bc), str(optimized)),
            )
        else:
            editor_command = (
                cc,
                *c_flags,
                *_clang_cl_depfile_flags(depfile, obj),
                "/c",
                f"/Fo{obj}",
                "--",
                str(source),
            )
            commands = (editor_command,)
        compile_units.append(
            CompileUnit(source, obj, commands, editor_command, depfile)
        )

    assembly_units: list[CompileUnit] = []
    ml = _tool(tools, "llvm-ml")
    ml_flags = ["-m64", "/nologo", "/c"]
    if mode == "debug":
        ml_flags.append("/Zi")
    for source in sorted((ROOT / "asm").rglob("*.asm")):
        relative = source.relative_to(ROOT / "asm")
        obj = (build_dir / relative).with_suffix(".obj")
        command = (ml, *ml_flags, f"/Fo{obj}", str(source.resolve()))
        assembly_units.append(CompileUnit(source.resolve(), obj, (command,), None))

    artifact = build_dir / core.filename
    objects = tuple(unit.object for unit in (*compile_units, *assembly_units))
    link_inputs = (
        *objects,
        *(path.resolve() for path in extra_link_inputs),
        *(path.resolve() for path in core.link_inputs),
    )
    link_command = (
        _tool(tools, "lld-link"),
        *(
            f"/DEF:{path}" if path.suffix.lower() == ".def" else str(path)
            for path in link_inputs
        ),
        *_link_flags(
            mode,
            core.format,
            config.require("build.subsystem", str),
            core.entry_symbol,
            graph.libraries,
            core.linker_options,
            build_dir,
        ),
        f"/OUT:{artifact}",
    )

    editor_flags = bc_flags if passes else c_flags
    return NativeBuild(
        root=ROOT.resolve(),
        makefile=build_dir / "generated" / "native.mk",
        make=_tool(tools, "make"),
        artifact=artifact,
        compile_units=tuple(compile_units),
        assembly_units=tuple(assembly_units),
        link_command=link_command,
        link_inputs=tuple(link_inputs),
        editor_flags=editor_flags,
    )


def _make_escape(path: Path) -> str:
    value = str(path)
    if "\n" in value or "\r" in value:
        raise ValueError(f"build path contains a newline: {path}")
    return value.replace("$", "$$").replace("#", "\\#").replace(" ", "\\ ")


def _recipe(command: tuple[str, ...]) -> str:
    for argument in command:
        if "\n" in argument or "\r" in argument:
            raise ValueError("native command argument contains a newline")
    return shlex.join(command).replace("$", "$$")


def write_native_makefile(native: NativeBuild, verbosity: int = 0) -> Path:
    out = native.makefile
    out.parent.mkdir(parents=True, exist_ok=True)
    depfiles = tuple(
        unit.depfile for unit in native.compile_units if unit.depfile is not None
    )
    lines = [
        "# Generated by veles.py -- do not edit manually",
        "",
        f"all: {_make_escape(native.artifact)}",
        "",
    ]
    makefile_dependency = _make_escape(native.makefile)
    for unit in (*native.compile_units, *native.assembly_units):
        lines.append(
            f"{_make_escape(unit.object)}: {_make_escape(unit.source)} {makefile_dependency}"
        )
        lines.append(f"\t{_recipe(('mkdir', '-p', str(unit.object.parent)))}")
        lines.extend(f"\t{_recipe(command)}" for command in unit.commands)
        lines.append("")

    link_dependencies = " ".join(_make_escape(path) for path in native.link_inputs)
    lines.append(
        f"{_make_escape(native.artifact)}: {link_dependencies} {makefile_dependency}"
    )
    lines.append(f"\t{_recipe(('mkdir', '-p', str(native.artifact.parent)))}")
    lines.append(f"\t{_recipe(native.link_command)}")
    lines.append("")

    if depfiles:
        lines.append("-include " + " ".join(_make_escape(path) for path in depfiles))
        lines.append("")

    lines.append(".PHONY: all")
    content = "\n".join(lines) + "\n"
    write_text_if_changed(out, content, verbosity)
    return out
