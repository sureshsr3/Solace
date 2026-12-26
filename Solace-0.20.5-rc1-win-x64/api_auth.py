"""Session-local client grants. Only the API event loop mutates this registry."""
from hashlib import sha256
import secrets
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

import security_audit as audit

Scope = Literal["chat", "time", "memory", "documents"]


class GrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scopes: list[Scope] = Field(min_length=1, max_length=4)
    ttl_seconds: int = Field(default=120, ge=1, le=300, strict=True)


class Grant(BaseModel):
    id: str
    scopes: list[Scope]
    remaining_seconds: int


class Issued(Grant):
    token: str


class Clients:
    def __init__(self, clock):
        self.clock = clock
        self.entries = {}

    def active(self):
        now = self.clock()
        for key, (_, _, deadline) in list(self.entries.items()):
            if deadline <= now:
                del self.entries[key]
        return self.entries

    def issue(self, body):
        if len(self.active()) >= 16:
            return None
        token = secrets.token_urlsafe(32)
        key = secrets.token_hex(12)
        scopes = frozenset(body.scopes)
        self.entries[key] = (sha256(token.encode()).digest(), scopes, self.clock() + body.ttl_seconds)
        audit.record("api.token", "opened")
        return Issued(id=key, scopes=sorted(scopes), remaining_seconds=body.ttl_seconds, token=token)

    def identify(self, supplied):
        digest = sha256(supplied).digest()
        for key, (expected, scopes, _) in self.active().items():
            if secrets.compare_digest(digest, expected):
                return key, scopes
        return None

    def grants(self):
        now = self.clock()
        return [Grant(id=key, scopes=sorted(scopes), remaining_seconds=int(deadline - now))
                for key, (_, scopes, deadline) in self.active().items()]

    def revoke(self, key):
        if self.active().pop(key, None) is None:
            return False
        audit.record("api.token", "revoked")
        return True
