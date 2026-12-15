from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import pytest

from plugins.pipeline.aes.plugin import PLAINTEXT_HEADER, prepare_stage

KEY_HEX = "00112233445566778899aabbccddeeff"
KEY = bytes.fromhex(KEY_HEX)


class Config:
    @staticmethod
    def get(key, expected_type):
        assert expected_type is str
        values = {
            "instance.aes_key": KEY_HEX,
            "pipeline.aes.keying_method": "none",
        }
        return values[key]


def _decrypt_artifact(artifact: bytes) -> bytes:
    iv = artifact[:16]
    ciphertext = artifact[16:]
    decryptor = Cipher(algorithms.AES(KEY), modes.CBC(iv)).decryptor()
    return decryptor.update(ciphertext) + decryptor.finalize()


@pytest.mark.parametrize("size", [0, 1, 7, 8, 15, 16, 17, 31, 32, 255, 4096])
def test_aes_frame_preserves_exact_input_length(size):
    data = bytes((index * 37) & 0xFF for index in range(size))
    stage = prepare_stage(Config(), require_reproducible=True)
    artifact = stage.encode(data)

    assert len(artifact) >= 32
    assert (len(artifact) - 16) % 16 == 0

    plaintext = _decrypt_artifact(artifact)
    restored_size = PLAINTEXT_HEADER.unpack_from(plaintext)[0]
    assert restored_size == len(data)
    assert (
        plaintext[PLAINTEXT_HEADER.size : PLAINTEXT_HEADER.size + restored_size] == data
    )
    assert set(plaintext[PLAINTEXT_HEADER.size + restored_size :]) <= {0}
    assert len(plaintext) - PLAINTEXT_HEADER.size - restored_size <= 15
