"""A content folder reached through a link: the root is resolved, like the media paths it is compared with."""
import os
import subprocess
import sys
import tempfile
import unittest

BOARD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "board")


class LinkedRoot(unittest.TestCase):
    def test_root_is_resolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            real, link = os.path.join(tmp, "real", "content"), os.path.join(tmp, "link")
            os.makedirs(real)
            os.symlink(real, link)
            env = {**os.environ, "BOARD_ROOT": link, "BOARD_HOME": tmp, "CONTENT_BOARD_HOME": tmp}
            out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {BOARD!r}); import config; print(config.ROOT)"],
                                 env=env, capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(out, os.path.realpath(real))


if __name__ == "__main__":
    unittest.main()
