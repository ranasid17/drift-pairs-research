"""Repository-scoped GitHub App publication; never change gh's login."""
import argparse
import base64
import json
import os
import re
from pathlib import Path
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request

PREVIOUS_REPOSITORY = "ranasid17/drift-pairs-research"
CURRENT_REPOSITORY = "ranasid17/openmarketkit"
TARGETS = (CURRENT_REPOSITORY, PREVIOUS_REPOSITORY)
REPOSITORY = CURRENT_REPOSITORY
LEGACY_REPOSITORY = "ranasid17/drift-quant"
REPOSITORY_ID = 1473827916
PERMISSIONS = {"contents": "read", "issues": "write", "pull_requests": "write", "metadata": "read"}
ROOT = Path.home() / ".config/drift/github-app"
ALLOWED = {"pr": {"create", "edit", "ready", "view", "checks", "diff", "list"},
           "issue": {"create", "edit", "view", "list"}}


class AppError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def private_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise AppError("App files must be owner-only regular files; use chmod 600.")
    if info.st_size > 65536:
        raise AppError("App file exceeds the allowed size.")


def jwt(issuer, key, now=None):
    private_file(key)
    now = int(time.time() if now is None else now)
    def encode(value):
        return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).rstrip(b"=")
    message = encode({"alg": "RS256", "typ": "JWT"}) + b"." + encode({"iat": now - 60, "exp": now + 540, "iss": str(issuer)})
    result = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)],
                            input=message, capture_output=True, check=False, timeout=10)
    if result.returncode:
        raise AppError("Unable to sign the app credential; verify the RSA private key.")
    return (message + b"." + base64.urlsafe_b64encode(result.stdout).rstrip(b"=")).decode()


