import copy
import importlib.util
from pathlib import Path
import unittest


spec = importlib.util.spec_from_file_location(
    "classification", Path(__file__).resolve().parents[1] / ".github/scripts/classification.py"
)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.pr = {
            "number": 2, "state": "open",
            "base": {"ref": "main", "repo": {"id": 10}},
            "head": {"sha": "a" * 40, "repo": {"id": 10}},
        }
        self.source = {
            "id": 50, "run_attempt": 1, "workflow_id": 20,
            "event": "pull_request_target", "path": ".github/workflows/classify-pr.yml",
            "repository": {"id": 10}, "status": "completed", "conclusion": "success",
        }
        self.result = {
            "schema_version": 1, "repository_id": 10, "pr_number": 2,
            "head_sha": "a" * 40, "head_repository_id": 10, "base_ref": "main",
            "origin": "canonical", "runner_class": "arm64",
            "classifier_run_id": 50, "classifier_run_attempt": 1,
        }
        self.consumer = {
            "id": 60, "event": "pull_request", "path": ".github/workflows/say-hi.yml",
            "repository": {"id": 10}, "head_sha": "a" * 40,
            "pull_requests": [{"number": 2, "head": {"sha": "a" * 40}}],
        }

    def validate(self):
        return policy.validate_result(self.result, self.source, self.pr, 10, 20)

    def test_canonical_allowed_on_arm_only(self):
        policy.pr_context(self.consumer, self.pr, 10)
        policy.require_pool(self.validate(), "arm64")
        with self.assertRaises(policy.Denied):
            policy.require_pool(self.result, "amd64")

    def test_fork_allowed_on_amd_only(self):
        self.pr["head"]["repo"]["id"] = 11
        self.result.update(head_repository_id=11, origin="fork", runner_class="amd64")
        policy.require_pool(self.validate(), "amd64")
        with self.assertRaises(policy.Denied):
            policy.require_pool(self.result, "arm64")

    def test_spoofed_source_rejected(self):
        original = copy.deepcopy(self.source)
        for key, value in [("event", "pull_request"), ("workflow_id", 99),
                           ("conclusion", "failure"), ("path", ".github/workflows/spoof.yml"),
                           ("repository", {"id": 99})]:
            with self.subTest(key=key), self.assertRaises(policy.Denied):
                self.source = {**original, key: value}
                self.validate()

    def test_tampered_or_stale_artifact_rejected(self):
        original = copy.deepcopy(self.result)
        for key, value in [("head_sha", "b" * 40), ("pr_number", 3),
                           ("head_repository_id", 11), ("classifier_run_id", 51),
                           ("classifier_run_attempt", 2), ("runner_class", "amd64"),
                           ("origin", "fork"), ("base_ref", "untrusted")]:
            with self.subTest(key=key), self.assertRaises(policy.Denied):
                self.result = {**original, key: value}
                self.validate()

    def test_stale_consumer_run_rejected(self):
        self.pr["head"]["sha"] = "b" * 40
        with self.assertRaises(policy.Denied):
            policy.pr_context(self.consumer, self.pr, 10)

    def test_closed_pr_rejected(self):
        self.pr["state"] = "closed"
        with self.assertRaises(policy.Denied):
            policy.pr_context(self.consumer, self.pr, 10)

    def test_missing_classifier_fails_closed(self):
        fixtures = {
            "": {"id": 10}, "/actions/runs/60": self.consumer,
            "/pulls/2": self.pr, "/actions/workflows/classify-pr.yml": {"id": 20},
            "/actions/workflows/20/runs?event=pull_request_target&status=success&per_page=100": {"workflow_runs": []},
        }

        class FakeAPI:
            def get(self, path):
                return fixtures[path]

        with self.assertRaisesRegex(policy.Denied, "No successful matching"):
            policy.resolve(FakeAPI(), 60, 0)


if __name__ == "__main__":
    unittest.main()
