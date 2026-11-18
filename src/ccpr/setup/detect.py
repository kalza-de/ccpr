"""Deterministic, local, network-free project detection for the
`project-setup` recipe's `detect` step and `ccpr config detect`.

Every fact is a filesystem check or a local `git` call (`remote get-url`,
`rev-list --count`); never `fetch`/`ls-remote`, so an unreachable remote does
not slow it down or change the result. `git_host` is a heuristic over the remote
URL string only. Everything is best-effort: an unrecognised project reports
empty languages and no suggested commands, and the recipe's `ask` step asks
the human instead.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..engine.gitops import GitError, run_git, run_nul
from ..resolver import load_config
from ..schema.check import CONFIG_FILENAME

_GIT_TIMEOUT_SECONDS = 5

# Ordered: for a mixed-language project the first matching language wins a
# shared `suggested_commands` key. Only a starting point; the ask step lets a
# human override.
LANGUAGE_MARKERS = (
    ("python", ("pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "Pipfile")),
    ("node", ("package.json",)),
    ("go", ("go.mod",)),
    ("rust", ("Cargo.toml",)),
    ("java", ("pom.xml", "build.gradle", "build.gradle.kts")),
)

# Fallback for a language without a manifest marker (a plain project of `*.py`
# files and `unittest` tests). Same language slugs as LANGUAGE_MARKERS.
LANGUAGE_EXTENSIONS = {
    "python": (".py",),
    "node": (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"),
    "go": (".go",),
    "rust": (".rs",),
    "java": (".java",),
}

# The extension scan looks at no more than this many files, and its shallow
# walk (used outside a git repository) no deeper than this many directories.
MAX_FILES_SCANNED = 2000
MAX_WALK_DEPTH = 3

# Never scanned: any hidden directory (`.git`, `.venv`, ...) and these.
_SKIPPED_DIRECTORIES = frozenset(
    {"node_modules", "vendor", "venv", "__pycache__", "site-packages", "target", "build", "dist"}
)

# Files whose text may name pytest as a dependency or configure it, plus
# `requirements*.txt` (`requirements-dev.txt`, `requirements_test.txt`, ...).
_PYTEST_EVIDENCE_FILES = ("pyproject.toml", "setup.cfg", "tox.ini", "requirements.txt", "Pipfile", "noxfile.py")
# Files whose mere presence is pytest evidence.
_PYTEST_MARKER_FILES = ("pytest.ini", "conftest.py", "tests/conftest.py")
_UNITTEST_COMMAND = "python3 -m unittest"

# "tests"/"lint" follow the command names of `ccpr.config.yml`'s `commands`
# mapping, not the language-generic "test".
SUGGESTED_COMMANDS = {
    "python": {"tests": "pytest -q", "lint": "ruff check ."},
    "node": {"tests": "npm test"},
    "go": {"tests": "go test ./...", "lint": "go vet ./..."},
    "rust": {"tests": "cargo test", "lint": "cargo clippy"},
    "java": {"tests": "mvn test"},
}

# Where a project keeps its own tools, searched in this order before `PATH`;
# language-independent. The suggestion names the tool by this relative path
# because a configured command is run without a shell, so a bare name is looked
# up on `PATH` only.
LOCAL_TOOL_DIRS = (".venv/bin", "venv/bin", "node_modules/.bin", "vendor/bin")

# node dependency name -> reported framework slug. Best-effort: only
# the handful of frameworks common enough to be worth a heuristic.
NODE_FRAMEWORK_DEPENDENCIES = (
    ("react", "react"),
    ("vue", "vue"),
    ("next", "next"),
    ("svelte", "svelte"),
    ("express", "express"),
    ("@angular/core", "angular"),
)


@dataclass
class DetectionResult:
    """Everything `detect()` could determine about a project, without
    asking a human anything. JSON-serialisable via `dataclasses.asdict()`.
    """

    project_root: str
    git_remote_url: str | None
    git_host: str  # "github" | "gitlab" | "forgejo-gitea" | "other" | "unknown"
    languages: list[str]  # detected language slugs, in LANGUAGE_MARKERS order
    frameworks: list[str]  # detected framework slugs (currently: node only)
    has_docs_dir: bool
    suggested_commands: dict[str, str]  # command name -> shell command string
    command_gaps: dict[str, dict[str, str]]  # command name -> {command, reason} of a suggestion that is not runnable
    commit_count: int
    is_greenfield: bool  # very few/no commits and no recognised source markers
    existing_config: bool  # anything under the name ccpr.config.yml counts: any file type, valid or not


def detect(project_root):
    """Run every detection check against `project_root`. Never raises
    on an unreadable/malformed marker file or a missing git remote --
    each check degrades to its "nothing detected" value instead.
    """
    project_root = Path(project_root)

    remote_url = _git_remote_url(project_root)
    languages = _detect_languages(project_root)
    commit_count = _git_commit_count(project_root)
    suggested, gaps = _suggested_commands(project_root, languages)

    return DetectionResult(
        project_root=str(project_root),
        git_remote_url=remote_url,
        git_host=_detect_git_host(remote_url),
        languages=languages,
        frameworks=_detect_node_frameworks(project_root) if "node" in languages else [],
        has_docs_dir=(project_root / "docs").is_dir(),
        suggested_commands=suggested,
        command_gaps=gaps,
        commit_count=commit_count,
        is_greenfield=(commit_count <= 1 and not languages),
        existing_config=os.path.lexists(project_root / CONFIG_FILENAME),
    )


_SYMLINK_REASON = (
    "is a symlink; ccpr config show, write, propose-mappings and pin-version refuse to follow it, "
    "replace the link by a regular file with the same content (or remove it for a first write)"
)


def config_symlink_reason(config_path):
    """Why `config show`, `write`, `propose-mappings` and `pin-version` refuse
    `config_path`, or `None` when it is not a symlink (a dangling link is
    one too).
    """
    return _SYMLINK_REASON if os.path.islink(config_path) else None


def config_issues(project_root):
    """The problems of an existing `ccpr.config.yml`, one formatted string per
    issue as `load_config` (the classifier `init` uses) reports them, plus one
    when the file is a symlink (`config show`, `write`, `propose-mappings` and
    `pin-version` refuse it); empty for a valid regular file or an absent
    config. Kept out of `DetectionResult` so that stays unchanged for a valid
    project.
    """
    issues = [issue.format() for issue in load_config(project_root).issues]
    config_path = Path(project_root) / CONFIG_FILENAME
    reason = config_symlink_reason(config_path)
    if reason is not None:
        issues.append(f"{config_path}: <config>: {reason}")
    return issues


def _run_git(project_root, *args):
    try:
        return run_git(
            ["git", "-C", str(project_root), *args],
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git_remote_url(project_root):
    """The `origin` remote's URL, credentials redacted, or `None`. Only `origin`
    is checked; another remote name reports `git_host: "unknown"` and the `ask`
    step covers it.
    """
    result = _run_git(project_root, "remote", "get-url", "origin")
    if result is None or result.returncode != 0:
        return None
    url = result.stdout.strip()
    return _redact_credentials(url) if url else None


# A URL's userinfo segment ("user:pass@"), anchored to "://" so the scp-like
# SSH form ("git@host:path") is untouched: its "git@" is a fixed service-account
# name and stripping it would break the URL.
_URL_USERINFO_RE = re.compile(r"(://)[^/@]*@")


def _redact_credentials(url):
    """Strip a `scheme://user[:pass]@host/...` URL's userinfo segment.

    CI systems embed short-lived push tokens in `origin` (GitLab CI's
    `gitlab-ci-token:<token>@`, GitHub Actions' `x-access-token:<token>@`) and
    `ccpr config detect` prints this field verbatim, also headless in CI, so a
    raw token must never reach that output.
    """
    return _URL_USERINFO_RE.sub(r"\1", url)


def _git_commit_count(project_root):
    result = _run_git(project_root, "rev-list", "--count", "HEAD")
    if result is None or result.returncode != 0:
        return 0
    try:
        return int(result.stdout.strip())
    except ValueError:
        return 0


def _detect_git_host(remote_url):
    if not remote_url:
        return "unknown"
    lowered = remote_url.lower()
    if "github.com" in lowered:
        return "github"
    if "gitlab" in lowered:
        return "gitlab"
    if "gitea" in lowered or "forgejo" in lowered:
        return "forgejo-gitea"
    return "other"


def _detect_languages(project_root):
    marked = {
        language
        for language, markers in LANGUAGE_MARKERS
        if any((project_root / marker).is_file() for marker in markers)
    }
    extensions = _scanned_extensions(project_root) if len(marked) < len(LANGUAGE_MARKERS) else set()
    return [
        language
        for language, _ in LANGUAGE_MARKERS
        if language in marked or extensions.intersection(LANGUAGE_EXTENSIONS[language])
    ]


def _scanned_extensions(project_root):
    """The lowercase file extensions among at most `MAX_FILES_SCANNED` files:
    tracked plus untracked-but-not-ignored files when `project_root` is in a git
    repository, else a shallow directory walk. Vendored and hidden directories
    are skipped either way.
    """
    paths = _git_listed_paths(project_root)
    if paths is None:
        paths = _walked_paths(project_root)
    extensions = set()
    for count, path in enumerate(paths):
        if count >= MAX_FILES_SCANNED:
            break
        extensions.add(Path(path).suffix.lower())
    return extensions


def _is_skipped_directory(name):
    return name.startswith(".") or name in _SKIPPED_DIRECTORIES


def _git_listed_paths(project_root):
    """Relative file paths git knows under `project_root` outside skipped
    directories, or `None` when it is not a git repository (or has no files).
    """
    try:
        listed = run_nul(
            project_root,
            ["ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            timeout=_GIT_TIMEOUT_SECONDS,
        )
    except (GitError, OSError, subprocess.TimeoutExpired):
        return None
    if not listed:
        return None
    return (path for path in listed if not any(_is_skipped_directory(part) for part in path.split("/")[:-1]))


def _walked_paths(project_root):
    pending = [(project_root, 0)]
    while pending:
        directory, depth = pending.pop(0)
        try:
            entries = sorted(directory.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if depth < MAX_WALK_DEPTH and not _is_skipped_directory(entry.name):
                    pending.append((entry, depth + 1))
            elif entry.is_file():
                yield entry.name


def _detect_node_frameworks(project_root):
    package_json = project_root / "package.json"
    if not package_json.is_file():
        return []
    try:
        data = json.loads(package_json.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict):
        return []

    dependency_names = set()
    for key in ("dependencies", "devDependencies"):
        deps = data.get(key)
        if isinstance(deps, dict):
            dependency_names.update(deps)

    frameworks = [slug for dep_name, slug in NODE_FRAMEWORK_DEPENDENCIES if dep_name in dependency_names]
    return sorted(set(frameworks))


def _suggested_commands(project_root, languages):
    """The merged per-language suggestions that can run, and a gap
    (`{command, reason}`) for each one that cannot.
    """
    merged = {}
    for language in languages:
        for name, command in _language_commands(project_root, language).items():
            merged.setdefault(name, command)
    suggested = {}
    gaps = {}
    for name, command in merged.items():
        resolved, reason = _resolve_suggestion(project_root, command)
        if resolved is None:
            gaps[name] = {"command": command, "reason": reason}
        else:
            suggested[name] = resolved
    return suggested, gaps


def _resolve_suggestion(project_root, command):
    """Check the first word of `command` without running it: `(command, None)`
    when it resolves (rewritten to its project-local relative path when a
    `LOCAL_TOOL_DIRS` entry holds it, which beats `PATH`), else `(None, reason)`.
    Only the first word is checked, so the inner command of `sh -c` is not.
    """
    try:
        words = shlex.split(command)
    except ValueError:
        return None, "could not be parsed"
    if not words:
        return None, "could not be parsed"
    tool = words[0]
    if "/" in tool:
        if _is_executable_file(project_root / tool):
            return command, None
        return None, f"{tool} is not an executable file"
    for directory in LOCAL_TOOL_DIRS:
        if _is_executable_file(project_root / directory / tool):
            return shlex.join([f"{directory}/{tool}", *words[1:]]), None
    if shutil.which(tool) is not None:
        return command, None
    return None, f"{tool} not found in {', '.join(LOCAL_TOOL_DIRS[:-1])}, {LOCAL_TOOL_DIRS[-1]} or on PATH"


def _is_executable_file(path):
    return path.is_file() and os.access(path, os.X_OK)


def _language_commands(project_root, language):
    commands = dict(SUGGESTED_COMMANDS.get(language, {}))
    if language == "python" and not _pytest_is_evidenced(project_root):
        commands["tests"] = _UNITTEST_COMMAND
    return commands


_PYTEST_EVIDENCE_MAX_BYTES = 64 * 1024


def _pytest_is_evidenced(project_root):
    if any((project_root / name).is_file() for name in _PYTEST_MARKER_FILES):
        return True
    candidates = [project_root / name for name in _PYTEST_EVIDENCE_FILES]
    candidates += sorted(project_root.glob("requirements*.txt"))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            with path.open("rb") as handle:
                text = handle.read(_PYTEST_EVIDENCE_MAX_BYTES).decode("utf-8", errors="ignore")
        except OSError:
            continue
        if "pytest" in text.lower():
            return True
    return False
