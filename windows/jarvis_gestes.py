"""Jarvis Gestes : controler Windows avec la main devant la webcam (sans souris ni clavier).

Tout se passe sur l'ordinateur : aucune image ni aucun son n'est enregistre ou envoye.

  Main ouverte, bouger        -> deplacer le curseur
  Pouce + index               -> clic (garder pince = glisser ; deux fois = double-clic)
  Pouce + majeur              -> clic droit
  Index + majeur leves (V)    -> defiler (monter / descendre la main)
  Poing ferme                 -> pause (pour replacer la main)
  Pouce leve 1 s              -> dictee vocale Windows (Win+H)
  Pouce + petit doigt 1 s     -> clavier a l'ecran
  Claquer des doigts          -> fermer Jarvis et mettre les gestes en veille
  Taper 2 fois des mains      -> tout rouvrir (au son, la main n'a pas besoin d'etre visible)
  (sans micro : main ouverte -> poing, vite, deux fois de suite)
La vraie souris reste toujours prioritaire. Touche Q ou X de la fenetre : quitter.
"""
import math
import os
import subprocess
import sys
import threading
import time

VERSION = "2026.12.26.3"

MARGE = 0.22          # bord de l'image qu'on n'a pas besoin d'atteindre pour aller au bord de l'ecran
PINCE_ON, PINCE_OFF = 0.28, 0.42   # distance pouce-doigt / taille de la main
TENUE = {"pouce": 1.0, "appel": 1.0}   # secondes a tenir
VITESSE_DEFILE = 2600
RECUL, GLISSER = 0.12, 0.035   # clic : position d'il y a 0,12 s ; mouvement minimal pour glisser
CONTACT, SEPARE = 0.36, 0.42   # claquement : pouce et majeur colles, puis separes
MAINS_FORT = 0.02     # force minimale d'un claquement de mains (baisser s'il n'est pas entendu)
PAGE_JARVIS = "http://localhost:8765"
ATTRAPE_VITE, ATTRAPE_DEUX = 0.45, 1.6   # duree max d'une fermeture ; delai max entre les deux


class Filtre:
    """Filtre « one euro » : enleve les tremblements a l'arret, reste vif quand la main bouge vite."""

    def __init__(self, mini=1.0, beta=6.0):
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


class Claquement:
    """Reconnait un « clac » : bruit soudain, aigu et tres court. La voix, plus longue et plus grave, est ignoree."""

    def __init__(self, freq):
        self.freq, self.fond, self.avant, self.reste = freq, 0.002, 0.0, None
        self.quand, self.liste = -9.0, []   # liste : derniers bruits (moment, force)

    def bloc(self, x, t):
        """x : environ 10 ms de son (-1 a 1). Met a jour self.quand quand un clac est confirme."""
        import numpy as np

        aigu = float(np.sqrt(np.mean(np.diff(x) ** 2))) * self.freq / 44100
        total = float(np.sqrt(np.mean((x - x.mean()) ** 2))) + 1e-9
        if self.reste is not None:      # on verifie que le bruit retombe vite
            debut, pic, n, fort = self.reste
            pic, n, fort = max(pic, aigu), n + 1, max(fort, total)
            self.reste = (debut, pic, n, fort)
            if n >= 8:
                if aigu < pic * 0.3:
                    self.quand = debut
                    self.liste = [*self.liste[-7:], (debut, fort)]
                self.reste = None
        elif aigu > max(0.006, self.fond * 7, self.avant * 3) and aigu / total > 0.13:
            self.reste = (t, aigu, 0, total)
        else:
            self.fond += 0.03 * (aigu - self.fond)
        self.avant = aigu


