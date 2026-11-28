from enum import Enum
import struct

from pydantic import BaseModel, Field, model_validator


class EncryptionType(str, Enum):
    DETERMINISTIC = "deterministic"
    SECRET = "secret"
    RANDOM = "random"


class Envelope(BaseModel):
    alg_id: int | None = None
    key_id: int | None = None
    nonce: bytes = b"0123456789ab"
    ciphertext: bytes = b""
    raw_envelope: bytes = b""
    envelope_header: str = Field(default=">BB12s", init=False)

    @model_validator(mode="after")
    def pack_or_unpack_envelope(self):
        if (
            self.alg_id is not None and self.key_id is not None and self.ciphertext
        ):
            header = struct.pack(
               self.envelope_header, self.alg_id, self.key_id, self.nonce
            )
            self.raw_envelope = header + self.ciphertext
        elif self.raw_envelope:
            header_size = struct.calcsize(self.envelope_header)
            self.alg_id, self.key_id, self.nonce = struct.unpack(
                self.envelope_header, self.raw_envelope[:header_size]
            )
            self.ciphertext = self.raw_envelope[header_size:]
        else:
            raise ValueError("raw_envelope or alg_id/key_id/nonce/ciphertext must be provided")
        return self
