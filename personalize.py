"""Owner-only installation of the selected local style and bundled personal guide."""
from pathlib import Path
import hashlib
import os
import sys

ROOT = Path(__file__).resolve().parent
APP = ROOT / "Solace-0.20.5-rc1-win-x64"
os.chdir(APP)
sys.path.insert(0, str(APP))

import auth
import learning
import security_audit as audit
from document_rag import DocumentIndex
from permissions import confirmed

GUIDE = "Solace-Quickstart.md"
DIGEST = "2341983f8c47414951f44fb76280dec1770ee0fbc868c4734952282e5a8dac16"
STYLE = {"length": -2, "examples": -1, "format": -1}


def apply_style():
    prefs = learning.Learning()
    prefs.command("on")
    if not prefs.enabled:
        raise RuntimeError("Cannot load preferences.")
    if prefs.scores == STYLE:
        print("Short conversational style already saved.")
        return
    if prefs.scores and not confirmed(auth.terminal_input("Replace previous reply style? [yes/no] ")):
        print("Kept previous style.")
        return
    prefs.scores = STYLE.copy()
    prefs.command("save")
    saved = learning.Learning()
    saved.command("on")
    if not saved.enabled or saved.scores != STYLE or saved.ratings != prefs.ratings:
        raise RuntimeError("Style verification failed.")
    print("Short conversational style saved and verified.")


def add_guide(index):
    if hashlib.sha256(index.read(GUIDE)).hexdigest() != DIGEST:
        raise ValueError("Guide changed.")
    print(index.index(GUIDE))
    if GUIDE not in index.list_names():
        raise RuntimeError("Index verification failed.")
    print("Guide verified in the local document index.")


def main():
    print("Sign in to save the short conversational style and index Solace-Quickstart.md.")
    print("No personal facts will be requested. No cloud requests will be made.")
    audit.start()
    identity = auth.authenticate()
    with auth.session(identity):
        if not auth.session_active():
            raise auth.Locked()
        apply_style()
        if not auth.session_active():
            raise auth.Locked()
        add_guide(DocumentIndex())
    print("In a new Solace AI Terminal session, use /learn on, then /local with your question.")
    print("Try /search-docs reply style or select Documents in local web chat.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError, auth.Locked):
        raise SystemExit("Setup stopped. Sign in again to resume.")
    except Exception as exc:
        raise SystemExit("Setup incomplete (" + type(exc).__name__ + "). Check the guide and local storage.") from None
