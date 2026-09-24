"""Documents what `git submodule add` does when the target path is
already a plain (non-submodule) git clone of the same origin -- the
"practice test" for the install docs: a user who ran
`git clone <ccpr-url> .ccpr` by hand (instead of `git submodule add`)
and then wants their project to track it as a real submodule.

This is real git behaviour, not ccpr code -- there is nothing in
`ccpr.install` to exercise here. The test exists so that behaviour is
pinned down and re-verified on whatever git version CI happens to run,
instead of being asserted from memory in a docstring/README somewhere.
"""

import subprocess


def _run(args, cwd, **kwargs):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, **kwargs)


def _run_ok(args, cwd, **kwargs):
    result = _run(args, cwd, **kwargs)
    assert result.returncode == 0, result.stderr
    return result


def test_submodule_add_adopts_an_existing_clone_of_the_same_origin(tmp_path):
    origin = tmp_path / "origin.git"
    _run_ok(["git", "init", "--bare", str(origin)], cwd=tmp_path)

    seed = tmp_path / "seed"
    seed.mkdir()
    _run_ok(["git", "init"], cwd=seed)
    _run_ok(["git", "config", "user.email", "test@example.invalid"], cwd=seed)
    _run_ok(["git", "config", "user.name", "Test"], cwd=seed)
    (seed / "marker.txt").write_text("origin content\n")
    _run_ok(["git", "add", "marker.txt"], cwd=seed)
    _run_ok(["git", "commit", "-m", "seed commit"], cwd=seed)
    _run_ok(["git", "push", str(origin), "HEAD:main"], cwd=seed)

    project = tmp_path / "project"
    project.mkdir()
    _run_ok(["git", "init"], cwd=project)
    _run_ok(["git", "config", "user.email", "test@example.invalid"], cwd=project)
    _run_ok(["git", "config", "user.name", "Test"], cwd=project)

    # The user clones by hand instead of using `git submodule add`.
    env_allow_file = {"GIT_ALLOW_PROTOCOL": "file"}
    _run_ok(
        ["git", "clone", str(origin), ".ccpr"],
        cwd=project,
        env={**_os_environ(), **env_allow_file},
    )
    assert (project / ".ccpr" / "marker.txt").is_file()
    assert not (project / ".gitmodules").exists()

    # `git submodule add` over that existing, already-populated
    # directory: this is the behaviour under test.
    result = _run(
        ["git", "submodule", "add", str(origin), ".ccpr"],
        cwd=project,
        env={**_os_environ(), **env_allow_file},
    )

    # Documented finding: git ADOPTS the existing clone in place --
    # it does not re-clone, does not fail, and does not delete the
    # existing content. It registers the path in .gitmodules and
    # stages it as a submodule, keeping the working tree as-is.
    assert result.returncode == 0, result.stderr
    assert (project / ".gitmodules").is_file()
    gitmodules = (project / ".gitmodules").read_text()
    assert '[submodule ".ccpr"]' in gitmodules
    assert (project / ".ccpr" / "marker.txt").is_file()

    status = _run_ok(["git", "status", "--porcelain"], cwd=project)
    # .gitmodules and the new submodule gitlink are staged.
    assert "A  .gitmodules" in status.stdout
    assert ".ccpr" in status.stdout


def _os_environ():
    import os

    return dict(os.environ)
