# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Code behind the project staging page (the Git tab).

The LeastActionGit* actions and the LeastActionGitMonitor operator are thin: they read their
variables and call this package.

Nothing here knows the service that runs the pipeline. A stage names a sync action that returns
the `run_status` format (src/core/task/action/output_formats.py), and that action holds the rest.
"""
