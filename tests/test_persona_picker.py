"""Tests for the shared persona picker.

ClaudeCodeStartCommand and ClaudeCodeSwitchCommand both route through this
module; it used to be copied into both.
"""
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.mock_sublime import sublime  # noqa: E402  installs the mock
from tests.plugin_pkg import load  # noqa: E402

persona_picker = load("persona_picker")


class PersonaPickerTest(unittest.TestCase):
    def setUp(self):
        self.window = MagicMock()
        self.window.folders.return_value = ["/project"]
        sublime.set_timeout = MagicMock(side_effect=lambda fn, _delay: fn())
        sublime.error_message = MagicMock()
        sublime.status_message = MagicMock()

        patcher = patch.object(persona_picker, "threading")
        self.threading = patcher.start()
        self.addCleanup(patcher.stop)
        self.threading.Thread.side_effect = (
            lambda target, daemon=None: MagicMock(start=target))

    def test_picker_lists_unlocked_personas_first(self):
        with patch.object(persona_picker.persona_client, "list_personas", return_value=[
            {"id": 2, "alias": "locked-one", "is_locked": True, "locked_by_session": "s1"},
            {"id": 1, "alias": "free-one", "is_locked": False, "notes": "ready"},
        ]):
            persona_picker.show_persona_picker(self.window, "http://x/personas")

        items = self.window.show_quick_panel.call_args[0][0]
        self.assertEqual(len(items), 2)
        self.assertIn("free-one", items[0][0])
        self.assertIn("locked-one", items[1][0])
        self.assertIn("Locked by s1", items[1][1])

    def test_picker_reports_an_empty_list(self):
        with patch.object(persona_picker.persona_client, "list_personas", return_value=[]):
            persona_picker.show_persona_picker(self.window, "http://x/personas")
        self.window.show_quick_panel.assert_not_called()
        sublime.status_message.assert_called_with("No personas available")

    def test_start_refuses_without_a_url(self):
        with patch("CC.settings.load_project_settings", return_value={}):
            persona_picker.start_with_persona(self.window, 1)
        sublime.error_message.assert_called_once()
        self.assertIn("persona_url", sublime.error_message.call_args[0][0])

    def test_acquire_failure_is_reported(self):
        with patch.object(persona_picker.persona_client, "acquire_persona",
                          return_value={"error": "locked"}):
            persona_picker.start_with_persona(self.window, 1, "http://x/personas")
        self.assertIn("locked", sublime.error_message.call_args[0][0])

    def test_profile_is_built_from_the_ability(self):
        created = {}

        def fake_create_session(window, profile=None, backend="claude"):
            created["profile"] = profile
            created["backend"] = backend
            return MagicMock()

        with patch.object(persona_picker.persona_client, "acquire_persona", return_value={
            "persona": {"alias": "tester", "model": "haiku"},
            "ability": {"model": "sonnet", "system_prompt": "be brief"},
        }):
            with patch("CC.core.create_session", side_effect=fake_create_session):
                persona_picker.start_with_persona(
                    self.window, 7, "http://x/personas", backend="kimi")

        self.assertEqual(created["profile"]["model"], "sonnet")
        self.assertEqual(created["profile"]["system_prompt"], "be brief")
        self.assertEqual(created["profile"]["persona_id"], 7)
        self.assertEqual(created["backend"], "kimi")

    def test_persona_fields_are_the_fallback(self):
        created = {}
        with patch.object(persona_picker.persona_client, "acquire_persona", return_value={
            "persona": {"alias": "tester", "model": "haiku", "system_prompt": "from persona"},
            "ability": {},
        }):
            with patch("CC.core.create_session",
                       side_effect=lambda window, profile=None, backend="claude":
                       created.update(profile=profile) or MagicMock()):
                persona_picker.start_with_persona(self.window, 7, "http://x/personas")

        self.assertEqual(created["profile"]["model"], "haiku")
        self.assertEqual(created["profile"]["system_prompt"], "from persona")


if __name__ == "__main__":
    unittest.main()
