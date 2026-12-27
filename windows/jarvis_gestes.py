"""Jarvis Gestes : controler Windows avec la main devant la webcam (sans souris ni clavier).

Tout se passe sur l'ordinateur : aucune image ni aucun son n'est enregistre ou envoye.

  UNE MAIN
  Main ouverte, bouger        -> deplacer le curseur (lentement = plus precis)
  Pouce + index               -> clic (garder pince = glisser ; deux fois = double-clic)
  Pouce + majeur              -> clic droit
  Pouce + index + majeur      -> attraper une fenetre et la deplacer (haut = plein ecran, cotes = moitie)
  Index + majeur leves (V)    -> defiler (monter / descendre la main)
  Trois doigts leves          -> gauche / droite : changer de fenetre ; haut : toutes les fenetres ; bas : bureau
  Pouce + index en L          -> tourner : volume ; balayer vite : chanson suivante / precedente
  Index + petit doigt 0,5 s   -> musique : lecture / pause
  Poing ferme                 -> pause (pour replacer la main)
  Pouce leve 1 s              -> dictee vocale Windows (Win+H)
  Pouce + petit doigt 1 s     -> clavier a l'ecran
  Claquer des doigts          -> fermer Jarvis et mettre les gestes en veille
  Taper 2 fois des mains      -> tout rouvrir (au son, la main n'a pas besoin d'etre visible)
  DEUX MAINS
  Pincer des deux mains, ecarter / rapprocher -> zoom
  Deux poings 1 s             -> fermer Jarvis (sans bruit)
  Deux mains ouvertes 1 s     -> tout rouvrir (sans bruit)
  VISAGE (reste sur ce PC, jamais envoye)
  F dans la petite fenetre    -> apprendre ton visage ; E -> l'effacer
  Ensuite : Jarvis se rouvre quand tu reviens devant l'ecran, et seul ton visage peut le rouvrir
  (sans micro : main ouverte -> poing, vite, deux fois de suite)
La vraie souris reste toujours prioritaire. Touche Q ou X de la fenetre : quitter.
"""
import math
import os
import subprocess
import sys
import threading
import time

VERSION = "2026.12.27.5"

MARGE = 0.22          # bord de l'image qu'on n'a pas besoin d'atteindre pour aller au bord de l'ecran
PINCE_ON, PINCE_OFF = 0.30, 0.43   # distance pouce-doigt / taille de la main
TENUE = {"pouce": 1.0, "appel": 1.0, "rock": 0.5}   # secondes a tenir
VITESSE_DEFILE = 2600
RECUL, GLISSER = 0.12, 0.035   # clic : position d'il y a 0,12 s ; mouvement minimal pour glisser
CONTACT, SEPARE = 0.40, 0.46   # claquement : pouce et majeur colles, puis separes
MAINS_FORT = 0.015    # force minimale d'un claquement de mains (baisser s'il n'est pas entendu)
PINCE_TROIS = 0.27    # pouce, index et majeur ensemble : attraper une fenetre
TENIR_FENETRE = 0.25  # secondes a tenir avant que la fenetre suive
PAS_FENETRE, PAS_HAUT = 0.09, 0.13     # trois doigts : distance pour changer de fenetre, puis pour haut / bas
PAS_VOLUME = 7        # degres de rotation pour un cran de volume
PAS_ZOOM = 1.10       # ecart des mains (x 1,10) pour un cran de zoom
GARDER = 0.12         # secondes : une main qui disparait un instant n'est pas perdue
STABLE = 0.006        # bouger moins que ca (part de l'image) = tremblement, a lisser
TOI = 0.45            # ressemblance (0 a 1) a partir de laquelle c'est bien ton visage
ABSENT = 30           # secondes sans visage avant que « tu reviens » rouvre Jarvis
PAGE_JARVIS = "http://localhost:8765"
ATTRAPE_VITE, ATTRAPE_DEUX = 0.45, 1.6   # duree max d'une fermeture ; delai max entre les deux


class Filtre:
    """Filtre « one euro » : enleve les tremblements a l'arret, reste vif quand la main bouge vite."""

    def __init__(self, mini=1.2, beta=9.0):
        self.mini, self.beta, self.x, self.dx, self.t = mini, beta, None, 0.0, 0.0

    @staticmethod
    def _a(coupe, dt):
        r = 2 * math.pi * coupe * dt
        return r / (r + 1)

    def __call__(self, x, t):
        if self.x is None:
            self.x, self.t = x, t
            return x
        dt = max(1e-3, t - self.t)
        self.t = t
        d = (x - self.x) / dt
        self.dx += self._a(1.0, dt) * (d - self.dx)
        self.x += self._a(self.mini + self.beta * abs(self.dx), dt) * (x - self.x)
        return self.x


class Suivi:
    """Entre MediaPipe et les gestes : retire les mains vues en double, garde une main qui clignote, et stabilise les
    points a l'arret. En mouvement les points passent tels quels : aucun retard sur la vraie main."""

    def __init__(self):
        self.t = 0.0
        self.liste = []       # une entree par main : points p, derniere fois vue t

    def __call__(self, mains, t, ratio=4 / 3, visages=()):
        ecart = lambda a, b: ecart_mains(a, b, ratio)
        centre = lambda p: (sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p))
        taille = lambda p: taille_main(p, ratio)
        uniques = []
        for p in mains:
            if all(ecart(p, q) > 0.45 * min(taille(p), taille(q)) for q in uniques):
                uniques.append(p)
        uniques = [p for p in uniques if not self._visage(p, t, ratio, visages)]
        libres, neuves = [m for m in self.liste if t - m["t"] <= GARDER], []
        paires = sorted(((ecart(p, m["p"]), i, j) for i, p in enumerate(uniques) for j, m in enumerate(libres)))
        pris, vus = {}, set()
        for e, i, j in paires:
            if i not in pris and j not in vus and e < 1.5 * taille(uniques[i]):
                pris[i] = j
                vus.add(j)
        for i, p in enumerate(uniques):
            if i in pris:
                avant = libres[pris[i]]["p"]
                (x, y), (x0, y0) = centre(p), centre(avant)
                bouge = 2.5 * math.hypot((x - x0) * ratio, y - y0)
                lisse = []
                for (a, b), (a0, b0) in zip(p, avant):
                    k = min(1.0, max(0.2, max(bouge, math.hypot((a - a0) * ratio, b - b0)) / STABLE))
                    lisse.append((a0 + (a - a0) * k, b0 + (b - b0) * k))
                p = lisse
            neuves.append({"p": p, "t": t, "dedans": libres[pris[i]].get("dedans") if i in pris else None})
        gardees = [m for j, m in enumerate(libres) if j not in vus]       # perdue depuis un instant : on la garde
        self.liste, self.t = (neuves + gardees)[:2], t
        return [m["p"] for m in self.liste]

    def _visage(self, p, t, ratio, visages):
        """Vrai si cette « main » est en fait un visage : elle apparait dedans, ou elle y reste sans jamais en sortir."""
        dedans = any(sum(x <= a <= x + l and y <= b <= y + h for a, b in p) >= 16 for x, y, l, h in visages)
        proche = min(self.liste, key=lambda m: ecart_mains(p, m["p"], ratio), default=None)
        if proche is None or ecart_mains(p, proche["p"], ratio) > taille_main(p, ratio):
            return dedans
        proche["dedans"] = (proche.get("dedans") or t) if dedans else None
        return dedans and proche["dedans"] is not None and t - proche["dedans"] > 1.5

    def vues(self):
        return [m["p"] for m in self.liste if m["t"] == self.t]


