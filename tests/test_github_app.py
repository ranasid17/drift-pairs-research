"""Exercise bot authentication without contacting GitHub or using a real app key."""
import base64
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("github_app", ROOT / "scripts/github_app.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class GitHubAppTests(unittest.TestCase):
    def test_rs256_signature_and_bounded_clock_claims(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key = root / "synthetic.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(key)], capture_output=True, check=True)
            key.chmod(0o600)
            token = app.jwt("123", key, now=1000)
            header, payload, signature = token.split(".")
            decode = lambda value: base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
            self.assertEqual(json.loads(decode(header))["alg"], "RS256")
            self.assertEqual(json.loads(decode(payload)), {"iss": "123", "iat": 940, "exp": 1540})
            public = root / "public.pem"
            result = subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout"], capture_output=True, check=True)
            public.write_bytes(result.stdout)
            signed = root / "signature"
            signed.write_bytes(decode(signature))
            subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public), "-signature", str(signed)], input=(header + "." + payload).encode(), capture_output=True, check=True)

    def test_world_readable_and_symlink_keys_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory) / "key"
            key.write_text("synthetic")
            key.chmod(0o644)
            with self.assertRaises(app.AppError):
                app.private_file(key)
            key.chmod(0o600)
            link = Path(directory) / "link"
            link.symlink_to(key)
            with self.assertRaises(app.AppError):
                app.private_file(link)

    def test_excess_or_missing_permissions_rejected(self):
        for permissions in [dict(app.PERMISSIONS, administration="write"), {"contents": "read"}]:
            with self.subTest(permissions=permissions), self.assertRaises(app.AppError):
                app.check_permissions(permissions)
        app.check_permissions(dict(app.PERMISSIONS, contents="write"))
        with self.assertRaises(app.AppError):
            app.check_permissions(app.PERMISSIONS, dict(app.PERMISSIONS, contents="write"))

    def test_commit_uses_staged_content_and_expected_head(self):
        head = "a" * 40
        raw = b":100644 100644 1111111 2222222 M\0README.md\0:100644 000000 1111111 0000000 D\0old.txt\0"
        reply = {"data": {"createCommitOnBranch": {"commit": {"oid": "b" * 40, "url": "https://github.com/commit", "signature": {"isValid": True}}}}}
        with patch.object(app, "git", side_effect=[(head + "\n").encode(), raw, b"staged content"]), patch.object(app, "api", return_value=reply) as api:
            app.create_commit("codex/example", "Update docs", False, "SYNTHETIC")
        payload = api.call_args.args[3]["variables"]["input"]
        self.assertEqual(payload["expectedHeadOid"], head)
        self.assertEqual(payload["fileChanges"]["additions"], [{"path": "README.md", "contents": base64.b64encode(b"staged content").decode()}])
        self.assertEqual(payload["fileChanges"]["deletions"], [{"path": "old.txt"}])

    def test_commit_rejects_branch_workflows_modes_and_graphql_errors(self):
        with patch.object(app, "api") as api, self.assertRaises(app.AppError):
            app.create_commit("main", "message", False, "SYNTHETIC")
        api.assert_not_called()
        for raw in [b":100644 100644 111 222 M\0.github/workflows/ci.yml\0", b":100644 100755 111 222 M\0script.sh\0"]:
            with patch.object(app, "git", return_value=raw), self.assertRaises(app.AppError):
                app.staged_changes()
        with patch.object(app, "git", side_effect=[b"a" * 40, b":000000 100644 000 111 A\0file\0", b"content"]), patch.object(app, "api", return_value={"errors": [{}]}), self.assertRaises(app.AppError):
            app.create_commit("codex/example", "message", False, "SYNTHETIC")

    def test_commit_branch_creation_uses_local_head(self):
        head = "a" * 40
        reply = {"data": {"createCommitOnBranch": {"commit": {"oid": "b" * 40, "signature": {"isValid": True}}}}}
        with patch.object(app, "git", side_effect=[head.encode(), b":000000 100644 000 111 A\0file\0", b"content"]), patch.object(app, "api", side_effect=[{}, reply]) as api:
            app.create_commit("codex/new", "message", True, "SYNTHETIC")
        self.assertEqual(api.call_args_list[0].args[3], {"ref": "refs/heads/codex/new", "sha": head})

    def test_reads_index_not_unstaged_worktree(self):
        with tempfile.TemporaryDirectory() as directory:
            def run(*args):
                subprocess.run(["git", *args], cwd=directory, check=True, capture_output=True)
            run("init", "-q")
            run("config", "user.name", "Test")
            run("config", "user.email", "test@example.invalid")
            path = Path(directory) / "file.txt"
            path.write_text("base")
            run("add", "file.txt")
            run("-c", "commit.gpgsign=false", "commit", "-qm", "base")
            path.write_text("staged")
            run("add", "file.txt")
            path.write_text("unstaged")
            def in_repo(*args):
                return subprocess.run(["git", *args], cwd=directory, check=True, capture_output=True).stdout
            with patch.object(app, "git", side_effect=in_repo):
                changes = app.staged_changes()
            self.assertEqual(base64.b64decode(changes["additions"][0]["contents"]), b"staged")

    def test_token_request_is_explicitly_repository_and_permission_scoped(self):
        replies = [{"token": "SYNTHETIC", "permissions": app.PERMISSIONS}, {"total_count": 1, "repositories": [{"id": app.REPOSITORY_ID, "full_name": app.REPOSITORY}]}]
        with patch.object(app, "api", side_effect=replies) as api:
            self.assertEqual(app.mint("JWT", 12), "SYNTHETIC")
            self.assertEqual(api.call_args_list[0].args, ("POST", "/app/installations/12/access_tokens", "JWT", {"repository_ids": [app.REPOSITORY_ID], "permissions": app.PERMISSIONS}))

    def test_wrong_repository_token_revoked_before_any_gh_command(self):
        with patch.object(app, "api", side_effect=[{"token": "SYNTHETIC", "permissions": app.PERMISSIONS}, {"total_count": 2, "repositories": []}, {}]) as api:
            with self.assertRaises(app.AppError):
                app.mint("JWT", 12)
            self.assertEqual(api.call_args_list[-1].args, ("DELETE", "/installation/token", "SYNTHETIC"))

    def test_rename_requires_both_path_and_numeric_identity(self):
        with patch.dict(os.environ, clear=True):
            self.assertEqual(app.target_repository(), "ranasid17/openmarketkit")
        self.assertIn("ranasid17/drift-pairs-research", app.TARGETS)
        for target in app.TARGETS:
            with patch.dict(os.environ, OMK_GITHUB_REPOSITORY=target), patch.object(app, "REPOSITORY", target):
                self.assertEqual(app.target_repository(), target)
                for number, path in [(app.REPOSITORY_ID, target), (123, target),
                                     (app.REPOSITORY_ID, "other/openmarketkit")]:
                    replies = [{"token": "fixture", "permissions": app.PERMISSIONS},
                               {"total_count": 1, "repositories": [{"id": number, "full_name": path}]}, {}]
                    with patch.object(app, "api", side_effect=replies) as api:
                        if number == app.REPOSITORY_ID and path == target:
                            self.assertEqual(app.mint("JWT", 12), "fixture")
                        else:
                            with self.assertRaises(app.AppError):
                                app.mint("JWT", 12)
                            self.assertEqual(api.call_args.args[0], "DELETE")
        for target in (app.LEGACY_REPOSITORY, "other/openmarketkit", "../drift", ""):
            with patch.dict(os.environ, OMK_GITHUB_REPOSITORY=target), self.assertRaises(app.AppError):
                app.target_repository()

    def test_owner_and_all_repository_installation_rejected(self):
        metadata = {"owner": {"login": "ranasid17"}, "permissions": app.PERMISSIONS}
        for installed in [{"account": {"login": "other"}, "repository_selection": "selected"}, {"account": {"login": "ranasid17"}, "repository_selection": "all"}]:
            with patch.object(app, "jwt", return_value="JWT"), patch.object(app, "api", side_effect=[metadata, installed]):
                with self.assertRaises(app.AppError):
                    app.installation("123", Path("unused"))

    def test_privileged_commands_and_repository_overrides_rejected(self):
        for arguments in [["auth", "token"], ["api", "/user"], ["pr", "merge", "1"], ["pr", "review", "1", "--approve"], ["pr", "view", "1", "--repo=other/repo"], ["pr", "create", "--web"]]:
            with self.subTest(arguments=arguments), patch.object(app.subprocess, "run") as run:
                with self.assertRaises(app.AppError):
                    app.run_gh(arguments, "SYNTHETIC")
                run.assert_not_called()

    def test_gh_environment_is_per_process_and_debug_is_removed(self):
        with patch.dict(os.environ, {"GH_TOKEN": "OWNER", "GH_DEBUG": "api", "GH_HTTP_UNIX_SOCKET": "bad", "GITHUB_TOKEN": "OTHER"}), patch.object(app.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertEqual(app.run_gh(["pr", "view", "1"], "SYNTHETIC"), 0)
            env = run.call_args.kwargs["env"]
            self.assertEqual(env["GH_TOKEN"], "SYNTHETIC")
            self.assertNotIn("GH_DEBUG", env)
            self.assertNotIn("GH_HTTP_UNIX_SOCKET", env)
            self.assertNotIn("GITHUB_TOKEN", env)
            self.assertEqual(os.environ["GH_TOKEN"], "OWNER")
            self.assertEqual(run.call_args.args[0][-2:], ["--repo", app.REPOSITORY])

    def test_failure_is_sanitized_and_token_revoked(self):
        config = {"issuer": "123", "installation_id": 12, "slug": "drift-quant-agent"}
        error_output = io.StringIO()
        with patch.object(app, "load_config", return_value=config), patch.object(app, "installation", return_value=("JWT", {"slug": config["slug"]}, {"id": 12})), patch.object(app, "mint", return_value="SYNTHETIC"), patch.object(app, "run_gh", side_effect=app.AppError("SECRET_VALUE")), patch.object(app, "api", return_value={}) as api, patch.object(app.sys, "argv", ["github_app.py", "gh", "pr", "view", "1"]), redirect_stderr(error_output):
            self.assertEqual(app.main(), 2)
            api.assert_called_once_with("DELETE", "/installation/token", "SYNTHETIC")
        self.assertNotIn("SECRET_VALUE", error_output.getvalue())

    def test_config_import_owner_only_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "synthetic.pem"
            source.write_text("SYNTHETIC PRIVATE KEY")
            source.chmod(0o600)
            target = root / "private-app"
            metadata = {"slug": "drift-quant-agent"}
            with patch.object(app, "ROOT", target), patch.object(app, "installation", return_value=("JWT", metadata, {"id": 12})), patch.object(app, "mint", return_value="SYNTHETIC"), patch.object(app, "api", return_value={}):
                app.save_config("123", source)
                self.assertEqual(target.stat().st_mode & 0o777, 0o700)
                for filename in ["config.json", "private-key.pem"]:
                    self.assertEqual((target / filename).stat().st_mode & 0o777, 0o600)
                self.assertNotIn("PRIVATE KEY", (target / "config.json").read_text())
                with self.assertRaises(app.AppError):
                    app.save_config("123", source)

    def test_authenticated_api_redirects_are_blocked(self):
        self.assertIsNone(app.NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.invalid"))


class ReviewCommentTests(unittest.TestCase):
    def setUp(self):
        self.pr = {"state": "open", "base": {"ref": "main", "sha": "b" * 40},
                   "head": {"sha": "c" * 40}}
        self.argv = ["github_app.py", "review-comment", "42", "--base", "main",
                     "--base-sha", "b" * 40, "--head", "c" * 40, "--recommendation", "fix"]
        self.output = io.StringIO()
        self.error = io.StringIO()

    def invoke(self, responses, body="Correct line 10.", dry_run=False):
        config = {"issuer": "123", "installation_id": 12, "slug": "test-app"}
        argv = self.argv + (["--dry-run"] if dry_run else [])
        with (patch.object(app.sys, "argv", argv),
              patch.object(app.sys, "stdin", io.StringIO(body)),
              patch.object(app.sys, "stdout", self.output),
              redirect_stderr(self.error),
              patch.object(app, "load_config", return_value=config),
              patch.object(app, "installation", return_value=("JWT", {"slug": "test-app"}, {"id": 12})),
              patch.object(app, "mint", return_value="SYNTHETIC"),
              patch.object(app, "api", side_effect=[*responses, {}]) as api):
            status = app.main()
        calls = [call.args for call in api.call_args_list]
        self.assertEqual(calls.pop(), ("DELETE", "/installation/token", "SYNTHETIC"))
        return status, calls

    def test_posts_only_a_conversation_comment_and_rechecks(self):
        status, calls = self.invoke([self.pr, {"html_url": "comment-url"}, self.pr])
        self.assertEqual(status, 0)
        self.assertEqual(self.output.getvalue().strip(), "comment-url")
        before, post, after = calls
        self.assertEqual(before, ("GET", f"/repos/{app.REPOSITORY}/pulls/42", "SYNTHETIC"))
        self.assertEqual(before, after)
        self.assertEqual(post[:3], ("POST", f"/repos/{app.REPOSITORY}/issues/42/comments", "SYNTHETIC"))
        self.assertEqual(set(post[3]), {"body"})
        for fragment in ("Fix before approval", "Correct line 10.", "c" * 40, "main", "b" * 40):
            self.assertIn(fragment, post[3]["body"])

    def test_preview_only_reads_pr(self):
        self.argv[-1] = "evidence"
        status, calls = self.invoke([self.pr], dry_run=True)
        self.assertEqual(status, 0)
        self.assertEqual([call[0] for call in calls], ["GET"])
        self.assertIn("Needs more evidence", self.output.getvalue())

    def test_closed_changed_or_retargeted_pr_never_posts(self):
        for change in ({"state": "closed"}, {"head": {"sha": "d" * 40}},
                       {"base": {"ref": "parent", "sha": "b" * 40}},
                       {"base": {"ref": "main", "sha": "a" * 40}}):
            with self.subTest(change=change):
                status, calls = self.invoke([{**self.pr, **change}])
                self.assertEqual(status, 2)
                self.assertEqual([call[0] for call in calls], ["GET"])
                self.assertIn("Refresh the review", self.error.getvalue())

    def test_concurrent_change_reports_posted_url_and_failure(self):
        status, calls = self.invoke([self.pr, {"html_url": "comment-url"}, dict(self.pr, state="closed")])
        self.assertEqual(status, 2)
        self.assertEqual([call[0] for call in calls], ["GET", "POST", "GET"])
        self.assertIn("comment-url", self.output.getvalue())
        self.assertIn("changed during publication", self.error.getvalue())

    def test_failed_post_publication_lookup_reports_existing_comment(self):
        status, calls = self.invoke([
            self.pr, {"html_url": "comment-url"}, app.AppError("PRIVATE_RESPONSE"),
        ])
        self.assertEqual(status, 2)
        self.assertEqual([call[0] for call in calls], ["GET", "POST", "GET"])
        self.assertEqual(self.output.getvalue().strip(), "comment-url")
        self.assertIn("The comment was posted", self.error.getvalue())
        self.assertIn("Check the linked comment and PR revisions before retrying", self.error.getvalue())
        self.assertNotIn("PRIVATE_RESPONSE", self.error.getvalue())

    def test_invalid_review_rejected_before_pr_lookup(self):
        for body in ("  ", "a" * 48001):
            self.assertEqual(self.invoke([], body), (2, []))
        self.argv[self.argv.index("--head") + 1] = "abc"
        self.assertEqual(self.invoke([]), (2, []))
