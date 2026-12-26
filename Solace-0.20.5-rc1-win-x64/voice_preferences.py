"""Owner playback settings, separate from permission and recording controls."""
from pydantic import BaseModel, ConfigDict, Field

from vault import locked, publish, seal, unseal


class Playback(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    voice: str = Field(default="", max_length=160)
    rate: int = Field(default=0, ge=-2, le=2)


class Preferences(Playback):
    volume: int = Field(default=100, ge=0, le=100)

    def save(self, path):
        raw = self.model_dump_json().encode()
        with locked(path):
            publish(path, seal(raw, "voice"), "voice", raw, replace=path.exists())

    @classmethod
    def load(cls, path):
        with locked(path):
            if not path.exists():
                return cls()
            return cls.model_validate_json(unseal(path.read_bytes(), "voice"))
