# test-workflow

This toy separates a trusted runner decision from PR-editable workflow logic. Forks use AMD64; canonical PRs use ARM64. No labels are used.

```mermaid
flowchart TD
  PR[PR opened or updated] --> C[Classify PR: pull_request_target, trusted main]
  PR --> S[Say hi: pull_request, PR workflow definition]
  C --> A[Artifact bound to PR, head SHA, repos, and run attempt]
  A --> S
  S --> R[Select runner and print hi]
  A --> H[Independent self-hosted admission hook]
  H --> D[Allow matching pool; deny missing, stale, or mismatched result]
```

## Trusted classifier

[Classify PR](.github/workflows/classify-pr.yml) runs on `pull_request_target` targeting `main`. It never checks out PR code. It compares head and base repository IDs, produces `origin` and `runner-class` outputs, and uploads a JSON artifact carrying those values plus the PR number, exact head SHA, repository IDs, classifier run ID, and attempt. Changes to this workflow proposed in a PR do not affect that PR's classifier.

## PR-editable consumer

[Say hi](.github/workflows/say-hi.yml) runs independently on `pull_request`, so its workflow definition includes the PR's proposed changes. Its selector checks out the PR version of the consumer code and waits up to three minutes for a successful classifier run. It downloads only a matching artifact from the canonical classifier workflow, validates the source event, workflow ID/path, PR identity, current head SHA, repository IDs, and run attempt, and exposes the result as job outputs. GitHub does not share job outputs across workflow runs directly, so the artifact is the handoff.

The `hi` job uses `needs.classification.outputs.runner` to select `ubuntu-24.04` for forks or `ubuntu-24.04-arm` for canonical PRs and prints `hi`. The selector itself runs on GitHub-hosted AMD64 with read-only permissions. PR changes can bypass this selector or hardcode `runs-on`: selection in PR-editable code is a convenience, not an enforcement boundary.

## Self-hosted admission example

The live toy uses GitHub-hosted runners and does not deploy an admission hook. [examples/admit-job.sh](examples/admit-job.sh) shows the intended self-hosted integration. Install the hook and a reviewed copy of [classification.py](.github/scripts/classification.py) outside the checkout, and configure `ACTIONS_RUNNER_HOOK_JOB_STARTED` to point to that installed hook. The hook must run before any PR-controlled job steps, including checkout or artifact execution.

The example expects `/etc/runner-admission/run-id` and `/etc/runner-admission/runner-class` to be populated read-only by your trusted controller for the actual assigned job and pool. These are integration placeholders, not built-in GitHub files. The repository is fixed in the hook. Never obtain admission identity from PR-controlled arguments, job environment variables, or files in the checkout. Use your existing admission infrastructure to provide that identity. If GitHub API credentials are needed, supply them through trusted admission infrastructure without exposing privileged credentials to PR steps.

The installed verifier independently looks up the actual consumer run and its current PR, locates the canonical classifier artifact, validates it, and compares its allowed class with the actual runner pool. A fork job hardcoding an ARM64 pool is denied, even if it bypasses all selector steps. Missing, expired, stale, malformed, or untrusted results fail closed. The installed verifier must remain independent of any modified copy in the PR. Pool restrictions and the hook's integrity must be enforced on every relevant self-hosted runner.

For self-hosted testing, replace the hosted `runs-on` choice with your pool labels. For example, with custom `amd64` and `arm64` pool labels:

```yaml
runs-on: [self-hosted, linux, "${{ needs.classification.outputs.runner-class }}"]
```

To exercise the admission decision without deploying a runner, use the trusted copy locally while a test PR is open, substituting the `Say hi` run ID:

```sh
GH_TOKEN="$(gh auth token)" python3 .github/scripts/classification.py admit --repository saturley-hall/test-workflow --run-id RUN_ID --runner-class arm64
GH_TOKEN="$(gh auth token)" python3 .github/scripts/classification.py admit --repository saturley-hall/test-workflow --run-id RUN_ID --runner-class amd64
```

For a canonical PR, ARM64 allows and AMD64 denies; a fork PR reverses those decisions. These local commands demonstrate policy evaluation, not a deployed enforcement boundary.

## Operational details

Artifacts expire after one day. Rerun the classifier before the consumer when artifacts have expired. The toy searches the latest 100 successful classifier runs and fails closed if none matches. It also rejects closed PRs and consumer runs for an older head SHA. API failures deny admission. Restrict modifications to canonical `main`, including classifier and installed policy updates, to trusted maintainers.

The repository has an active Actions event policy allowing `pull_request_target` specifically for `.github/workflows/classify-pr.yml`. GitHub blocks that event by default on public repositories; configure an equivalent policy when copying this setup. The PR consumer does not inherit the classifier's trust or credentials, and PR code still requires appropriate runner isolation.

Run local checks with `python3 -m unittest discover -s tests -v` and `actionlint`.
