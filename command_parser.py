"""Slash command parsing for /command syntax."""
from typing import Optional, List, Callable
from dataclasses import dataclass


@dataclass
class SlashCommand:
    """A parsed slash command."""
    name: str  # Command name without /
    args: str  # Arguments after command name
    raw: str  # Original input


@dataclass
class CommandDef:
    """Definition of a slash command."""
    name: str
    description: str
    handler: Optional[Callable] = None  # Local handler, or None to send to bridge


class CommandParser:
    """Parses input for /command patterns."""

    BACKEND_ALIASES = {
        "claude": "claude",
        "kimi": "kimi",
        "gemini": "gemini",
        "ollama": "openai",
        "openai": "openai",
        "deepseek": "deepseek",
        "codex": "codex",
        "copilot": "copilot",
    }

    BUILTIN_COMMANDS = {
        "clear": "Clear conversation history (local)",
        "compact": "Summarize conversation to reduce context",
        "context": "Show pending context items",
        "model": "Switch model for current session (/model <id>)",
        "backend": "Switch or open session on backend (/backend <name>)",
        "claude": "Switch or open a Claude session (/claude [prompt])",
        "kimi": "Switch or open a Kimi session (/kimi [prompt])",
        "gemini": "Switch or open a Gemini session (/gemini [prompt])",
        "ollama": "Switch or open an Ollama/OpenAI session (/ollama [prompt])",
        "openai": "Switch or open an OpenAI session (/openai [prompt])",
        "deepseek": "Switch or open a DeepSeek session (/deepseek [prompt])",
        "codex": "Switch or open a Codex session (/codex [prompt])",
        "copilot": "Switch or open a Copilot session (/copilot [prompt])",
    }

    @staticmethod
    def resolve_backend_alias(name: str) -> Optional[str]:
        """Resolve a slash backend alias (e.g. 'ollama' -> 'openai')."""
        return CommandParser.BACKEND_ALIASES.get((name or "").strip().lower())

    @staticmethod
    def parse(text: str) -> Optional[SlashCommand]:
        """Parse text for slash command.

        Returns SlashCommand if text starts with /, None otherwise.
        """
        text = text.strip()
        if not text.startswith("/"):
            return None

        # Split into command and args
        parts = text[1:].split(None, 1)  # Split on whitespace, max 2 parts
        if not parts:
            return None

        name = parts[0].lower()
        args = parts[1] if len(parts) > 1 else ""

        return SlashCommand(name=name, args=args, raw=text)

    @staticmethod
    def is_builtin(name: str) -> bool:
        """Check if command is a builtin."""
        return name in CommandParser.BUILTIN_COMMANDS

    @staticmethod
    def get_completions() -> List[CommandDef]:
        """Get list of available commands for autocomplete."""
        return [
            CommandDef(name=name, description=desc)
            for name, desc in CommandParser.BUILTIN_COMMANDS.items()
        ]
