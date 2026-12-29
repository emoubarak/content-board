import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "board"))


class FormerNamesTiktokPrepare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"BOARD_ROOT": tmp.name, "BOARD_HOME": os.path.join(tmp.name, "instance")})
        env.start()
        cls.addClassCleanup(env.stop)
        import former_names
        import tiktok_prepare
        cls.names = former_names.NAMES["tiktok_prepare"]
        cls.prepare = tiktok_prepare

    def test_next_month_selector_former_name_reaches_current_one(self):
        self.assertEqual(self.names["SEL_MOIS_SUIVANT"], "NEXT_MONTH_SELECTORS")
        self.assertIs(self.prepare.SEL_MOIS_SUIVANT, self.prepare.NEXT_MONTH_SELECTORS)


if __name__ == "__main__":
    unittest.main()
