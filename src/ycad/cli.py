"""The command itself: `git ycad diff file.FCStd` or `git ycad old new`,
the --decimals setting, reading the last commit from git, and plain
error messages instead of tracebacks.
"""

import io
import os
import subprocess
import sys

from ycad import output, values
from ycad.fcstd import YcadError, read_file, read_model
from ycad.output import show_changes


def git_version(path: str, commit: str = "HEAD") -> io.BytesIO | None:
    """Return a file as it was in a git commit, ready for zipfile.

    None means the file isn't in that commit yet (a new file).
    """
    try:
        result = subprocess.run(
            ["git", "show", f"{commit}:./{path}"],
            capture_output=True,
            check=True,
        )
    except FileNotFoundError:
        raise YcadError("git isn't installed (or not on PATH)") from None
    except subprocess.CalledProcessError as error:
        message = error.stderr.decode(errors="replace").lower()
        if "not a git repository" in message:
            raise YcadError(
                "not inside a git repository. "
                "To compare two files directly: git ycad old.FCStd new.FCStd"
            ) from None
        new_file = ("does not exist", "exists on disk, but not in")
        no_commits_yet = f"invalid object name '{commit.lower()}'"  # a fresh repo
        if any(text in message for text in new_file) or no_commits_yet in message:
            return None
        raise YcadError(f"git couldn't read {path}: {message.strip()}") from None
    return io.BytesIO(result.stdout)


MAX_DECIMALS = 10


def decimals_setting(args: list[str]) -> int:
    """How many decimals to show: --decimals N, else git config, else 2.

    `git config ycad.decimals 3` sets it for one repo, and with --global
    for every repo; git itself picks the repo setting over the global one.
    The flag is removed from args, so only the file names are left.
    """
    if "--decimals" in args:
        i = args.index("--decimals")
        text = args[i + 1] if i + 1 < len(args) else ""
        del args[i : i + 2]
        where = "--decimals"
    else:
        try:
            result = subprocess.run(
                ["git", "config", "--get", "ycad.decimals"],
                capture_output=True,
                text=True,
                check=False,  # "not set" is a normal answer, not an error
            )
        except FileNotFoundError:  # git isn't installed: use the default
            return 2
        text = result.stdout.strip()
        if not text:
            return 2
        where = "git config ycad.decimals"
    if not text.isdigit() or int(text) > MAX_DECIMALS:
        sys.exit(
            f"ycad: {where} needs a whole number from 0 to {MAX_DECIMALS}, got {text!r}"
        )
    return int(text)


USAGE = """usage:
  git ycad diff file.FCStd          what changed since the last commit
  git ycad old.FCStd new.FCStd      compare two files
options:
  --decimals N                      decimals to show (or: git config ycad.decimals N)
  --all                             also list what is normally only counted"""


def compare(args: list[str], show_all: bool = False) -> None:
    """Read the two versions the arguments name, and print what changed."""
    if len(args) == 1:
        committed = git_version(args[0])
        if committed is None:  # like git: a brand-new file is all additions
            print(
                f"ycad: {args[0]} isn't in the last commit yet: all of it is new",
                file=sys.stderr,
            )
            old = read_model([])
        else:
            old = read_file(committed, f"{args[0]} (last commit)")
        if committed is not None and not os.path.exists(args[0]):
            print(f"ycad: {args[0]} was deleted: all of it is removed", file=sys.stderr)
            new = read_model([])
        else:
            new = read_file(args[0])
    elif len(args) == 2:
        old = read_file(args[0])
        new = read_file(args[1])
    else:
        raise YcadError(f"expected one or two files, got {len(args)}\n{USAGE}")
    show_changes(old, new, show_all)


def use_color() -> bool:
    """Colours for a person: on a terminal, or in the pager git opens for one."""
    if "NO_COLOR" in os.environ:
        return False
    return sys.stdout.isatty() or os.environ.get("GIT_PAGER_IN_USE") == "true"


def all_setting() -> bool:
    """Is ycad.all on in git config? `git diff` has no room for ycad's own flags,
    but `git -c ycad.all=true diff` passes this one along."""
    result = subprocess.run(
        ["git", "config", "--type=bool", "--get", "ycad.all"],
        capture_output=True,
        text=True,
        check=False,  # "not set" is a normal answer, not an error
    )
    return result.stdout.strip() == "true"


def git_driver(args: list[str]) -> None:
    """Print one file's changes for git itself (diff.ycad.command).

    Git picks the two versions and passes: path, old file, old hash, old mode,
    new file, new hash, new mode (and two more for a rename). The missing side
    of a new or deleted file is /dev/null.
    """
    path = args[0]
    print(f"=== {path}" + (f" → {args[7]}" if len(args) > 7 else ""))
    if len(args) < 7:  # git passes only the path while a merge is unresolved
        print("unmerged: pick one version first")
        return
    try:
        old, new = (
            read_model([]) if file == os.devnull else read_file(file, path)
            for file in (args[1], args[4])
        )
    except YcadError as error:  # git stops at the first failure: explain, go on
        print(f"ycad: {error}")
        return
    show_changes(old, new, all_setting())


def main() -> None:
    args = sys.argv[1:]
    if args and args[0] == "driver":
        values.DECIMALS = decimals_setting([])
        if not use_color():
            output.RED = output.GREEN = output.RESET = ""
        output.LIST_HINT = "To list them: git -c ycad.all=true diff ..."
        git_driver(args[1:])
        return
    if args and args[0] == "diff":
        args = args[1:]
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return
    # The setting lives in values.py (ftm reads it there), so set it there:
    # like assigning a static field on another class in Java.
    values.DECIMALS = decimals_setting(args)
    show_all = "--all" in args
    args = [arg for arg in args if arg != "--all"]
    try:
        compare(args, show_all)
    except YcadError as error:
        sys.exit(f"ycad: {error}")
    except Exception as error:  # a bug in ycad: say so plainly, not a traceback
        if os.environ.get("YCAD_DEBUG"):
            raise
        sys.exit(
            f"ycad: unexpected problem ({type(error).__name__}: {error}).\n"
            "Please report it with the file; run with YCAD_DEBUG=1 for details."
        )
