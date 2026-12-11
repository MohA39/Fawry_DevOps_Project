import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

import yaml


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True)


def merge_requests(project, token, *, query=None, payload=None):
    url = f"{os.environ['CI_API_V4_URL'].rstrip('/')}/projects/{project}/merge_requests"
    if query:
        url += "?" + urlencode(query)
    request = Request(
        url,
        headers={"PRIVATE-TOKEN": token, "Content-Type": "application/json"},
        data=json.dumps(payload).encode() if payload else None,
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def update_values(path, repository, tag, digest):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("Release image digest is invalid")
    values = yaml.safe_load(path.read_text(encoding="utf-8"))
    image = values["image"]
    if (image["repository"], image["tag"], image.get("digest")) == (repository, tag, digest):
        return False
    image.update(repository=repository, tag=tag, digest=digest)
    path.write_text(yaml.safe_dump(values, sort_keys=False), encoding="utf-8")
    return True


def main():
    url = os.environ["GITOPS_REPO_URL"]
    parsed = urlsplit(url)
    api = urlsplit(os.environ["CI_API_V4_URL"])
    if parsed.scheme != "https" or parsed.netloc != api.netloc or parsed.username or parsed.password:
        raise SystemExit("GITOPS_REPO_URL must be a credential-free HTTPS clone URL on the CI GitLab instance.")
    project = quote(os.environ["GITOPS_PROJECT_ID"], safe="")
    token = os.environ["GITOPS_TOKEN"]
    tag = os.environ["IMAGE_TAG"]
    target = os.environ["GITOPS_TARGET_BRANCH"]
    branch = f"deploy/flaskapp-{tag}"
    values_file = Path(os.environ["GITOPS_VALUES_FILE"])
    if values_file.is_absolute() or ".." in values_file.parts:
        raise SystemExit("GITOPS_VALUES_FILE must be relative to each chart directory.")
    query = {"state": "opened", "source_branch": branch, "target_branch": target}
    existing = merge_requests(project, token, query=query)
    if existing:
        print(existing[0]["web_url"])
        return

    with TemporaryDirectory() as folder:
        root = Path(folder)
        repo = root / "repo"
        askpass = root / "askpass"
        askpass.write_text(
            '#!/bin/sh\ncase "$1" in *Username*) printf "%s\\n" oauth2;; '
            '*) printf "%s\\n" "$GITOPS_TOKEN";; esac\n',
            encoding="utf-8",
        )
        askpass.chmod(0o700)
        os.environ.update(GIT_ASKPASS=str(askpass), GIT_TERMINAL_PROMPT="0")
        git("-c", "credential.helper=", "clone", "--branch", target, "--single-branch", url, str(repo))
        changed = [
            update_values(
                repo / chart / values_file,
                os.environ[f"{prefix}_REPOSITORY"],
                tag,
                os.environ[f"{prefix}_DIGEST"],
            )
            for chart, prefix in (("flaskapp", "FLASK"), ("mysql", "MYSQL"))
        ]
        if not any(changed):
            print("Both target branch images already match this release.")
            return
        git("switch", "-c", branch, cwd=repo)
        git("add", "--", str(Path("flaskapp") / values_file), str(Path("mysql") / values_file), cwd=repo)
        git("-c", "user.name=GitOps CI", "-c", "user.email=gitops-ci@users.noreply.gitlab.com",
            "commit", "-m", f"deploy(flaskapp): {tag}", cwd=repo)
        # A retried job can reuse a branch created before an API interruption.
        remote_branch = subprocess.run(
            ["git", "-c", "credential.helper=", "ls-remote", "--exit-code", "origin", f"refs/heads/{branch}"],
            cwd=repo,
            check=False,
            stdout=subprocess.DEVNULL,
        )
        if remote_branch.returncode == 2:
            git("-c", "credential.helper=", "push", "origin", f"HEAD:refs/heads/{branch}", cwd=repo)
        else:
            remote_branch.check_returncode()
            git("-c", "credential.helper=", "fetch", "origin", f"refs/heads/{branch}", cwd=repo)
            git("diff", "--exit-code", "FETCH_HEAD", "HEAD", "--",
                str(Path("flaskapp") / values_file), str(Path("mysql") / values_file), cwd=repo)

    try:
        result = merge_requests(project, token, payload={
            "source_branch": branch,
            "target_branch": target,
            "title": f"deploy(flaskapp): {tag}",
            "remove_source_branch": True,
        })
    except HTTPError:
        existing = merge_requests(project, token, query=query)
        if not existing:
            raise
        result = existing[0]
    print(result["web_url"])


if __name__ == "__main__":
    main()
