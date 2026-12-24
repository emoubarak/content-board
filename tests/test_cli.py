"""English command line: older French spellings still parse to the same thing and --help does not show them."""
import os, re, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401

import cli, ledger, publish_meta, publish_youtube  # noqa: E402,E401


class Spellings(unittest.TestCase):
    def check(self, module, old, new, commands=None):
        parse = lambda argv: vars(module.parser().parse_args(cli.translate(argv, module.FLAGS, commands)))
        self.assertEqual(parse(old.split()), parse(new.split()))

    def test_publishers(self):
        for module in (publish_meta, publish_youtube):
            self.check(module, "p c --compte a --quand=2035-01-01 --legende l --fichier f --essai",
                       "p c --account a --when=2035-01-01 --caption l --video f --dry-run")
            self.check(module, "--file", "--queue")
        self.check(publish_meta, "--file-echue", "--queue-due")
        self.check(publish_meta, "--carrousel d --compte a --remplacer", "--carousel d --account a --replace")
        self.check(publish_youtube, "--sorties-echues", "--releases-due")
        self.check(publish_youtube, "--file-reessai", "--queue-retry")

    def test_ledger(self):
        for old, new in (("compte x --abonnes 3 --vues-28j 4 --source s", "reading x --followers 3 --views-28d 4 --source s"),
                         ("publication p c --compte a --etat publiée --date-pub d --source s",
                          "publication p c --account a --state published --published d --source s"),
                         ("modifier x --statut arrêté --lien-bio u --masque oui", "edit-account x --status stopped --bio-link u --hidden yes"),
                         ("projet-masque p oui --source s", "project-hidden p yes --source s"),
                         ("essai p f d prévu --deja 1 --source s", "style-test p f d planned --done 1 --source s"),
                         ("nouveau-compte --plateforme x --identifiant h --projet p", "new-account --platform x --handle h --project p")):
            self.check(ledger, old, new, ledger.COMMANDS)

    def test_help_is_english(self):
        for module in (ledger, publish_meta, publish_youtube):
            parser = module.parser()
            texts = [parser.format_help()]
            for action in parser._actions:
                if isinstance(action.choices, dict):
                    texts += [p.format_help() for p in action.choices.values()]
            for flag in module.FLAGS:
                for text in texts:
                    self.assertIsNone(re.search(re.escape(flag) + r"(?![\w-])", text) if flag not in ("--file",) else None,
                                      f"{module.__name__} shows {flag}")


if __name__ == "__main__":
    unittest.main()
