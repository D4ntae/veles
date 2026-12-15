from buildtools import ROOT
from buildtools.plugins import PluginCatalog


DOCS_ROOT = ROOT / "docs" / "src" / "content" / "docs"


def _documentation_text() -> str:
    return "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(DOCS_ROOT.rglob("*.md"))
    )


def test_every_bundled_plugin_has_a_full_id_reference() -> None:
    text = _documentation_text()
    missing = sorted(
        plugin_id
        for plugin_id in PluginCatalog.discover().plugins
        if plugin_id not in text
    )
    assert missing == []


def test_removed_placeholder_plugin_selections_do_not_return() -> None:
    text = _documentation_text()
    stale_selections = (
        'delivery = "embedded"',
        'delivery = "https"',
        'processor = "pe_loader"',
        'processor = "shellcode_loader"',
        'injection = "direct"',
        'injection = "worker"',
        'output = "direct"',
        'output = "zip_archive"',
        'output = "script_wrapper"',
        'output = "application_bundle"',
        'pipeline = ["aes", "zlib"]',
    )
    assert [value for value in stale_selections if value in text] == []


def test_generated_site_favicon_source_exists() -> None:
    assert (ROOT / "docs" / "public" / "favicon.svg").is_file()
