#!/usr/bin/env python3
"""Create or verify a private tar.gz of a standalone checkout. Never delete the source."""
import argparse
import gzip
import hashlib
import os
import stat
import subprocess
import tarfile
import tempfile
import zlib
from pathlib import Path, PurePosixPath

from inventory import git, physical_path, workspace


def demand(condition, message):
    if not condition:
        raise ValueError(message)


def layout(root, excluded):
    gd = root / ".git"
    demand(gd.is_dir() and not gd.is_symlink(), "use a standalone .git directory")
    top = os.fsdecode(git(root, "rev-parse", "--show-toplevel")).rstrip("\n")
    demand(Path(top).resolve() == root and not git(root, "config", "--get", "core.worktree", allow=(0, 1)),
           "explicit or external worktree; verify a portable restore separately")
    common = os.fsdecode(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).rstrip("\n")
    demand(Path(common).resolve() == gd, "shared or external Git directory")
    trees = [v for v in git(root, "worktree", "list", "--porcelain", "-z").split(b"\0")
             if v.startswith(b"worktree ")]
    demand(trees == [b"worktree " + os.fsencode(root)], "other registered worktrees; review common storage")
    demand(not (gd / "objects/info/alternates").exists(), "alternate object store; use a tailored backup")
    for rel in excluded:
        # Restrict generic exclusions to exact, ignored, untracked directories.
        path = Path(rel)
        demand(path.parts and not path.is_absolute() and str(path) == rel
               and ".." not in path.parts and ".git" not in path.parts, "invalid exclusion")
        demand(physical_path(str(root / path)).is_dir(), "invalid exclusion")
        demand(not git(root, "--literal-pathspecs", "ls-files", "-z", "--", rel), "exclusion contains tracked files")
        # check-ignore accepts pathnames and rejects Git's "literal" magic.
        git(root, "check-ignore", "-q", "--", "./" + rel)


def entries(root, excluded):
    """Snapshot membership and file identity; symlinks are never followed."""
    result = {}
    missing = set(excluded)
    device = root.stat().st_dev
    def visit(p):
        rel = str(p.relative_to(root))
        if rel in excluded:
            missing.remove(rel)
            return
        st = p.lstat()
        mode = st.st_mode
        demand(st.st_dev == device, "filesystem boundary: " + rel)
        demand(stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode),
               "special file requires individual handling: " + rel)
        if p.name == ".git" and p != root / ".git":
            raise ValueError("nested Git checkout: " + rel)
        if stat.S_ISDIR(mode) and p != root / ".git" and (p / "HEAD").is_file() and (p / "objects").is_dir() and (p / "refs").is_dir():
            raise ValueError("nested Git object store: " + rel)
        if rel.startswith(".git/") and stat.S_ISLNK(mode):
            raise ValueError("symlink in Git metadata: " + rel)
        result[rel] = (st.st_dev, st.st_ino, mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        if stat.S_ISDIR(mode):
            for child in p.iterdir():
                visit(child)
    visit(root)
    demand(not missing, "missing, overlapping or incorrectly cased exclusion")
    return result


def file_hash(stream):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.digest()


def pack(root, snapshot, destination):
    # An explicit NUL-delimited file list avoids matching same-named nested directories.
    with tempfile.TemporaryFile(dir=destination.parent) as names, destination.open("wb") as raw:
        for name in snapshot:
            names.write(os.fsencode("./" + name if name != "." else ".") + b"\0")
        names.seek(0)
        cmd = ["tar", "-cf", "-", "-C", str(root), "--no-recursion", "--null", "-T", "-"]
        # Disable synthetic AppleDouble members and inherited GNU tar options
        # (which can even request removal of the input files).
        env = dict(os.environ, COPYFILE_DISABLE="1")
        env.pop("TAR_OPTIONS", None)
        with subprocess.Popen(cmd, stdin=names, stdout=subprocess.PIPE, env=env) as tar:
            with tar.stdout, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=3, filename="") as out:
                for chunk in iter(lambda: tar.stdout.read(1024 * 1024), b""):
                    out.write(chunk)
            if tar.wait():
                raise ValueError("tar did not finish successfully")
        raw.flush()
        os.fsync(raw.fileno())


def verify(root, excluded, snapshot, archive):
    # Check the gzip trailer as well as the members (tar may stop before the trailer).
    with gzip.open(archive, "rb") as stream:
        while stream.read(1024 * 1024):
            pass
    seen = set()
    with tarfile.open(archive, "r|gz") as tar:
        for item in tar:
            rel = PurePosixPath(item.name)
            demand(not rel.is_absolute() and ".." not in rel.parts, "unexpected archive path")
            name = str(rel)
            demand(name in snapshot and name not in seen, "unexpected or repeated member: " + name)
            path = root / name
            st = path.lstat()
            if item.islnk():
                target = PurePosixPath(item.linkname)
                valid = (stat.S_ISREG(st.st_mode) and str(target) in seen
                         and os.path.samestat(st, (root / str(target)).lstat()))
            elif item.issym():
                valid = stat.S_ISLNK(st.st_mode) and item.linkname == os.readlink(path)
            elif item.isdir():
                valid = stat.S_ISDIR(st.st_mode)
            elif item.isfile() and stat.S_ISREG(st.st_mode) and st.st_size == item.size:
                with path.open("rb") as source:
                    valid = file_hash(source) == file_hash(tar.extractfile(item))
            else:
                valid = False
            demand(valid, "archive differs from source: " + name)
            if not item.issym() and not item.islnk():
                demand((item.mode & 0o7777) == stat.S_IMODE(st.st_mode), "mode differs: " + name)
            seen.add(name)
    demand(seen == snapshot.keys(), "files missing from archive")
    demand(snapshot == entries(root, excluded), "source changed during verification")


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("repo", type=workspace)
    p.add_argument("archive", help="exact archive path outside the source, in an existing private directory")
    p.add_argument("--exclude-dir", action="append", default=[], metavar="REL")
    p.add_argument("--verify", action="store_true", help="compare an existing archive against the source")
    args = p.parse_args()
    root = args.repo
    dst = physical_path(args.archive)
    demand(dst.parent.is_dir() and not args.archive.endswith(os.sep), "invalid archive destination")
    demand(not any(root.samefile(parent) for parent in dst.parents), "archive must be outside source")
    excluded = set(args.exclude_dir)
    layout(root, excluded)
    snapshot = entries(root, excluded)
    if args.verify:
        demand(dst.is_file(), "expected a regular archive file")
        verify(root, excluded, snapshot, dst)
    else:
        demand(not dst.exists(), "archive already exists")
        with tempfile.NamedTemporaryFile(prefix=".repo-backup-", dir=dst.parent, delete=False) as temp:
            tmp = Path(temp.name)
        try:
            pack(root, snapshot, tmp)
            verify(root, excluded, snapshot, tmp)
            os.link(tmp, dst)  # Publish atomically, without overwriting an existing file.
        finally:
            tmp.unlink(missing_ok=True)
    print(f"Verified {len(snapshot)} entries; archive {dst.stat().st_size} bytes: {dst}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, EOFError, zlib.error, tarfile.TarError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))
