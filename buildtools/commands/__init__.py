from __future__ import annotations

from buildtools.commands.add_lsp import COMMAND as ADD_LSP
from buildtools.commands.build import COMMAND as BUILD
from buildtools.commands.clean import COMMAND as CLEAN
from buildtools.commands.compare import COMMAND as COMPARE
from buildtools.commands.doctor import COMMAND as DOCTOR
from buildtools.commands.encode_payload import COMMAND as ENCODE_PAYLOAD
from buildtools.commands.format import COMMAND as FORMAT
from buildtools.commands.plan import COMMAND as PLAN
from buildtools.commands.plugin import COMMAND as PLUGIN
from buildtools.commands.rebuild import COMMAND as REBUILD

COMMANDS = {
    command.name: command
    for command in (
        BUILD,
        REBUILD,
        CLEAN,
        COMPARE,
        PLAN,
        ADD_LSP,
        ENCODE_PAYLOAD,
        FORMAT,
        DOCTOR,
        PLUGIN,
    )
}
DEFAULT_COMMAND = next(c.name for c in COMMANDS.values() if c.default)