def deux_claps(liste, t, depuis):
    """Exactement deux bruits forts et semblables, bien espaces, avec du calme avant et apres (sinon : clavier, applaudissements)."""
    if len(liste) < 2:
        return False
    (t1, f1), (t2, f2) = liste[-2:]
    return (t1 > depuis and 0.5 < t - t2 < 1.2 and 0.18 < t2 - t1 < 0.9
            and min(f1, f2) > MAINS_FORT and max(f1, f2) < 3 * min(f1, f2)
            and not any(t1 - 0.9 < q < t1 for q, _ in liste[:-2]))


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
        self.t_ouvert, self.arme, self.n_poing, self.t_attrape, self.repos = -9.0, False, 0, -9.0, -9.0

    def raz(self):
        self.fx, self.fy, self.defile_y, self.reste = Filtre(), Filtre(), None, 0.0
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
        self.gauche = self.droit = False

    def _pose(self, p):
        d = lambda a, b: math.hypot((p[a][0] - p[b][0]) * self.ratio, p[a][1] - p[b][1])
        taille = max(1e-4, d(0, 9), d(5, 17) * 1.2)
        leve = [d(0, bout) > d(0, milieu) * 1.12 for bout, milieu in ((8, 6), (12, 10), (16, 14), (20, 18))]
        pouce = d(4, 17) > d(3, 17) * 1.08 and d(4, 5) > taille * 0.45
        pi, pm = d(4, 8) / taille, d(4, 12) / taille
        self.majeur = d(0, 12) / taille
        self.ouverts, self.autres = sum(leve), leve[2] or leve[3]
        if (self.gauche or self.droit) and not any(leve):
            self.relacher()   # la main s'est refermee : ce n'est plus une pince
        # Pendant une pince, la main reste « ouverte » : les autres doigts sont leves.
        if self.gauche or self.droit:
            return "main", pi, pm
        if not any(leve):
            if pouce and p[4][1] < p[5][1] - taille * 0.35:
                return "pouce", pi, pm
            return "poing", pi, pm
        if leve == [False, False, False, True] and pouce:
            return "appel", pi, pm
        if leve[0] and leve[1] and not leve[2] and not leve[3]:
            return "defile", pi, pm
        return "main", pi, pm

    def ecoute(self, t):
        """En veille, avec un micro : taper deux fois des mains rouvre tout."""
        if self.veille and self.clac and deux_claps(self.clac.liste, t, self.repos):
            self.repos = t + 1.0
            self.clac_vu = self.clac.quand
            self.basculer()

    def _claquer(self, p, t, pm=9.0):
        """Pouce et majeur colles, puis separes au moment du « clac ». Il faut l'image ET le son."""
        if not self.clac or self.veille:
            return False
        # Le majeur qui tombe d'un coup dans la paume compte aussi, meme si le pouce le touche encore.
        tombe = p is not None and self.majeur < self.majeur_contact - 0.3 and t - self.t_contact < 0.5
        if p is not None and pm < CONTACT and p[0][1] > p[9][1] and not tombe:   # main levee
            suite = t - self.t_contact < 0.3
            self.n_contact = self.n_contact + 1 if suite else 1
            self.majeur_contact = self.majeur
            self.t_contact = t
            return False
        son = self.clac.quand
        if ((pm < SEPARE and not tombe) or self.n_contact < 2 or son <= self.clac_vu or t - son > 0.7
                or not -0.3 < son - self.t_contact < 0.5 or t < self.repos):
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
                        self.basculer()
                        self.t_attrape, self.repos = -9.0, t + 1.5   # evite de fermer puis rouvrir d'un coup
                    else:
                        self.t_attrape = t

    # --- Viser juste : fermer les doigts fait toujours bouger un peu la main. Au moment du clic, le curseur
    # revient ou il etait juste avant et y reste, sauf si on bouge vraiment (glisser).
    def _ancrer(self, x, y, t):
        avant = [q for q in self.trace if q[0] <= t - RECUL]
        ax, ay = avant[-1][1:] if avant else (x, y)
        tc, cx, cy = self.dernier_clic
        if t - tc < 0.7 and math.hypot(cx - ax, cy - ay) < 0.06:
            ax, ay = cx, cy                      # double-clic : exactement au meme endroit
        self.ancre = (ax, ay, x, y)
        self.pc.bouger(ax, ay)

    def _lever_ancre(self):
        if self.ancre:                           # on repart de la ou est le curseur, sans saut
            ax, ay, mx, my = self.ancre
            x, y = self.trace[-1][1:] if self.trace else (mx, my)
            self.dx, self.dy, self.ancre = ax - x, ay - y, None

    def _viser(self, x, y, t):
        self.trace = [q for q in self.trace if q[0] > t - 0.4] + [(t, x, y)]
        if self.ancre:
            ax, ay, mx, my = self.ancre
            if math.hypot(x - mx, y - my) < GLISSER:
                return ax, ay
            self._lever_ancre()
        self.dx, self.dy = self.dx * 0.93, self.dy * 0.93     # l'ecart se rattrape en douceur
        return min(1, max(0, x + self.dx)), min(1, max(0, y + self.dy))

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
            self.raz()
        if pose in TENUE:
            if self.tenu != pose:
                self.tenu, self.t_tenu, self.fait = pose, t, False
            elif not self.fait and t - self.t_tenu >= TENUE[pose]:
                self.fait = True
                {"pouce": self.pc.dictee, "appel": self.pc.clavier}[pose]()
            return pose
        self.tenu = ""
        if pose == "poing":
            return pose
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
        # Curseur : base de l'index, qui ne bouge presque pas quand on pince.
        x = self.fx((p[5][0] - MARGE) / (1 - 2 * MARGE), t)
        y = self.fy((p[5][1] - MARGE) / (1 - 2 * MARGE), t)
        x, y = self._viser(min(1, max(0, x)), min(1, max(0, y)), t)
        if not self.pc.bouger(x, y):
            self.ancre = None
            self.relacher()
            return "souris"
        if not self.gauche and not self.droit:
            # Un autre doigt doit rester leve : sinon c'est un poing qui se ferme, pas un clic.
            if not self.autres:
                pass
            elif pi < PINCE_ON and pi <= pm:
                self.gauche = True
                self._ancrer(x, y, t)
                self.pc.bouton(True)
            elif pm < PINCE_ON:
                self.droit = True
                self._ancrer(x, y, t)
        elif self.gauche and pi > PINCE_OFF:
            self.relacher()
            if self.ancre:
                self.dernier_clic = (t, *self.ancre[:2])
            self._lever_ancre()
        elif self.droit and pm > PINCE_OFF:
            self.droit, self.t_droit = False, t
            self._lever_ancre()
        return "clic" if self.gauche else "clic droit" if self.droit else pose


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
        self.dernier, self.pause = None, 0.0

    def position(self):
        pt = self.POINT()
        self.u.GetCursorPos(self.byref(pt))
        return pt.x, pt.y

    def bouger(self, x, y):
        """False si la vraie souris vient de bouger : elle garde la priorite 1,5 s."""
        px, py = self.position()
        if self.dernier and max(abs(px - self.dernier[0]), abs(py - self.dernier[1])) > 12:
            self.pause = time.time() + 1.5
        if time.time() < self.pause:
            self.dernier = (px, py)
            return False
        self.u.mouse_event(0x8001, round(x * 65535), round(y * 65535), 0, 0)
        self.dernier = (round(x * (self.l - 1)), round(y * (self.h - 1)))
        return True

    def bouton(self, bas):
        self.u.mouse_event(0x0002 if bas else 0x0004, 0, 0, 0, 0)

    def clic_droit(self):
        self.u.mouse_event(0x0008, 0, 0, 0, 0)
        self.u.mouse_event(0x0010, 0, 0, 0, 0)

    def defiler(self, n):
        self.u.mouse_event(0x0800, 0, 0, n & 0xFFFFFFFF, 0)

    def touches(self, *codes):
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
        "pouce": "DICTEE (tenir)", "appel": "CLAVIER (tenir)", "veille": "VEILLE", "veille2": "VEILLE: 2 CLAPS", "souris": "SOURIS PRIORITAIRE", "": "MONTRE TA MAIN"}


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
    gestes, titre, rates, numero, veille = Gestes(Windows(), ecouter()), "Jarvis Gestes (Q = quitter)", 0, 0, False
    cv2.namedWindow(titre, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(titre, 320, 240)
    cv2.setWindowProperty(titre, cv2.WND_PROP_TOPMOST, 1)
    print("Pret ! Montre ta main a la webcam.", flush=True)
    dessin = mp.solutions.drawing_utils
    fichier, relance = os.path.abspath(__file__), False
    date, prochain = os.path.getmtime(fichier), time.time() + 3
    try:
        with mp.solutions.hands.Hands(max_num_hands=1, model_complexity=0, min_detection_confidence=0.7,
                                      min_tracking_confidence=0.6) as detecteur:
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
                gestes.ecoute(time.time())
                if gestes.veille and numero % 2:
                    continue   # en veille : une image sur deux, moins de processeur
                image = cv2.flip(image, 1)   # comme un miroir
                h, l = image.shape[:2]
                r = detecteur.process(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
                etat = ""
                if r.multi_hand_landmarks:
                    m = r.multi_hand_landmarks[0]
                    gestes.ratio = l / h
                    pts = [(q.x, q.y) for q in m.landmark]
                    etat = gestes.main(pts, time.time())
                    dessin.draw_landmarks(image, m, mp.solutions.hands.HAND_CONNECTIONS)
                else:
                    gestes.perdue(time.time())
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
                cv2.imshow(titre, image)
                if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(titre, cv2.WND_PROP_VISIBLE) < 1:
                    break
    finally:
        gestes.perdue()
        if gestes.clac:
            gestes.clac.flux.close()
        cam.release()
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
