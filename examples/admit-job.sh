#!/usr/bin/env bash
set -euo pipefail

# Install this hook and classification.py outside the PR workspace. These files
# must be provisioned read-only by your trusted runner controller for the actual
# assigned job/pool. They are integration points, not GitHub-provided files.
# Never replace them with PR-defined inputs, job environment, or checkout files.
exec python3 /opt/runner-admission/classification.py admit \
  --repository saturley-hall/test-workflow \
  --run-id "$(cat /etc/runner-admission/run-id)" \
  --runner-class "$(cat /etc/runner-admission/runner-class)"
