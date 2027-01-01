"""Styles page on a throwaway content folder: directions shared by two projects, format x direction cells, planned
tries that turn to done, pictures served only when listed in the registry."""
import os, shutil, sys, tempfile, unittest
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "board"))
import test_board  # noqa: E402,F401  (a temporary instance, never the one of this computer)
import collect  # noqa: E402
import styles  # noqa: E402

AUJ = date(2026, 12, 4)
TMP = tempfile.TemporaryDirectory(prefix="styles-")
ROOT = os.path.join(TMP.name, "content")


def tsv(chemin, *lignes):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("".join("\t".join(x) + "\n" for x in lignes))


def ecrit(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def content():
    R = ROOT
    for p in ("alpha", "beta"):
        ecrit(f"{R}/{p}/projet.json", "{}")
    tsv(f"{R}/alpha/formats.tsv", ["id", "nom", "nom_en", "statut", "debut", "contenus", "reference", "description", "verdict", "duree", "etapes_en"],
        ["recit", "Récit", "Story", "actif", "2026-11-01", "a1 a2", "a1", "", "", "70 s", "Hook > Story > Lesson"],
        ["liste", "Liste", "List", "en test", "", "a3", "", "", "", "", ""])
    tsv(f"{R}/alpha/da.tsv", styles.COLS, ["encre", "Encre", "Ink", "arrêté", "2026-11-02", "a1 a3", "a1", "", ""], ["nuit", "Nuit", "Night", "en test", "", "a2", "", "", "Dark blue"])
    tsv(f"{R}/beta/da.tsv", styles.COLS, ["encre", "Encre", "", "actif", "2026-10-01", "b*", "", "", "Thick ink"],
        ["pilote", "Pilote", "Pilot", "pilote", "", "", "", "beta/refs/ok.png beta/refs/absent.png ../dehors.png beta/x-secrets/s.png", ""])
    for f in ("beta/refs/ok.png", "beta/x-secrets/s.png", "../dehors.png"):
        ecrit(f"{R}/{f}", "x")


def data_set():
    c = lambda p, i, **k: {"projet": p, "id": i, "titre": i.upper(), "vues": 10, "rendu": f"{p}/{i}.mp4", "format": "9:16", "statut": "publiée", **k}
    vieux = (AUJ - timedelta(days=9)).isoformat()
    pub = lambda p, i, v: {"projet": p, "contenu": i, "vues": v, "date_pub": vieux, "etat": "publiée", "compte_id": "tt", "compte": "tt", "plateforme": "tiktok", "likes": 1}
    return {"projets": [{"id": "alpha", "nom": "Alpha", "couleur": "#111"}, {"id": "beta", "nom": "Beta", "masque": True}],
            "contenus": [c("alpha", "a1"), c("alpha", "a2", vues=40), c("alpha", "a3", rendu=None), c("beta", "b1"), c("beta", "b2", importe=True, vues=999)],
            "publications": [pub("alpha", "a1", 100), pub("alpha", "a2", 300), pub("alpha", "a3", 200)]}


class Styles(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(collect, "ROOT", ROOT),):
            p.start()
            self.addCleanup(p.stop)
        shutil.rmtree(ROOT, ignore_errors=True)
        content()
        self.s = styles.styles(data_set(), {}, today_day=AUJ)
        self.da = {x["id"]: x for x in self.s["da"]}

    def test_da_commune(self):
        e = self.da["encre"]
        self.assertEqual((e["projets"], e["n"], e["nom"], e["look"], e["statut"], e["debut"]), (["alpha"], 2, "Ink", "Thick ink", "arrêté", "2026-11-02"))
        self.assertFalse(e["masque"])
        self.assertTrue(self.da["pilote"]["masque"])
        self.assertEqual(e["vignettes"][0]["c"], "alpha:a1")
        self.assertEqual([v["c"] for v in e["vignettes"]], ["alpha:a1"])

    def test_scores_et_cellules(self):
        self.assertEqual(self.da["nuit"]["score"], 150)
        cel = {(c["f"], c["da"]): c for c in self.s["cellules"]}
        self.assertEqual(set(cel), {("alpha/recit", "encre"), ("alpha/recit", "nuit"), ("alpha/liste", "encre")})
        self.assertEqual((cel[("alpha/recit", "encre")]["n"], cel[("alpha/recit", "encre")]["score"]), (1, 50))
        f = {x["cle"]: x for x in self.s["formats"]}["alpha/recit"]
        self.assertEqual((f["etapes"], f["ref"], f["film"], f["duree"]), (["Hook", "Story", "Lesson"], "alpha:a1", True, "70 s"))

    def test_visuels_du_registre_seulement(self):
        self.assertTrue(styles.visual("beta", "pilote", 0).endswith("beta/refs/ok.png"))
        for i in (1, 2, 3, 9, -1):
            self.assertIsNone(styles.visual("beta", "pilote", i))
        self.assertIsNone(styles.visual("..", "pilote", 0))
        self.assertEqual(self.da["pilote"]["vignettes"], [{"v": "beta:pilote:0"}])

    def test_essai_prevu_fait_retire(self):
        e = lambda n, st="prévu": ["2026-12-04", "liste", "nuit", st, str(n), "", "tableau de bord"]
        f = f"{ROOT}/alpha/essais-da.tsv"
        tsv(f, styles.TEST_COLS, e(0))
        x = styles.styles(data_set(), {}, today_day=AUJ)["essais"]
        self.assertEqual([(y["f"], y["da"], y["fait"]) for y in x], [("alpha/liste", "nuit", False)])
        tsv(f"{ROOT}/alpha/da.tsv", styles.COLS, ["encre", "Encre", "Ink", "arrêté", "", "a1", "a1", "", ""], ["nuit", "Nuit", "Night", "en test", "", "a2 a3", "", "", ""])
        self.assertTrue(styles.styles(data_set(), {}, today_day=AUJ)["essais"][0]["fait"])
        tsv(f, styles.TEST_COLS, e(0), e(0, "retiré"))
        self.assertEqual(styles.styles(data_set(), {}, today_day=AUJ)["essais"], [])
        tsv(f, styles.TEST_COLS, e(1))
        self.assertFalse(styles.styles(data_set(), {}, today_day=AUJ)["essais"][0]["fait"])

    def test_essai_fait_dans_un_autre_projet(self):
        d = data_set()
        d["contenus"] += [{"projet": "beta", "id": "x1", "titre": "X", "vues": None, "rendu": None, "statut": "en préparation"}]
        tsv(f"{ROOT}/beta/formats.tsv", ["id", "nom", "nom_en", "statut", "debut", "contenus"], ["liste", "L", "", "", "", "x1"])
        tsv(f"{ROOT}/beta/da.tsv", styles.COLS, ["nuit", "", "", "", "", "x1", "", "", ""])
        self.assertEqual(styles.pair_count(d, "liste", "nuit"), 0)
        d["contenus"][-1]["rendu"] = "beta/x1.mp4"
        self.assertEqual(styles.pair_count(d, "liste", "nuit"), 1)
        cel = {(c["f"], c["da"]): c["n"] for c in styles.styles({**d, "projets": [{**p, "masque": False} for p in d["projets"]]}, {}, today_day=AUJ)["cellules"]}
        self.assertEqual(cel[("alpha/liste", "nuit")], 1)
        d["contenus"][-1]["statut"] = "abandonnée"
        self.assertEqual(styles.pair_count(d, "liste", "nuit"), 0)

    def test_verifier(self):
        d = data_set()
        self.assertEqual(styles.check(d, "alpha"), ([], [], []))
        tsv(f"{ROOT}/alpha/da.tsv", styles.COLS, ["encre", "", "", "", "", "a1", "", "", ""], ["nuit", "", "", "", "", "a*", "", "", ""])
        self.assertEqual(styles.check(d, "alpha")[1], [("a1", ["encre", "nuit"])])

if __name__ == "__main__":
    unittest.main()
