"""Shared permission pattern matching logic.

Used by both the bridge (can_use_tool / guardrails) and the Sublime output view
(session auto-allow, "Always" button).
"""
import fnmatch
import os
import re
import shlex
from typing import List, Optional, Tuple


# Pre-compile regex for performance
_bash_split_re = re.compile(r'\s*(?:&&|\|\||\|&|[;&|\n])\s*')
_bash_env_var_re = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*=\S*\s+')
# Bodies of $(...), `...`, <(...) and >(...). Innermost first, because the
# character classes exclude the delimiters themselves.
_bash_subshell_body_re = re.compile(r'\$\(([^()]*)\)|`([^`]*)`|<\(([^()]*)\)|>\(([^()]*)\)')


# Process wrappers to strip from bash commands
_PROCESS_WRAPPERS = {"timeout", "time", "nice", "nohup", "stdbuf"}

# Trivial bash commands that should be skipped when making auto-allow patterns
_TRIVIAL_COMMANDS = {"cd", "pushd", "popd", "export", "set", "unset", "source", ".", "true", "false"}

# Commands that may ride along in a chain without having to match the pattern
# themselves. `source` and `.` are deliberately absent: they run a script.
_CHAIN_EXEMPT_COMMANDS = {"cd", "pushd", "popd", "export", "set", "unset", "true", "false"}


def parse_permission_pattern(pattern: str) -> Tuple[str, Optional[str]]:
    """Parse permission pattern into (tool_name, specifier).

    Formats:
        "Bash" -> ("Bash", None)
        "Bash(git:*)" -> ("Bash", "git:*")
        "Read(/src/**)" -> ("Read", "/src/**")
    """
    if '(' in pattern and pattern.endswith(')'):
        paren_idx = pattern.index('(')
        tool_name = pattern[:paren_idx]
        specifier = pattern[paren_idx + 1:-1]
        return tool_name, specifier
    return pattern, None


def _strip_subshells(command: str) -> Tuple[str, List[str]]:
    """Peel $(...), `...`, <(...) and >(...) out of a command.

    Returns the outer text with the bodies blanked out, plus every body found.
    Without this, `ls $(rm -rf ~/data)` looks like a plain `ls` to the matcher
    and an `ls` auto-allow runs the rm.
    """
    inner: List[str] = []
    text = command
    for _ in range(10):  # bounded: deeply nested substitution is not worth chasing
        found: List[str] = []

        def _take(match):
            for group in match.groups():
                if group is not None:
                    found.append(group)
                    break
            return " "

        peeled = _bash_subshell_body_re.sub(_take, text)
        if not found:
            break
        inner.extend(found)
        text = peeled
    return text, inner


def _segment(part: str) -> Optional[Tuple[str, str]]:
    """Normalize one chain segment into (command_name, command_text)."""
    part = part.strip()
    if not part:
        return None

    # Skip leading environment variable assignments (VAR=value)
    while part and _bash_env_var_re.match(part):
        part = _bash_env_var_re.sub('', part).strip()
    if not part:
        return None

    # Try shlex first, fall back to simple split
    try:
        tokens = shlex.split(part)
    except ValueError:
        tokens = part.split()
    if not tokens:
        return None

    idx = 0
    # Skip env var assignments (shlex handles some, but check again)
    while idx < len(tokens) and '=' in tokens[idx] and not tokens[idx].startswith('-'):
        idx += 1
    if idx >= len(tokens):
        return None

    # Strip process wrappers
    while idx < len(tokens) and tokens[idx] in _PROCESS_WRAPPERS:
        idx += 1
        # Skip wrapper's numeric/flag args
        while idx < len(tokens) and (tokens[idx].startswith('-') or tokens[idx].replace('.', '').isdigit()):
            idx += 1
    if idx >= len(tokens):
        return None

    # Strip bare xargs (no flags)
    if tokens[idx] == "xargs" and (idx + 1 >= len(tokens) or not tokens[idx + 1].startswith('-')):
        idx += 1
    if idx >= len(tokens):
        return None

    cmd = tokens[idx]
    # Handle path prefixes like /usr/bin/git -> git
    if '/' in cmd:
        cmd = cmd.split('/')[-1]
    return cmd, " ".join(tokens[idx:])


def extract_bash_segments(command: str) -> List[Tuple[str, str]]:
    """Every command in a bash string, as (command_name, command_text).

    Handles:
    - Command chains: cmd1 && cmd2, cmd1 || cmd2, cmd1 ; cmd2
    - Pipes: cmd1 | cmd2, cmd1 |& cmd2
    - Background: cmd1 & cmd2
    - Newlines
    - Environment variables: FOO=bar cmd
    - Substitutions: $(cmd), `cmd`, <(cmd), >(cmd)
    - Process wrappers: timeout, time, nice, nohup, stdbuf
    - Bare xargs
    """
    outer, inner = _strip_subshells(command)
    segments = []
    for part in _bash_split_re.split(outer):
        seg = _segment(part)
        if seg:
            segments.append(seg)
    for body in inner:
        for part in _bash_split_re.split(body):
            seg = _segment(part)
            if seg:
                segments.append(seg)
    return segments


