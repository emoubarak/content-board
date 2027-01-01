"""Photo carousels and the Instagram queue of the Meta publisher: fake Graph calls, synthetic images, no network."""
import importlib.util, json, os, sys, tempfile, types, unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import meta_api as M  # noqa: E402
import publish_meta as P  # noqa: E402

PILLOW = importlib.util.find_spec("PIL") is not None
if PILLOW:
    from PIL import Image

RESULTATS = []


def ok(c, msg):
    RESULTATS.append((bool(c), msg))


class Patch:
    """Remplace des attributs le temps d'un bloc, puis remet les originaux."""
    def __init__(self, *triplets):
        self.t, self.vieux = triplets, []

    def __enter__(self):
        for obj, nom, val in self.t:
            self.vieux.append((obj, nom, getattr(obj, nom)))
            setattr(obj, nom, val)

    def __exit__(self, *_):
        for obj, nom, val in reversed(self.vieux):
            setattr(obj, nom, val)


def jpeg(chemin, l=1080, h=1350, fmt="JPEG"):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    Image.new("RGB", (l, h), (120, 80, 40)).save(chemin, fmt)
    return chemin


FB = {"id": "fb-demo"}
IG = {"id": "ig-demo"}


def target(cid, env=None):
    return {"fb-demo": ("fb", "PAGE", "jeton-page"), "ig-demo": ("ig", "IGID", "jeton-ig")}[cid]


