"""Single-owner terminal authentication. The vault remains bound to Windows DPAPI."""
import getpass
import agent_context
import team_memory
import visual_memory
import security_audit as audit
import hmac
import json
import math
import os
import sys
import threading
import time
import unicodedata
import warnings
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from vault import DATA, locked, publish, seal, unseal

IDLE_SECONDS = 300
MAX_FAILURES = 5
COOLDOWN = 60
_active = ContextVar("terminal_session", default=None)
_idle_cleanup = ContextVar("idle_cleanup", default=None)


class LoginError(Exception):
    pass


class WrongPassword(LoginError):
    pass


class Locked(BaseException):
    """Unwind the full command stack, including tool approval handlers."""


def secret(prompt):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise LoginError("A private interactive terminal is required.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return unicodedata.normalize("NFC", getpass.getpass(prompt))


def derive(password, salt):
    return Argon2id(salt=salt, length=32, iterations=3, lanes=1,
                    memory_cost=65536).derive(password.encode("utf-8"))


class Owner:
    def __init__(self, path=DATA / "owner.auth"):
        self.path = Path(path)

    def _load(self):
        if not self.path.exists():
            raise LoginError("Owner setup required. Run python main.py --setup in a private terminal.")
        return json.loads(unseal(self.path.read_bytes(), "owner"))

    def _save(self, record, replace=True):
        raw = json.dumps(record).encode()
        publish(self.path, seal(raw, "owner"), "owner", raw, replace=replace)

    def enroll(self, *, change=False):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if change:
            previous = self.login()
        elif self.path.exists():
            raise LoginError("Already configured. Use python main.py --change-password.")
        password = secret("New assistant passphrase (15 or more characters): ")
        if len(password.strip()) < 15 or len(set(password)) < 2:
            raise LoginError("Choose a longer, unique passphrase.")
        if password != secret("Confirm new passphrase: "):
            raise LoginError("Passphrases did not match.")
        salt = os.urandom(16)
        record = {"salt": salt.hex(), "hash": derive(password, salt).hex(),
                  "failures": 0, "until": 0}
        with locked(self.path):
            if change and self._load()["salt"] != previous:
                raise LoginError("Owner changed. Try again.")
            if not change and self.path.exists():
                raise LoginError("Already configured.")
            self._save(record, replace=change)
        print("Owner passphrase saved. Start the assistant with python main.py.")

    @staticmethod
    def check_delay(record):
        wait = math.ceil(record["until"] - time.time())
        if wait > 0:
            audit.record("login.cooldown", "blocked")
            raise LoginError(f"Too many attempts. Retry in {wait} seconds.")

    @audit.tracked("login")
    def login(self):
        if not self.path.parent.exists():
            raise LoginError("Owner setup required. Run python main.py --setup in a private terminal.")
        with locked(self.path):
            self.check_delay(self._load())
        password = secret("Assistant passphrase: ")
        with locked(self.path):
            record = self._load()
            self.check_delay(record)
            actual = derive(password, bytes.fromhex(record["salt"]))
            if not hmac.compare_digest(actual, bytes.fromhex(record["hash"])):
                record["failures"] += 1
                if record["failures"] >= MAX_FAILURES:
                    record.update(failures=0, until=time.time() + COOLDOWN)
                self._save(record)
                self.check_delay(record)
                raise WrongPassword("Incorrect passphrase.")
            if record["failures"] or record["until"]:
                record.update(failures=0, until=0)
                self._save(record)
            return record["salt"]


def authenticate(action=None):
    owner = Owner()
    try:
        if action in ("--setup", "--change-password"):
            change = action == "--change-password"
            audit.tracked("owner.change" if change else "owner.setup")(owner.enroll)(change=change)
            return None
        if action:
            raise LoginError("Use --setup or --change-password.")
        while True:
            try:
                return owner, owner.login()
            except WrongPassword as error:
                print(error)
    except LoginError as error:
        print(error)
    except (KeyboardInterrupt, EOFError):
        print("Login cancelled.")
    except Exception:
        print("Authentication unavailable. Check the Windows profile and owner file.")
    raise SystemExit(1)


@contextmanager
def session(identity):
    token = _active.set(identity)
    memory_token = agent_context.CURRENT.set(agent_context.WorkingMemory())
    visual_token = visual_memory.CURRENT.set({})
    team_token = team_memory.CURRENT.set(team_memory.Board())
    audit.record("session", "opened")
    try:
        yield
    finally:
        agent_context.clear()
        visual_memory.clear()
        visual_memory.CURRENT.reset(visual_token)
        team_memory.clear()
        team_memory.CURRENT.reset(team_token)
        agent_context.CURRENT.reset(memory_token)
        _active.reset(token)
        audit.record("session", "closed")


@contextmanager
def on_idle(cleanup):
    token = _idle_cleanup.set(cleanup)
    try:
        yield
    finally:
        _idle_cleanup.reset(token)


def session_active():
    identity = _active.get()
    if identity is None:
        return False
    owner, version = identity
    try:
        return owner._load()["salt"] == version
    except Exception:
        return False


def terminal_input(prompt):
    identity = _active.get()
    if identity is None:
        raise Locked()
    expired = threading.Event()
    cleanup = _idle_cleanup.get()
    memory = agent_context.CURRENT.get()
    snapshot = visual_memory.CURRENT.get()
    board = team_memory.CURRENT.get()

    def expire():
        expired.set()
        if memory is not None:
            memory.clear()
        if snapshot is not None:
            snapshot.clear()
        if board is not None:
            board.clear()
        if cleanup is not None:
            cleanup()
        audit.record("session.lock", "idle")
        print("\nLocked for inactivity. Press Enter to sign in again.", flush=True)

    start = time.monotonic()
    timer = threading.Timer(IDLE_SECONDS, expire)
    timer.daemon = True
    timer.start()
    try:
        try:
            line = input(prompt)
        finally:
            timer.cancel()
            timer.join()
    except (EOFError, KeyboardInterrupt):
        if expired.is_set() or time.monotonic() - start >= IDLE_SECONDS:
            raise Locked() from None
        raise
    if expired.is_set() or time.monotonic() - start >= IDLE_SECONDS:
        if not expired.is_set():
            audit.record("session.lock", "idle")
        raise Locked()
    if line.strip().casefold() == "/lock":
        audit.record("session.lock", "manual")
        raise Locked()
    if not session_active():
        audit.record("session.lock", "revoked")
        raise Locked()
    return line