def api(method, path, credential, body=None):
    # No configurable host, redirects, response bodies in errors, or credential logs.
    if not path.startswith("/") or path.startswith("//"):
        raise AppError("Invalid GitHub API path.")
    request = urllib.request.Request("https://api.github.com" + path,
        data=json.dumps(body).encode() if body is not None else None, method=method,
        headers={"Authorization": "Bearer " + credential, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2026-03-10", "Content-Type": "application/json",
                 "User-Agent": "drift-github-app"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=30) as response:
            content = response.read(2_000_001)
            if len(content) > 2_000_000:
                raise AppError("GitHub response exceeds the allowed size.")
            return json.loads(content) if content else {}
    except urllib.error.HTTPError as error:
        raise AppError(f"GitHub API request failed (HTTP {error.code}); check app permissions and installation.") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise AppError("GitHub request failed; no credentials or response body were logged.") from None


def check_permissions(permissions, required=PERMISSIONS):
    allowed = dict(PERMISSIONS, contents="write")
    if any(key not in allowed or (value != allowed[key] and not (key == "contents" and value == "read")) for key, value in permissions.items()):
        raise AppError("App permissions exceed the approved setup.")
    if any(permissions.get(key) != value and not (key == "contents" and value == "read" and permissions.get(key) == "write") for key, value in required.items() if key != "metadata"):
        raise AppError("App lacks the required repository permissions.")


def installation(issuer, key):
    credential = jwt(issuer, key)
    app = api("GET", "/app", credential)
    if app.get("owner", {}).get("login") != "ranasid17":
        raise AppError("The app must be owned by ranasid17.")
    check_permissions(app.get("permissions", {}))
    installed = api("GET", f"/repos/{REPOSITORY}/installation", credential)
    if installed.get("account", {}).get("login") != "ranasid17" or installed.get("repository_selection") != "selected":
        raise AppError("Install the app on selected repositories under ranasid17, selecting Drift only.")
    check_permissions(installed.get("permissions", {}))
    return credential, app, installed


def mint(credential, installation_id, permissions=PERMISSIONS):
    response = api("POST", f"/app/installations/{int(installation_id)}/access_tokens", credential,
                   {"repository_ids": [REPOSITORY_ID], "permissions": permissions})
    token = response.get("token")
    if not isinstance(token, str) or not token:
        raise AppError("GitHub did not return an installation token.")
    try:
        check_permissions(response.get("permissions", {}), permissions)
        if response.get("permissions", {}).get("contents") != permissions["contents"]:
            raise AppError("Token contents permission is not the requested scope.")
        repos = api("GET", "/installation/repositories", token)
        identity = [(r.get("id"), r.get("full_name")) for r in repos.get("repositories", [])]
        if repos.get("total_count") != 1 or identity != [(REPOSITORY_ID, REPOSITORY)]:
            raise AppError("Installation token is not limited to Drift.")
    except Exception:
        api("DELETE", "/installation/token", token)
        raise
    return token


def save_config(issuer, source):
    source = source.expanduser().absolute()
    credential, app, installed = installation(issuer, source)
    token = mint(credential, installed["id"])
    api("DELETE", "/installation/token", token)
    if ROOT.is_symlink():
        raise AppError("App configuration directory must not be a symlink.")
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    if ROOT.stat().st_uid != os.getuid():
        raise AppError("App configuration directory must be owned by the current user.")
    ROOT.chmod(0o700)
    if (ROOT / "config.json").exists() or (ROOT / "private-key.pem").exists():
        raise AppError("App configuration already exists; refusing to overwrite credentials.")
    private_file(source)
    key = ROOT / "private-key.pem"
    with key.open("xb") as output:
        key.chmod(0o600)
        output.write(source.read_bytes())
    config = {"issuer": str(issuer), "installation_id": installed["id"], "slug": app["slug"], "repository": REPOSITORY}
    try:
        with (ROOT / "config.json").open("x") as output:
            (ROOT / "config.json").chmod(0o600)
            json.dump(config, output)
    except Exception:
        key.unlink()
        raise
    print(f"Configured {app['slug']}[bot] for {REPOSITORY}. Tokens remain in memory only.")


def load_config():
    if ROOT.is_symlink() or ROOT.stat().st_uid != os.getuid() or ROOT.stat().st_mode & 0o077:
        raise AppError("App directory must be owner-only and must not be a symlink.")
    private_file(ROOT / "config.json")
    config = json.loads((ROOT / "config.json").read_text())
    if config.get("repository") not in (*TARGETS, LEGACY_REPOSITORY):
        raise AppError("App configuration repository does not match Drift.")
    return config


def run_gh(arguments, token):
    if len(arguments) < 2 or arguments[1] not in ALLOWED.get(arguments[0], set()):
        raise AppError("Only PR/issue publication and inspection commands are permitted. Approvals, merges, auth, API and admin commands are excluded.")
    if any(arg in {"--repo", "-R", "--hostname", "--web"} or arg.startswith(("--repo=", "--hostname=", "--web=", "-R")) for arg in arguments):
        raise AppError("Repository/host overrides and browser delegation are excluded.")
    environment = dict(os.environ)
    for name in ("GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GH_DEBUG", "GH_TRACE", "GH_HTTP_UNIX_SOCKET"):
        environment.pop(name, None)
    environment.update(GH_TOKEN=token, GH_HOST="github.com", GH_PROMPT_DISABLED="1")
    return subprocess.run(["gh", *arguments, "--repo", REPOSITORY], env=environment, check=False).returncode


def git(*arguments):
    result = subprocess.run(["git", *arguments], capture_output=True, check=True, timeout=30)
    return result.stdout


def staged_changes():
    # Compare the index with HEAD, not the working tree; never stage files implicitly.
    entries = git("diff", "--cached", "--raw", "-z", "--no-renames", "--no-ext-diff", "HEAD", "--").split(b"\0")
    additions, deletions = [], []
    for i in range(0, len(entries) - 1, 2):
        header, path_bytes = entries[i:i + 2]
        fields = header.decode("ascii").split()
        if len(fields) != 5 or fields[4] not in {"A", "M", "D"}:
            raise AppError("Unsupported staged change.")
        path = path_bytes.decode("utf-8")
        if not path or path.startswith(".github/workflows/"):
            raise AppError("Workflow files are outside the app's scope.")
        if fields[4] == "D":
            deletions.append({"path": path})
        else:
            if fields[1] != "100644" or (fields[4] == "M" and fields[0] != ":100644"):
                raise AppError("Only regular non-executable files can be added or modified.")
            content = git("cat-file", "blob", ":" + path)
            if len(content) > 1_000_000:
                raise AppError("Staged file exceeds the size limit.")
            additions.append({"path": path, "contents": base64.b64encode(content).decode("ascii")})
    if not additions and not deletions:
        raise AppError("There are no staged changes.")
    changes = {}
    if additions:
        changes["additions"] = additions
    if deletions:
        changes["deletions"] = deletions
    if len(json.dumps(changes)) > 5_000_000:
        raise AppError("Staged changes exceed the size limit.")
    return changes


def create_commit(branch, message, create, token):
    if not re.fullmatch(r"codex/[A-Za-z0-9][A-Za-z0-9._/-]*", branch) or ".." in branch or "//" in branch or branch.endswith(("/", ".", ".lock")):
        raise AppError("Use a valid codex/ feature branch.")
    if not message.strip() or "\n" in message or len(message) > 200:
        raise AppError("Use a single-line commit message of at most 200 characters.")
    head = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise AppError("Invalid local HEAD.")
    changes = staged_changes()
    if create:
        api("POST", f"/repos/{REPOSITORY}/git/refs", token,
            {"ref": "refs/heads/" + branch, "sha": head})
    query = """mutation($input: CreateCommitOnBranchInput!) {
      createCommitOnBranch(input: $input) { commit { oid url signature { isValid } } }
    }"""
    response = api("POST", "/graphql", token, {"query": query, "variables": {"input": {
        "branch": {"repositoryNameWithOwner": REPOSITORY, "branchName": branch},
        "expectedHeadOid": head, "message": {"headline": message}, "fileChanges": changes}}})
    if response.get("errors"):
        raise AppError("GitHub rejected the commit; check the branch head and permissions.")
    commit = response.get("data", {}).get("createCommitOnBranch", {}).get("commit", {})
    oid = commit.get("oid")
    if not isinstance(oid, str) or not re.fullmatch(r"[0-9a-f]{40}", oid):
        raise AppError("Commit result is incomplete; inspect the branch before retrying.")
    print(json.dumps({"branch": branch, "oid": oid, "url": commit.get("url"),
                      "verified": (commit.get("signature") or {}).get("isValid") is True}))
    if (commit.get("signature") or {}).get("isValid") is not True:
        raise AppError("Commit was created but its signature was not verified; inspect it before retrying.")


class ReviewError(AppError):
    """Fixed, user-facing review validation messages only."""


RECOMMENDATIONS = {
    "approve": "Recommend approval",
    "fix": "Fix before approval",
    "evidence": "Needs more evidence",
}


def review_comment(args, token):
    if args.number < 1 or not args.base.strip() or not all(
        re.fullmatch(r"[0-9a-f]{40}", oid) for oid in (args.head, args.base_sha)
    ):
        raise ReviewError("Provide the PR number, base branch and full commit IDs.")
    # Accept the review on stdin so the command cannot be used to read a local file by path.
    raw = sys.stdin.read(48001)
    if not raw.strip() or len(raw) > 48000:
        raise ReviewError("Expected a nonempty review of at most 48000 characters.")

    path = f"/repos/{REPOSITORY}/pulls/{args.number}"

    def current():
        pr = api("GET", path, token)
        return (pr["state"] == "open" and pr["base"]["ref"] == args.base
                and pr["base"]["sha"] == args.base_sha and pr["head"]["sha"] == args.head)

    if not current():
        raise ReviewError("The PR closed or changed. Refresh the review before posting.")
    body = (f"## Independent review · {RECOMMENDATIONS[args.recommendation]}\n\n"
            f"Reviewed head `{args.head}` against `{args.base}` at `{args.base_sha}`.\n\n"
            f"{raw.strip()}\n\n"
            "_Advisory review by a separate agent, published through the shared GitHub App. "
            "The owner decides whether to approve._")
    if args.dry_run:
        print(body)
        return
    result = api("POST", f"/repos/{REPOSITORY}/issues/{args.number}/comments", token, {"body": body})
    print(result["html_url"])
    try:
        revision_matches = current()
    except (AppError, KeyError, TypeError):
        raise ReviewError(
            "The comment was posted, but the PR revision could not be verified. "
            "Check the linked comment and PR revisions before retrying."
        ) from None
    if not revision_matches:
        raise ReviewError("The PR changed during publication. The posted review requires a fresh check.")


def target_repository():
    target = os.environ.get("OMK_GITHUB_REPOSITORY", CURRENT_REPOSITORY)
    if target not in TARGETS:
        raise AppError("Unsupported repository target.")
    return target


def main():
    global REPOSITORY
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    configure = commands.add_parser("configure")
    configure.add_argument("--app-id", required=True)
    configure.add_argument("--private-key", required=True, type=Path)
    commands.add_parser("status")
    commit = commands.add_parser("commit")
    commit.add_argument("--branch", required=True)
    commit.add_argument("--message", required=True)
    commit.add_argument("--create", action="store_true")
    review = commands.add_parser("review-comment", help="Post a revision-specific advisory comment from stdin.")
    review.add_argument("number", type=int)
    review.add_argument("--head", required=True)
    review.add_argument("--base", required=True)
    review.add_argument("--base-sha", required=True)
    review.add_argument("--recommendation", required=True, choices=RECOMMENDATIONS)
    review.add_argument("--dry-run", action="store_true")
    gh = commands.add_parser("gh")
    gh.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        REPOSITORY = target_repository()
        if args.command == "configure":
            save_config(args.app_id, args.private_key)
            return 0
        config = load_config()
        credential, app, installed = installation(config["issuer"], ROOT / "private-key.pem")
        if installed["id"] != config["installation_id"] or app["slug"] != config["slug"]:
            raise AppError("App identity or installation changed; refusing to continue.")
        permissions = dict(PERMISSIONS, contents="write") if args.command == "commit" else PERMISSIONS
        if args.command == "commit":
            check_permissions(installed.get("permissions", {}), permissions)
        token = mint(credential, installed["id"], permissions) if args.command == "commit" else mint(credential, installed["id"])
        try:
            if args.command == "status":
                print(json.dumps({"author": app["slug"] + "[bot]", "repository": REPOSITORY, "authenticated": True}))
                return 0
            if args.command == "commit":
                create_commit(args.branch, args.message, args.create, token)
                return 0
            if args.command == "review-comment":
                review_comment(args, token)
                return 0
            return run_gh(args.arguments, token)
        finally:
            api("DELETE", "/installation/token", token)
    except ReviewError as error:
        print(error, file=sys.stderr)
        return 2
    except (AppError, OSError, ValueError, KeyError, TypeError, AttributeError, UnicodeError, subprocess.SubprocessError):
        # Do not interpolate exception text: it can contain paths or provider data.
        print("GitHub App operation failed. Verify setup, owner-only key files, scoped permissions and allowed commands; no credentials were logged.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
