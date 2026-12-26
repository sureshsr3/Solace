"""Verify an offline release against the current source commit before testing."""
import argparse
from collections import Counter
import hashlib
import io
from pathlib import Path
from zipfile import ZipFile

from build_release import DIST, VERSION, git

SOURCE_ONLY = {".gitignore", "release-files.txt", "build_release.py", "verify_release.py", "test_gemini.py"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(extract=False, revision="HEAD"):
    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    files = git("show", commit + ":release-files.txt").decode().splitlines()
    tracked = set(git("ls-tree", "-r", "--name-only", commit).decode().splitlines())
    require(set(files) == tracked - SOURCE_ONLY, "Review release manifest coverage")
    name = f"Solace-{VERSION}-win-x64"
    target = DIST / (name + ".zip")
    with target.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    checksum = target.with_suffix(".zip.sha256").read_text(encoding="ascii").strip()
    require(checksum == f"{digest}  {target.name}", "Release checksum mismatch")
    source = git("archive", "--format=zip", commit, "--", *files)
    prefix = name + "/"
    with ZipFile(target) as archive, ZipFile(io.BytesIO(source)) as src:
        members = archive.namelist()
        require(len(set(m.casefold() for m in members)) == len(members), "Duplicate ZIP paths")
        wheels = [m for m in members if m.startswith(prefix + "wheels/") and m.endswith(".whl")]
        require(all("/" not in m[len(prefix + "wheels/"):] and "\\" not in m and ":" not in m
                    for m in wheels), "Invalid wheel path")
        expected = {prefix + f for f in files} | {prefix + "BUILD.txt"} | set(wheels)
        require(set(members) == expected, "Unexpected or missing release files")
        require(archive.read(prefix + "BUILD.txt").decode() == f"Solace {VERSION}\nGit {commit}\n",
                "Build identity mismatch")
        for f in files:
            require(archive.read(prefix + f) == src.read(f), f"Source mismatch for {f}")
        lock = src.read("requirements-windows.txt").decode("ascii").splitlines()
        pins = Counter(line.split("--hash=sha256:")[1] for line in lock)
        hashes = Counter()
        for wheel in wheels:
            with archive.open(wheel) as stream:
                hashes[hashlib.file_digest(stream, "sha256").hexdigest()] += 1
        require(pins and hashes == pins, "Bundled wheels differ from pinned dependencies")
        print(f"Verified {commit[:7]} | {len(files)} source files | {len(wheels)} wheels | {digest}")
        if extract:
            destination = DIST / "qa"
            (destination / name).mkdir(parents=True, exist_ok=False)
            archive.extractall(destination)
            print("Extracted to", destination / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", action="store_true", help="create a fresh dist/qa installation folder")
    parser.add_argument("--commit", default="HEAD", help="trusted Git revision for this release version")
    args = parser.parse_args()
    verify(args.extract, args.commit)
