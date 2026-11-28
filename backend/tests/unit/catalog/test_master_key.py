# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""An install with no .env starts: the backend falls back to the MASTER_KEY that
key-init generated into the keys volume. One set in the environment still wins."""

import base64
import os

import pytest

from src.core.encrypt import service
from src.core.encrypt.service import EncryptionService, load_master_key


def _key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


@pytest.fixture
def backend_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)
    monkeypatch.delenv("USE_AWS_SECRETS", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "keys").mkdir()
    return tmp_path


def test_generated_key_file_is_used_when_env_is_unset(backend_dir):
    key = _key()
    (backend_dir / service.MASTER_KEY_FILE).write_text(key + "\n")
    assert load_master_key() == key
    assert EncryptionService().master_key == base64.b64decode(key)


def test_env_key_wins_over_the_file(backend_dir, monkeypatch):
    (backend_dir / service.MASTER_KEY_FILE).write_text(_key())
    env_key = _key()
    monkeypatch.setenv("MASTER_KEY", env_key)
    assert load_master_key() == env_key


def test_no_key_anywhere_fails_with_a_clear_message(backend_dir):
    with pytest.raises(ValueError, match="key-init"):
        EncryptionService()
