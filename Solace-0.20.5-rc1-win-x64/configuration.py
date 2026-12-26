"""Solace startup configuration. Keep credentials out of diagnostic snapshots."""
from io import StringIO
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values
from dotenv.parser import parse_stream

HOST = "127.0.0.1"
EMBED_MODEL = "nomic-embed-text"
VISION_MODEL = "moondream"
ENV_FILE = Path(__file__).resolve().with_name(".env")


class ConfigurationError(ValueError):
    pass


@lru_cache(maxsize=1)
def file_values():
    try:
        content = ENV_FILE.read_text(encoding="utf-8-sig")
        for binding in parse_stream(StringIO(content)):
            if binding.error:
                raise ConfigurationError(f"Invalid .env syntax on line {binding.original.line}.")
        return dotenv_values(stream=StringIO(content))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError):
        raise ConfigurationError("Cannot read the project .env as UTF-8.") from None


def value(name, default=""):
    if name in os.environ:
        return os.environ[name]
    return file_values().get(name, default) or ""


def number(name, default, minimum, maximum):
    raw = value(name, str(default))
    if not re.fullmatch(r"[0-9]{1,5}", raw) or not minimum <= int(raw) <= maximum:
        raise ConfigurationError(f"{name} must be an integer from {minimum} to {maximum}.")
    return int(raw)


def model(name, default=""):
    raw = value(name, default)
    if len(raw) > 128 or not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*(?::[\w.-]+)?", raw, re.ASCII):
        raise ConfigurationError(f"Missing or invalid {name}.")
    return raw


@dataclass(frozen=True)
class Settings:
    chat_model: str
    ollama_port: int
    timeout: int
    api_port: int
    minimum_free_mib: int
    backup_copies: int = 7


@lru_cache(maxsize=1)
def settings():
    result = Settings(
        model("SOLACE_CHAT_MODEL", "qwen2.5:3b"),
        number("SOLACE_OLLAMA_PORT", 11434, 1024, 65535),
        number("SOLACE_TIMEOUT", 120, 1, 600),
        number("SOLACE_API_PORT", 8000, 1024, 65535),
        number("SOLACE_MIN_FREE_MIB", 100, 1, 65535),
        number("SOLACE_BACKUP_COPIES", 7, 0, 30),
    )
    if result.api_port == result.ollama_port:
        raise ConfigurationError("SOLACE_API_PORT and SOLACE_OLLAMA_PORT must differ.")
    return result


def gemini():
    key = value("GEMINI_API_KEY")
    if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        raise ConfigurationError("Missing or invalid GEMINI_API_KEY.")
    return key, model("GEMINI_MODEL")


def preflight(*, cloud=False):
    try:
        result = settings()
        if cloud:
            gemini()
        return result
    except ConfigurationError as error:
        raise SystemExit(f"Configuration error: {error}") from None


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Validate Solace settings offline.")
    parser.add_argument("--terminal", action="store_true", help="also check Gemini settings")
    args = parser.parse_args()
    preflight(cloud=args.terminal)
    print("Terminal configuration valid." if args.terminal else "Local configuration valid.")
