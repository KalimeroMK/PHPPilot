"""Claude Code context and git commands for Sublime Text."""
import os
import platform
import sublime
import sublime_plugin

from .constants import MAX_DIFF_LENGTH
from .core import get_active_session, create_session


class ClaudeCodeAddFileCommand(sublime_plugin.WindowCommand):
    """Add current file to context."""
    def run(self) -> None:
        view = self.window.active_view()
        if not view or not view.file_name():
            sublime.status_message("No file to add")
            return
        s = get_active_session(self.window)
        if not s:
            sublime.status_message("No active session. Use 'Claude: New Session' first.")
            return
        content = view.substr(sublime.Region(0, view.size()))
        s.add_context_file(view.file_name(), content)
        name = view.file_name().split("/")[-1]
        sublime.status_message(f"Added: {name}")



class ClaudeCodeAddSelectionCommand(sublime_plugin.WindowCommand):
    """Add selection to context."""
    def run(self) -> None:
        view = self.window.active_view()
        if not view:
            sublime.status_message("No active view")
            return
        sel = view.sel()
        if not sel or sel[0].empty():
            sublime.status_message("No selection")
            return
        s = get_active_session(self.window)
        if not s:
            sublime.status_message("No active session. Use 'Claude: New Session' first.")
            return
        content = view.substr(sel[0])
        path = view.file_name() or "untitled"
        s.add_context_selection(path, content)
        name = path.split("/")[-1] if "/" in path else path
        sublime.status_message(f"Added selection from: {name}")



class ClaudeCodeAddOpenFilesCommand(sublime_plugin.WindowCommand):
    """Add all open files to context."""
    def run(self) -> None:
        s = get_active_session(self.window)
        if not s:
            sublime.status_message("No active session. Use 'Claude: New Session' first.")
            return
        count = 0
        for view in self.window.views():
            if view.file_name() and not view.settings().get("claude_output"):
                content = view.substr(sublime.Region(0, view.size()))
                s.add_context_file(view.file_name(), content)
                count += 1
        sublime.status_message(f"Added {count} files")



class ClaudeCodeAddFolderCommand(sublime_plugin.WindowCommand):
    """Add current file's folder path to context."""
    def run(self) -> None:
        import os

        view = self.window.active_view()
        if not view or not view.file_name():
            sublime.status_message("No file open")
            return

        s = get_active_session(self.window)
        if not s:
            sublime.status_message("No active session. Use 'Claude: New Session' first.")
            return

        folder = os.path.dirname(view.file_name())
        s.add_context_folder(folder)
        folder_name = folder.split("/")[-1]
        sublime.status_message(f"Added folder: {folder_name}/")



class ClaudeCodeClearContextCommand(sublime_plugin.WindowCommand):
    """Clear pending context."""
    def run(self) -> None:
        s = get_active_session(self.window)
        if s:
            s.clear_context()
            sublime.status_message("Context cleared")



class ClaudeCodeQueuePromptCommand(sublime_plugin.WindowCommand):
    """Queue a prompt to be sent when current query finishes."""
    def run(self) -> None:
        s = get_active_session(self.window)
        if not s:
            sublime.status_message("No active session")
            return
        s.show_queue_input()



class ClaudeAttachFileCommand(sublime_plugin.WindowCommand):
    """Attach a file or image to the current session."""
    _IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".svg"}

    def run(self):
        session = get_active_session(self.window)
        if not session:
            sublime.status_message("No active session")
            return
        # Use native file picker on macOS off the UI thread, input panel otherwise
        if platform.system() == "Darwin":
            import threading
            threading.Thread(target=self._pick_macos_file, args=(session,), daemon=True).start()
            return
        self._prompt_path_input(session)

    def _prompt_path_input(self, session):
        self.window.show_input_panel("File path:", "", lambda p: self._add(session, p), None, None)

    def _pick_macos_file(self, session):
        import subprocess
        try:
            result = subprocess.run([
                "osascript", "-e",
                'POSIX path of (choose file with prompt "Select file to attach")'
            ], capture_output=True, text=True, timeout=60)
            if result.returncode == 0:
                path = result.stdout.strip()
                if path and os.path.isfile(path):
                    sublime.set_timeout(lambda: self._add(session, path), 0)
                return
            stderr = result.stderr or ""
            if "-128" in stderr or "User canceled" in stderr:
                return
        except Exception as e:
            print(f"[Claude] macOS picker error: {e}")
        sublime.set_timeout(lambda: self._prompt_path_input(session), 0)

    def _add(self, session, path):
        if not path or not os.path.isfile(path):
            sublime.status_message("Invalid file path")
            return
        ext = os.path.splitext(path)[1].lower()
        if ext in self._IMAGE_EXTS:
            # Image — send as binary with mime type
            try:
                with open(path, "rb") as f:
                    data = f.read()
                mime = "image/png"
                if ext in (".jpg", ".jpeg"): mime = "image/jpeg"
                elif ext == ".gif": mime = "image/gif"
                elif ext == ".webp": mime = "image/webp"
                elif ext == ".svg": mime = "image/svg+xml"
                session.add_context_image(data, mime)
                sublime.status_message(f"Added image: {os.path.basename(path)}")
            except Exception as e:
                sublime.status_message(f"Error: {e}")
        else:
            # Regular file — send as text
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                session.add_context_file(path, content)
                sublime.status_message(f"Added file: {os.path.basename(path)}")
            except Exception as e:
                sublime.status_message(f"Error: {e}")

    def is_enabled(self):
        session = get_active_session(self.window)
        return session is not None


