"""The French names private plugins and scripts use keep working, reading and assigning."""
import importlib
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "board"))


class FormerNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"BOARD_ROOT": tmp.name, "BOARD_HOME": os.path.join(tmp.name, "instance")})
        env.start()
        cls.addClassCleanup(env.stop)
        import former_names
        cls.names = former_names.NAMES

    def test_every_former_name_reaches_the_current_one(self):
        for module, table in self.names.items():
            loaded = importlib.import_module(module)
            for former, current in table.items():
                with self.subTest(module=module, former=former):
                    self.assertIs(getattr(loaded, former), getattr(loaded, current))

    def test_assigning_the_former_dry_run_switch_changes_the_real_one(self):
        reader = importlib.import_module("tiktok_read")
        before = reader.DRY_RUN
        self.addCleanup(setattr, reader, "DRY_RUN", before)
        reader.A_BLANC = not before
        self.assertEqual((reader.DRY_RUN, reader.A_BLANC), (not before, not before))
        self.assertNotIn("A_BLANC", vars(reader))


if __name__ == "__main__":
    unittest.main()
