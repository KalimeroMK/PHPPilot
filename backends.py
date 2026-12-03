"""Backend registry and per-backend configuration.

Centralizes everything that varies between Claude / Codex / Copilot / DeepSeek / OpenAI:
- Display label and tab abbreviation
- Bridge subprocess script
- Default model fallback
- Static env var additions
- Theme path
- Model list shown in the picker
- Availability check

Adding a 5th backend = one entry in BACKENDS plus optional `available()`.
"""
import os
import shutil
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple


@dataclass
class BackendSpec:
    name: str                                    # backend key
    label: str                                   # display label
    abbrev: str                                  # tab abbreviation ("" / "CX" / "CP" / "DS" / "OA")
    bridge_script: str                           # filename under bridge/
    fallback_model: str                          # used when settings has no default for this backend
    default_models: List[Tuple[str, str]]        # [(id, label), ...] for picker
    theme: str = ""                              # color_scheme path; empty = default
    static_env: Dict[str, str] = field(default_factory=dict)  # always added via setdefault
    dynamic_env: Optional[Callable[[dict], Tuple[Dict[str, str], Dict[str, str]]]] = None
    """Build env from runtime settings dict. Returns (overwrite, defaults) tuple.
    Called once per session start. Overwrite entries always replace; defaults use setdefault."""
    available: Optional[Callable[[], bool]] = None
    """Returns True if this backend can currently be used."""


def _deepseek_dynamic_env(settings: dict) -> Tuple[Dict[str, str], Dict[str, str]]:
    """DeepSeek uses the Claude bridge with Anthropic-compat endpoint + API key.

    Returns (overwrite_env, default_env). The endpoint and auth token MUST point
    to DeepSeek for this backend to work, so they're in overwrite. Model aliases
    and disable-nonessential are defaults so users can override in settings.

    Also forcibly clears ANTHROPIC_API_KEY in overwrite — if it leaked from the
    parent process (e.g. a developer who exports their Anthropic key in shell rc),
    the SDK would prefer it over ANTHROPIC_AUTH_TOKEN and send Anthropic creds to
    api.deepseek.com, which DeepSeek would reject with 401.
    """
    api_key = settings.get("deepseek_api_key") or os.environ.get("DEEPSEEK_API_KEY", "")
    overwrite = {
        "ANTHROPIC_BASE_URL": "https://api.deepseek.com/anthropic",
        # Empty string explicitly unsets it for the child process
        "ANTHROPIC_API_KEY": "",
    }
    if api_key:
        overwrite["ANTHROPIC_AUTH_TOKEN"] = api_key
    else:
        print("[Claude] WARNING: deepseek backend has no API key set "
              "(settings.deepseek_api_key or DEEPSEEK_API_KEY env var). "
              "Requests will likely fail with 401.")
    defaults = {
        "ANTHROPIC_DEFAULT_OPUS_MODEL": "deepseek-v4-pro[1m]",
        "ANTHROPIC_DEFAULT_SONNET_MODEL": "deepseek-v4-pro",
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": "deepseek-v4-flash",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK": "1",
    }
    return overwrite, defaults


def _deepseek_available() -> bool:
    import sublime
    s = sublime.load_settings("ClaudeCode.sublime-settings")
    return bool(s.get("deepseek_api_key") or os.environ.get("DEEPSEEK_API_KEY"))


def _codex_available() -> bool:
    return bool(shutil.which("codex"))


def _kimi_available() -> bool:
    if shutil.which("kimi"):
        return True
    home = os.path.expanduser("~")
    return any(
        os.path.isfile(p) and os.access(p, os.X_OK)
        for p in (
            os.path.join(home, ".kimi-code", "bin", "kimi"),
            "/opt/homebrew/bin/kimi",
            "/usr/local/bin/kimi",
        )
    )


def _copilot_available() -> bool:
    plugin_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.exists(os.path.join(plugin_dir, "bridge", "copilot_main.py"))


