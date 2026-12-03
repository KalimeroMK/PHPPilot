"""Tests for voice input command — keybinding hint and non-blocking Whisper upload."""
import os
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from tests.mock_sublime import sublime
from tests.plugin_pkg import FakeSettings, load

voice = load("commands_voice")


class VoiceInputRealTest(unittest.TestCase):
    def setUp(self):
        sublime.status_message.reset_mock()

    def test_start_recording_shows_cmd_shift_r_stop_hint(self):
        cmd = voice.ClaudeVoiceInputCommand()
        cmd.window = MagicMock()
        with patch.object(sublime, "platform", return_value="osx"), \
             patch.object(voice.subprocess, "Popen", return_value=MagicMock()):
            cmd._start_recording()
        try:
            msg = sublime.status_message.call_args[0][0]
            self.assertIn("Cmd+Shift+R", msg)
            self.assertNotIn("Cmd+Shift+V", msg)
        finally:
            if cmd._audio_path and os.path.exists(cmd._audio_path):
                os.remove(cmd._audio_path)

    def test_transcribe_runs_off_main_thread_and_inserts_text(self):
        cmd = voice.ClaudeVoiceInputCommand()
        view = MagicMock()
        cmd.window = MagicMock()
        cmd.window.active_view.return_value = view

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"RIFF" + b"\x00" * 2048)
            wav_path = f.name
        cmd._audio_path = wav_path

        worker_threads = []
        done = threading.Event()

        def fake_post(path, api_key):
            worker_threads.append(threading.current_thread())
            self.assertEqual(api_key, "sk-test")
            self.assertTrue(os.path.exists(path))
            return "hello from whisper"

        orig_set_timeout = sublime.set_timeout

        def tracking_timeout(fn, ms=0):
            fn()
            done.set()

        with patch.object(sublime, "load_settings", return_value=FakeSettings({"openai_api_key": "sk-test"})), \
             patch.object(voice, "_post_whisper", side_effect=fake_post, create=True), \
             patch.object(voice, "get_active_session", return_value=None), \
             patch.object(sublime, "set_timeout", side_effect=tracking_timeout):
            cmd._transcribe()
            self.assertTrue(done.wait(timeout=2.0), "Background transcription did not complete")

        sublime.set_timeout = orig_set_timeout
        self.assertEqual(len(worker_threads), 1)
        self.assertIsNot(worker_threads[0], threading.main_thread())
        view.run_command.assert_called_once_with("insert", {"characters": "hello from whisper"})
        self.assertFalse(os.path.exists(wav_path))


if __name__ == "__main__":
    unittest.main()
