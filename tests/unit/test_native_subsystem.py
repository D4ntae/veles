from build_options import CORE_SCHEMA
from buildtools.config import resolve_config
from buildtools.native import _link_flags


def _flags(tmp_path, core_output: str, subsystem: str) -> tuple[str, ...]:
    return _link_flags(
        "release",
        core_output,
        subsystem,
        "main" if core_output == "exe" else "DllMain",
        (),
        (),
        tmp_path,
    )


def test_core_subsystem_defaults_to_windows():
    config = resolve_config({"payload": {"format": "exe"}}, CORE_SCHEMA, {})
    assert config.require("build.subsystem", str) == "windows"


def test_exe_subsystem_is_selected_from_config(tmp_path):
    assert "/SUBSYSTEM:WINDOWS" in _flags(tmp_path, "exe", "windows")
    assert "/SUBSYSTEM:CONSOLE" in _flags(tmp_path, "exe", "console")


def test_dll_subsystem_remains_windows(tmp_path):
    flags = _flags(tmp_path, "dll", "windows")
    assert "/DLL" in flags
    assert "/SUBSYSTEM:WINDOWS" in flags