BACKENDS: Dict[str, BackendSpec] = {
    "claude": BackendSpec(
        name="claude",
        label="Claude",
        abbrev="",
        bridge_script="main.py",
        fallback_model="opus",
        default_models=[
            ("opus", "Opus 4.7"),
            ("opus@400k", "Opus 4.7 (400K context)"),
            ("claude-opus-4-6[1m]", "Opus 4.6 (1M context)"),
            ("claude-opus-4-6[1m]@400k", "Opus 4.6 (400K context)"),
            ("claude-opus-4-6", "Opus 4.6"),
            ("sonnet", "Sonnet 4.6"),
            ("haiku", "Haiku 4.5"),
            ("claude-opus-4-5", "Opus 4.5"),
            ("claude-sonnet-4-5", "Sonnet 4.5"),
        ],
    ),
    "kimi": BackendSpec(
        name="kimi",
        label="Kimi",
        abbrev="KM",
        bridge_script="kimi_main.py",
        fallback_model="kimi-code/kimi-for-coding",
        default_models=[
            ("kimi-code/kimi-for-coding", "Kimi K2.8 Preview"),
            ("kimi-code/k3.1-pro", "Kimi K3.1 Pro"),
            ("kimi-code/k3", "Kimi K3"),
            ("kimi-code/kimi-for-coding-highspeed", "Kimi K2.7 Highspeed"),
        ],
        available=_kimi_available,
    ),
    "gemini": BackendSpec(
        name="gemini",
        label="Gemini",
        abbrev="GM",
        bridge_script="kimi_main.py",
        fallback_model="google/gemini-4-carbon",
        default_models=[
            ("google/gemini-4-carbon", "Gemini 4 Carbon"),
            ("google/gemini-4-neon", "Gemini 4 Neon"),
            ("google/gemini-3.8-flash", "Gemini 3.8 Flash"),
            ("google/gemini-3.1-pro-preview", "Gemini 3.1 Pro Preview"),
            ("google/gemini-2.5-pro", "Gemini 2.5 Pro"),
            ("google/gemini-2.5-flash", "Gemini 2.5 Flash"),
        ],
        available=_kimi_available,
    ),
    "codex": BackendSpec(
        name="codex",
        label="Codex",
        abbrev="CX",
        bridge_script="codex_main.py",
        fallback_model="gpt-5.5",
        theme="Packages/ClaudeCode/ClaudeOutput-codex.hidden-tmTheme",
        default_models=[
            ("gpt-5.5", "GPT-5.5"),
            ("gpt-5.4", "GPT-5.4"),
            ("gpt-5.4-mini", "GPT-5.4 Mini"),
            ("gpt-5.3-codex", "GPT-5.3 Codex"),
            ("o3", "O3"),
        ],
        available=_codex_available,
    ),
    "copilot": BackendSpec(
        name="copilot",
        label="Copilot",
        abbrev="CP",
        bridge_script="copilot_main.py",
        fallback_model="claude-sonnet-4-6",
        theme="Packages/ClaudeCode/ClaudeOutput-copilot.hidden-tmTheme",
        default_models=[
            ("claude-sonnet-4-6", "Sonnet 4.6"),
            ("claude-opus-4-7", "Opus 4.7"),
            ("gpt-5.5", "GPT-5.5"),
            ("gpt-5.4", "GPT-5.4"),
            ("gpt-5.3-codex", "GPT-5.3 Codex"),
            ("gpt-5-mini", "GPT-5 Mini (free)"),
        ],
        available=_copilot_available,
    ),
    "deepseek": BackendSpec(
        name="deepseek",
        label="DeepSeek",
        abbrev="DS",
        bridge_script="main.py",  # Same Claude bridge, different endpoint
        fallback_model="opus",
        default_models=[
            ("opus", "Opus → V4 Pro (1M)"),
            ("sonnet", "Sonnet → V4 Pro"),
            ("haiku", "Haiku → V4 Flash"),
        ],
        dynamic_env=_deepseek_dynamic_env,
        available=_deepseek_available,
    ),
    "openai": BackendSpec(
        name="openai",
        label="OpenAI",
        abbrev="OA",
        bridge_script="openai_main.py",
        fallback_model="gpt-4o",
        default_models=[
            ("gpt-4o", "GPT-4o"),
            ("gpt-4o-mini", "GPT-4o Mini"),
            ("gpt-4-turbo", "GPT-4 Turbo"),
            ("o3-mini", "O3 Mini"),
            ("llama3.1", "Ollama: Llama 3.1"),
            ("qwen2.5", "Ollama: Qwen 2.5"),
            ("mistral", "Ollama: Mistral"),
            ("phi4", "Ollama: Phi-4"),
        ],
    ),
}


def get(name: str) -> BackendSpec:
    """Look up backend spec; falls back to claude if unknown."""
    return BACKENDS.get(name, BACKENDS["claude"])


def is_available(name: str) -> bool:
    """Check whether a backend can currently be used (defaults to True if no check)."""
    spec = BACKENDS.get(name)
    if spec is None:
        return False
    return spec.available is None or spec.available()


def default_models_dict() -> Dict[str, List[List[str]]]:
    """Backwards-compat shape for legacy DEFAULT_MODELS consumers (list-of-lists)."""
    return {name: [list(m) for m in spec.default_models] for name, spec in BACKENDS.items()}
