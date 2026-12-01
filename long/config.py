from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_PATH = Path.home() / ".config" / "long" / "config.toml"


class ConfigError(Exception):
    pass


@dataclass
class Config:
    backend: str = "openai"
    openai: dict = field(default_factory=lambda: {
        "base_url": "http://localhost:11434/v1", "model": "qwen2.5-coder:14b", "api_key_env": "OPENAI_API_KEY"})
    llamacpp: dict = field(default_factory=lambda: {"model_path": "", "n_ctx": 8192, "n_gpu_layers": -1})
    skills: dict = field(default_factory=lambda: {"match": "triggers"})  # match: off | triggers | model
    max_steps: int = 12
    mode: str = "manual"          # manual | auto | plan
    trace: bool = False           # show the full trajectory: thinking vs tool calls and results


def load(path: Path | None = None) -> Config:
    cfg = Config()
    p = path or CONFIG_PATH
    if p.is_file():
        data = tomllib.loads(p.read_text())
        cfg.backend = data.get("backend", cfg.backend)
        cfg.max_steps = int(data.get("max_steps", cfg.max_steps))
        cfg.mode = str(data.get("mode", cfg.mode))
        cfg.trace = bool(data.get("trace", cfg.trace))
        cfg.openai.update(data.get("openai", {}))
        cfg.llamacpp.update(data.get("llamacpp", {}))
        cfg.skills.update(data.get("skills", {}))
    return cfg


# ---- creating and updating the config file --------------------------------------------------------------
# Known settings: dotted key -> (type, allowed values or None, comment written into the file).
KEYS: dict[str, tuple[type, tuple[str, ...] | None, str]] = {
    "backend": (str, ("openai", "llamacpp"), "openai | llamacpp"),
    "max_steps": (int, None, "cap on model/tool round trips per request"),
    "mode": (str, ("manual", "auto", "plan"), "manual | auto | plan"),
    "trace": (bool, None, "show the full trajectory"),
    "skills.match": (str, ("off", "triggers", "model"), "off | triggers | model"),
    "openai.base_url": (str, None, "any OpenAI-compatible server"),
    "openai.model": (str, None, ""),
    "openai.api_key_env": (str, None, "name of the env var holding the key (the key itself is never stored here)"),
    "llamacpp.model_path": (str, None, "GGUF file, e.g. ~/models/qwen2.5-7b-instruct-q4_k_m.gguf"),
    "llamacpp.n_ctx": (int, None, ""),
    "llamacpp.n_gpu_layers": (int, None, "-1 offloads every layer"),
    "llamacpp.chat_format": (str, None, "optional llama-cpp-python chat format"),
}
_TOP = ["backend", "max_steps", "mode", "trace"]
_TABLES = ["skills", "openai", "llamacpp"]


def defaults() -> dict:
    """The default settings as a TOML-shaped dict."""
    c = Config()
    return {"backend": c.backend, "max_steps": c.max_steps, "mode": c.mode, "trace": c.trace,
            "skills": dict(c.skills), "openai": dict(c.openai), "llamacpp": dict(c.llamacpp)}


def _str(s: str) -> str:
    esc = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}
    out = []
    for ch in s:
        if ch in esc:
            out.append(esc[ch])
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _key(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _str(k)


def _fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return _str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_fmt(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_fmt(x)}" for k, x in v.items()) + " }"
    raise ConfigError(f"can't write a value of type {type(v).__name__} ({v!r})")


def _line(key: str, value, dotted: str) -> str:
    line = f"{_key(key)} = {_fmt(value)}"
    comment = KEYS.get(dotted, (None, None, ""))[2]
    return f"{line:<40}# {comment}" if comment else line


def render(data: dict) -> str:
    """TOML text for `data`: known settings in a fixed order with comments, unknown keys kept as they are."""
    out = ["# long configuration. Command-line flags override these settings.",
           "# Update one setting with: long --set-config KEY=VALUE  (e.g. openai.model=qwen2.5-coder:7b)", ""]
    scalars = [k for k in data if not isinstance(data[k], dict)]
    for k in sorted(scalars, key=lambda k: (_TOP.index(k) if k in _TOP else len(_TOP), scalars.index(k))):
        out.append(_line(k, data[k], k))
    tables = [k for k in data if isinstance(data[k], dict)]
    for t in sorted(tables, key=lambda k: (_TABLES.index(k) if k in _TABLES else len(_TABLES), tables.index(k))):
        out += ["", f"[{_key(t)}]"]
        out += [_line(k, v, f"{t}.{k}") for k, v in data[t].items()]
    return "\n".join(out) + "\n"


def read_raw(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} is not valid TOML: {e}") from e


def write(path: Path, data: dict) -> None:
    text = render(data)
    tomllib.loads(text)  # never leave a file `load` can't read
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def init(path: Path, force: bool = False) -> Path | None:
    """Write the default config. Refuses an existing file unless `force`; then the old one is kept as
    `<name>.bak`, whose path is returned."""
    backup = None
    if path.exists():
        if not force:
            raise ConfigError(f"{path} already exists (use --force to replace it, or --set-config to change it)")
        backup = path.with_name(path.name + ".bak")
        os.replace(path, backup)
    write(path, defaults())
    return backup


def parse_value(key: str, raw: str):
    if key not in KEYS:
        raise ConfigError(f"unknown setting '{key}' (known: {', '.join(KEYS)})")
    typ, choices, _ = KEYS[key]
    raw = raw.strip()
    if typ is bool:
        low = raw.lower()
        if low in ("true", "yes", "on", "1"):
            return True
        if low in ("false", "no", "off", "0"):
            return False
        raise ConfigError(f"{key} must be true or false, not '{raw}'")
    if typ is int:
        try:
            return int(raw)
        except ValueError:
            raise ConfigError(f"{key} must be a whole number, not '{raw}'") from None
    if choices and raw not in choices:
        raise ConfigError(f"{key} must be one of {', '.join(choices)}, not '{raw}'")
    return raw


def update(path: Path, assignments: list[str]) -> list[tuple[str, object]]:
    """Apply `KEY=VALUE` assignments to the config file, creating it from the defaults if it doesn't exist.
    All assignments are validated before anything is written. Returns the (key, value) pairs written."""
    data = read_raw(path) if path.exists() else defaults()
    applied = []
    for a in assignments:
        key, sep, raw = a.partition("=")
        key = key.strip()
        if not sep or not key:
            raise ConfigError(f"expected KEY=VALUE, got '{a}'")
        value = parse_value(key, raw)
        table, _, name = key.rpartition(".")
        target = data
        if table:
            if not isinstance(data.setdefault(table, {}), dict):
                raise ConfigError(f"'{table}' in {path} is not a table")
            target = data[table]
        target[name] = value
        applied.append((key, value))
    write(path, data)
    return applied


def describe(key: str, value) -> str:
    """`key = value` as it appears in the file."""
    return f"{key} = {_fmt(value)}"