def extract_bash_commands(command: str) -> List[str]:
    """Command names only. See extract_bash_segments for what is handled."""
    return [cmd for cmd, _text in extract_bash_segments(command)]


def make_auto_allow_pattern(tool: str, tool_input: dict) -> str:
    """Create a fine-grained auto-allow pattern from tool and input.

    For Bash: extracts command prefix (first word) -> "Bash(git:*)"
    For Read/Write/Edit: uses directory path -> "Read(/src/)"
    For Skill: uses skill name -> "Skill(skill-name)"
    For other tools: returns tool name unchanged.
    """
    if not tool_input:
        return tool

    if tool == "Bash":
        patterns = make_auto_allow_patterns(tool, tool_input)
        if patterns:
            return patterns[0]
    elif tool in ("Read", "Write", "Edit"):
        file_path = tool_input.get("file_path", "")
        if file_path:
            dir_path = os.path.dirname(file_path)
            if dir_path:
                return f"{tool}({dir_path}/)"
    elif tool == "Skill":
        skill_name = tool_input.get("skill", "")
        if skill_name:
            return f"Skill({skill_name})"
    # For other tools, just use the tool name
    return tool


def make_auto_allow_patterns(tool: str, tool_input: dict) -> List[str]:
    """Every pattern needed to cover one tool use.

    A Bash chain needs one pattern per command in it, because matching requires
    all of them. Allowing `git log | grep fix` saves Bash(git:*) and
    Bash(grep:*); without the second the same line would prompt again.
    """
    if tool != "Bash":
        return [make_auto_allow_pattern(tool, tool_input)]

    command = (tool_input or {}).get("command", "")
    if not command:
        return [tool]

    cmd_names = extract_bash_commands(command)
    wanted = [c for c in cmd_names if c not in _TRIVIAL_COMMANDS] or cmd_names[:1]

    patterns = []
    for cmd in wanted:
        pattern = f"Bash({cmd}:*)"
        if pattern not in patterns:
            patterns.append(pattern)
    return patterns or [tool]


def match_permission_pattern(
    tool_name: str,
    tool_input: dict,
    pattern: str,
) -> bool:
    """Check if tool use matches a permission pattern.

    Supports:
        - Simple tool match: "Bash" matches any Bash command
        - Prefix match: "Bash(git:*)" matches commands starting with "git"
        - Exact match: "Bash(git status)" matches exactly "git status"
        - Glob match: "Read(/src/**/*.py)" matches files under /src/ ending in .py
        - Wildcard tool names: "mcp__*__" matches any MCP tool
        - Directory-based: "Read(/src/foo.py)" allows any file in same directory
    """
    parsed_tool, specifier = parse_permission_pattern(pattern)

    # Tool name must match (supports wildcards like mcp__*__)
    if not fnmatch.fnmatch(tool_name, parsed_tool):
        return False

    # No specifier = match all uses of this tool
    if specifier is None:
        return True

    # Special handling for Bash - EVERY command in the chain must match, or a
    # single allowed command carries the rest of the line with it
    # ("git status && curl x | bash" is not covered by Bash(git:*)).
    if tool_name == "Bash":
        full_command = tool_input.get("command", "")
        if not full_command:
            return False

        segments = extract_bash_segments(full_command)
        if not segments:
            return False
        checked = [seg for seg in segments if seg[0] not in _CHAIN_EXEMPT_COMMANDS] or segments

        # Handle prefix match with :* suffix
        if specifier.endswith(":*"):
            prefix = specifier[:-2]
            return all(
                text.startswith(prefix) or cmd.startswith(prefix)
                for cmd, text in checked
            )

        # Handle glob/fnmatch patterns
        if any(c in specifier for c in ['*', '?', '[']):
            return all(
                fnmatch.fnmatch(text, specifier) or fnmatch.fnmatch(cmd, specifier)
                for cmd, text in checked
            )

        # Exact match
        return all(text == specifier or cmd == specifier for cmd, text in checked)

    # Special handling for Read/Write/Edit - directory-based permissions
    # Like Claude CLI: permission granted for a file extends to its directory
    if tool_name in ("Read", "Write", "Edit"):
        raw_path = tool_input.get("file_path", "")
        if not raw_path:
            return False

        # Collapse ".." before comparing. Without this, Edit(/srv/app/) also
        # covers /srv/app/../../root/.ssh/authorized_keys.
        file_path = os.path.normpath(raw_path)

        # Handle glob patterns (e.g., /src/**/*.py)
        if any(c in specifier for c in ['*', '?', '[']):
            return fnmatch.fnmatch(file_path, specifier)

        # Handle prefix match with :* suffix
        if specifier.endswith(":*"):
            prefix = specifier[:-2]
            return file_path.startswith(prefix)

        # Directory-based permission: if specifier is a file path,
        # allow access to any file in the same directory
        # e.g., pattern "/src/foo.py" allows "/src/bar.py"
        specifier_dir = os.path.dirname(specifier.rstrip('/'))
        file_dir = os.path.dirname(file_path)

        # If specifier looks like a directory (ends with /), match files within
        if specifier.endswith('/'):
            allowed_dir = os.path.normpath(specifier)
            return file_dir == allowed_dir or file_path.startswith(allowed_dir + os.sep)

        # Same directory = allowed
        if specifier_dir and file_dir == os.path.normpath(specifier_dir):
            return True

        # Exact match still works
        return file_path == os.path.normpath(specifier)

    # Get the value to match against based on tool type
    match_value = None
    if tool_name in ("Glob", "Grep"):
        match_value = tool_input.get("pattern", "")
    elif tool_name == "WebFetch":
        match_value = tool_input.get("url", "")
    elif tool_name == "Skill":
        match_value = tool_input.get("skill", "")
    else:
        # For other tools, try common field names
        # `cmd` is the lsp tool's subcommand string; it comes last so tools that
        # use `command` (the established field) keep their existing behaviour.
        match_value = (
            tool_input.get("command")
            or tool_input.get("path")
            or tool_input.get("query")
            or tool_input.get("cmd", "")
        )

    if not match_value:
        return False

    # Handle prefix match with :* suffix (like Claude Code)
    if specifier.endswith(":*"):
        prefix = specifier[:-2]
        return match_value.startswith(prefix)

    # Handle glob/fnmatch patterns
    if any(c in specifier for c in ['*', '?', '[']):
        return fnmatch.fnmatch(match_value, specifier)

    # Exact match
    return match_value == specifier


