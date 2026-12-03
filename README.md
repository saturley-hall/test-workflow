# test-workflow

Two GitHub Actions workflows demonstrate routing pull requests by their source repository.

1. `classify-pr.yml` runs on `pull_request_target` for opened, reopened, and updated PRs, and reconciles edits to either origin label. It compares the head and base repository IDs, applies `from-fork` or `from-canonical`, removes the opposite label, and outputs the origin. Forks of this repository are accepted automatically.
2. `say-hi.yml` is a reusable workflow called after classification using that output. Fork PRs run on `ubuntu-24.04` (AMD64); canonical PRs run on `ubuntu-24.04-arm` (ARM64). Its only step prints `hi`.

The reusable workflow runs within the caller's workflow run, so no artifacts or cross-run output transfer are needed. Runner selection uses the classifier output, not editable PR labels. Neither workflow checks out or executes PR code, and only the classification job receives permission to write PR labels.

GitHub does not support per-label permissions: users with label access can still add or remove these labels. The classifier corrects manual edits when the corresponding event is processed; a manually added label never authorizes a runner choice. Label edits made with the workflow's `GITHUB_TOKEN` do not trigger another run. Keep direct pushes to the default branch restricted to trusted maintainers, since the workflow definitions are the trust boundary.

The repository has an active Actions event policy allowing `pull_request_target` specifically for `.github/workflows/classify-pr.yml`. GitHub blocks this event by default on public repositories; configure an equivalent policy when copying this setup.
