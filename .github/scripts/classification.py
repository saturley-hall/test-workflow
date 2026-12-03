#!/usr/bin/env python3
"""Read the canonical classifier's result; never execute artifact contents.

The PR workflow uses a PR-editable copy for runner selection. An admission hook
must use an independently installed, trusted copy and trusted job/pool identity.
"""

import argparse
import io
import json
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request
import zipfile


class Denied(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHub:
    def __init__(self, repository):
        self.prefix = f"/repos/{repository}"
        self.token = os.environ.get("GH_TOKEN", "")

    def request(self, path):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "toy-runner-admission"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request("https://api.github.com" + self.prefix + path, headers=headers)
        # Artifact downloads redirect to signed storage URLs. Never forward the
        # GitHub API credential to that other host.
        try:
            return urllib.request.build_opener(NoRedirect).open(request, timeout=20)
        except urllib.error.HTTPError as error:
            if error.code != 302 or not path.endswith("/zip"):
                raise
            location = error.headers["Location"]
            if not location.startswith("https://"):
                raise Denied("Artifact redirect must use HTTPS")
            return urllib.request.urlopen(location, timeout=20)

    def get(self, path):
        with self.request(path) as response:
            return json.load(response)

    def artifact(self, artifact_id):
        with self.request(f"/actions/artifacts/{artifact_id}/zip") as response:
            archive = response.read(65537)
        if len(archive) > 65536:
            raise Denied("Classification artifact exceeds size limit")
        with zipfile.ZipFile(io.BytesIO(archive)) as archive:
            entries = archive.infolist()
            if len(entries) != 1 or entries[0].filename != "classification.json" or entries[0].file_size > 4096:
                raise Denied("Unexpected classification artifact contents")
            return json.loads(archive.read(entries[0]))


def pr_context(run, pr, repository_id):
    """Bind the job being admitted to a current PR, using GitHub API metadata."""
    if run["event"] != "pull_request" or run["path"] != ".github/workflows/say-hi.yml":
        raise Denied("Only the PR consumer workflow is admitted")
    if run["repository"]["id"] != repository_id:
        raise Denied("Consumer run belongs to another repository")
    associations = run["pull_requests"]
    if len(associations) != 1 or associations[0]["number"] != pr["number"]:
        raise Denied("Consumer run must identify exactly one matching PR")
    if pr["state"] != "open" or pr["base"]["repo"]["id"] != repository_id or pr["base"]["ref"] != "main":
        raise Denied("PR must be open and target canonical main")
    if run["head_sha"] != pr["head"]["sha"] or associations[0]["head"]["sha"] != pr["head"]["sha"]:
        raise Denied("Consumer run is for a stale PR commit")
    if not pr["head"]["repo"]:
        raise Denied("PR head repository is unavailable")


def validate_result(result, source_run, pr, repository_id, workflow_id):
    if (source_run["event"] != "pull_request_target"
            or source_run["path"] != ".github/workflows/classify-pr.yml"
            or source_run["workflow_id"] != workflow_id
            or source_run["repository"]["id"] != repository_id
            or source_run["status"] != "completed"
            or source_run["conclusion"] != "success"):
        raise Denied("Artifact source is not a successful canonical classifier run")

    # Derive the allowed values independently as well as checking the artifact.
    origin = "canonical" if pr["head"]["repo"]["id"] == repository_id else "fork"
    expected = {
        "schema_version": 1,
        "repository_id": repository_id,
        "pr_number": pr["number"],
        "head_sha": pr["head"]["sha"],
        "head_repository_id": pr["head"]["repo"]["id"],
        "base_ref": "main",
        "origin": origin,
        "runner_class": "arm64" if origin == "canonical" else "amd64",
        "classifier_run_id": source_run["id"],
        "classifier_run_attempt": source_run["run_attempt"],
    }
    if result != expected:
        raise Denied("Classification does not match the PR, policy, or classifier attempt")
    return result


def require_pool(result, runner_class):
    if result["runner_class"] != runner_class:
        raise Denied(f"Runner pool {runner_class} is forbidden; classifier requires {result['runner_class']}")


def resolve(api, run_id, wait_seconds):
    repository_id = api.get("")["id"]
    consumer = api.get(f"/actions/runs/{run_id}")
    if len(consumer["pull_requests"]) != 1:
        raise Denied("No unambiguous PR association on consumer run")
    number = consumer["pull_requests"][0]["number"]
    pr = api.get(f"/pulls/{number}")
    pr_context(consumer, pr, repository_id)
    workflow_id = api.get("/actions/workflows/classify-pr.yml")["id"]
    deadline = time.monotonic() + wait_seconds
    inspected = set()
    while True:
        runs = api.get(f"/actions/workflows/{workflow_id}/runs?event=pull_request_target&status=success&per_page=100")
        for summary in runs["workflow_runs"]:
            key = (summary["id"], summary["run_attempt"])
            if key in inspected:
                continue
            source = api.get(f"/actions/runs/{summary['id']}")
            expected_name = f"pr-classification-{number}-{pr['head']['sha']}-{source['run_attempt']}"
            artifacts = api.get(f"/actions/runs/{source['id']}/artifacts?per_page=100")["artifacts"]
            matches = [a for a in artifacts if a["name"] == expected_name and not a["expired"]]
            if len(matches) > 1:
                raise Denied("Ambiguous classifier artifacts")
            if matches:
                result = validate_result(api.artifact(matches[0]["id"]), source, pr, repository_id, workflow_id)
                # Recheck freshness after polling/downloading to reject pushes during the wait.
                pr_context(consumer, api.get(f"/pulls/{number}"), repository_id)
                return result
            inspected.add(key)
        if time.monotonic() >= deadline:
            raise Denied("No successful matching classifier artifact; deny execution")
        time.sleep(min(5, max(0, deadline - time.monotonic())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["select", "admit"])
    parser.add_argument("--repository", required=True)
    parser.add_argument("--run-id", required=True, type=int, help="Consumer run ID, supplied by trusted runner context for admission")
    parser.add_argument("--wait-seconds", type=int, default=0)
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--runner-class", choices=["amd64", "arm64"])
    args = parser.parse_args()
    if args.mode == "admit" and not args.runner_class:
        parser.error("admit requires --runner-class from trusted pool configuration")
    if args.mode == "admit" and args.github_output:
        parser.error("admit does not accept --github-output")
    try:
        result = resolve(GitHub(args.repository), args.run_id, args.wait_seconds)
        if args.mode == "admit":
            require_pool(result, args.runner_class)
        elif args.github_output:
            runner = {"amd64": "ubuntu-24.04", "arm64": "ubuntu-24.04-arm"}[result["runner_class"]]
            with args.github_output.open("a") as output:
                output.write(f"origin={result['origin']}\nrunner-class={result['runner_class']}\nrunner={runner}\n")
        print(json.dumps({"decision": "allow" if args.mode == "admit" else "selected", **result}))
    except Exception as error:
        print(f"DENY: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
