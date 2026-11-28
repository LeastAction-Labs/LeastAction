# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""An import the item's own install script provides is not an unresolvable import."""

import runpy
from pathlib import Path

from src.core.validation.service import CodeblockValidator, declared_runtime_packages

OPERATOR = (
    Path(__file__).parents[3]
    / "onboarding_setup"
    / "operators"
    / "AWS"
    / "S3ToLeastActionQdrant.py"
)

CODE = {
    "main.py": (
        "def initialize(least_action_task_object):\n"
        "    return None\n\n"
        "def run(least_action_task_object, client):\n"
        "    from sentence_transformers import SentenceTransformer\n"
        "    return {'status': 'success', 'execution_type': 'sync', 'result': str(SentenceTransformer)}\n\n"
        "def check_completion(least_action_task_object, client, run_details):\n"
        "    return {'status': 'success'}\n\n"
        "def finish(least_action_task_object, client, completion_details, run_details):\n"
        "    return None\n"
    )
}


def _codes(result):
    return {e.code for e in result.errors}


def test_declared_packages_are_parsed_from_pip_lines():
    script = (
        "#!/bin/bash\nset -e\n"
        "pip install boto3>=1.28.0\n"
        "pip install -q 'sentence-transformers>=2.6.0' scikit-learn==1.5 && echo done\n"
        "python -m pip install --upgrade PyYAML  # comment\n"
    )
    assert declared_runtime_packages({"main.sh": script}) >= {
        "boto3",
        "sentence_transformers",
        "sklearn",
        "yaml",
    }
    assert "echo" not in declared_runtime_packages({"main.sh": script})


def test_import_installed_by_the_script_is_accepted():
    validator = CodeblockValidator()
    without = validator.validate(CODE, "operator")
    assert "EXTERNAL_PATH_IMPORT" in _codes(without)
    script = {"main.sh": "pip install sentence-transformers>=2.6.0\n"}
    assert "EXTERNAL_PATH_IMPORT" not in _codes(
        validator.validate(CODE, "operator", bashblock=script)
    )


def test_s3_to_qdrant_operator_now_validates():
    module = runpy.run_path(str(OPERATOR))
    result = CodeblockValidator().validate(
        module["codeblock"], "operator", bashblock=module["bashblock"]
    )
    assert result.valid, [e.model_dump() for e in result.errors]