def creer_detecteur(precis, seuil=0.4):
    """MediaPipe pour deux mains : le detecteur rapide pour TROUVER les mains (il voit mieux les petites et celles au bord),
    et le modele precis pour placer les points. Retourne (traiter, fermer)."""
    import mediapipe as mp

    if precis:
        try:
            from mediapipe.framework import calculator_pb2
            from mediapipe.python.solution_base import SolutionBase

            plan = calculator_pb2.CalculatorGraphConfig()
            with open(os.path.join(os.path.dirname(mp.__file__), "modules", "hand_landmark", "hand_landmark_tracking_cpu.binarypb"), "rb") as f:
                plan.ParseFromString(f.read())
            for noeud in plan.node:
                if noeud.calculator == "PalmDetectionCpu":
                    noeud.input_side_packet[:] = ["MODEL_COMPLEXITY:trouver" if q.startswith("MODEL_COMPLEXITY") else q
                                                  for q in noeud.input_side_packet]
            plan.input_side_packet.append("trouver")
            d = SolutionBase(graph_config=plan, outputs=["multi_hand_landmarks"],
                             side_inputs={"model_complexity": 1, "trouver": 0, "num_hands": 2, "use_prev_landmarks": True},
                             calculator_params={"palmdetectioncpu__TensorsToDetectionsCalculator.min_score_thresh": seuil,
                                                "handlandmarkcpu__ThresholdingCalculator.threshold": 0.5})
            return (lambda image: d.process({"image": image}).multi_hand_landmarks or []), d.close
        except Exception as exc:
            print(f"Detecteur simple utilise ({exc})", flush=True)
    d = mp.solutions.hands.Hands(max_num_hands=2, model_complexity=0, min_detection_confidence=seuil, min_tracking_confidence=0.5)
    return (lambda image: d.process(image).multi_hand_landmarks or []), d.close


def ecart_mains(a, b, ratio=4 / 3):
    return sum(math.hypot((q[0] - r[0]) * ratio, q[1] - r[1]) for q, r in zip(a, b)) / len(a)


def taille_main(p, ratio=4 / 3):
    return max(0.03, math.hypot((p[0][0] - p[9][0]) * ratio, p[0][1] - p[9][1]))


class Detecteur:
    """Trouve les deux mains. S'il en manque une, un second detecteur la cherche en zoomant dans l'image, puis la suit."""

    def __init__(self, precis=1):
        from concurrent.futures import ThreadPoolExecutor

        self.precis = precis
        self.a, self.fermer_a = creer_detecteur(precis)
        self.b, self.fermer_b = creer_detecteur(precis)
        self.fil = ThreadPoolExecutor(1)
        self.n, self.tour, self.zone, self.suivie, self.derniere, self.nb = 0, 0, None, False, None, 0

    def _zoom(self, image, zone):
        x, y, c = zone
        h, l = image.shape[:2]
        return [[((x + q.x * c) / l, (y + q.y * c) / h) for q in m.landmark] for m in self.b(image[y:y + c, x:x + c].copy())]

    def _prochaine(self, h, l):
        """Ou zoomer : d'abord la ou la main a disparu, puis gauche, droite, centre."""
        c = round(h * 0.75)
        if self.derniere:
            (x, y), self.derniere = self.derniere, None
        else:
            x, y = ((0.28, 0.5), (0.72, 0.5), (0.5, 0.5))[self.tour % 3]
            self.tour += 1
        return min(l - c, max(0, round(x * l - c / 2))), min(h - c, max(0, round(y * h - c / 2))), c

    def __call__(self, image):
        h, l = image.shape[:2]
        self.n += 1
        travail = None
        if self.nb < 2 and (self.suivie or self.n % 3 == 0):      # une recherche toutes les 3 images suffit
            if not self.suivie:
                self.zone = self._prochaine(h, l)
            travail = self.fil.submit(self._zoom, image, self.zone)
        mains = [[(q.x, q.y) for q in m.landmark] for m in self.a(image)]
        self.nb = len(mains)
        if travail:
            zoom = travail.result()
            neuves = [p for p in zoom if all(ecart_mains(p, q, l / h) > 0.45 * min(taille_main(p, l / h), taille_main(q, l / h)) for q in mains)]
            if self.suivie and not zoom and self.vue:
                self.derniere = self.vue
            self.suivie = bool(neuves)
            if neuves:
                self.vue = neuves[0][9]
                mains = (mains + neuves)[:2]
        elif self.nb == 2:
            self.suivie = False
        return mains

    vue = None

    def close(self):
        self.fil.shutdown(wait=True)
        self.fermer_a()
        self.fermer_b()


