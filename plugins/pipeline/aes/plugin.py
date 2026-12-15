import os
import struct

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from buildtools.errors import VelesError
from buildtools.plugins import (
    Condition,
    ConfigField,
    ConfigSchema,
    EnumDefine,
    FieldUI,
    PipelinePluginPlan,
    PipelineStagePlan,
    Plugin,
    PreparedPipelineStage,
)


PLAINTEXT_HEADER = struct.Struct("<Q")


def _validate_key(value: str) -> None:
    if not value:
        return
    if len(value) != 32:
        raise ValueError("must contain exactly 32 hexadecimal characters")
    try:
        bytes.fromhex(value)
    except ValueError as exc:
        raise ValueError("must be valid hexadecimal") from exc


def _validate_keying_value(value: str) -> None:
    if not value:
        return
    if not value.isascii():
        raise ValueError("must contain only ASCII characters")
    if len(value) > 255:
        raise ValueError("must contain at most 255 characters")


def _djb2a(value: str) -> int:
    result = 0x1337
    for character in value.lower():
        result = ((result << 5) + result + ord(character)) & 0xFFFFFFFFFFFFFFFF
    return result


def _derive_environment_key(value: str) -> bytes:
    return struct.pack("<QQ", _djb2a(value + "\x01"), _djb2a(value + "\x02"))


def prepare_stage(config, require_reproducible: bool) -> PreparedPipelineStage:
    raw = config.get("instance.aes_key", str)
    if raw:
        key = bytes.fromhex(raw)
    elif require_reproducible:
        raise VelesError(
            "external payload encoding with AES requires a fixed instance.aes_key"
        )
    else:
        key = os.urandom(16)

    method = config.get("pipeline.aes.keying_method", str)
    packed_key = key
    if method != "none":
        value = config.require("pipeline.aes.keying_env_value", str)
        environment_key = _derive_environment_key(value)
        packed_key = bytes(a ^ b for a, b in zip(key, environment_key))

    def encode(data: bytes) -> bytes:
        iv = os.urandom(16)
        plaintext = PLAINTEXT_HEADER.pack(len(data)) + data
        remainder = len(plaintext) % 16
        if remainder:
            plaintext += b"\x00" * (16 - remainder)
        cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
        encryptor = cipher.encryptor()
        return iv + encryptor.update(plaintext) + encryptor.finalize()

    return PreparedPipelineStage(
        encode=encode,
        instance_values={"pipeline.aes.key": packed_key},
    )


class AesPipelinePlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="instance.aes_key",
                    value_type=str,
                    description="Optional 16-byte AES key encoded as 32 hexadecimal characters",
                    default=None,
                    secret=True,
                    validator=_validate_key,
                    ui=FieldUI(
                        label="AES key",
                        format="hex",
                        placeholder="Random when left empty",
                        pattern="^[0-9A-Fa-f]{32}$",
                    ),
                ),
                ConfigField(
                    key="pipeline.aes.keying_method",
                    value_type=str,
                    description="Runtime environment source used to protect the payload key",
                    default="none",
                    cli_flag="aes-keying-method",
                    choices={
                        "none": "Disabled",
                        "domain": "Domain name",
                        "hostname": "Hostname",
                        "username": "User name",
                    },
                    c_projection=EnumDefine(
                        "AES_KEYING",
                        {
                            "none": 0,
                            "domain": 1,
                            "hostname": 2,
                            "username": 3,
                        },
                    ),
                ),
                ConfigField(
                    key="pipeline.aes.keying_env_value",
                    value_type=str,
                    description="Expected environment value used to protect the payload key",
                    default=None,
                    cli_flag="aes-keying-env-value",
                    validator=_validate_keying_value,
                    ui=FieldUI(
                        label="Expected value",
                        visible_when=Condition(
                            "pipeline.aes.keying_method", "not-equals", "none"
                        ),
                        required_when=Condition(
                            "pipeline.aes.keying_method", "not-equals", "none"
                        ),
                    ),
                ),
            )
        )

    def configure(self, ctx) -> PipelinePluginPlan:
        method = ctx.config.get("pipeline.aes.keying_method", str)
        if method != "none" and not ctx.config.get(
            "pipeline.aes.keying_env_value", str
        ):
            raise VelesError(
                f"pipeline.aes.keying_env_value is required for method {method!r}"
            )
        stage = PipelineStagePlan(
            name="aes",
            decode_function="decode_aes",
            prepare=prepare_stage,
        )
        libraries = ("advapi32.lib",) if method == "username" else ()
        return PipelinePluginPlan(pipeline_stage=stage, libraries=libraries)


PLUGIN = AesPipelinePlugin()
