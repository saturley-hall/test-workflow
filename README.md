# test-workflow

Two GitHub Actions workflows demonstrate routing pull requests by their source repository, without labels.

1. `classify-pr.yml` runs on `pull_request_target` for opened, reopened, and updated PRs. It compares head and base repository IDs, outputs `fork` or `canonical`, and uploads the same value as the `pr-classification` artifact. Forks of this repository are accepted automatically.
2. `say-hi.yml` runs independently through `workflow_run` when `Classify PR` completes. It requires a successful `pull_request_target` run from `.github/workflows/classify-pr.yml`, downloads the artifact from that exact run in this repository, validates the value, and exposes it as a job output. A dependent job uses that output to select `ubuntu-24.04` (AMD64) for forks or `ubuntu-24.04-arm` (ARM64) for canonical PRs, then prints `hi`.

GitHub does not expose job outputs across workflow runs. The artifact transports the classifier output between runs; it is read as data and never executed. Missing or invalid artifacts fail the classification reader and prevent the `hi` job from running. Artifacts expire after one day, so a later rerun may require rerunning the classifier first.

Neither workflow checks out or executes PR code, uses PR labels, or receives label-write permissions. Only the artifact reader has `actions: read`; other jobs have no repository permissions. The `workflow_run` receiver must exist on the default branch. Keep direct pushes to that branch restricted to trusted maintainers, since the workflow definitions are the trust boundary.

The repository has an active Actions event policy allowing `pull_request_target` specifically for `.github/workflows/classify-pr.yml`. GitHub blocks this event by default on public repositories; configure an equivalent policy when copying this setup.

Temporary verification of workflow_run routing.
