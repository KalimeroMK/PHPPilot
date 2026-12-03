"""Voice input commands using macOS afrecord + Whisper API."""
import json
import os
import subprocess
import tempfile
import threading
import urllib.request
import sublime
import sublime_plugin

from .core import get_active_session


def _post_whisper(audio_path: str, api_key: str) -> str:
    """Upload WAV file to OpenAI Whisper API and return transcribed text."""
    boundary = "----VoiceFormBoundary"
    data = [
        f"--{boundary}\r\n".encode(),
        b'Content-Disposition: form-data; name="model"\r\n\r\n',
        b"whisper-1\r\n",
        f"--{boundary}\r\n".encode(),
        b'Content-Disposition: form-data; name="file"; filename="voice.wav"\r\n',
        b"Content-Type: audio/wav\r\n\r\n",
    ]
    with open(audio_path, "rb") as f:
        data.append(f.read())
    data.append(b"\r\n")
    data.append(f"--{boundary}--\r\n".encode())
    body = b"".join(data)

    req = urllib.request.Request(
        "https://api.openai.com/v1/audio/transcriptions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read().decode())
    return (result.get("text") or "").strip()


class ClaudeVoiceInputCommand(sublime_plugin.WindowCommand):
    """Record audio and transcribe via Whisper API."""

    _recording = False
    _audio_path = None

    def run(self) -> None:
        if self._recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self) -> None:
        """Start audio recording."""
        platform = sublime.platform()

        if platform == "osx":
            # macOS: use afrecord
            self._audio_path = os.path.join(tempfile.gettempdir(), "claude_voice_input.wav")
            # Remove old file
            if os.path.exists(self._audio_path):
                os.remove(self._audio_path)
            # Start recording in background (30s max)
            self._proc = subprocess.Popen(
                ["afrecord", "-d", "30", self._audio_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            sublime.status_message("Voice input: only macOS is supported")
            return

        self._recording = True
        sublime.status_message("Recording... press Cmd+Shift+R to stop")

    def _stop_recording(self) -> None:
        """Stop recording and transcribe."""
        if not self._recording or not self._audio_path:
            return

        # Stop the recording process
        if hasattr(self, "_proc") and self._proc:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()

        self._recording = False
        sublime.status_message("Transcribing...")

        # Check if file exists and has content
        if not os.path.exists(self._audio_path) or os.path.getsize(self._audio_path) < 1024:
            sublime.status_message("No audio recorded")
            return

        # Transcribe via Whisper API
        self._transcribe()

    def _apply_transcription(self, text: str, error: str = "") -> None:
        if error:
            sublime.status_message(f"Transcription error: {error}")
            return
        if not text:
            sublime.status_message("No speech detected")
            return
        session = get_active_session(self.window)
        if session and session.output.view and session.output.is_input_mode():
            session.output.view.run_command("insert", {"characters": text})
            sublime.status_message(f"Voice: {text[:40]}...")
        else:
            view = self.window.active_view()
            if view:
                view.run_command("insert", {"characters": text})
                sublime.status_message(f"Voice: {text[:40]}...")

    def _transcribe(self) -> None:
        """Send audio to Whisper API in a background thread and insert text."""
        settings = sublime.load_settings("ClaudeCode.sublime-settings")
        api_key = settings.get("openai_api_key", "")
        audio_path = self._audio_path
        self._audio_path = None

        if not api_key:
            sublime.status_message("No OpenAI API key. Set openai_api_key in settings.")
            if audio_path and os.path.exists(audio_path):
                try:
                    os.remove(audio_path)
                except Exception:
                    pass
            return

        def worker():
            try:
                try:
                    text = _post_whisper(audio_path, api_key)
                finally:
                    try:
                        if audio_path and os.path.exists(audio_path):
                            os.remove(audio_path)
                    except Exception:
                        pass
                sublime.set_timeout(lambda: self._apply_transcription(text), 0)
            except Exception as e:
                err_msg = str(e)
                print(f"[Claude] Voice input error: {err_msg}")
                sublime.set_timeout(lambda: self._apply_transcription("", err_msg), 0)

        threading.Thread(target=worker, daemon=True).start()

    def is_enabled(self) -> bool:
        return sublime.platform() == "osx"
