import struct

from buildtools.errors import VelesError
from buildtools.plugins import (
    ConfigField,
    ConfigSchema,
    EnumDefine,
    PipelinePluginPlan,
    PipelineStagePlan,
    Plugin,
    PreparedPipelineStage,
)

# Artifact framing:
#   [u64 little-endian original size][u64 little-endian body size][codec body]
# The explicit body size lets the decoder distinguish this stage's bytes from
# zero padding introduced by a later AES stage.
HEADER = struct.Struct("<QQ")
MAX_DECOMPRESSED_SIZE = 512 * 1024 * 1024

# LZ4 block format bounds: the last five bytes of the block are always
# literals and the last match must start at least 12 bytes before the end.
MIN_MATCH = 4
MAX_OFFSET = 0xFFFF
LAST_MATCH_DISTANCE = 12
LAST_LITERALS = 5

# Single-candidate hash of four-byte sequences, encoder-internal only.
HASH_BITS = 16
HASH_SIZE = 1 << HASH_BITS


def _hash_sequence(data: bytes, pos: int) -> int:
    # Assemble directly to avoid allocating a four-byte slice at every input
    # position. This is a hot path for multi-megabyte payloads.
    value = (
        data[pos] | (data[pos + 1] << 8) | (data[pos + 2] << 16) | (data[pos + 3] << 24)
    )
    return ((value * 2654435761) >> 24) & (HASH_SIZE - 1)


def _emit_sequence(
    out: bytearray, literals: bytes, offset: int, match_len: int
) -> None:
    """Append one LZ4 sequence. match_len == 0 marks the final literals-only sequence."""
    literal_len = len(literals)
    token = min(literal_len, 15) << 4
    if match_len:
        token |= min(match_len - MIN_MATCH, 15)
    out.append(token)
    if literal_len >= 15:
        rest = literal_len - 15
        while rest >= 255:
            out.append(255)
            rest -= 255
        out.append(rest)
    out.extend(literals)
    if match_len:
        out.append(offset & 0xFF)
        out.append((offset >> 8) & 0xFF)
        if match_len - MIN_MATCH >= 15:
            rest = match_len - MIN_MATCH - 15
            while rest >= 255:
                out.append(255)
                rest -= 255
            out.append(rest)


def lz4_compress(data: bytes) -> bytes:
    """Deterministic, dependency-free LZ4 block encoder.

    Greedy single-candidate matching: hash every four-byte sequence, extend the
    most recent candidate, and emit it as one sequence when it reaches the
    minimum match length. Output is a valid LZ4 block decodable by any
    conforming decoder, including the shipped runtime decoder.
    """
    size = len(data)
    out = bytearray()
    if size == 0:
        out.append(0)  # a block that contains only an empty final sequence
        return bytes(out)

    table = [-1] * HASH_SIZE
    literals_start = 0
    pos = 0
    match_limit = size - LAST_MATCH_DISTANCE
    extend_limit = size - LAST_LITERALS
    while pos < match_limit:
        index = _hash_sequence(data, pos)
        candidate = table[index]
        table[index] = pos
        if candidate >= 0 and pos - candidate <= MAX_OFFSET:
            length = 0
            while (
                pos + length < extend_limit
                and data[candidate + length] == data[pos + length]
            ):
                length += 1
            if length >= MIN_MATCH:
                _emit_sequence(out, data[literals_start:pos], pos - candidate, length)
                pos += length
                literals_start = pos
                continue
        pos += 1

    _emit_sequence(out, data[literals_start:size], 0, 0)
    return bytes(out)


def prepare_stage(config, require_reproducible: bool) -> PreparedPipelineStage:
    # Encoding is fully deterministic, so no reproducibility keying is needed.
    method = config.get("pipeline.compression.method", str)

    def encode(data: bytes) -> bytes:
        original_size = len(data)
        if original_size > MAX_DECOMPRESSED_SIZE:
            raise VelesError(
                "compression input exceeds the 512 MiB runtime decode limit"
            )
        body = data if method == "store" else lz4_compress(data)
        return HEADER.pack(original_size, len(body)) + body

    return PreparedPipelineStage(encode=encode, instance_values={})


class CompressionPipelinePlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="pipeline.compression.method",
                    value_type=str,
                    description="Codec applied to the payload before later stages",
                    default="lz4",
                    cli_flag="compression-method",
                    choices={
                        "lz4": "LZ4 block format",
                        "store": "Stored without compression",
                    },
                    c_projection=EnumDefine(
                        "COMPRESSION",
                        {
                            "lz4": 0,
                            "store": 1,
                        },
                    ),
                ),
            )
        )

    def configure(self, ctx) -> PipelinePluginPlan:
        stage = PipelineStagePlan(
            name="compression",
            decode_function="decode_compression",
            prepare=prepare_stage,
        )
        return PipelinePluginPlan(pipeline_stage=stage)


PLUGIN = CompressionPipelinePlugin()