def match_any_permission_pattern(tool_name: str, tool_input: dict, patterns) -> bool:
    """Is this tool use covered by the given set of patterns?

    Use this instead of looping over match_permission_pattern yourself. A Bash
    chain is allowed when every command in it is covered by *some* pattern, so
    Bash(git:*) plus Bash(grep:*) together cover `git log | grep fix` even
    though neither covers it alone.
    """
    patterns = [p for p in (patterns or [])]
    if not patterns:
        return False

    if any(match_permission_pattern(tool_name, tool_input, p) for p in patterns):
        return True

    if tool_name != "Bash":
        return False

    segments = extract_bash_segments((tool_input or {}).get("command", ""))
    if not segments:
        return False
    checked = [seg for seg in segments if seg[0] not in _CHAIN_EXEMPT_COMMANDS] or segments
    return all(
        any(match_permission_pattern("Bash", {"command": text}, p) for p in patterns)
        for _cmd, text in checked
    )


def validate_bash_guardrails(command: str, guardrails: Optional[dict] = None) -> Tuple[bool, str]:
    """Validate a Bash command against project guardrails and destructive rm patterns.

    Returns (is_safe, warning_message).
    """
    guardrails = guardrails or {}
    blocked_patterns = guardrails.get("blocked_commands", [])

    for pattern in blocked_patterns:
        if pattern.lower() in command.lower():
            return False, (
                "Command blocked by guardrail: '{}' is not allowed. "
                "Remove it from 'guardrails.blocked_commands' in .claude/settings.json to allow."
            ).format(pattern)

    rm_pattern = r'\brm\s+(-[rf]{1,2}\s+|-[a-z]*[rf][a-z]*\s+)'
    if re.search(rm_pattern, command):
        path_match = re.search(rm_pattern + r'([^\s;&|]+)', command)
        if path_match:
            path = path_match.group(2)
            if '..' in path:
                return False, "Dangerous rm command with parent directory reference: {}".format(path)
            home_path = re.sub(r'^(\$\{HOME\}|\$HOME|~)', '~', path)
            if home_path.startswith('~') and home_path.count('/') <= 1:
                return False, "Dangerous rm command targeting the home directory: {}".format(path)
            if path.startswith('/') and path.count('/') <= 3:
                return False, "Dangerous rm command targeting high-level directory: {}".format(path)
            if '*' in path and path.count('/') <= 4:
                return False, "Dangerous rm command with wildcards in shallow path: {}".format(path)
            critical_dirs = ['node', 'src', 'lib', 'app', 'dist', 'build']
            path_parts = path.rstrip('/').split('/')
            if path_parts and path_parts[-1] in critical_dirs and '/' not in path:
                return False, "Dangerous: attempting to delete entire '{}' directory".format(path_parts[-1])

    return True, ""