def _git(project_root: str, *args: str) -> str:
    """Run git in project_root and return stdout, or "" on any failure.

    Never call this on Sublime's main thread: on a large repository `git diff`
    takes seconds and the whole editor stops repainting until it returns.
    """
    import subprocess
    try:
        result = subprocess.run(
            ["git", "-C", project_root] + list(args),
            capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def collect_commit_diff(project_root: str) -> str:
    """Staged diff, falling back to unstaged, truncated to MAX_DIFF_LENGTH."""
    diff = _git(project_root, "diff", "--staged") or _git(project_root, "diff")
    if len(diff) > MAX_DIFF_LENGTH:
        diff = diff[:MAX_DIFF_LENGTH] + "\n\n... [truncated]\n"
    return diff


class ClaudeCodeGitCommitMessageCommand(sublime_plugin.WindowCommand):
    """Generate commit message from git diff."""
    def run(self) -> None:
        import threading

        s = get_active_session(self.window)
        if not s:
            sublime.status_message("No active session")
            return

        project_root = self.window.folders()[0] if self.window.folders() else None
        if not project_root:
            sublime.status_message("No project folder")
            return

        def worker():
            diff = collect_commit_diff(project_root)
            sublime.set_timeout(lambda: self._ask(s, diff), 0)

        sublime.status_message("Reading git diff...")
        threading.Thread(target=worker, daemon=True).start()

    def _ask(self, s, diff: str) -> None:
        if not diff:
            sublime.status_message("No changes to commit")
            return

        prompt = (
            "Write a concise, conventional commit message for the following changes.\n"
            "Format: <type>(<scope>): <description>\n\n"
            "```diff\n" + diff + "\n```"
        )

        def on_done(response: str) -> None:
            if response and not response.startswith("Error"):
                # Show result in output view
                s.output.text("\n\n**Generated commit message:**\n```\n" + response.strip() + "\n```\n")
                s.output.show()
                sublime.status_message("Commit message generated")
            else:
                sublime.status_message("Failed to generate commit message")

        s.send_message_with_callback(prompt, on_done, display_prompt="[git commit message]")
        sublime.status_message("Generating commit message...")


class ClaudeCodeGitStatusCommand(sublime_plugin.WindowCommand):
    """Show git status in the Claude output view."""
    def run(self) -> None:
        import threading

        s = get_active_session(self.window)
        if not s:
            sublime.status_message("No active session")
            return

        project_root = self.window.folders()[0] if self.window.folders() else None
        if not project_root:
            sublime.status_message("No project folder")
            return

        def worker():
            status = _git(project_root, "status", "--short")
            sublime.set_timeout(lambda: self._show(s, status), 0)

        threading.Thread(target=worker, daemon=True).start()

    def _show(self, s, status: str) -> None:
        if not status:
            s.output.text("\n\n*Working tree clean*\n")
        else:
            s.output.text("\n\n**Git status:**\n```\n" + status + "\n```\n")

        s.output.show()
        sublime.status_message("Git status shown")


class ClaudeCodeReviewBranchCommand(sublime_plugin.WindowCommand):
    """Review current git branch (or working tree changes) with Pint/PHPStan context."""

    def run(self, base_branch: str = "") -> None:
        import threading
        from .session_core import ContextItem
        from .session_query import collect_branch_review_context

        project_root = self.window.folders()[0] if self.window.folders() else None
        if not project_root:
            sublime.status_message("No project folder")
            return

        session = get_active_session(self.window) or create_session(self.window)
        if not session:
            return
        session.output.show()
        sublime.status_message("Collecting branch diff and quality checks...")

        def worker():
            info = collect_branch_review_context(project_root, base_branch=base_branch)
            if not info.get("diff"):
                sublime.set_timeout(
                    lambda: sublime.status_message("No branch or working-tree changes to review"), 0
                )
                return

            review_prompt = (
                "Review the changes on branch `{branch}` against `{base}`.\n"
                "Focus on:\n"
                "1. Bugs, regressions, null/edge cases, and broken invariants.\n"
                "2. Security, authorization, validation, or SQL/N+1 issues.\n"
                "3. Any Pint/PHPStan findings included in context.\n"
                "Cite exact `path/to/file:line` locations for every finding so I can jump straight to them."
            ).format(branch=info["branch"], base=info["base"])

            def send_on_main():
                session.pending_context.append(ContextItem(
                    kind="file",
                    name="@branch {}..{}".format(info["base"], info["branch"]),
                    content=info["content"],
                ))
                display = "Review branch {} vs {} ({} files)".format(
                    info["branch"], info["base"], len(info.get("changed_files") or [])
                )
                if session.initialized:
                    session.query(review_prompt, display_prompt=display)
                else:
                    session._queued_prompts.append(review_prompt)

            sublime.set_timeout(send_on_main, 0)

        threading.Thread(target=worker, daemon=True).start()


