"""Warnings for run files (`.ccpr-state/runs/<run>.md`) that `HEAD` does not vouch for.

Only the YAML frontmatter text is compared, never the free-form
Markdown body (which is carried over unchanged by `ccpr.engine.runs`). Callers pass
in the frontmatter text (`ccpr.schema.frontmatter.extract_frontmatter`).

The engine commits every run-file write at once (`runs.update()`), so `HEAD` is
the only anchor. Every engine read (`runs._read()` via `verify()`) accepts the
file and warns (`UnverifiedRunCommitWarning`, on every read: a hook usually
reads first and its stderr is not seen) when

- its frontmatter differs from `HEAD` or the file was never committed (a hand
  edit or an interrupted command; the next engine command commits it as it is,
  so after that only the git history records the edit), or
- the last commit touching it does not have the engine's subject
  `chore(ccpr): <run id> <event>` (a human `git commit -am` can legitimately
  commit an edited run file, and a fresh clone could not tell that from a hand
  edit).

The emission never raises, even under `-W error`. This is tamper-evidence, not
authenticity: the subject is forgeable.
"""

import warnings

from ..schema.frontmatter import FrontmatterError, extract_frontmatter
from . import gitops


class UnverifiedRunCommitWarning(UserWarning):
    """A run file differs from `HEAD` or was last committed by someone else than the engine."""


def _normalize(frontmatter_text):
    """Strip a trailing newline before comparing.

    The write side's YAML text ends in a newline, the read side's extracted
    text does not; without normalizing, identical frontmatter would compare
    unequal and every legitimate read would look tampered.
    """
    return frontmatter_text.rstrip("\n")


def _extract_frontmatter_text(raw):
    """`extract_frontmatter(raw).text`, or `None` if `raw` has no well-formed
    frontmatter (`verify()` treats that as a mismatch).
    """
    try:
        return extract_frontmatter(raw).text
    except FrontmatterError:
        return None


def _warn(message):
    """Emit the warning; never raises, so `-W error` cannot turn an accepted
    read into a failure (a guard calling `verify()` would fail closed).
    """
    try:
        warnings.warn(message, UnverifiedRunCommitWarning, stacklevel=3)
    except Warning:
        pass


def abandon_hint(relative_path):
    """The way out when the run cannot be repaired: ending it (human only)."""
    run_id = relative_path.rsplit("/", 1)[-1].removesuffix(".md")
    return f"; or, to give the run up, `ccpr runs abandon {run_id} --reason <why>` ends it and deletes this file"


def _difference(project_root, relative_path, frontmatter_text):
    """How `frontmatter_text`, read from `relative_path`, differs from the
    frontmatter committed at `HEAD`, or `None` if it does not.
    """
    committed = gitops.show_head_content(project_root, relative_path)
    if committed is None:
        return "is not committed"
    committed_frontmatter = _extract_frontmatter_text(committed)
    if committed_frontmatter is None or _normalize(committed_frontmatter) != _normalize(frontmatter_text):
        return "differs from the last commit"
    return None


def verify(project_root, run_id, relative_path, frontmatter_text):
    """Warn (never raise) if `frontmatter_text`, just read from `relative_path`,
    is not what `HEAD` holds from the engine (see the module docstring).
    """
    if (difference := _difference(project_root, relative_path, frontmatter_text)) is not None:
        _warn(f"run file {relative_path} {difference}; the next ccpr command commits it as it is")
        return
    subject = gitops.last_commit_subject(project_root, relative_path)
    if subject is None or not subject.startswith(f"chore(ccpr): {run_id} "):
        _warn(
            f"run file for {run_id!r} at {relative_path} was last committed with subject {subject!r}, "
            f"not the engine's 'chore(ccpr): {run_id} <event>' -- check who changed it"
        )
