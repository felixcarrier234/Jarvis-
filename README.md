# Jarvis

Ma mise en place de **[OpenJarvis](https://github.com/open-jarvis/OpenJarvis)** : un assistant IA personnel qui tourne en local sur ta machine (via Ollama).

## Installation (macOS / Linux / WSL2)

```bash
git clone https://github.com/felixcarrier234/Jarvis-.git
cd Jarvis-
./install.sh
```

Le script :
1. lance l'installeur officiel d'OpenJarvis (uv, Python, Ollama, un modèle de départ) ;
2. copie `config/config.toml` vers `~/.openjarvis/config.toml` (l'ancienne config est sauvegardée en `.bak`) ;
3. télécharge le modèle `qwen3.5:4b`.

Pour un autre modèle : `JARVIS_MODEL=qwen3.5:9b ./install.sh`

**Windows natif** : dans PowerShell, `irm https://open-jarvis.github.io/OpenJarvis/install.ps1 | iex`, puis copie `config/config.toml` dans `%USERPROFILE%\.openjarvis\config.toml`.
Il existe aussi une appli bureau (`.exe`, `.dmg`, `.deb`…) dans les [releases](https://github.com/open-jarvis/OpenJarvis/releases/latest).

## Utilisation

```bash
jarvis doctor                    # vérifier que tout est OK
jarvis                           # discuter
jarvis ask "Explique-moi X"      # question unique
jarvis gui                       # interface dans le navigateur (Node.js 22+)
```

Autres presets disponibles (remplacent la config) :
`jarvis init --preset <nom> --force` avec `code-assistant`, `deep-research`, `morning-digest-mac`, `morning-digest-linux`, `scheduled-monitor`, `chat-simple`.

## Jarvis Voix : ton assistant dans Telegram (`jarvis_voix.py`)

Tu lui parles en vocal (ou par écrit) dans Telegram, il répond en texte **et en vocal**.
Il lit tes courriels, connaît ton agenda, te rappelle tes rendez-vous et te fait un résumé le matin.

### Installation (Windows + Ubuntu/WSL)
1. Crée un bot avec **@BotFather** (`/newbot`) et récupère ton Id avec **@userinfobot**.
2. Mets le token et l'Id dans `~/.openjarvis/config.toml` (sections `[channel]` avec `enabled = false` et `[channel.telegram]` avec `bot_token` et `allowed_chat_ids`).
3. Outils :
   ```bash
   sudo apt install -y ffmpeg zstd
   ~/.local/bin/uv venv ~/.jarvis-voix
   ~/.local/bin/uv pip install --python ~/.jarvis-voix/bin/python \
     python-telegram-bot faster-whisper edge-tts httpx icalendar recurring-ical-events "av>=11,<19" ddgs "openwakeword==0.4.0"
   cp jarvis_voix.py ~/
   ```
4. Courriel + agenda : `~/.jarvis-voix/bin/python ~/jarvis_voix.py reglages`
   - **Courriel** : Outlook/Hotmail bloque l'IMAP (« Basic authentication is disabled »). Solution : transférer Outlook → Gmail (outlook.live.com → ⚙️ → Courrier → Transfert), puis utiliser l'adresse Gmail, un **mot de passe d'application Google** (myaccount.google.com/apppasswords) et le serveur `imap.gmail.com`.
   - **Agenda** : Google Agenda → ⚙️ Paramètres → ton agenda → Intégrer l'agenda → « Adresse secrète au format iCal ».
5. Démarrage automatique avec Windows : `./demarrage-auto.sh` (retirer : `./demarrage-auto.sh retirer`).

### Utilisation
- **Moins de RAM** : `~/.jarvis-voix/bin/python ~/jarvis_voix.py memoire` écrit `%USERPROFILE%\.wslconfig` (WSL limité à 6 Go sur un PC de 16 Go, mémoire inutilisée rendue à Windows), puis redémarrer le PC. Réglage 15 : IA en pause pendant les jeux.
- **Page d'un sujet** : touche une carte (Météo, Agenda, Courriels, Rappels, Canadiens, Nouvelles) et elle s'ouvre sur sa propre page : tous les détails, une conversation avec Jarvis juste sur ce sujet (texte ou 🎤), et les photos publiées. Dans Nouvelles, touche un titre pour voir ses photos et que Jarvis t'en parle. « ← Retour » (ou Échap / glisser vers la gauche) pour revenir.
- **Photos publiées sur un sujet** : « Jarvis, montre-moi des photos de la Tour Eiffel » (ou tape un sujet dans la page) : d'abord les photos des articles récents (marquées « Publié »), puis d'autres images du web. Touche une photo pour l'agrandir et ouvrir l'article.
- **Appli du téléphone** : menu en bas (Accueil, Discussion, Photos, Réglages) avec le micro au centre, mode conduite, « Mon PC » (musique, volume, verrouiller, ouvrir/fermer Jarvis), listes, prix de l'or (indicatif, gold-api.com), réglages du micro.
- **Anti-veille** : tant que la fenêtre Jarvis est ouverte sur le PC (ou que le téléphone vient de servir), Windows ne se met pas en veille ; l'écran peut s'éteindre. Désactiver : `"anti_veille": false` dans assistant.json.
- **Mise à jour** : appli du téléphone → Réglages → « Mettre à jour », ou « Jarvis, mets-toi à jour ». Prend la version de cette branche si son `VERSION` est plus récent, l'essaie à part, garde l'ancienne (`~/jarvis_voix_ancien.py`) et la remet si la nouvelle plante.
- **Démarrage avec Windows** : `~/.jarvis-voix/bin/python ~/jarvis_voix.py demarrage` (Jarvis + gestes ; enlever : `… demarrage retirer`).
- **Gestes** (`windows/`) : contrôle de Windows à la webcam (souris, fenêtres, musique, zoom à deux mains). La liste des gestes est en haut de `windows/jarvis_gestes.py`.
- **Voix et IA** : appli du téléphone → Réglages (écouter et choisir la voix, débit, IA « Rapide » qwen3.5:4b ou « Intelligente » qwen3.5:9b). Le contexte de l'IA s'ajuste une fois pour entrer au complet dans la carte graphique (`~/.openjarvis/vitesse.json`).
- **Journal de trading** : « J'ai acheté 0,1 lot d'or à 3 640, vendu à 3 655 », « J'ai fermé mon trade à 3 620 », « Mes résultats de la semaine », « Efface mon dernier trade » (`~/.openjarvis/trades.json` ; montants estimés, 1 lot = 100 onces, sans les frais).
- **Leçons de code**, **lecture de papiers** (photo lue par l'IA locale, jamais gardée), **« Où est mon char ? »** (position gardée sur le téléphone) et **traducteur** français ↔ anglais / espagnol : appli du téléphone.
- **Notifications sans Telegram** : appli du téléphone → 🔔 → « Activer les notifications » (Web Push chiffré, iPhone 16.4+, appli ajoutée à l'écran d'accueil). Une fois reçues, Telegram est débranché (`"telegram": false` dans assistant.json) ; on peut le rebrancher au même endroit.
- **Cours de trading** : 22 cours, un par jour, notification à midi (`heure_cours`). Éducatif seulement.
- **Jarvis prévient de lui-même** : 18 h, départ plus tôt demain selon la neige, le verglas ou le froid, et rendez-vous trop proches ; 17 h, courriels importants pas ouverts et trades oubliés ; gros mouvement de l'or. « Qu'est-ce que je devrais savoir ? » pour l'avoir tout de suite. Se coupe dans 🔔.
- **Reconnaître ma voix** : Réglages (cell) ou « Jarvis, apprends ma voix » (PC). Local (sherpa-onnx, `~/.openjarvis/ma_voix.json`). Confort, pas une sécurité.
- **« Jarvis ? » sur le téléphone** : Réglages → « Dire Jarvis sans toucher ». Appli ouverte à l'écran seulement ; le micro n'envoie rien pendant les silences.
- **Notifications qui n'arrivent pas** : 🔔 → « Vérifier les notifications » envoie un essai et dit où ça bloque (icône trop vieille, permission, Apple, cell). L'abonnement se refait tout seul à l'ouverture de l'appli.
- **« Jarvis » avec ta voix** : Réglages → « Apprendre Jarvis avec ma voix » (10 fois, `~/.openjarvis/mon_jarvis.npz`, local).
- **Sauvegardes** : chaque nuit dès 3 h, 14 gardées, dans `~/.openjarvis/sauvegardes` et Documents/Sauvegardes Jarvis ; copie sur le cell et restauration dans Réglages. Sans mots de passe ni clés.
- **Statistiques de trading** : page Trading, ou « Analyse mon trading » (gains cumulés, moments, erreurs qui reviennent).
- **Alertes de prix** : « Avertis-moi si l'or touche 3 700 », « Mes alertes de prix », « Annule mon alerte de prix à 3 700 ».
- **Dépenses** : « J'ai dépensé 45 $ chez IGA », « Combien j'ai dépensé ce mois-ci ? », « Mon budget d'épicerie est de 400 $ par mois ».
- **Habitudes** : « Nouvelle habitude : m'entraîner tous les jours à 18 h », « Je me suis entraîné », « Mes habitudes ».
- **Mode concentration** : « 45 minutes de travail » (messages gardés pour après, musique, pause) ; « Arrête la concentration ».
- **Personnalité** : Réglages (ton, humour, comment il t'appelle), ou « Sois plus drôle », « Appelle-moi … ».
- **Voir l'écran** : « C'est quoi cette erreur ? », « Regarde mon écran ». Seulement sur demande ; image lue par l'IA locale, jamais enregistrée.
- **Suivi automatique de l'argent** : page Dépenses → « Suivi automatique ». L'app Raccourcis de l'iPhone envoie le texte des notifications de la banque et de Portefeuille (iOS 27), ou les achats Apple Pay (iOS 17 à 26). Les courriels d'alerte de la banque sont lus aussi. Jamais de connexion au compte bancaire ; tout reste sur le PC.
- **Plan d'économies** : « Fais-moi un plan pour économiser », « Je gagne 2 800 $ par mois », « Je veux économiser 2 000 $ d'ici juillet pour un voyage », « J'ai mis 50 $ de côté », « Combien je peux dépenser ? ». Calculs sur tes chiffres, dans Dépenses → Mon plan d'économies.
- **Oreille précise** : reconnaissance vocale « large-v3-turbo » sur la carte NVIDIA (1,6 Go, téléchargée toute seule ; retour à « small » si l'IA déborde). Réécoute les phrases douteuses, demande « Tu as dit … ? », et apprend de tes corrections : Réglages → Son oreille (`~/.openjarvis/oreille.json`). Le micro se choisit sur la page du PC.
- **Récap sur demande** : « Fais-moi un récap ». Jamais tout seul (ni à l'ouverture, ni matin et soir), sauf après « Remets le récap automatique » (`recap_auto`).
- **Mode jeu** : quand un jeu est lancé (Steam, Epic, Riot, Xbox, Battle.net…), Jarvis libère la carte graphique, répond avec une petite IA sur le processeur et se tait sur les haut-parleurs ; retour automatique à la fermeture du jeu. Aussi « mode jeu » / « j'ai fini de jouer » / `/jeu`. Hors jeu, l'IA libère la carte graphique après 10 min sans question (réglable).
- **Google Agenda en écriture** (après `~/.jarvis-voix/bin/python ~/jarvis_voix.py google`) : « Ajoute dentiste mardi à 14 h à mon agenda », « Mets dans mon agenda : souper avec Julie vendredi de 18 h à 21 h », « Prends-moi un rendez-vous chez le coiffeur jeudi à 16 h pendant une heure », « Déplace le dentiste à jeudi », « Annule mon rendez-vous chez le dentiste ». Toujours confirmé avant d'écrire. L'agenda est aussi lu en temps réel (plus de délai de l'adresse iCal).
- **Répondre aux courriels** : « Réponds à Amélie que je serai là samedi », ou « Réponds à Amélie » (il résume et demande quoi répondre), ou « Écris un courriel à nom@exemple.com pour dire que … ». Il lit le brouillon et n'envoie qu'après « oui » (boutons ✅/❌ sur Telegram). Envoi par Gmail (même mot de passe d'application).
- **Contrôler le PC** : « Ouvre Spotify / YouTube / la calculatrice », « Mets Céline Dion sur YouTube », « Mets de la musique », « Pause », « Chanson suivante », « Monte le son », « Volume à 30 », « Verrouille l'ordi », « Éteins l'ordi » (à confirmer, « annule l'arrêt »), « Mets un minuteur de 10 minutes ».
- **Trajets** (OpenStreetMap, sans trafic) : « Combien de temps pour aller au Costco de Laval ? » ; avant un rendez-vous avec un lieu, « il est temps de partir ». Adresse de départ dans les réglages.
- **Interface « HUD »** (http://localhost:8765) : dites **« Jarvis ? »** (il répond « Oui patron ? ») ou « Jarvis, quelle heure est-il ? » d'un coup, cliquez sur le réacteur ou appuyez sur Espace. Il répond phrase par phrase sur les haut-parleurs, réécoute 6 s pour la suite, et « Hey Jarvis » le coupe quand il parle. Nécessite `openwakeword==0.4.0`.
- **Reconnaissance vocale sur la carte NVIDIA** : `~/.jarvis-voix/bin/python ~/jarvis_voix.py accelerer`.
- **Routine du matin** (sur les haut-parleurs du PC) : « Fais ma routine du matin à 7 h 40 en semaine » → à l'heure dite, récap de la journée à voix haute puis Spotify. Aussi « tous les jours », « la fin de semaine », « sans musique », « Lance ma routine » (essai tout de suite), « C'est quoi ma routine ? », « Désactive ma routine ». Le PC doit être allumé (pas en veille).
- **Routines à la voix** : « Bonne nuit » (1er rendez-vous et météo de demain, rappels, puis l'écran du PC s'éteint), « Bon matin » (récap + musique), « Je pars » (météo, prochain rendez-vous et temps de route avec la marge).
- **Mémoire** : « Souviens-toi que … », « Oublie ce que je t'ai dit sur … », « Qu'est-ce que tu sais sur moi ? » (`/memoire`). Les anniversaires dictés (« l'anniversaire de Julie est le 21 novembre ») sont rappelés le jour même.
- **Listes** : « Ajoute du lait et des œufs à l'épicerie », « J'ai acheté le lait », « Qu'est-ce qu'il y a sur ma liste ? », « Ajoute appeler le garage à mes tâches » (`/liste`, `/epicerie`, `/taches`).
- **Automatique** : tri des courriels (pubs ignorées), alertes météo la veille (neige, grand froid, verglas, vent), résumé du soir, résultat du Canadien dès la fin du match (`/canadiens`).
- **Stop** : « Stop » / « Tais-toi » / `/stop`, ou cliquer sur le cercle, coupe la voix sur l'ordi.
- **IA selon la carte graphique** : `~/.jarvis-voix/bin/python ~/jarvis_voix.py modele` — **Diagnostic** : `… jarvis_voix.py diagnostic`.
- **Sur l'ordinateur, avec le micro** : ouvre http://localhost:8765 dans Edge ou Chrome, clique sur le cercle et parle (il répond à voix haute et réécoute). Astuce : dans Edge, menu ⋯ → Applications → « Installer ce site en tant qu'application » pour avoir une icône Jarvis.
- Vocal 🎤 (bouton micro de Telegram) ou texte : « Qu'est-ce que j'ai demain ? », « Lis-moi mes courriels »…
- Commandes : `/recap`, `/agenda`, `/courriels`, `/meteo`, `/nouvelles`, `/cherche …`, `/rappels`, `/aide`.
- Changer la voix (on écoute chaque voix sur l'ordi) : `~/.jarvis-voix/bin/python ~/jarvis_voix.py voix`
- Automatique : rappel avant chaque rendez-vous, annonce des nouveaux courriels, résumé du matin.
- Journal : `tail -20 ~/.openjarvis/jarvis-voix.log` — Redémarrer : `pkill -f jarvis_voix.py` (relancé en 15 s).
- Désactive la **mise en veille** de Windows, sinon Jarvis ne répond plus.

### Jarvis dans l'auto (téléphone + Tailscale)
Le cerveau reste sur le PC de la maison ; le téléphone sert de micro et de haut-parleur (dans l'auto par CarPlay ou Bluetooth).
1. Installe **Tailscale** sur le PC Windows et sur l'iPhone, avec le même compte.
2. `~/.jarvis-voix/bin/python ~/jarvis_voix.py auto` : crée une clé secrète et affiche le lien à ouvrir sur le téléphone.
3. Dans PowerShell : `tailscale serve --bg 8765` (une seule fois).
4. Sur l'iPhone, ouvre le lien dans Safari, puis Partager → « Sur l'écran d'accueil ».
5. Dans l'auto : touche le cercle et parle. Mode « Conversation » : il réécoute 6 s après chaque réponse. Bouton « Mon récap ».
- La page n'est accessible que par ton réseau Tailscale **et** avec la clé. Nouvelle clé : `… jarvis_voix.py auto nouvelle`.
- Le PC doit rester allumé (pas de mise en veille). Les commandes du PC (« mets de la musique ») agissent sur le PC de la maison.

Note : `telephone.sh` est l'ancienne méthode (connecteur Telegram intégré à OpenJarvis, texte seulement) ; Jarvis Voix la remplace.

## Configuration

`config/config.toml` = preset `chat-simple` + profil de sécurité `personal` + analytics désactivées.
Modèles : `qwen3.5:4b` (léger, ~8 Go de RAM conseillés) ou `qwen3.5:9b` (meilleur, ~16 Go).