def main():
    with tempfile.TemporaryDirectory() as t:
        # ---------- images ----------
        lot = os.path.join(t, "lot")
        for n in (1, 2, 10):
            jpeg(os.path.join(lot, "rendu", "instagram", f"slide-{n:d}.jpg"))
            jpeg(os.path.join(lot, "rendu", "tiktok", f"slide-{n:d}.jpg"), 1080, 1920)
        jpeg(os.path.join(lot, "rendu", "instagram", "contact.jpg"))
        imgs = P.carousel_images(lot)
        ok([os.path.basename(p) for p in imgs] == ["slide-1.jpg", "slide-2.jpg", "slide-10.jpg"]
           and all("/instagram/" in p for p in imgs), "images_carrousel : rendu/instagram/ seul, ordre numérique (2 avant 10)")
        ok(P.image_refusal(imgs) is None, "refus_images : 3 JPEG 1080x1350 acceptés")
        ok("2 to 20" in (P.image_refusal(imgs[:1]) or ""), "refus_images : une seule image refusée")
        tk = P.carousel_images(os.path.join(t, "rien"))
        ok(tk == [] and P.image_refusal(tk), "lot sans rendu/instagram/ : aucune image, refus")
        png = jpeg(os.path.join(t, "png", "slide-1.jpg"), fmt="PNG")
        ok("JPEG" in (P.image_refusal([png, imgs[0]]) or ""), "refus_images : PNG déguisé en .jpg refusé")
        vertical = jpeg(os.path.join(t, "v", "slide-1.jpg"), 1080, 1920)
        ok("4:5" in (P.image_refusal([vertical, vertical]) or ""), "refus_images : 9:16 (rendu TikTok) refusé")
        carre = jpeg(os.path.join(t, "c", "slide-1.jpg"), 1080, 1080)
        ok("different sizes" in (P.image_refusal([imgs[0], carre]) or ""), "refus_images : tailles mélangées refusées")

        # ---------- Facebook : paramètres envoyés ----------
        vus = []
        with Patch((M, "call_item", lambda m, ch, j, params=None, body=None, headers_list=None, **k: vus.append((m, ch, params, body, headers_list)) or {"id": "PH1"})):
            M.fb_hidden_photo("PAGE", "jeton", imgs[0], temporaire=True)
            M.fb_hidden_photo("PAGE", "jeton", imgs[0], temporaire=False)
        m, ch, _p, body_, ent = vus[0]
        ok(m == "POST" and ch == "PAGE/photos" and ent["Content-Type"].startswith("multipart/form-data; boundary=")
           and b'name="published"\r\n\r\nfalse' in body_ and b'name="temporary"\r\n\r\ntrue' in body_
           and b'name="source"; filename="slide-1.jpg"' in body_ and b"\xff\xd8" in body_,
           "fb_photo_cachee : multipart, published=false, temporary=true, fichier JPEG joint")
        ok(b'name="temporary"' not in vus[1][3], "fb_photo_cachee(temporaire=False) : pas de temporary")
        vus.clear()
        with Patch((M, "call_item", lambda m, ch, j, params=None, **k: vus.append((ch, params)) or {"id": "PAGE_POST"})):
            pid = M.fb_post_photos("PAGE", "jeton", ["A", "B"], "Ma légende", 1764340200)
            M.fb_post_photos("PAGE", "jeton", ["A", "B"], "Ma légende")
        ch, p = vus[0]
        ok(pid == "PAGE_POST" and ch == "PAGE/feed" and json.loads(p["attached_media[0]"]) == {"media_fbid": "A"}
           and json.loads(p["attached_media[1]"]) == {"media_fbid": "B"} and p["published"] == "false"
           and p["scheduled_publish_time"] == "1764340200" and p["unpublished_content_type"] == "SCHEDULED"
           and p["message"] == "Ma légende", "fb_post_photos programmé : attached_media, published=false, heure, SCHEDULED")
        ok("published" not in vus[1][1] and "scheduled_publish_time" not in vus[1][1], "fb_post_photos sans heure : publié tout de suite")

        # ---------- Facebook : envoi et relecture ----------
        quand = "2026-11-28 15:30"
        e = P.epoch(quand)
        relu = {"is_published": False, "scheduled_publish_time": e, "message": "Légende",
                "attachments": {"data": [{"subattachments": {"data": [{}, {}, {}]}}]}}
        appels = []
        with Patch((M, "target", target),
                   (M, "fb_hidden_photo", lambda page, j, f, temporaire=True: appels.append(("photo", temporaire)) or f"PH{len(appels)}"),
                   (M, "fb_post_photos", lambda page, j, ph, leg, q=None: appels.append(("post", ph, q)) or "1524_777"),
                   (M, "fb_read_post", lambda pid, j: relu)):
            etat, lien, ecart = P.send_carousel(FB, imgs, "Légende", quand)
        ok(etat == "programmée" and lien == "https://www.facebook.com/1524/posts/777" and ecart is None,
           f"Facebook programmé et relu conforme ({etat}, {lien}, {ecart})")
        ok([a for a in appels if a[0] == "photo"] == [("photo", True)] * 3 and appels[-1] == ("post", ["PH1", "PH2", "PH3"], e),
           "Facebook : 3 photos temporary puis un post à l'heure (epoch de Paris)")
        ok(P.id_fb_post(lien) == "1524_777" and P.id_fb_post("https://www.facebook.com/reel/1") is None,
           "id_fb_post relit le lien inscrit (pour --remplacer)")
        ok(P.fb_gap(dict(relu, scheduled_publish_time="2026-11-28T14:30:00+0000"), "Légende", 3, e) is None,
           "ecart_fb : heure relue en ISO acceptée")
        mauvais = P.fb_gap({"is_published": True, "scheduled_publish_time": e + 3600, "message": "Autre",
                              "attachments": {"data": [{"subattachments": {"data": [{}]}}]}}, "Légende", 3, e)
        ok(all(x in mauvais for x in ("is_published", "time read back", "caption read back", "1 photo(s) read back out of 3")),
           f"ecart_fb : publié au lieu de programmé, heure, légende, photos manquantes ({mauvais})")

        # ---------- Instagram : enfants, parent, publication ----------
        def faux_ig(publie_ok=True, relecture=True, statut_conteneur="FINISHED"):
            journal = {"post": [], "publier": 0, "supprimees": [], "groupes": 0}

            def post(chemin, jeton, **params):
                journal["post"].append((chemin, params))
                return {"id": f"C{len(journal['post'])}"}

            def get(obj, jeton, **params):
                if params.get("fields") == "status_code,status":   # attente (ig_attendre_tous)
                    journal["groupes"] += 1
                    return {"status_code": "FINISHED"}
                if params.get("fields") == "status_code":          # contrôle après un media_publish coupé
                    return {"status_code": statut_conteneur}
                if not relecture:
                    raise RuntimeError("Meta 500 : coupure")
                return {"permalink": "https://www.instagram.com/p/XYZ/", "media_type": "CAROUSEL_ALBUM",
                        "children": {"data": [{"id": "1"}, {"id": "2"}, {"id": "3"}]}}

            def publier(ig, conteneur, jeton):
                journal["publier"] += 1
                if not publie_ok:
                    raise RuntimeError("Meta 500 : coupure")
                return "MEDIA1"
            patch = Patch((M, "target", target), (M, "post", post), (M, "get", get), (M, "ig_publish", publier),
                          (M.time, "sleep", lambda _s: None),
                          (M, "fb_hidden_photo", lambda page, j, f, temporaire=True: f"PH-{os.path.basename(f)}"),
                          (M, "fb_photo_urls", lambda phs, j: [f"https://scontent.example/{ph}" for ph in phs]),
                          (M, "fb_delete", lambda ph, j: journal["supprimees"].append(ph)))
            return patch, journal

        patch, j = faux_ig()
        with patch:
            etat, lien, ecart = P.send_carousel(IG, imgs, "Légende IG")
        enfants = [p for c, p in j["post"] if p.get("is_carousel_item")]
        parent = [p for c, p in j["post"] if p.get("media_type") == "CAROUSEL"]
        ok(len(enfants) == 3 and all(p["image_url"].startswith("https://scontent.example/PH-slide-") for p in enfants)
           and all("caption" not in p and "is_ai_generated" not in p for p in enfants),
           "Instagram : 3 enfants is_carousel_item avec l'adresse CDN, sans légende ni étiquette IA")
        ok(len(parent) == 1 and parent[0]["children"] == "C1,C2,C3" and parent[0]["caption"] == "Légende IG"
           and parent[0]["is_ai_generated"] == "true", "Instagram : parent CAROUSEL avec enfants dans l'ordre, légende, étiquette IA")
        ok(j["publier"] == 1 and etat == "publiée" and lien == "https://www.instagram.com/p/XYZ/" and ecart is None,
           f"Instagram : publié une fois, relu CAROUSEL_ALBUM de 3 images ({etat}, {lien}, {ecart})")
        appels = len(j["post"]) + j["groupes"] + j["publier"] + 1 + len(j["supprimees"])
        ok(not j["supprimees"] and appels <= 3 * len(imgs) + 4,
           f"Instagram : économe en appels ({appels} pour 3 images hors envoi des photos, un état par conteneur, photos laissées à Meta)")

        patch, j = faux_ig()
        with patch:
            r = P.send_carousel(IG, imgs, "Légende IG", publish_it=False)
        ok(r == ("ready", "C4", None) and j["publier"] == 0, "répétition à blanc : conteneur prêt, jamais publié")

        patch, j = faux_ig(relecture=False)
        with patch:
            etat, lien, ecart = P.send_carousel(IG, imgs, "Légende IG")
        ok(etat == "publiée" and j["publier"] == 1 and "could not read it back" in ecart,
           "relecture en échec après publication : pas d'exception (la file ne republierait pas)")

        patch, j = faux_ig(publie_ok=False, statut_conteneur="PUBLISHED")
        with patch:
            etat, lien, ecart = P.send_carousel(IG, imgs, "Légende IG")
        ok(etat == "publiée" and "media_publish answer was lost" in ecart,
           "media_publish coupé mais conteneur PUBLISHED : compté publié, pas de nouvel essai")

        patch, j = faux_ig(publie_ok=False, statut_conteneur="FINISHED")
        leve = False
        with patch:
            try:
                P.send_carousel(IG, imgs, "Légende IG")
            except RuntimeError:
                leve = True
        ok(leve, "media_publish refusé (conteneur non publié) : erreur remontée")

        # lecture d'état coupée par Meta (#4) : répétition arrêtée au conteneur créé ; publication tentée quand même
        limite = lambda o, jt, **p: (_ for _ in ()).throw(RuntimeError("Meta 403 : (#4) Application request limit reached")) \
            if p.get("fields") in ("status_code,status", "status_code") else {"permalink": "https://www.instagram.com/p/L/",
                                                                             "media_type": "CAROUSEL_ALBUM", "children": {"data": [{}, {}, {}]}}
        patch, j = faux_ig()
        with patch, Patch((M, "get", limite)):
            r = P.send_carousel(IG, imgs, "Légende IG", publish_it=False)
        ok(r[0] == "created" and r[1] == "C4" and "unreadable" in r[2] and j["publier"] == 0,
           "lecture d'état coupée : répétition arrêtée au conteneur créé, rien publié")
        patch, j = faux_ig()
        with patch, Patch((M, "get", limite)):
            r = P.send_carousel(IG, imgs, "Légende IG")
        ok(r == ("publiée", "https://www.instagram.com/p/L/", None) and j["publier"] == 1,
           "lecture d'état coupée : publication tentée directement, une seule fois, relue")

        # media_publish coupé et statut illisible : l'erreur remonte, le conteneur a été noté avant (pour la reprise)
        patch, j = faux_ig(publie_ok=False, statut_conteneur="FINISHED")
        notes, leve = [], False
        with patch, Patch((M, "get", lambda o, jt, **p: {"status_code": "FINISHED"} if p.get("fields") == "status_code,status"
                           else (_ for _ in ()).throw(OSError("coupure")))):
            try:
                P.send_carousel(IG, imgs, "Légende IG", note_it=notes.append)
            except OSError:
                leve = True
        ok(leve and notes == ["C4"], "media_publish coupé, statut illisible : erreur remontée, conteneur noté juste avant")

        # Reel Instagram : la relecture du lien après publication ne lève plus
        with Patch((M, "target", target), (M, "ig_holder", lambda *a, **k: ("CR", "https://rupload")),
                   (M, "send_file", lambda *a: {}), (M, "ig_wait", lambda *a, **k: {}),
                   (M, "ig_publish", lambda *a: "MEDIAR"), (M, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("500")))):
            r = P.send(IG, "/v.mp4", "x")
        ok(r[:2] == ("publiée", "") and "could not read it back" in r[2],
           "Reel Instagram : relecture en échec après publication, pas d'exception, écart rendu (inscrit en note)")

        # Facebook : réponse de /feed perdue mais post bien programmé : retrouvé, pas de second post
        with Patch((M, "target", target), (M, "fb_hidden_photo", lambda *a, **k: "PH"),
                   (M, "fb_post_photos", lambda *a, **k: (_ for _ in ()).throw(OSError("coupure"))),
                   (M, "get", lambda o, jt, **p: {"data": [{"id": "1524_888", "message": "Légende", "scheduled_publish_time": e}]}),
                   (M, "fb_read_post", lambda pid, jt: relu)):
            etat, lien, ecart = P.send_carousel(FB, imgs, "Légende", quand)
        ok(lien.endswith("/1524/posts/888") and ecart is None, "Facebook : réponse de /feed perdue, post programmé retrouvé dans scheduled_posts")

        # ---------- file Instagram ----------
        P.FILE = os.path.join(t, "file", "file.jsonl")
        M0 = datetime(2026, 11, 1, 10, 5, tzinfo=P.ZONE)
        reg = types.SimpleNamespace(per_id={"ig-demo": {"id": "ig-demo", "lien_bio": "x"}})

        def entree(contenu, quand="2026-11-01 10:00", **k):
            x = {"compte": "ig-demo", "projet": "p", "contenu": contenu, "sorte": "carrousel", "fichiers": imgs,
                 "legende": contenu, "dossier": lot, "quand": quand, "fait": False}
            x.update(k)
            return x
        reel = entree("reel-ancien", fichier="/v.mp4")
        del reel["sorte"], reel["fichiers"]
        registre = {"lot-deja": [{"etat": "publiée", "auto": False}],          # vraiment publié
                    "lot-a": [{"etat": "publiée", "auto": True}]}               # « programmée » passée seule (collecte)
        P.write_queue([reel, entree("lot-a"), entree("lot-deja"), entree("lot-futur", "2099-01-01 10:00"),
                       entree("lot-retard", "2026-10-31 10:00")])
        envois, inscrits = [], []

        def register_it(*a):
            inscrits.append(a)
            inscrits.append(("fait déjà écrit", {x["contenu"]: x["fait"] for x in P.read_queue()}.get(a[1])))
        with Patch((P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                   (P.T, "already_posted", lambda pr, c, cid: registre.get(c, [{"etat": "programmée", "auto": False}])),
                   (P, "send", lambda c, f, leg, q=None, note_it=None, ai_flag=True: envois.append(("reel", f)) or ("publiée", "https://ig/reel", None)),
                   (P, "send_carousel", lambda c, im, leg, q=None, publish_it=True, note_it=None, ai_flag=True: envois.append(("carrousel", len(im), publish_it))
                    or ("publiée", "https://ig/p/1", None)),
                   (P, "register_it", register_it)):
            res = P._due_queue(False, now_time=M0)
        apres = {x["contenu"]: x for x in P.read_queue()}
        ok(envois == [("reel", "/v.mp4"), ("carrousel", 3, True)],
           f"file : Reel ancien (sans « sorte ») en Reel, carrousel en carrousel, même si sa ligne est passée « publiée » seule ({envois})")
        ok(apres["lot-deja"]["fait"] == "déjà publiée" and apres["lot-futur"]["fait"] is False and apres["lot-retard"]["fait"] == "en retard"
           and apres["lot-a"]["fait"] is True and apres["reel-ancien"]["fait"] is True and not res,
           "file : vraiment publié jamais republié, futur laissé, plus de 6 h de retard pas publié, et la routine le signale (code 1)")
        gone = [(a, b) for a, b in zip(inscrits[::2], inscrits[1::2]) if a[4] == "supprimée"]
        ok([a[1] for a, _ in gone] == ["lot-retard"], "file : trop en retard, sorti du registre")
        inscrits = [x for pair in zip(inscrits[::2], inscrits[1::2]) if pair not in gone for x in pair]
        pubs = [i for i in inscrits if i[0] != "fait déjà écrit"]
        ok([(i[1], i[4], i[5]) for i in pubs] == [("reel-ancien", "publiée", "https://ig/reel"), ("lot-a", "publiée", "https://ig/p/1")]
           and "carousel of 3 photos" in pubs[1][7], "file : chaque publication inscrite au registre avec son lien")
        ok([i[1] for i in inscrits if i[0] == "fait déjà écrit"] == [True, True], "file : « fait » écrit avant l'inscription au registre")

        # coupure ou erreur imprévue (KeyError) : comptée, l'entrée reste ; le conteneur noté passe à la reprise
        for erreur in (OSError("réseau coupé"), KeyError("id")):
            P.write_queue([entree("lot-a")])

            def casse(c, im, leg, q=None, publish_it=True, note_it=None, erreur=erreur, ai_flag=True):
                if isinstance(erreur, KeyError):
                    note_it("C77")
                raise erreur
            with Patch((P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                       (P.T, "already_posted", lambda *a: [{"etat": "programmée", "auto": False}]),
                       (P, "send_carousel", casse), (P, "register_it", lambda *a: None)):
                res = P._due_queue(False, now_time=M0)
            x = P.read_queue()[0]
            ok(not res and x["essais"] == 1 and x["fait"] is False and (x.get("conteneur") == "C77") == isinstance(erreur, KeyError),
               f"file : {type(erreur).__name__} comptée, entrée gardée pour un nouvel essai, conteneur noté s'il existait")

        # limite d'appels de Meta à l'heure de publication : réessayée sans compter dans les 3 essais
        P.write_queue([entree("lot-a")])
        with Patch((P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                   (P.T, "already_posted", lambda *a: []), (P, "register_it", lambda *a: None),
                   (P, "send_carousel", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Meta 403 : (#4) Application request limit reached")))):
            res = P._due_queue(False, now_time=M0)
        x = P.read_queue()[0]
        ok(res and x["fait"] is False and not x.get("essais"), "limite d'appels de Meta : entrée gardée, aucun essai compté, pas d'alerte avant 30 min")
        envois = []
        with Patch((P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                   (P.T, "already_posted", lambda *a: []), (P, "register_it", lambda *a: None),
                   (P, "send_carousel", lambda *a, **k: envois.append(1) or ("publiée", "https://ig/p/2", None))):
            P._due_queue(False, now_time=M0 + timedelta(minutes=5))
            attente = P.read_queue()[0]["fait"]
            P._due_queue(False, now_time=M0 + timedelta(minutes=21))
        ok(x["pause_jusqua"] == "2026-11-01 10:25" and attente is False and envois == [1] and P.read_queue()[0]["fait"] is True,
           "limite d'appels : pause de 20 min (rien recréé entre-temps), puis publié")

        # reprise avec lecture d'état coupée : publication de CE conteneur tentée, aucun conteneur créé
        P.write_queue([entree("lot-a", conteneur="C77", essais=1)])
        patch, j = faux_ig()
        with patch, Patch((M, "get", limite), (P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                          (P.T, "already_posted", lambda *a: []), (P, "register_it", lambda *a: None)):
            P._due_queue(False, now_time=M0)
        ok(P.read_queue()[0]["fait"] is True and j["publier"] == 1 and not j["post"],
           "reprise, lecture d'état coupée : ce conteneur publié une fois, aucun conteneur créé")

        # reprise d'une entrée dont le conteneur est noté : jamais de nouveau conteneur
        for statut, attendu in (("PUBLISHED", ("publiée", 0)), ("FINISHED", ("publiée", 1)), ("EXPIRED", ("à vérifier", 0))):
            P.write_queue([entree("lot-a", conteneur="C77", essais=1)])
            patch, j = faux_ig(statut_conteneur=statut)
            inscrits = []
            with patch, Patch((P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                              (P.T, "already_posted", lambda *a: [{"etat": "publiée", "auto": True}]),
                              (P, "register_it", lambda *a: inscrits.append(a))):
                P._due_queue(False, now_time=M0)
            x = P.read_queue()[0]
            etat = inscrits[0][4] if inscrits else x["fait"]
            ok(etat == attendu[0] and j["publier"] == attendu[1] and not j["post"],
               f"reprise, conteneur {statut} : {attendu[0]}, {attendu[1]} media_publish, aucun conteneur créé")

        # reprise, conteneur ERROR alors que media_publish est passé (28/11/2026, 403 de limite) : retrouvé sur le compte
        for legende, quand_media, attendu in (("lot-a", "2026-11-01T09:01:00+0000", "publiée"),     # 10:01 Paris, même légende
                                              ("lot-a", "2026-10-31T09:00:00+0000", "à vérifier"),  # avant l'heure prévue
                                              ("autre", "2026-11-01T09:01:00+0000", "à vérifier")):  # autre légende
            P.write_queue([entree("lot-a", conteneur="C77", essais=1)])
            patch, j = faux_ig(statut_conteneur="ERROR")
            inscrits = []
            with patch:
                fg = M.get
                with Patch((M, "get", lambda o, jt, **pr: {"data": [{"id": "MED9", "caption": legende, "timestamp": quand_media}]}
                            if o == "IGID/media" else fg(o, jt, **pr)),
                           (P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                           (P.T, "already_posted", lambda *a: []), (P, "register_it", lambda *a: inscrits.append(a))):
                    P._due_queue(False, now_time=M0)
            etat = inscrits[0][4] if inscrits else P.read_queue()[0]["fait"]
            ok(etat == attendu and j["publier"] == 0 and not j["post"],
               f"reprise, conteneur ERROR, média {legende} à {quand_media[11:16]} UTC : {attendu}, aucun media_publish")

        # reprise : statut illisible = essai compté (pas « à vérifier » d'emblée) ; FINISHED trop tard = pas publié
        P.write_queue([entree("lot-a", conteneur="C77", essais=0)])
        patch, j = faux_ig()
        with patch, Patch((M, "get", lambda *a, **k: (_ for _ in ()).throw(OSError("coupure"))),
                          (P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                          (P.T, "already_posted", lambda *a: []), (P, "register_it", lambda *a: None)):
            P._due_queue(False, now_time=M0)
        x = P.read_queue()[0]
        ok(x["fait"] is False and x["essais"] == 1, "reprise, statut illisible (coupure) : essai compté, l'entrée reste")
        P.write_queue([entree("lot-a", conteneur="C77", quand="2026-10-31 10:00")])
        patch, j = faux_ig(statut_conteneur="FINISHED")
        with patch, Patch((P.C, "Register", lambda *a: reg), (P.T, "refusal", lambda *a: None),
                          (P.T, "already_posted", lambda *a: []), (P, "register_it", lambda *a: None)):
            res = P._due_queue(False, now_time=M0)
        ok(not res and j["publier"] == 0 and P.read_queue()[0]["fait"] == "à vérifier",
           "reprise, conteneur FINISHED mais plus de 6 h de retard : pas publié, « à vérifier », alerte")

        # --remplacer : une programmation au registre qu'on ne sait pas retirer (Business Suite) bloque (vrai unschedule_one)
        bs = [{"projet": "p", "contenu": "lot-a", "compte_id": "ig-demo", "etat": "programmée", "url": ""}]
        P.write_queue([])
        with Patch((P.collector, "collect_all", lambda *a, **k: {"publications": bs})):
            r = P.unschedule_one({"id": "ig-demo"}, "p", "lot-a")
        ok(r.startswith("REFUS") and "Business Suite" in r, f"retirer_programme : ligne « programmée » sans entrée de file -> REFUS ({r[:60]})")
        with Patch((P.collector, "collect_all", lambda *a, **k: {"publications": []})):
            ok(P.unschedule_one({"id": "ig-demo"}, "p", "lot-a") == "nothing to remove", "retirer_programme : rien au registre -> rien à retirer")

        # ---------- handle_it : carrousel programmé sur Instagram = répétition puis file ----------
        P.write_queue([])
        reg2 = types.SimpleNamespace(per_id={"ig-demo": {"id": "ig-demo", "lien_bio": "x"},
                                             "fb-demo": {"id": "fb-demo", "lien_bio": "x"}})

        def args(**k):
            d = dict(projet="p", contenu="lot-a", compte="ig-demo,fb-demo", quand="2099-01-01 15:30",
                     legende=None, fichier=None, carrousel=None, remplacer=False, essai=False)
            d.update(k)
            return types.SimpleNamespace(**d)

        def contexte(envois, inscrits, retraits, actif=True):
            return Patch((P.C, "Register", lambda *x: reg2), (M, "target", target), (P, "routine_active", lambda: actif),
                         (P.T, "content_of", lambda pr, c: {"id": c, "type": "carrousel", "dossier": os.path.relpath(lot, P.RACINE)}),
                         (P.T, "request_of", lambda d, f=None: ("Légende", None, "", None)),
                         (P.T, "already_posted", lambda *x: [{"etat": "programmée"}] if retraits is not None else []),
                         (P, "unschedule_one", lambda c, pr, ct, essai=False: (retraits if retraits is not None else []).append(c["id"]) or "fait"),
                         (P, "send_carousel", lambda c, im, leg, q=None, publish_it=True, note_it=None, ai_flag=True: envois.append((c["id"], q, publish_it)) or
                          (("ready", "C9", None) if not publish_it else ("programmée", "https://www.facebook.com/1524/posts/1", None))),
                         (P, "register_it", lambda *x: inscrits.append(x)))
        envois, inscrits = [], []
        with contexte(envois, inscrits, None):
            res = P.handle_it(args())
        f = P.read_queue()
        ok(res and envois == [("ig-demo", None, False), ("fb-demo", "2099-01-01 15:30", True)],
           f"traiter : Instagram répété à blanc, Facebook programmé chez Meta ({envois})")
        ok(len(f) == 1 and f[0]["sorte"] == "carrousel" and f[0]["fichiers"] == imgs and f[0]["quand"] == "2099-01-01 15:30"
           and "fichier" not in f[0], "traiter : entrée de file « carrousel » avec les images dans l'ordre")
        ok([(i[3], i[4]) for i in inscrits] == [("instagram", "programmée"), ("facebook", "programmée")]
           and "rehearsal passed" in inscrits[0][7], "traiter : deux lignes « programmée » au registre")

        envois, inscrits = [], []
        with contexte(envois, inscrits, None, actif=False):
            res = P.handle_it(args(compte="ig-demo"))
        ok(not res and not envois and not inscrits, "traiter : Instagram programmé refusé là où la routine ne tourne pas")

        envois, inscrits, retraits = [], [], []
        with contexte(envois, inscrits, retraits):
            res = P.handle_it(args(remplacer=True, quand="2020-01-01 15:30"))
        ok(not res and not retraits and not envois, "--remplacer refusé (heure passée) : l'ancienne programmation n'est pas retirée")
        with contexte(envois, inscrits, retraits):
            res = P.handle_it(args(remplacer=True))
        ok(res and retraits == ["ig-demo", "fb-demo"] and envois[0] == ("ig-demo", None, False),
           "--remplacer accepté : répétition à blanc d'abord, puis retrait, puis nouvelle programmation")
        with contexte([], [], []):
            res = P.handle_it(args())
        ok(not res, "sans --remplacer, un contenu déjà programmé est refusé")


    # ---------- étiquette IA et appli propre à une marque ----------
    ok(P.ai_of("") and P.ai_of("Publication :\nÉtiquette IA : oui\n") and not P.ai_of("Publication :\nÉtiquette IA : non\n"),
       "étiquette IA : mise d'office, retirée seulement par « Étiquette IA : non »")
    recus = []
    with Patch((M, "target", lambda c, env=None: ("ig", "1", "j")), (M, "ig_holder", lambda i, j, leg, ai_flag=True: recus.append(ai_flag) or ("C", "u")),
               (M, "send_file", lambda *a: {}), (M, "ig_wait", lambda *a, **k: {}),
               (P, "publish_holder", lambda *a: "M1"), (P, "reread_ig", lambda *a, **k: ("publiée", "u", None))):
        P.send({"id": "ig-otherapp"}, "/v.mp4", "x", ai_flag=False)
        P.send({"id": "ig-otherapp"}, "/v.mp4", "x")
    ok(recus == [False, True], "étiquette IA : transmise au conteneur du Reel")
    JETONS = {"META_FB_OTHER_ID": "1", "META_IG_OTHER_ID": "2", "META_FB_OTHER_TOKEN": "page", "META_USER_TOKEN_LONG": "autre"}
    try:
        M.target("ig-otherapp", JETONS)
        ok(False, "The other brand ne prend jamais le jeton de l'autre appli")
    except M.MetaDown:
        ok(M.target("ig-otherapp", {**JETONS, "META_USER_TOKEN_LONG_OTHER": "sien"})[2] == "sien",
           "The other brand ne prend jamais le jeton de l'autre appli")
    ok(not M.branch("fb-other", {"META_APP_ID": "1"}) and M.branch("fb-other", {"META_APP_ID_OTHER": "1"})
       and M.branch("fb-demo", {"X": "1"}), "compte d'une appli pas encore branchée : sauté par les relevés")

@unittest.skipUnless(PILLOW, "carousel checks need Pillow")
class Carousels(unittest.TestCase):
    def test_carousels_and_queue(self):
        RESULTATS.clear()
        keys = {"fb-demo": ("fb", "DEMO"), "ig-demo": ("ig", "DEMO"), "fb-other": ("fb", "OTHER"), "ig-otherapp": ("ig", "OTHER")}
        with mock.patch.dict(M.KEYS, keys, clear=True), mock.patch.dict(M.APPS, {"OTHER": "_OTHER"}, clear=True), \
                mock.patch.object(P, "FILE", P.FILE), \
                mock.patch.object(P, "ZONE", ZoneInfo("Europe/Paris")), mock.patch("builtins.print"):
            main()
        self.assertEqual([m for passed, m in RESULTATS if not passed], [])


if __name__ == "__main__":
    unittest.main()
