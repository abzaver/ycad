"""ycad as git's own diff tool for .FCStd files: git picks the versions."""

import shutil
import subprocess
import sys

import pytest
from helpers import FIXTURES, make_repo

from ycad.cli import main


@pytest.fixture
def git(tmp_path, monkeypatch):
    """A repo with bracket v1 and v2 committed, and git set up to use ycad."""
    make_repo(tmp_path)
    monkeypatch.chdir(tmp_path)

    def run(*args: str) -> str:
        user = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
        result = subprocess.run(["git", *user, *args], capture_output=True, check=True)
        return result.stdout.decode()

    code = "from ycad import main; main()"
    run("config", "diff.ycad.command", f"'{sys.executable}' -c '{code}' driver")
    (tmp_path / ".gitattributes").write_text("*.FCStd diff=ycad\n")
    run("commit", "-qam", "v2")
    return run


def test_any_two_commits(git):
    printed = git("diff", "HEAD~1", "HEAD")
    assert printed.startswith("=== bracket.FCStd\nBody\n")
    assert "Radius: 11.09 → 5.32 mm" in printed, "and no colour codes in a pipe"


def test_the_other_direction(git):
    assert "Radius: 5.32 → 11.09 mm" in git("diff", "HEAD", "HEAD~1")


def test_staged_and_unstaged_changes(git):
    shutil.copy(FIXTURES / "bracket-v1.FCStd", "bracket.FCStd")
    assert "Radius: 5.32 → 11.09 mm" in git("diff")
    git("add", "bracket.FCStd")
    assert git("diff") == ""
    assert "Radius: 5.32 → 11.09 mm" in git("diff", "--staged")


def test_hidden_changes_can_be_listed(git):
    printed = git("diff", "HEAD~1", "HEAD")
    assert "To list them: git -c ycad.all=true diff" in printed
    assert "(computed shapes)" not in printed
    printed = git("-c", "ycad.all=true", "diff", "HEAD~1", "HEAD")
    assert "Shape: changed (computed shapes)" in printed
    assert "Not shown" not in printed


def test_history_of_a_file(git):
    printed = git("log", "-p", "--ext-diff", "--", "bracket.FCStd")
    assert "Radius: 11.09 → 5.32 mm" in printed
    assert "+ Body" in printed, "the first commit adds everything"


def test_deleted_and_renamed_files(git):
    git("mv", "bracket.FCStd", "holder.FCStd")
    assert "=== bracket.FCStd → holder.FCStd" in git("diff", "--staged", "-M")
    git("rm", "-qf", "holder.FCStd")
    assert "- Body" in git("diff", "HEAD")


def test_a_broken_file_does_not_stop_the_others(git, tmp_path):
    (tmp_path / "bracket.FCStd").write_text("not a zip")
    shutil.copy(FIXTURES / "bracket-v1.FCStd", "other.FCStd")
    git("add", "-N", "other.FCStd")
    printed = git("diff")
    assert "ycad: bracket.FCStd: not a FreeCAD file" in printed
    assert "=== other.FCStd" in printed


def test_unmerged_file(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["git-ycad", "driver", "part.FCStd"])
    main()
    assert "unmerged" in capsys.readouterr().out
