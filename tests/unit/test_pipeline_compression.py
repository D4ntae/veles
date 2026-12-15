import random

import pytest

from buildtools.errors import VelesError
from plugins.pipeline.compression.plugin import (
    HEADER,
    MAX_DECOMPRESSED_SIZE,
    lz4_compress,
    prepare_stage,
)

lz4_block = pytest.importorskip("lz4.block")

CORPUS = {
    "empty": b"",
    "one": b"A",
    "four": b"AAAA",
    "run": b"a" * 10000,
    "pattern": b"ABABABAB" * 500,
    "edge_12": bytes(range(12)),
    "edge_17": bytes(range(17)),
    "last_literals_rule": b"\x01" * 20 + b"\x00" * 5,
    "text": (b"def payload_entry(instance):\n    return instance\n" * 200),
}


@pytest.mark.parametrize("name", sorted(CORPUS))
def test_lz4_block_matches_reference_decoder(name):
    data = CORPUS[name]
    body = lz4_compress(data)
    restored = lz4_block.decompress(body, uncompressed_size=len(data))
    assert restored == data


@pytest.mark.parametrize("name", sorted(CORPUS))
def test_lz4_block_is_deterministic(name):
    assert lz4_compress(CORPUS[name]) == lz4_compress(CORPUS[name])


def test_randomized_lz4_blocks_match_reference_decoder():
    rng = random.Random(0xC10A)
    for _ in range(250):
        size = rng.randrange(0, 16_384)
        alphabet = rng.randrange(1, 257)
        data = bytes(rng.randrange(alphabet) for _ in range(size))
        body = lz4_compress(data)
        assert lz4_block.decompress(body, uncompressed_size=size) == data


def test_artifact_framing_starts_with_little_endian_size():
    data = b"payload-bytes" * 10
    body = lz4_compress(data)
    artifact = HEADER.pack(len(data), len(body)) + body
    assert int.from_bytes(artifact[:8], "little") == len(data)
    assert int.from_bytes(artifact[8:16], "little") == len(body)
    restored = lz4_block.decompress(
        artifact[16 : 16 + len(body)],
        uncompressed_size=int.from_bytes(artifact[:8], "little"),
    )
    assert restored == data


def test_encoder_rejects_payloads_above_runtime_limit():
    class OversizedBytes(bytes):
        def __len__(self):
            return MAX_DECOMPRESSED_SIZE + 1

    class Config:
        @staticmethod
        def get(key, expected_type):
            assert key == "pipeline.compression.method"
            assert expected_type is str
            return "store"

    stage = prepare_stage(Config(), require_reproducible=False)
    with pytest.raises(VelesError, match="512 MiB"):
        stage.encode(OversizedBytes())
