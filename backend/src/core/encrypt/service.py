import base64
import json
import os
from typing import Any
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, AESSIV

from src.common.context_vars.catalog_context import get_schema_manager
from src.common.secrets import get_secret
from src.core.api.utils import convert_objectid_to_str
from src.core.encrypt.schema import EncryptionType, Envelope


# Written by the key-init service on first install, next to the JWT keypair.
MASTER_KEY_FILE = "keys/master_key"


def load_master_key() -> str | None:
    """MASTER_KEY from the environment (or AWS Secrets Manager) wins; otherwise the key
    key-init generated into the keys volume, so an install with no .env still starts."""
    key = get_secret("MASTER_KEY")
    if key:
        return key
    try:
        with open(MASTER_KEY_FILE) as f:
            return f.read().strip() or None
    except FileNotFoundError:
        return None


class EncryptionService:
    def __init__(self) -> None:
        master_key = load_master_key()
        if not master_key:
            raise ValueError(
                f"Master key is missing: set MASTER_KEY, or run key-init to create {MASTER_KEY_FILE}"
            )
        self.master_key: bytes = base64.b64decode(master_key)
        self.key_rand_bytes: bytes = self._derive_key(
            self.master_key, b"db-encryption:k_rand:aes-256-gcm:v1", 32
        )
        self.key_det_bytes: bytes = self._derive_key(
            self.master_key,
            b"db-encryption:k_det:aes-256-siv:v1",
            64,  # AES-256-SIV needs 64 bytes
        )
        self.key_secret_bytes: bytes = self._derive_key(
            self.master_key, b"db-encryption:k_secret:aes-256-gcm:v1", 32
        )
        self.aes_gcm_rand: AESGCM = AESGCM(self.key_rand_bytes)
        self.aes_siv_det: AESSIV = AESSIV(self.key_det_bytes)
        self.aes_gcm_secret: AESGCM = AESGCM(self.key_secret_bytes)
        self.encryption_type_algo_dict: dict[EncryptionType, AESGCM | AESSIV] = {
            EncryptionType.DETERMINISTIC: self.aes_siv_det,
            EncryptionType.RANDOM: self.aes_gcm_rand,
            EncryptionType.SECRET: self.aes_gcm_secret,
        }

    def _derive_key(self, ikm: bytes, info: bytes, length: int) -> bytes:
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=length,
            salt=None,
            info=info,
        )
        return hkdf.derive(ikm)

    def encrypt(
        self, value: Any, encryption_type: EncryptionType, auth_data: list[bytes] | None
    ) -> bytes:
        value = convert_objectid_to_str(value)
        bytes = json.dumps(value).encode("utf-8")

        if encryption_type == EncryptionType.DETERMINISTIC:
            ciphertext = self.aes_siv_det.encrypt(bytes, auth_data)
            return Envelope(alg_id=0, key_id=0, ciphertext=ciphertext).raw_envelope

        auth_data_flattened = b"".join(auth_data) if auth_data else None

        if encryption_type == EncryptionType.SECRET:
            nonce = os.urandom(12)
            ciphertext = self.aes_gcm_secret.encrypt(nonce, bytes, auth_data_flattened)
            return Envelope(alg_id=1, key_id=0, nonce=nonce, ciphertext=ciphertext).raw_envelope

        nonce = os.urandom(12)
        ciphertext = self.aes_gcm_rand.encrypt(nonce, bytes, auth_data_flattened)
        return Envelope(alg_id=2, key_id=0, nonce=nonce, ciphertext=ciphertext).raw_envelope

    def decrypt(self, raw_envelope: bytes, auth_data: list[bytes] | None) -> Any:
        envelope = Envelope(raw_envelope=raw_envelope)

        encryption_type = EncryptionType.DETERMINISTIC
        if envelope.alg_id == 1:
            encryption_type = EncryptionType.SECRET
        if envelope.alg_id == 2:
            encryption_type = EncryptionType.RANDOM

        if encryption_type == EncryptionType.DETERMINISTIC:
            return json.loads(self.aes_siv_det.decrypt(envelope.ciphertext, auth_data))
        auth_data_flattened = b"".join(auth_data) if auth_data else None
        if encryption_type == EncryptionType.SECRET:
            return json.loads(
                self.aes_gcm_secret.decrypt(
                    envelope.nonce, envelope.ciphertext, auth_data_flattened
                ).decode("utf-8")
            )
        return json.loads(
            self.aes_gcm_rand.decrypt(
                envelope.nonce, envelope.ciphertext, auth_data_flattened
            ).decode("utf-8")
        )

    def encrypt_item(self, input: dict[str, Any]) -> dict[str, Any]:
        item_type: str = input.get("item_type", "folder").split(".")[0]
        item_encryption_dict = get_schema_manager(item_type).encryption_dict
        for field, value in input.items():
            if encryption_config := item_encryption_dict.get(field):
                auth_data = None
                if encryption_config.auth_tag_keys:
                    auth_data = [
                        f"key:{input.get(key, '')}".encode()
                        for key in encryption_config.auth_tag_keys
                    ]
                input[field] = self.encrypt(value, encryption_config.type, auth_data)
        return input

    def decrypt_item(self, input: dict[str, Any]) -> dict[str, Any]:
        item_type: str = input.get("item_type", "folder").split(".")[0]
        item_encryption_dict = get_schema_manager(item_type).encryption_dict
        for field, value in input.items():
            if isinstance(value, bytes):
                auth_data = None
                if encryption_config := item_encryption_dict.get(field):
                    if encryption_config.auth_tag_keys:
                        auth_data = [
                            f"key:{input.get(key, '')}".encode()
                            for key in encryption_config.auth_tag_keys
                        ]
                input[field] = self.decrypt(value, auth_data)
        return input
