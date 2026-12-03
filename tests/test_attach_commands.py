"""Tests for attach file command (handles both images and regular files)."""
import unittest
import sys
import os
import tempfile
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.mock_sublime import sublime, sublime_plugin
from tests.plugin_pkg import load

commands_mod = load("commands_context")
_orig_get_active_session = commands_mod.get_active_session


class AttachCommandsTest(unittest.TestCase):
    """Test attach file command (handles images + regular files)."""

    def setUp(self):
        """Reset mocks before each test."""
        self.mock_get_active = MagicMock(return_value=None)
        commands_mod.get_active_session = self.mock_get_active
        sublime.status_message.reset_mock()

    def tearDown(self):
        commands_mod.get_active_session = _orig_get_active_session

    def _make_session(self):
        """Create a mock session with tracking."""
        session = MagicMock()
        session.add_context_image = MagicMock()
        session.add_context_file = MagicMock()
        return session

    def test_is_enabled_no_session(self):
        """Command is disabled when no session exists."""
        self.mock_get_active.return_value = None
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()
        self.assertFalse(cmd.is_enabled())

    def test_is_enabled_with_session(self):
        """Command is enabled when a session exists."""
        self.mock_get_active.return_value = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()
        self.assertTrue(cmd.is_enabled())

    def test_add_png_image(self):
        """PNG image is sent as binary with image/png mime type."""
        session = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"\x89PNG\r\n\x1a\n")
            path = f.name

        try:
            cmd._add(session, path)
            session.add_context_image.assert_called_once()
            session.add_context_file.assert_not_called()
            args = session.add_context_image.call_args[0]
            self.assertEqual(args[1], "image/png")
            self.assertEqual(args[0], b"\x89PNG\r\n\x1a\n")
        finally:
            os.unlink(path)

    def test_add_jpg_image(self):
        """JPG image gets image/jpeg mime type."""
        session = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()

        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            f.write(b"\xff\xd8\xff")
            path = f.name

        try:
            cmd._add(session, path)
            args = session.add_context_image.call_args[0]
            self.assertEqual(args[1], "image/jpeg")
        finally:
            os.unlink(path)

    def test_add_webp_image(self):
        """WEBP image gets image/webp mime type."""
        session = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()

        with tempfile.NamedTemporaryFile(suffix=".webp", delete=False) as f:
            f.write(b"RIFF")
            path = f.name

        try:
            cmd._add(session, path)
            args = session.add_context_image.call_args[0]
            self.assertEqual(args[1], "image/webp")
        finally:
            os.unlink(path)

    def test_add_svg_image(self):
        """SVG image gets image/svg+xml mime type."""
        session = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()

        with tempfile.NamedTemporaryFile(suffix=".svg", delete=False) as f:
            f.write(b"<svg></svg>")
            path = f.name

        try:
            cmd._add(session, path)
            args = session.add_context_image.call_args[0]
            self.assertEqual(args[1], "image/svg+xml")
        finally:
            os.unlink(path)

    def test_add_gif_image(self):
        """GIF image gets image/gif mime type."""
        session = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()

        with tempfile.NamedTemporaryFile(suffix=".gif", delete=False) as f:
            f.write(b"GIF89a")
            path = f.name

        try:
            cmd._add(session, path)
            args = session.add_context_image.call_args[0]
            self.assertEqual(args[1], "image/gif")
        finally:
            os.unlink(path)

    def test_add_text_file(self):
        """Text file is sent as text content."""
        session = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()

        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("print('hello')")
            path = f.name

        try:
            cmd._add(session, path)
            session.add_context_file.assert_called_once()
            session.add_context_image.assert_not_called()
            args = session.add_context_file.call_args[0]
            self.assertEqual(args[0], path)
            self.assertEqual(args[1], "print('hello')")
        finally:
            os.unlink(path)

    def test_add_nonexistent_path(self):
        """Missing file is rejected."""
        session = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()
        cmd._add(session, "/nonexistent/file.py")
        session.add_context_file.assert_not_called()
        session.add_context_image.assert_not_called()

    def test_add_binary_file(self):
        """Binary file falls back gracefully with errors=replace."""
        session = self._make_session()
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()

        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            f.write(b"\x00\x01\x02\xff")
            path = f.name

        try:
            cmd._add(session, path)
            session.add_context_file.assert_called_once()
            session.add_context_image.assert_not_called()
        finally:
            os.unlink(path)

    def test_mime_mapping_all_extensions(self):
        """All supported image extensions map to correct mime types."""
        ext_to_mime = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
            ".svg": "image/svg+xml",
        }
        for ext, expected_mime in ext_to_mime.items():
            with self.subTest(ext=ext):
                session = self._make_session()
                cmd = commands_mod.ClaudeAttachFileCommand()
                cmd.window = MagicMock()

                with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
                    f.write(b"dummy")
                    path = f.name

                try:
                    cmd._add(session, path)
                    actual_mime = session.add_context_image.call_args[0][1]
                    self.assertEqual(actual_mime, expected_mime)
                finally:
                    os.unlink(path)

    def test_image_extensions_class_constant(self):
        """_IMAGE_EXTS contains all expected extensions."""
        expected = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".svg"}
        self.assertEqual(commands_mod.ClaudeAttachFileCommand._IMAGE_EXTS, expected)

    def test_macos_picker_cancel_does_not_open_fallback_input_panel(self):
        """Cancelling the native macOS dialog (-128) must not open show_input_panel."""
        import subprocess
        import threading
        from unittest.mock import patch

        session = self._make_session()
        self.mock_get_active.return_value = session
        cmd = commands_mod.ClaudeAttachFileCommand()
        cmd.window = MagicMock()

        picker_threads = []
        finished = threading.Event()

        def fake_run(*_args, **_kwargs):
            picker_threads.append(threading.current_thread())
            finished.set()
            return subprocess.CompletedProcess(
                args=["osascript"],
                returncode=1,
                stdout="",
                stderr="0:44: execution error: User canceled. (-128)\n",
            )

        with patch("platform.system", return_value="Darwin"), \
             patch("subprocess.run", side_effect=fake_run):
            cmd.run()
            self.assertTrue(finished.wait(timeout=2.0))

        self.assertEqual(len(picker_threads), 1)
        self.assertIsNot(picker_threads[0], threading.main_thread())
        cmd.window.show_input_panel.assert_not_called()


if __name__ == "__main__":
    unittest.main()