class Visages:
    """Trouve les visages (pour ne pas les prendre pour des mains) et reconnait le tien. Travaille a part : la webcam ne ralentit pas.
    Tout reste dans ce dossier (visage.npy) ; aucune photo n'est gardee."""

    SOURCE = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
    MODELES = (("face_detection_yunet/face_detection_yunet_2023mar.onnx", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
               ("face_recognition_sface/face_recognition_sface_2021dec.onnx", "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"))

    def __init__(self, dossier):
        self.dossier, self.pret, self.fini = dossier, False, False
        self.boites, self.t_boites, self.t_present, self.toi, self.ressemble = [], -9.0, None, [], 0.0
        self.connu, self.lecon, self.message, self.t_message = None, None, "", -9.0
        self.image, self.t_image, self.retour = None, 0.0, False
        self.reveil = threading.Event()
        threading.Thread(target=self._travail, daemon=True).start()

    # --- utilise par la boucle
    def voir(self, image, t):
        """Donne une image (BGR) a regarder, si le travail precedent est fini."""
        if self.pret and self.image is None and t - self.t_image > 0.15:
            self.image, self.t_image = image.copy(), t
            self.reveil.set()

    def cadres(self, t):
        return self.boites if t - self.t_boites < 0.7 else []

    def est_toi(self, t):
        """Ton visage reconnu au moins 3 fois dans les 4 dernieres secondes."""
        return len([q for q in self.toi if q > t - 4]) >= 3

    def permis(self, t):
        return self.connu is None or self.est_toi(t)

    def reviens(self, t):
        """Vrai une seule fois : tu etais parti, et ton visage est de retour."""
        if self.connu is None or not self.retour or not self.est_toi(t):
            return False
        self.retour = False
        return True

    def apprendre(self):
        if self.pret:
            self.lecon = []

    def effacer(self):
        self.connu, self.lecon, self.toi = None, None, []
        try:
            os.remove(os.path.join(self.dossier, "visage.npy"))
        except OSError:
            pass
        self._dire("VISAGE EFFACE")

    def _dire(self, m):
        self.message, self.t_message = m, time.time()

    # --- le travail
    def _telecharger(self):
        import hashlib
        import urllib.request

        chemins = []
        for nom, empreinte in self.MODELES:
            chemin = os.path.join(self.dossier, os.path.basename(nom))
            if not os.path.exists(chemin):
                print("Telechargement : " + os.path.basename(nom), flush=True)
                with urllib.request.urlopen(self.SOURCE + nom, timeout=60) as r:
                    contenu = r.read()
                if hashlib.sha256(contenu).hexdigest() != empreinte:
                    raise ValueError("fichier abime")
                with open(chemin + ".tmp", "wb") as f:
                    f.write(contenu)
                os.replace(chemin + ".tmp", chemin)
            chemins.append(chemin)
        return chemins

    def _travail(self):
        try:
            import cv2
            import numpy as np

            trouver, reconnaitre = self._telecharger()
            self.trouveur = cv2.FaceDetectorYN.create(trouver, "", (320, 240), 0.8)
            self.lecteur = cv2.FaceRecognizerSF.create(reconnaitre, "")
            fichier = os.path.join(self.dossier, "visage.npy")
            if os.path.exists(fichier):
                self.connu = np.load(fichier, allow_pickle=False)
            self.pret = True
        except Exception as exc:
            print(f"Visages indisponibles ({exc})", flush=True)
            return
        while not self.fini:
            if not self.reveil.wait(1):
                continue
            self.reveil.clear()
            try:
                self._regarder(cv2, np, self.image, self.t_image)
            except Exception as exc:
                print(f"Visage : {exc}", flush=True)
            self.image = None

    def _regarder(self, cv2, np, image, t):
        h, l = image.shape[:2]
        petite = cv2.resize(image, (320, round(320 * h / l)), interpolation=cv2.INTER_AREA)
        self.trouveur.setInputSize((petite.shape[1], petite.shape[0]))
        _, f = self.trouveur.detect(petite)
        f = [] if f is None else sorted(f, key=lambda q: -q[2] * q[3])
        k = l / 320
        self.boites, self.t_boites = [(q[0] * k / l, q[1] * k / h, q[2] * k / l, q[3] * k / h) for q in f], t
        if not f:
            if self.t_present is not None and t - self.t_present > ABSENT:
                self.retour, self.toi = True, []
            self.t_present = t if self.t_present is None else self.t_present
            return
        self.t_present = t
        if self.connu is None and self.lecon is None:
            return
        grand = f[0].copy()
        if grand[2] * k < 60:                # trop loin pour etre sur
            return
        grand[:14] *= k
        e = self.lecteur.feature(self.lecteur.alignCrop(image, grand)).flatten()
        e = e / (np.linalg.norm(e) + 1e-9)
        if self.lecon is not None:
            self._lecon(np, e, len(f))
        elif self.connu is not None:
            self.ressemble = float(np.sort(self.connu @ e)[-5:].mean())
            if self.ressemble > TOI:
                self.toi = [*self.toi[-9:], t]

    def _lecon(self, np, e, combien):
        if combien > 1:
            return self._dire("UNE SEULE PERSONNE SVP")
        if self.lecon and float(np.mean(np.array(self.lecon) @ e)) < 0.3:      # quelqu'un d'autre s'est glisse
            return None
        self.lecon.append(e)
        n = len(self.lecon)
        self._dire(f"{('REGARDE LA CAMERA', 'TOURNE UN PEU LA TETE', 'APPROCHE / RECULE')[min(2, n * 3 // 40)]} {n * 100 // 40}%")
        if n >= 40:
            self.connu, self.lecon = np.array(self.lecon, dtype=np.float32), None
            np.save(os.path.join(self.dossier, "visage.npy"), self.connu)
            self._dire("VISAGE APPRIS !")
        return None


class Claquement:
    """Reconnait un « clac » : bruit soudain, aigu et court. Regle sur de vrais enregistrements de claps, clavier, souris et portes."""

    def __init__(self, freq):
        self.freq, self.fond, self.avant, self.reste = freq, 0.002, 0.0, None
        self.quand, self.liste = -9.0, []   # liste : derniers bruits (moment, force, ressemble a des mains)
        self.niveau, self.son, self.debut = 0.0, 0.0, None

    def bloc(self, x, t):
        """x : environ 10 ms de son (-1 a 1). Met a jour self.quand quand un clac est confirme."""
        import numpy as np

        aigu = float(np.sqrt(np.mean(np.diff(x) ** 2))) * self.freq / 44100
        total = float(np.sqrt(np.mean((x - x.mean()) ** 2))) + 1e-9
        self.niveau = max(total, self.niveau * 0.9)
        self.debut = t if self.debut is None else self.debut
        if total > 2e-6:
            self.son = t
        if self.reste is not None:
            r = self.reste
            r["n"] += 1
            if r["n"] <= 4 and aigu > r["pic"]:      # le bruit monte encore
                r.update(pic=aigu, ratio=aigu / total, k=r["n"])
            elif r["n"] == r["k"] + 1:
                r["suite"] = aigu / r["pic"]         # une souris s'arrete net, des mains resonnent un peu
            r["fort"] = max(r["fort"], total)
            if r["n"] >= 9:
                r["bas"] = min(r["bas"], aigu)
            if r["n"] >= 12:
                if r["bas"] < r["pic"] * 0.38:       # retombe : ce n'etait ni la voix ni de la musique
                    self.quand = r["t"]
                    mains = 0.17 < r["ratio"] < 0.8 and r["suite"] > 0.17
                    self.liste = [*self.liste[-7:], (r["t"], r["fort"], mains)]
                self.reste = None
        elif aigu > max(0.0035, self.fond * 5, self.avant * 2.2) and aigu / total > 0.12:
            self.reste = {"t": t, "pic": aigu, "ratio": aigu / total, "k": 0, "n": 0, "fort": total, "suite": 0.0, "bas": 9.0}
        else:
            self.fond += 0.03 * (aigu - self.fond)
        self.avant = aigu

    def muet(self, t):
        """Le micro ne donne que du vide : coupe dans Windows, ou bouton « muet »."""
        return self.debut is not None and t - max(self.debut, self.son) > 4


def deux_claps(liste, t, depuis, fort=MAINS_FORT):
    """Exactement deux claps semblables, bien espaces, avec du calme avant et apres (sinon : clavier, applaudissements)."""
    if len(liste) < 2:
        return False
    (t1, f1, *m1), (t2, f2, *m2) = liste[-2:]
    return (t1 > depuis and 0.58 < t - t2 < 1.3 and 0.16 < t2 - t1 < 1.0 and all(m1 + m2)
            and min(f1, f2) > fort and max(f1, f2) < 4 * min(f1, f2)
            and not any(t1 - 0.9 < q[0] < t1 and q[1] > 0.2 * min(f1, f2) for q in liste[:-2]))


def ecouter():
    """Ouvre le micro ; None s'il n'y en a pas (on garde alors « attraper deux fois »)."""
    try:
        import sounddevice as sd

        freq = int(sd.query_devices(kind="input")["default_samplerate"])
        clac = Claquement(freq)
        clac.flux = sd.InputStream(samplerate=freq, channels=1, blocksize=freq // 100, latency="low",
                                   callback=lambda x, n, h, e: clac.bloc(x[:, 0], time.time()))
        clac.flux.start()
        return clac
    except Exception as exc:
        print(f"Micro indisponible ({exc}).\nPour fermer ou rouvrir : ferme la main en poing deux fois, vite.", flush=True)
        return None


class Gestes:
    """Transforme les 21 points de la main (x, y de 0 a 1) en actions sur « pc »."""

    def __init__(self, pc, clac=None):
        self.pc, self.clac = pc, clac
        self.t_contact, self.n_contact, self.clac_vu, self.t_droit = -9.0, 0, -9.0, None
        self.majeur, self.majeur_contact = 0.0, 0.0   # distance poignet - bout du majeur
        self.ratio = 4 / 3   # largeur / hauteur de l'image
        self.gauche = self.droit = self.veille = False
        self.raz()
        self.tenu, self.t_tenu, self.fait = "", 0.0, False
        self.candidat, self.n = "", 0
        self.mode = ""
        self.dernier_clic = (-9.0, 0.0, 0.0)
        self.pos, self.t_pos, self.autre, self.n_autre = None, -9.0, None, 0   # la main qui commande ; l'autre main
        self.zoom, self.n_lache, self.libre, self.duo, self.t_duo = None, 0, -9.0, "", 0.0
        self.attente, self.fenetre, self.alt = None, False, False
        self.frappes, self.bruits, self.entendu, self.fort = [], [], -9.0, MAINS_FORT
        self.permis, self.refus = (lambda t: True), -9.0      # permis : le bon visage est-il la ?
        self.t_ouvert, self.arme, self.n_poing, self.t_attrape, self.repos = -9.0, False, 0, -9.0, -9.0

    def raz(self):
        self.fx, self.fy, self.defile_y, self.reste = Filtre(), Filtre(), None, 0.0
        self.visees = []
        self.trois, self.angle, self.tours, self.balai, self.t_balai = None, None, 0.0, [], -9.0
        self.trace, self.ancre, self.dx, self.dy = [], None, 0.0, 0.0   # trace : positions recentes ; ancre : ou on a clique

    def perdue(self, t=None):
        """Plus de main visible : ne jamais laisser un bouton enfonce."""
        if t is not None and self._claquer(None, t):   # main floue pendant le claquement
            return
        self.t_droit = None
        self.relacher()
        self.raz()
        self.tenu, self.candidat, self.mode = "", "", ""

    def basculer(self):
        self.perdue()
        self.veille = not self.veille
        self.pc.fermer_jarvis() if self.veille else self.pc.ouvrir_jarvis()

    def relacher(self):
        if self.gauche:
            self.pc.bouton(False)
        if self.fenetre:
            self.pc.lacher()
        self.gauche = self.droit = self.fenetre = False
        self.attente = None
        self._lacher_alt()

    def _lacher_alt(self):
        if self.alt:                 # ne jamais laisser la touche Alt enfoncee
            self.pc.touche_alt(False)
            self.alt = False

    # --- Deux mains -------------------------------------------------------------------------------------------
    def _mesure(self, p):
        d = lambda a, b: math.hypot((p[a][0] - p[b][0]) * self.ratio, p[a][1] - p[b][1])
        taille = max(1e-4, d(0, 9), d(5, 17) * 1.2)
        leves = sum(d(0, bout) > d(0, milieu) * 1.12 for bout, milieu in ((8, 6), (12, 10), (16, 14), (20, 18)))
        return taille, d(4, 8) / taille, leves

    def mains(self, liste, t):
        """Point d'entree : toutes les mains vues dans l'image. Une seule commande le curseur."""
        if liste and not self.veille and self.tape(t):
            self.autre, self.n_autre, self.duo, self.zoom = None, 0, "", None
            self.perdue()
            return "clavier"
        if not liste:
            self.autre, self.n_autre, self.duo = None, 0, ""
            self._fin_zoom(t)
            self.perdue(t)
            return ""
        if len(liste) > 1:
            if self.pos and t - self.t_pos < 0.8:      # toujours la meme main, meme si la webcam les inverse
                liste = sorted(liste, key=lambda p: math.hypot(p[9][0] - self.pos[0], p[9][1] - self.pos[1]))
            else:
                liste = sorted(liste, key=lambda p: -self._mesure(p)[0])
        p = liste[0]
        self.pos, self.t_pos, autre = p[9], t, None
        if len(liste) > 1:
            q = liste[1]
            (tp, pp, lp), (tq, pq, lq) = self._mesure(p), self._mesure(q)
            loin = math.hypot((p[9][0] - q[9][0]) * self.ratio, p[9][1] - q[9][1])
            # Une main posee, couchee ou vue en double ne compte pas.
            if loin > 1.3 * max(tp, tq) and tq > 0.45 * tp and q[0][1] - q[9][1] > 0.45 * tq:
                autre = q
        self.n_autre = min(9, self.n_autre + 1) if autre else max(0, self.n_autre - 3)
        self.autre = autre if self.n_autre >= 3 else None
        if self.autre:
            droite = p[0][1] - p[9][1] > 0.45 * tp
            duo = "poings" if lp == lq == 0 and droite else "ouvertes" if min(lp, lq) >= 4 and min(pp, pq) > 0.5 and droite else ""
            if duo != self.duo:
                self.duo, self.t_duo = duo, t
            if duo and t - self.t_duo >= 1.0 and t > self.repos and (duo == "ouvertes") == self.veille:
                self.repos, self.t_duo = t + 1.5, t + 9
                self.ouvrir(t) if self.veille else self.basculer()
                return "veille" if self.veille else ""
        else:
            self.duo = ""
        if not self.veille and (self.zoom or (self.autre and not self.gauche and not self.fenetre)):
            if r := self._zoomer(p, self.autre, t):
                return r
        return self.main(p, t)

    def _fin_zoom(self, t):
        if self.zoom:
            self.zoom, self.libre = None, t + 0.35     # les doigts se rouvrent : pas de clic par erreur
            self.raz()

    def _zoomer(self, p, q, t):
        if q is None:
            self.n_lache += 1
        else:
            (_, a, _), (_, b, _) = self._mesure(p), self._mesure(q)
            limite = PINCE_OFF + 0.06 if self.zoom else PINCE_ON + 0.05
            if max(a, b) < limite:
                self.n_lache = 0
                pt = lambda m: ((m[4][0] + m[8][0]) / 2 * self.ratio, (m[4][1] + m[8][1]) / 2)
                (x1, y1), (x2, y2) = pt(p), pt(q)
                ecart = max(0.02, math.hypot(x1 - x2, y1 - y2))
                if not self.zoom:
                    self.attente, self.ancre, self.zoom = None, None, ecart
                n = int(math.log(ecart / self.zoom) / math.log(PAS_ZOOM))
                if n:
                    n = max(-3, min(3, n))
                    self.pc.zoom(n)
                    self.zoom *= PAS_ZOOM ** n
                return "zoom"
            self.n_lache += 1
        if self.zoom and self.n_lache >= 3:
            self._fin_zoom(t)
        return "zoom" if self.zoom else ""

    def _pose(self, p):
        d = lambda a, b: math.hypot((p[a][0] - p[b][0]) * self.ratio, p[a][1] - p[b][1])
        taille = max(1e-4, d(0, 9), d(5, 17) * 1.2)
        leve = [d(0, bout) > d(0, milieu) * 1.12 for bout, milieu in ((8, 6), (12, 10), (16, 14), (20, 18))]
        pouce = d(4, 17) > d(3, 17) * 1.08 and d(4, 5) > taille * 0.45
        pi, pm = d(4, 8) / taille, d(4, 12) / taille
        self.majeur = d(0, 12) / taille
        self.ouverts, self.autres = sum(leve), leve[2] or leve[3]
        if (self.gauche or self.droit or self.fenetre or self.attente) and not any(leve):
            self.relacher()   # la main s'est refermee : ce n'est plus une pince
        # Pendant une pince, la main reste « ouverte » : les autres doigts sont leves.
        if self.gauche or self.droit or self.fenetre or self.attente:
            return "main", pi, pm
        if not any(leve):
            if pouce and p[4][1] < p[5][1] - taille * 0.35:
                return "pouce", pi, pm
            return "poing", pi, pm
        if leve == [False, False, False, True] and pouce:
            return "appel", pi, pm
        if leve == [True, False, False, True]:
            return "rock", pi, pm
        if leve == [True, True, True, False] and not pouce:
            return "trois", pi, pm
        if leve == [True, False, False, False] and pouce and pi > 0.7:
            return "son", pi, pm
        if leve[0] and leve[1] and not leve[2] and not leve[3]:
            return "defile", pi, pm
        return "main", pi, pm

    def ecoute(self, t):
        """En veille, avec un micro : taper deux fois des mains rouvre tout."""
        if not self.clac:
            return
        self._apprendre_clavier(t)
        if self.veille and deux_claps(self.clac.liste, t, self.repos, self.fort):
            self.repos = t + 1.0
            self.clac_vu = self.clac.quand
            if self.touche_pendant(t - 2.6, t):      # c'etait le clavier ou la souris
                return
            self.ouvrir(t)

    def ouvrir(self, t):
        """Rouvre Jarvis ; si un visage a ete appris, il faut que ce soit le bon."""
        if self.permis(t):
            self.basculer()
        else:
            self.refus = t

    # --- Clavier : Windows dit quand une vraie touche est enfoncee. Un bruit au meme moment n'est donc pas un clap.
    def frappe(self, t):
        self.frappes = [q for q in self.frappes if q > t - 5] + [t]

    def touche_pendant(self, t1, t2):
        return any(t1 <= q <= t2 for q in self.frappes)

    def tape(self, t):
        """En train d'ecrire : les mains au-dessus du clavier ne doivent rien faire."""
        return len([q for q in self.frappes if q > t - 1.2]) >= 2 and self.frappes[-1] > t - 0.8

    def _apprendre_clavier(self, t):
        """Retient la force du bruit de CE clavier : des mains doivent taper plus fort que lui."""
        for q in self.clac.liste:
            if q[0] > self.entendu and t - q[0] > 0.3:
                self.entendu = q[0]
                if self.touche_pendant(q[0] - 0.2, q[0] + 0.2):
                    self.bruits = [*self.bruits[-39:], q[1]]
                    if len(self.bruits) >= 8:
                        self.fort = max(MAINS_FORT, min(0.12, 1.5 * sorted(self.bruits)[len(self.bruits) // 2]))

    def _claquer(self, p, t, pm=9.0):
        """Pouce et majeur colles, puis separes au moment du « clac ». Il faut l'image ET le son."""
        if not self.clac or self.veille:
            return False
        # Le majeur qui tombe d'un coup dans la paume compte aussi, meme si le pouce le touche encore.
        tombe = p is not None and self.majeur < self.majeur_contact - 0.3 and t - self.t_contact < 0.5
        levee = p is not None and p[0][1] - p[9][1] > 0.5 * math.hypot((p[0][0] - p[9][0]) * self.ratio, p[0][1] - p[9][1])
        if pm < CONTACT and levee and not tombe:         # main levee, pas posee sur le clavier
            suite = t - self.t_contact < 0.3
            self.n_contact = self.n_contact + 1 if suite else 1
            self.majeur_contact = self.majeur
            self.t_contact = t
            return False
        son = self.clac.quand
        if ((pm < SEPARE and not tombe) or self.n_contact < 2 or son <= self.clac_vu or t - son > 0.7
                or not -0.3 < son - self.t_contact < 0.5 or t < self.repos):
            return False
        if self.touche_pendant(son - 1.0, t):            # une touche du clavier, pas un claquement
            self.clac_vu, self.n_contact = son, 0
            return False
        self.clac_vu, self.n_contact, self.repos = son, 0, t + 1.0
        self.basculer()
        return True

    def _attraper(self, pose, t):
        """Main ouverte qui se referme vite. Deux fois de suite : fermer. Une seule fois : simple pause."""
        if self.ouverts >= 3:
            self.t_ouvert, self.arme, self.n_poing = t, True, 0
        elif pose == "poing" and self.arme:
            self.n_poing += 1
            if self.n_poing >= 2:
                self.arme = False
                if t - self.t_ouvert <= ATTRAPE_VITE and t > self.repos:
                    if t - self.t_attrape <= ATTRAPE_DEUX:
                        self.ouvrir(t) if self.veille else self.basculer()
                        self.t_attrape, self.repos = -9.0, t + 1.5   # evite de fermer puis rouvrir d'un coup
                    else:
                        self.t_attrape = t

    # --- Viser juste : fermer les doigts fait toujours bouger un peu la main. Au moment du clic, le curseur
    # revient ou il etait juste avant et y reste, sauf si on bouge vraiment (glisser).
    def _ancrer(self, x, y, t, mx, my):
        avant = [q for q in self.visees if q[0] <= t - RECUL]
        ax, ay = avant[-1][1:] if avant else (x, y)
        tc, cx, cy = self.dernier_clic
        if t - tc < 0.7 and math.hypot(cx - ax, cy - ay) < 0.06:
            ax, ay = cx, cy                      # double-clic : exactement au meme endroit
        self.ancre = (ax, ay, mx, my)
        self.pc.bouger(ax, ay)

    def _lever_ancre(self):
        if self.ancre:                           # on repart de la ou est le curseur, sans saut
            ax, ay, mx, my = self.ancre
            x, y = self.trace[-1][1:] if self.trace else (mx, my)
            self.dx, self.dy, self.ancre = ax - x, ay - y, None

    def _viser(self, x, y, t):
        """x, y peuvent depasser 0-1 : c'est le curseur, pas la main, qui s'arrete au bord."""
        avant = self.trace[-1] if self.trace else None
        self.trace = [q for q in self.trace if q[0] > t - 0.4] + [(t, x, y)]
        if self.ancre:
            ax, ay, mx, my = self.ancre
            if math.hypot(x - mx, y - my) < GLISSER:
                return ax, ay
            self._lever_ancre()
        elif avant:
            # Main lente : le curseur avance moins vite qu'elle (viser un petit bouton). Main rapide : il la rattrape.
            mx, my = x - avant[1], y - avant[2]
            v = math.hypot(mx, my) / max(1e-3, t - avant[0])
            frein = 0.55 * (1 - min(1.0, max(0.0, (v - 0.06) / 0.35)))
            self.dx, self.dy = self.dx - mx * frein, self.dy - my * frein
            if v > 0.5:
                f = math.exp(-5 * math.hypot(mx, my))
                self.dx, self.dy = self.dx * f, self.dy * f
            self.dx, self.dy = max(-0.25, min(0.25, self.dx)), max(-0.25, min(0.25, self.dy))
        cx, cy = min(1, max(0, x + self.dx)), min(1, max(0, y + self.dy))
        self.visees = [q for q in self.visees if q[0] > t - 0.4] + [(t, cx, cy)]   # ou etait le curseur
        return cx, cy

    # --- Fenetres et musique
    def _trois_doigts(self, p, t):
        x, y = p[9]
        if self.trois is None:
            self.trois = [x, y, False]
            return "trois"
        x0, y0, fini = self.trois
        if fini:
            return "trois"
        if not self.alt and abs(y - y0) > PAS_HAUT and abs(y - y0) > 1.3 * abs(x - x0):
            self.trois[2] = True
            self.pc.vue_fenetres() if y < y0 else self.pc.bureau()
        elif abs(x - x0) > PAS_FENETRE:
            if not self.alt:
                self.alt = True
                self.pc.touche_alt(True)
            sens = 1 if x > x0 else -1
            self.pc.fenetre_suivante(sens)
            self.trois[0] += sens * PAS_FENETRE
        return "trois"

    def _musique(self, p, t):
        x = p[5][0]
        self.balai = [q for q in self.balai if q[0] > t - 0.3] + [(t, x)]
        bouge = x - self.balai[0][1]
        if abs(bouge) > 0.2 and t - self.t_balai > 0.9:
            self.t_balai, self.balai = t, [(t, x)]
            self.pc.chanson(1 if bouge > 0 else -1)
            return "son"
        a = math.degrees(math.atan2((p[8][0] - p[5][0]) * self.ratio, p[5][1] - p[8][1]))
        if self.angle is None or abs(bouge) > 0.06 or t - self.t_balai < 0.5:
            self.angle = a
            return "son"
        d = (a - self.angle) * 0.5
        self.angle += d
        self.tours += d if abs(d) < 40 else 0
        n = int(self.tours / PAS_VOLUME)
        if n:
            self.pc.volume(n)
            self.tours -= n * PAS_VOLUME
        return "son"

    def main(self, p, t):
        pose, pi, pm = self._pose(p)
        if self.clac:
            self._claquer(p, t, pm)
        else:                         # sans micro : fermer ET rouvrir avec le poing
            self._attraper(pose, t)
        if self.veille:
            return "veille"   # en veille, aucun geste n'agit sauf « attraper deux fois »
        # Le clic droit part un peu apres la pince, le temps de savoir si c'etait un claquement.
        if self.t_droit is not None:
            if t - self.t_droit < 0.25:
                return "clic droit"
            self.t_droit = None
            self.pc.clic_droit()
        # Une pose doit durer 3 images avant de compter (evite les faux gestes).
        if pose != self.mode:
            self.n = self.n + 1 if pose == self.candidat else 1
            self.candidat = pose
            if self.n < 3 and self.mode:
                return self.mode
            self.mode = pose
            self._lacher_alt()
            self.raz()
        if pose in TENUE:
            if self.tenu != pose:
                self.tenu, self.t_tenu, self.fait = pose, t, False
            elif not self.fait and t - self.t_tenu >= TENUE[pose]:
                self.fait = True
                {"pouce": self.pc.dictee, "appel": self.pc.clavier, "rock": self.pc.lecture}[pose]()
            return pose
        self.tenu = ""
        if pose == "poing":
            return pose
        if pose == "trois":
            return self._trois_doigts(p, t)
        if pose == "son":
            return self._musique(p, t)
        if pose == "defile":
            y = (p[5][1] + p[9][1]) / 2
            if self.defile_y is not None:
                self.reste += (self.defile_y - y) * VITESSE_DEFILE
                n = int(self.reste)
                if abs(n) >= 20:
                    self.pc.defiler(n)
                    self.reste -= n
            self.defile_y = y
            return pose
        # Curseur : milieu de la paume (4 points), qui ne bouge presque pas quand on pince et tremble moins qu'un seul.
        cx, cy = sum(p[i][0] for i in (5, 9, 13, 17)) / 4, sum(p[i][1] for i in (5, 9, 13, 17)) / 4
        x = self.fx((cx - MARGE) / (1 - 2 * MARGE), t)
        y = self.fy((cy - MARGE) / (1 - 2 * MARGE), t)
        mx, my = x, y
        x, y = self._viser(x, y, t)
        if not self.pc.bouger(x, y):
            self.ancre = None
            self.relacher()
            return "souris"
        if self.fenetre:
            if max(pi, pm) > PINCE_OFF + 0.05:
                self.pc.lacher()
                self.fenetre, self.libre = False, t + 0.3
                self._lever_ancre()
            return "fenetre"
        if self.attente:                         # clic pas encore envoye : est-ce plutot une fenetre, ou un zoom ?
            t0, delai = self.attente
            trois = pi < PINCE_TROIS and pm < PINCE_TROIS and not self.autre
            if trois and t - t0 >= TENIR_FENETRE:
                self._prendre()
            elif trois:
                pass                             # on attend : relache vite, c'est un clic ; tenu, c'est une fenetre
            elif pi > PINCE_OFF:
                self.attente = None
                self.pc.bouton(True)
                self.pc.bouton(False)
                self._fin_clic(t)
            elif t - t0 >= delai:
                self.attente, self.gauche = None, True
                self.pc.bouton(True)
        elif not self.gauche and not self.droit:
            # Un autre doigt doit rester leve : sinon c'est un poing qui se ferme, pas un clic.
            if not self.autres or t < self.libre:
                pass
            elif pi < PINCE_ON and pi <= pm:
                self._ancrer(x, y, t, mx, my)
                delai = 0.2 if self.autre else 0.1 if pm < PINCE_OFF else 0
                if delai:
                    self.attente = (t, delai)
                    return "clic"
                self.gauche = True
                self.pc.bouton(True)
            elif pm < PINCE_ON:
                self.droit = True
                self._ancrer(x, y, t, mx, my)
        elif self.gauche and pi > PINCE_OFF:
            self.relacher()
            self._fin_clic(t)
        elif self.droit and pi < PINCE_TROIS and pm < PINCE_TROIS and not self.autre:
            self.droit, self.attente = False, (t, 0.1)
        elif self.droit and pm > PINCE_OFF:
            self.droit, self.t_droit = False, t
            self._lever_ancre()
        return "fenetre" if self.fenetre else "clic" if self.gauche or self.attente else "clic droit" if self.droit else pose

    def _prendre(self):
        self.attente, self.droit = None, False
        self.fenetre = bool(self.pc.prendre())

    def _fin_clic(self, t):
        if self.ancre:
            self.dernier_clic = (t, *self.ancre[:2])
        self._lever_ancre()


class Lisse:
    """Entre deux images de la webcam (30 par seconde), le curseur glisse au lieu de sauter. La vraie souris garde la priorite."""

    def __init__(self, lire, ecrire, suivre=lambda x, y: None):
        self.lire, self.ecrire, self.suivre = lire, ecrire, suivre
        self.verrou = threading.RLock()
        self.actuel = self.cible = self.dernier = None
        self.pause, self.t = 0.0, 0.0
        self.passes = []             # derniers points envoyes : Windows peut avoir un petit retard

    def _poser(self, x, y):
        self.actuel = (x, y)
        px = (round(x), round(y))
        if px != self.dernier:
            self.ecrire(*px)
            self.dernier = px
            self.passes = [*self.passes[-4:], px]
            self.suivre(*px)

    def viser(self, x, y, t):
        with self.verrou:
            if t < self.pause:
                return False
            self.cible = (x, y)
            if self.actuel is None or t - self.t > 0.3:   # la main vient d'arriver
                self.dernier = self.lire()
                self.passes = [self.dernier]
                self._poser(x, y)
            self.t = t
            return True

    def pas(self, dt, t):
        with self.verrou:
            ici = self.lire()
            marge = 12 if t >= self.pause else 2
            if self.passes and all(max(abs(ici[0] - a), abs(ici[1] - b)) > marge for a, b in self.passes):
                self.pause, self.cible, self.actuel, self.dernier = t + 1.5, None, None, ici   # la vraie souris a bouge
                self.passes = [ici]
                return
            if self.cible and self.actuel:
                k = 1 - math.exp(-dt / 0.016)
                (ax, ay), (cx, cy) = self.actuel, self.cible
                self._poser(cx, cy) if abs(cx - ax) + abs(cy - ay) < 0.8 else self._poser(ax + (cx - ax) * k, ay + (cy - ay) * k)

    def arriver(self):
        """Avant un clic : le curseur doit etre exactement au bon endroit."""
        with self.verrou:
            if self.cible:
                self._poser(*self.cible)


class Windows:
    """Souris et touches de Windows."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.u, self.POINT, self.byref = ctypes.windll.user32, wintypes.POINT, ctypes.byref
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            self.u.SetProcessDPIAware()
        self.u.mouse_event.argtypes = [wintypes.DWORD, wintypes.LONG, wintypes.LONG, wintypes.DWORD, ctypes.c_size_t]
        self.u.mouse_event.restype = None
        self.u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
        self.u.keybd_event.restype = None
        self.l, self.h = self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)
        H, I, U, B = wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.BOOL
        for nom, args, retour in (("WindowFromPoint", [wintypes.POINT], H), ("GetAncestor", [H, U], H), ("IsZoomed", [H], B), ("ShowWindow", [H, I], B),
                                  ("GetWindowRect", [H, ctypes.POINTER(wintypes.RECT)], B), ("SetForegroundWindow", [H], B),
                                  ("SetWindowPos", [H, H, I, I, I, I, U], B), ("GetClassNameW", [H, wintypes.LPWSTR, I], I)):
            f = getattr(self.u, nom)
            f.argtypes, f.restype = args, retour
        self.RECT, self.tient = wintypes.RECT, None
        self.injecte, self.alt, self.basses = -9.0, False, set()
        self.lisse = Lisse(self.position, self._ecrire, self._trainer)
        threading.Thread(target=self._glisser, daemon=True).start()

    def _glisser(self):
        avant = time.time()
        while True:
            time.sleep(0.007)
            t = time.time()
            try:
                self.lisse.pas(min(0.05, t - avant), t)
            except Exception as exc:
                print(f"Curseur : {exc}", flush=True)
                time.sleep(1)
            avant = t

    def _ecrire(self, x, y):
        self.u.mouse_event(0x8001, round(x * 65535 / max(1, self.l - 1)), round(y * 65535 / max(1, self.h - 1)), 0, 0)

    def position(self):
        pt = self.POINT()
        self.u.GetCursorPos(self.byref(pt))
        return pt.x, pt.y

    def bouger(self, x, y):
        """False si la vraie souris vient de bouger : elle garde la priorite 1,5 s."""
        return self.lisse.viser(x * (self.l - 1), y * (self.h - 1), time.time())

    def bouton(self, bas):
        self.lisse.arriver()
        self.u.mouse_event(0x0002 if bas else 0x0004, 0, 0, 0, 0)

    # --- fenetres
    def prendre(self):
        """Attrape la fenetre sous le curseur (jamais le bureau ni la barre des taches)."""
        import ctypes

        self.lisse.arriver()
        x, y = self.position()
        f = self.u.GetAncestor(self.u.WindowFromPoint(self.POINT(x, y)), 2)
        classe = ctypes.create_unicode_buffer(100)
        if not f or not self.u.GetClassNameW(f, classe, 100) or classe.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False
        r = self.RECT()
        self.u.GetWindowRect(f, self.byref(r))
        part = (x - r.left) / max(1, r.right - r.left)
        if self.u.IsZoomed(f):                   # plein ecran : elle reprend sa taille, sous la main
            self.u.ShowWindow(f, 9)
            self.u.GetWindowRect(f, self.byref(r))
            self.tient = (f, round((r.right - r.left) * part), 15)
        else:
            self.tient = (f, x - r.left, y - r.top)
        self.u.SetForegroundWindow(f)
        self._trainer(x, y)
        return True

    def _trainer(self, x, y):
        if tient := self.tient:
            f, ox, oy = tient
            self.u.SetWindowPos(f, None, x - ox, y - oy, 0, 0, 0x0001 | 0x0004 | 0x0010 | 0x4000)

    def lacher(self):
        if not self.tient:
            return
        self.lisse.arriver()
        (f, _, _), self.tient = self.tient, None
        x, y = self.position()
        if y <= self.h * 0.01:
            self.u.ShowWindow(f, 3)              # en haut : plein ecran
        elif x <= self.l * 0.01 or x >= self.l * 0.99:
            z = self.RECT()
            self.u.SystemParametersInfoW(0x0030, 0, self.byref(z), 0)   # l'ecran sans la barre des taches
            moitie = (z.right - z.left) // 2
            self.u.SetWindowPos(f, None, z.left if x < self.l / 2 else z.left + moitie, z.top, moitie, z.bottom - z.top, 0x0004 | 0x0010)

    def vraie_touche(self, souris=False):
        """Une vraie touche vient-elle d'etre enfoncee ? (seulement oui ou non : laquelle n'est ni gardee ni regardee)"""
        neuves, basses = False, set()
        for c in range(1, 255):
            if c in (1, 2, 4, 5, 6) and not souris:
                continue
            e = self.u.GetAsyncKeyState(c)
            if e & 0x8000:
                basses.add(c)
            if e & 1 or (e & 0x8000 and c not in self.basses):
                neuves = True
        self.basses = basses
        return neuves and not self.alt and time.time() - self.injecte > 0.25      # pas celles de Jarvis lui-meme

    def touche_alt(self, bas):
        self.injecte, self.alt = time.time(), bas
        self.u.keybd_event(0x12, 0, 0 if bas else 2, 0)

    def fenetre_suivante(self, sens):
        self.touches(0x09) if sens > 0 else self.touches(0x10, 0x09)   # Alt est deja enfoncee

    def vue_fenetres(self):
        self.touches(0x5B, 0x09)          # Win + Tab

    def bureau(self):
        self.touches(0x5B, 0x44)          # Win + D

    def zoom(self, n):
        self.injecte = time.time()
        self.u.keybd_event(0x11, 0, 0, 0)
        self.defiler(120 * n)
        self.u.keybd_event(0x11, 0, 2, 0)

    # --- musique
    def _media(self, code, n=1):
        self.injecte = time.time()
        for _ in range(n):
            self.u.keybd_event(code, 0, 1, 0)
            self.u.keybd_event(code, 0, 3, 0)

    def volume(self, n):
        self._media(0xAF if n > 0 else 0xAE, min(5, abs(n)))

    def chanson(self, sens):
        self._media(0xB0 if sens > 0 else 0xB1)

    def lecture(self):
        self._media(0xB3)

    def clic_droit(self):
        self.u.mouse_event(0x0008, 0, 0, 0, 0)
        self.u.mouse_event(0x0010, 0, 0, 0, 0)

    def defiler(self, n):
        self.u.mouse_event(0x0800, 0, 0, n & 0xFFFFFFFF, 0)

    def touches(self, *codes):
        self.injecte = time.time()
        for c in codes:
            self.u.keybd_event(c, 0, 0, 0)
        for c in reversed(codes):
            self.u.keybd_event(c, 0, 2, 0)

    def dictee(self):
        self.touches(0x5B, 0x48)          # Win + H

    def clavier(self):
        self.touches(0x5B, 0x11, 0x4F)    # Win + Ctrl + O

    def fermer_jarvis(self):
        for fen in self.fenetres_jarvis():
            self.u.PostMessageW(fen, 0x0010, 0, 0)   # WM_CLOSE

    def ouvrir_jarvis(self):
        import ctypes

        if not self.fenetres_jarvis():
            ctypes.windll.shell32.ShellExecuteW(None, "open", "msedge", "--app=" + PAGE_JARVIS, None, 1)

    def fenetres_jarvis(self):
        """Fenetres Jarvis ouvertes. Titre exact seulement : jamais un navigateur avec d'autres onglets."""
        import ctypes
        from ctypes import wintypes

        self.u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

        trouvees = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def voir(fen, _):
            titre, classe = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(100)
            self.u.GetWindowTextW(wintypes.HWND(fen), titre, 200)
            self.u.GetClassNameW(wintypes.HWND(fen), classe, 100)
            if titre.value.strip() == "Jarvis" and classe.value.startswith("Chrome_WidgetWin"):
                trouvees.append(fen)
            return True

        self.u.EnumWindows(voir, 0)
        return trouvees


NOMS = {"main": "CURSEUR", "clic": "CLIC", "clic droit": "CLIC DROIT", "defile": "DEFILER", "poing": "PAUSE",
        "pouce": "DICTEE (tenir)", "appel": "CLAVIER (tenir)", "veille": "VEILLE", "veille2": "VEILLE: 2 CLAPS", "souris": "SOURIS PRIORITAIRE", "fenetre": "FENETRE", "trois": "CHANGER DE FENETRE", "son": "MUSIQUE", "rock": "LECTURE / PAUSE", "zoom": "ZOOM", "clavier": "TU ECRIS : PAUSE", "": "MONTRE TA MAIN"}


def seul():
    """Un seul Jarvis Gestes a la fois. Retourne le verrou, ou None s'il tourne deja."""
    if sys.platform != "win32":
        return True
    import ctypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    for _ in range(10):   # apres une mise a jour, l'ancien met un instant a partir
        verrou = k.CreateMutexW(None, False, "JarvisGestes")
        if ctypes.get_last_error() != 183:
            return verrou
        k.CloseHandle(ctypes.c_void_p(verrou))
        time.sleep(0.5)
    return None


def ouvrir_camera(cv2, essais=12):
    """Au demarrage de Windows, la webcam peut prendre un moment : on reessaie pendant une minute."""
    for n in range(essais):
        for i in range(3):
            cam = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if cam.isOpened() and cam.read()[0]:
                return cam
            cam.release()
        if n < essais - 1:
            print("Webcam pas prete, je reessaie...", flush=True)
            time.sleep(5)
    return None


class Images:
    """Lit la webcam a part et garde seulement la derniere image : pas de retard qui s'accumule."""

    def __init__(self, cam):
        self.cam, self.image, self.n, self.vu, self.fini = cam, None, 0, 0, False
        self.nouvelle = threading.Condition()
        self.fil = threading.Thread(target=self._lire, daemon=True)
        self.fil.start()

    def _lire(self):
        while not self.fini:
            ok, image = self.cam.read()
            if not ok:
                time.sleep(0.02)
                continue
            with self.nouvelle:
                self.image, self.n = image, self.n + 1
                self.nouvelle.notify()

    def read(self):
        with self.nouvelle:
            self.nouvelle.wait_for(lambda: self.n != self.vu, timeout=0.5)
            if self.n == self.vu:
                return False, None
            self.vu = self.n
            return True, self.image

    def release(self):
        self.fini = True
        self.fil.join(1)
        self.cam.release()


def lancer():
    import cv2
    import mediapipe as mp

    cam = ouvrir_camera(cv2)
    if cam is None:
        sys.exit("Webcam introuvable. Ferme les autres applis qui l'utilisent (Zoom, Teams, Discord...) et recommence.")
    cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))   # 30 images/s sur la plupart des webcams
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cam.set(cv2.CAP_PROP_FPS, 30)
    cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    cam = Images(cam)
    windows = Windows()
    gestes, titre, rates, numero, veille = Gestes(windows, ecouter()), "Jarvis Gestes (Q = quitter)", 0, 0, False
    visages = Visages(os.path.dirname(os.path.abspath(__file__)))
    gestes.permis = visages.permis
    cv2.namedWindow(titre, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(titre, 320, 240)
    cv2.setWindowProperty(titre, cv2.WND_PROP_TOPMOST, 1)
    print("Pret ! Montre ta main a la webcam.", flush=True)
    fichier, relance = os.path.abspath(__file__), False
    date, prochain, detecteur = os.path.getmtime(fichier), time.time() + 3, None
    try:
        # Modele precis (1) ; si le PC ne suit pas, on passe au modele rapide (0).
        suivi, precis, detecteur, durees, passages = Suivi(), 1, Detecteur(1), [], []
        while True:
            ok, image = cam.read()
            if not ok:
                rates += 1
                gestes.perdue()
                if rates > 20:
                    sys.exit("La webcam ne repond plus.")
                time.sleep(0.05)
                continue
            rates, numero = 0, numero + 1
            if time.time() > prochain:   # mis a jour par Jarvis : on se relance avec la nouvelle version
                prochain = time.time() + 3
                try:
                    relance = os.path.getmtime(fichier) != date
                except OSError:
                    pass
                if relance:
                    break
            if windows.vraie_touche(gestes.veille):
                gestes.frappe(time.time())
            gestes.ecoute(time.time())
            if not gestes.veille:
                visages.retour = False           # il faut partir APRES avoir ferme Jarvis
            elif visages.reviens(time.time()):
                gestes.basculer()
            if gestes.veille and numero % 2:
                continue   # en veille : une image sur deux, moins de processeur
            image = cv2.flip(image, 1)   # comme un miroir
            h, l = image.shape[:2]
            visages.voir(image, time.time())
            debut = time.perf_counter()
            trouvees = detecteur(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            fin = time.perf_counter()
            passages = [q for q in passages if q > fin - 1] + [fin]
            if precis and trouvees:
                durees = [*durees[-44:], fin - debut]
                if len(durees) == 45 and sorted(durees)[22] > 0.030:
                    precis = 0
                    detecteur.close()
                    detecteur = Detecteur(0)
            gestes.ratio = l / h
            vues = suivi(trouvees, time.time(), l / h, visages.cadres(time.time()))
            etat = gestes.mains(vues, time.time())
            for p in suivi.vues():       # seulement les mains vraiment vues dans cette image
                px = [(round(x * l * 16), round(y * h * 16)) for x, y in p]      # 1/16 de pixel
                for a, b in mp.solutions.hands.HAND_CONNECTIONS:
                    cv2.line(image, px[a], px[b], (255, 255, 255), 2, cv2.LINE_AA, 4)
                for q in px:
                    cv2.circle(image, q, 4 * 16, (60, 60, 255), -1, cv2.LINE_AA, 4)
            cv2.rectangle(image, (int(l * MARGE), int(h * MARGE)), (int(l * (1 - MARGE)), int(h * (1 - MARGE))), (255, 216, 63), 1)
            cv2.rectangle(image, (0, 0), (l, 44), (15, 7, 3), -1)
            if etat and time.time() - gestes.t_attrape < ATTRAPE_DEUX:
                etat = "ENCORE = OUVRIR" if gestes.veille else "ENCORE = FERMER"
            elif gestes.veille:
                etat = "veille2" if gestes.clac else "veille"
            if gestes.veille != veille:   # en veille, la petite fenetre ne reste plus par-dessus les autres
                veille = gestes.veille
                cv2.setWindowProperty(titre, cv2.WND_PROP_TOPMOST, 0 if veille else 1)
            cv2.putText(image, NOMS.get(etat, etat), (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 216, 63), 2)
            if gestes.clac and time.time() - gestes.clac.quand < 0.6:
                cv2.putText(image, "CLAC", (l - 110, 32), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            cv2.putText(image, f"MAINS : {len(suivi.vues())}   {len(passages)} images/s{'' if precis else ' (rapide)'}   v{VERSION[8:]}", (12, 64), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (120, 255, 120), 2)
            if gestes.clac:              # barre du micro : elle doit bouger quand on tape des mains
                muet = gestes.clac.muet(time.time())
                cv2.rectangle(image, (l - 22, h - 12 - int(min(1, gestes.clac.niveau * 4) ** 0.5 * (h - 80))), (l - 10, h - 12), (120, 255, 120), -1)
                if muet:
                    cv2.putText(image, "MICRO MUET", (12, h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (60, 60, 255), 2)
            maintenant = time.time()
            for a, b, c, d in visages.cadres(maintenant):
                cv2.rectangle(image, (int(a * l), int(b * h)), (int((a + c) * l), int((b + d) * h)), (120, 255, 120) if visages.est_toi(maintenant) else (200, 200, 200), 2)
            if maintenant - gestes.refus < 2.5:
                bas = "VISAGE PAS RECONNU"
            elif maintenant - visages.t_message < 2.5:
                bas = visages.message
            elif visages.pret and visages.connu is None:
                bas = "F = APPRENDRE TON VISAGE"
            else:
                bas = "C'EST TOI" if visages.connu is not None and visages.est_toi(maintenant) else ""
            if bas:
                cv2.putText(image, bas, (12, h - 44), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (120, 255, 120), 2)
            cv2.imshow(titre, image)
            touche = cv2.waitKey(1) & 0xFF
            if touche in (ord("f"), ord("F")):
                visages.apprendre()
            elif touche in (ord("e"), ord("E")):
                visages.effacer()
            if touche in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(titre, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        gestes.perdue()
        if gestes.clac:
            gestes.clac.flux.close()
        cam.release()
        if detecteur:
            detecteur.close()
        cv2.destroyAllWindows()


    if relance:
        subprocess.Popen([sys.executable, fichier], cwd=os.path.dirname(fichier))


if __name__ == "__main__":
    if sys.stdout is None:   # lance sans fenetre noire (demarrage de Windows) : messages dans un fichier
        sys.stdout = sys.stderr = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gestes.log"), "w", encoding="utf-8")
    verrou = seul()
    if verrou:
        lancer()
    else:
        print("Jarvis Gestes est deja ouvert.")
