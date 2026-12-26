"""Build a reproducible Windows x64 offline ZIP from a reviewed Git commit."""
import hashlib
import io
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
VERSION = "0.20.5-rc1"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def dependencies(lock, directory):
    required = {}
    for line in lock.splitlines():
        match = re.fullmatch(r"([\w.-]+)==([\w.]+) --hash=sha256:([a-f0-9]{64})", line)
        if not match:
            raise ValueError("Invalid dependency lock")
        name, version, digest = match.groups()
        required[digest] = (name.replace("-", "_") + "-" + version + "-").lower()
    for wheel in sorted(directory.glob("*.whl")):
        with wheel.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        prefix = required.pop(digest, None)
        if not prefix or not wheel.name.lower().startswith(prefix):
            raise ValueError("Unexpected or altered wheel")
        yield wheel
    if required or not lock.strip():
        raise ValueError("Missing release wheels")


def build():
    if git("status", "--porcelain"):
        raise SystemExit("Build from a clean working tree.")
    commit = git("rev-parse", "HEAD").decode().strip()
    files = git("show", commit + ":release-files.txt").decode().splitlines()
    if not files or any(not re.fullmatch(r"(?:(?:tests|web|plugins)/)?[\w-]+\.(?:py|md|ps1|css|js|html|json|txt)|env\.example|tests/capture\.test\.js", f) for f in files):
        raise ValueError("Invalid release file list")
    source = git("archive", "--format=zip", commit, "--", *files)
    name = f"Solace-{VERSION}-win-x64"
    target = DIST / (name + ".zip")
    staging = target.with_suffix(".tmp")
    DIST.mkdir(exist_ok=True)
    with ZipFile(io.BytesIO(source)) as src:
        if {p.filename for p in src.infolist() if not p.is_dir()} != set(files):
            raise ValueError("Release file mismatch")
        wheels = list(dependencies(src.read("requirements-windows.txt").decode(), DIST / "wheels"))
        with ZipFile(staging, "w") as out:
            for f in sorted(files):
                out.writestr(ZipInfo(name + "/" + f), src.read(f), compress_type=ZIP_DEFLATED)
            out.writestr(ZipInfo(name + "/BUILD.txt"), f"Solace {VERSION}\nGit {commit}\n")
            for wheel in wheels:
                out.writestr(ZipInfo(name + "/wheels/" + wheel.name), wheel.read_bytes())
    with ZipFile(staging) as archive:
        if archive.testzip():
            raise ValueError("ZIP integrity check failed")
    with staging.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if target.exists():
        with target.open("rb") as stream:
            previous = hashlib.file_digest(stream, "sha256").hexdigest()
        staging.unlink()
        if previous != digest:
            raise SystemExit("Release ZIP already exists with different contents. Choose a new version.")
    else:
        staging.rename(target)  # On Windows an existing destination is never replaced.
    target.with_suffix(".zip.sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii")
    print(target, digest)


if __name__ == "__main__":
    build()
