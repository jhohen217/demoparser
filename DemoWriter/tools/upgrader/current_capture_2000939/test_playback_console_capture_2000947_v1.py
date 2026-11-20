import io
import unittest

from .validate_native_playback_2000947_v1 import new_console_bytes


class ConsoleCaptureTests(unittest.TestCase):
    def test_appended_log_excludes_previous_session(self):
        old = b'previous session\n'
        current = b'owned startup\n'
        self.assertEqual(new_console_bytes(io.BytesIO(old + current), (len(old), old[-8:])),
                         (current, 'appended'))

    def test_reset_log_keeps_startup_even_when_larger_than_previous_session(self):
        old = b'previous session\n'
        current = b'owned session\nstartup warning\n'
        self.assertEqual(new_console_bytes(io.BytesIO(current), (len(old), old[-8:])),
                         (current, 'fresh_or_reset'))
