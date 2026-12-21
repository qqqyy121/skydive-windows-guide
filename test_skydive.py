"""Offline tests. No real registry writes, no application launches."""
from contextlib import nullcontext
import time
import unittest
from unittest.mock import Mock, patch

import skydive as s

PROXY = "http://127.0.0.1:8888"


class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.values = {}
        self.launch = Mock()
        self.guard = Mock()
        self.guard.is_alive.return_value = True
        for p in [
            patch.object(s, "user_key", side_effect=lambda *a: nullcontext(self.values)),
            patch.object(s, "read", side_effect=lambda reg, k: reg.get(k)),
            patch.object(s.winreg, "SetValueEx", side_effect=self.write),
            patch.object(s.winreg, "DeleteValue", side_effect=lambda reg, k: reg.pop(k)),
            patch.object(s.mp, "Process", return_value=self.guard),
            patch.object(s.mp, "Event", return_value=Mock()),
            patch.object(s, "launch_alias"),
        ]:
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def write(reg, k, reserved, kind, value):
        reg[k] = (value, kind)

    def test_normal(self):
        def inspect(deadline):
            self.assertEqual(self.values, dict.fromkeys(s.KEYS, (PROXY, s.winreg.REG_SZ)))
            return "ok"
        self.assertEqual(s.temporary(PROXY, inspect), "ok")
        self.assertFalse(self.values)

    def test_already_set(self):
        for key in s.KEYS:
            self.values = {key: ("", s.winreg.REG_SZ)}
            with self.assertRaises(RuntimeError):
                s.temporary(PROXY, self.launch)
            self.assertIn(key, self.values)
        self.launch.assert_not_called()

    def test_interrupted(self):
        self.launch.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            s.temporary(PROXY, self.launch)
        self.assertFalse(self.values)

    def test_second_write_fails(self):
        def partial(*args):
            if args[1] == s.KEYS[1]:
                raise PermissionError
            self.write(*args)
        s.winreg.SetValueEx.side_effect = partial
        with self.assertRaises(PermissionError):
            s.temporary(PROXY, self.launch)
        self.assertFalse(self.values)
        self.launch.assert_not_called()

    def test_dead_guard(self):
        self.guard.is_alive.return_value = False
        with self.assertRaises(RuntimeError):
            s.temporary(PROXY, self.launch)
        s.winreg.SetValueEx.assert_not_called()

    def test_foreign_change(self):
        changed = (PROXY, s.winreg.REG_EXPAND_SZ)
        self.launch.side_effect = lambda deadline: self.values.update(HTTP_PROXY=changed)
        with self.assertRaises(RuntimeError):
            s.temporary(PROXY, self.launch)
        self.assertEqual(self.values, {"HTTP_PROXY": changed})

    def test_watchdog(self):
        def timeout(seconds):
            self.values.update(dict.fromkeys(s.KEYS, (PROXY, s.winreg.REG_SZ)))
            return False
        done = Mock()
        done.wait.side_effect = timeout
        with patch.object(s.signal, "signal"):
            s.watchdog(PROXY, [1, 1], Mock(), done)
        self.assertFalse(self.values)

    def test_startup_detection(self):
        app = Mock(pid=12)
        sky = Mock()
        sky.ppid.return_value = app.pid
        sky.create_time.return_value = time.time() - 2
        sky.children.return_value = []
        self.assertFalse(s.ready_sky(sky, app))
        child = Mock()
        child.name.return_value = "codex.exe"
        sky.children.return_value = [child]
        self.assertTrue(s.ready_sky(sky, app))
        sky.create_time.return_value = time.time()
        self.assertFalse(s.ready_sky(sky, app))

    def test_timeout(self):
        with patch.object(s, "processes", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "限时"):
                s.start_sky(PROXY, Mock(), time.monotonic() - 1)

    def test_concurrent_launch(self):
        with self.assertRaisesRegex(RuntimeError, "另一次"):
            s.temporary(PROXY, lambda _: s.temporary(PROXY, self.launch))
        self.assertFalse(self.values)
        self.launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
