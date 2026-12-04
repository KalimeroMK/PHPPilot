"""Commands for PHP debugging: setup, project configuration, and step control.

Stepping is forwarded to the Debugger package rather than reimplemented. Its
own keymap stays in charge of the keys; these entries exist so the commands
show up in the palette next to the rest of PHPPilot, and so a missing package
produces a sentence instead of a silent no-op.
"""
import sublime
import sublime_plugin

from . import php_debug

# Palette action -> the action name the Debugger package expects.
DEBUG_ACTIONS = {
    "open": "open",
    "start": "start",
    "stop": "stop",
    "continue": "continue",
    "pause": "pause",
    "step_over": "step_over",
    "step_in": "step_in",
    "step_out": "step_out",
    "toggle_breakpoint": "toggle_breakpoint",
    "run_to_selected_line": "run_to_selected_line",
    "add_watch_expression": "add_watch_expression",
    "install_adapters": "install_adapters",
}


class ClaudePhpDebugSetupCommand(sublime_plugin.WindowCommand):
    """Install what PHP debugging needs, then write the project configurations."""

    def run(self):
        missing = php_debug.missing_requirements()

        if "Debugger package" in missing:
            answer = sublime.yes_no_cancel_dialog(
                "PHPPilot: PHP debugging uses the Debugger package.\n\n"
                "Install it with Package Control?",
                "Install", "Not now")
            if answer != sublime.DIALOG_YES:
                return
            from . import lsp_install
            lsp_install.install_with_package_control([php_debug.DEBUGGER_PACKAGE])
            sublime.message_dialog(
                "Installing Debugger.\n\n"
                "When it finishes, run this command again to write the project "
                "configurations, then 'Debugger: Install Adapters' and pick PHP.")
            return

        result = php_debug.apply_configurations(self.window)
        if result.get("error"):
            sublime.error_message("PHPPilot: " + result["error"])
            return

        lines = []
        if result["added"]:
            lines.append("Added: " + ", ".join(result["added"]))
        if result["kept"]:
            lines.append("Already present, left alone: " + ", ".join(result["kept"]))
        for warning in result.get("warnings", []):
            lines.append("")
            lines.append(warning)
        if "node (the PHP debug adapter runs on it)" in missing:
            lines.append("")
            lines.append("node was not found on PATH. The PHP adapter is a node "
                         "program and will not start without it.")
        lines.append("")
        lines.append("Next: 'Debugger: Install Adapters' → PHP, then set a "
                     "breakpoint and run 'Debugger: Start'.")
        sublime.message_dialog("PHPPilot: PHP debugging\n\n" + "\n".join(lines))


class ClaudePhpDebugConfigureCommand(sublime_plugin.WindowCommand):
    """Rewrite the generated debugger configurations for this project."""

    def run(self):
        result = php_debug.apply_configurations(self.window)
        if result.get("error"):
            sublime.error_message("PHPPilot: " + result["error"])
            return
        sublime.status_message(
            "PHPPilot: {} debugger configurations ({} added)".format(
                result["total"], len(result["added"])))


class ClaudePhpDebugCommand(sublime_plugin.WindowCommand):
    """Forward one action to the Debugger package."""

    def is_enabled(self, action="open"):
        return action in DEBUG_ACTIONS

    def run(self, action="open"):
        if not php_debug.is_debugger_installed():
            sublime.message_dialog(
                "PHPPilot: the Debugger package is not installed.\n\n"
                "Run 'PHPPilot: Set Up PHP Debugging (Xdebug)' first.")
            return
        self.window.run_command("debugger", {"action": DEBUG_ACTIONS[action]})


class ClaudePhpDebugStatusCommand(sublime_plugin.WindowCommand):
    """Show where the debugger is, in the session output view."""

    def run(self):
        from .core import get_active_session

        state = php_debug.status(self.window)
        summary = state.get("summary", "")
        session = get_active_session(self.window)
        if session and session.output:
            body = [summary]
            if state.get("paused"):
                body.append("")
                body.append(php_debug.stack(self.window).get("summary", ""))
            session.output.text("\n\n**Debugger:**\n```\n" + "\n".join(body) + "\n```\n")
            session.output.show()
        else:
            sublime.message_dialog("PHPPilot: " + summary)
