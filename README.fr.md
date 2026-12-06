# Scripts de traitement par lots pour Chromaforge (et LightCraft)

Des scripts Python, avec une petite fenêtre pour les lancer, pour mettre de l'ordre dans une grosse bibliothèque Chromaforge (fork de [LightCraft](https://github.com/storytold/lightcraft)) sous Windows : sidecars, visages, mots-clés et champs de lieu, tri et qualité, aperçus, et — si l'on garde ses JPG comme photos à part — paires RAW + JPG.

![Fenêtre des scripts](LC%20Scripts%20GUI%20Fr.jpg)

**Fournis tels quels, sans support.** Ils ont été écrits pour une bibliothèque et sont partagés comme point de départ : copiez-les, modifiez-les, gardez ce qui vous sert. Écrits d'abord pour LightCraft 0.21.1, utilisés aujourd'hui avec Chromaforge 26.49. Une version ultérieure pourra changer une commande et casser un script. Pour LightCraft, mettre `app_name` et `cli` en conséquence dans `config.txt`.

## Ce qu'ils font

Les scripts sont rangés dans la fenêtre comme ci-dessous. Tous portent le préfixe `lc_` (ou `cf_` quand ils ne servent qu'à Chromaforge).

**En tête**

| Script | Rôle |
|---|---|
| `lc_inventory.py` | Lecture seule. Une ligne par photo : ce que tiennent le catalogue et le sidecar (mots-clés, lieu et GPS, visages nommés et ignorés, note, drapeau, libellé), s'ils concordent, le sidecar manquant, l'état du sidecar selon l'application, et pour un raw son JPG compagnon. Écrit `inventory.csv`. |
| `lc_chain.py` | L'enchaînement : lance dans l'ordre les étapes cochées sur un dossier, puis écrit les sidecars **une seule fois**, pour les seules photos réellement modifiées, et réactive l'écriture automatique. Étapes : visages sans nom, lieux, mots-clés des personnes, qualité, tri assisté, régions de visages dans les sidecars (ExifTool) ; plus les piles et le miroir en mode « séparé ». Les étapes partagent une seule lecture du dossier tant que le catalogue ne change pas. |

**Visages**

| Script | Rôle |
|---|---|
| `lc_unnamed_faces.py` | Ignore (ou supprime) les visages détectés automatiquement que personne n'a nommés. Les visages nommés ne sont jamais touchés. |
| `lc_faces_small.py` | Trouve les visages nommés trop petits pour servir d'exemples à la reconnaissance (d'après le dernier export) ; les range dans un album de revue ou ajoute le mot-clé de la personne, retire le nom et ignore le visage. |
| `lc_faces_keywords.py` | Ajoute à chaque photo le mot-clé de chaque personne nommée dessus, s'il manque. Ne change que les photos concernées, sidecars écrits une fois à la fin. |
| `lc_faces_export.py` | Lecture seule. Écrit tous les visages nommés dans `faces_library.json` : une sauvegarde du travail sur les visages, qui n'a besoin d'aucune application. |
| `lc_faces_import.py` | Rajoute au catalogue les visages du dernier export qui lui manquent ; un visage de nom différent au même endroit est listé comme conflit, jamais changé. |
| `lc_faces_to_xmp.py` | Écrit les visages du dernier export dans les sidecars `.xmp`, comme régions MWG standard (lues par Lightroom, digiKam, Chromaforge…), avec ExifTool. Les originaux ne sont jamais touchés ; un zip des sidecars est fait avant. Un auto-test sur deux copies est proposé. |
| `cf_index_faces.py` | Calcule, application fermée, les empreintes de visages manquantes puis les vignettes de la vue Personnes ; reprend là où il s'était arrêté. |

**Tri et qualité**

| Script | Rôle |
|---|---|
| `lc_quality_scan.py` | Note chaque photo de 0 à 100 pour sa qualité technique (flou, bruit, exposition, artefacts JPEG), gardée sur la photo. Peut écrire drapeaux et étoiles, jamais par-dessus les vôtres sauf demande expresse. Fonctionne application ouverte ou fermée (fermée : 26.49.3+, `ALLOW_CLOSED`, activé par défaut). Chromaforge 26.49.3+ : netteté mesurée sur les visages (`FACE_AWARE`), plus de facteur de compression pour les JPEG de plus de 512 px ; les scores des anciennes versions ne sont pas comparables. |
| `lc_cull.py` | Tri assisté : groupe les prises voisines, note netteté, écrêtage, yeux ouverts et esthétique, repère la meilleure de chaque groupe et suggère étoiles et drapeau. Les notes sont toujours gardées ; drapeaux et étoiles ne sont écrits que sur demande, jamais par-dessus les vôtres. |

**Chemins et sidecars**

| Script | Rôle |
|---|---|
| `lc_sidecars.py` | Écrit les sidecars `.xmp` depuis le catalogue (sens unique), seulement ceux qui sont en retard sur le catalogue. |
| `lc_xmp_conflicts.py` | Compare champ par champ le catalogue et les sidecars en conflit ou modifiés sur le disque ; réécrit ceux qui n'ont aucune différence, laisse les autres. |
| `lc_reload.py` | « Recharger depuis le disque » en masse, pour remplir les champs appareil et objectif vides. |

**Divers**

| Script | Rôle |
|---|---|
| `lc_previews.py` | Génère les aperçus standards (grille et loupe) et/ou les aperçus dynamiques. Seul le magasin d'aperçus est écrit. L'application saute d'elle-même les aperçus standards déjà faits (on ne peut donc pas les compter à l'avance) ; les aperçus dynamiques manquants sont comptés à l'essai à blanc. |
| `lc_places.py` | Remplit lieu, ville, province et pays depuis les mots-clés, grâce à une table (`places_table.csv`). |
| `lc_collapse_stacks.py` | Replie toutes les piles ouvertes. |
| `cf_jpg_xmp.py` | Pour les JPG compagnons d'un raw, écrit `NOM.JPG.xmp` depuis le sidecar du raw, sans les réglages de développement. Seulement quand il le faut (sortir un JPG de Chromaforge, le donner à un autre programme). |

**Raw + JPG (JPG gardés comme photos à part)** : groupe replié en mode « compagnons », déplié en mode « séparé » (voir plus bas).

| Script | Rôle |
|---|---|
| `lc_relink.py` | Re-pointe les photos sur leur chemin écrit en antislashs, pour contourner un problème de comparaison des chemins qui peut faire écrire le RAW et son JPG dans le **même** sidecar sous Windows. Ne touche à aucun fichier. |
| `lc_audit.py` | Lecture seule. Liste les paires dont les mots-clés, la note, le drapeau ou les champs de lieu diffèrent, et les photos à mot-clé de lieu sans ville ni pays. |
| `lc_stacks.py` | Empile chaque paire RAW + JPG, RAW en tête, pile repliée. |
| `lc_mirror.py` | Donne au RAW et à son JPG les mêmes mots-clés, champs, lieu, GPS, note, drapeau et libellé ; les contradictions sont listées, pas touchées. |

`lc_gui.py` est la fenêtre : choisir un script, des dossiers et des réglages, puis *Essai à blanc* et *Appliquer*. Les dossiers s'ajoutent un par un (*Ajouter…*) ou plusieurs d'un coup (*Ajouter plusieurs…* : le sélecteur de dossiers de Windows, où Ctrl ou Maj en choisit plusieurs, par exemple les mois d'une année ; il demande `pywin32`, que `Launch-GUI.bat` installe au premier lancement et que `uv run lc_gui.py` récupère seul ; sans lui, le bouton propose les sous-dossiers d'un dossier parent à cocher). Les scripts « plusieurs dossiers » tournent une fois par dossier ; l'inventaire, l'audit et les deux scripts de visages (export, écriture dans les sidecars) prennent tous les dossiers en un seul passage et écrivent un seul jeu de fichiers. `lc_common.py` regroupe ce que tous partagent.

## Sécurité d'abord

- **Chaque script tourne à blanc par défaut** : il compte, liste et écrit ses CSV, sans rien modifier. Il n'agit qu'avec `--apply` (ou le bouton *Appliquer*, qui demande confirmation).
- **Le catalogue fait foi** ; les sidecars en sont la copie, jamais relue en masse. Aucun script ne supprime de photo ; les seuls fichiers supprimés sont les anciens CSV et journaux du dossier de sortie (voir plus bas).
- **Sauvegardez votre bibliothèque** avant le premier vrai lancement, et lisez les CSV d'un essai à blanc avant d'appliquer.
- Les lieux, les mots-clés des personnes et le miroir reposent sur **votre** hiérarchie de mots-clés : réglez les branches dans `config.txt`, et voyez ces scripts comme des exemples à adapter.

## Installation

1. Installer [uv](https://docs.astral.sh/uv/) (ou Python 3.11 ou plus). Les scripts n'utilisent que la bibliothèque standard ; ExifTool n'est utile que pour écrire les régions de visages dans les sidecars.
2. Mettre les fichiers dans un dossier et lancer une fois `uv run lc_inventory.py` : il crée `config.txt` à partir de `config.example.txt` et s'arrête.
3. Remplir `config.txt` (texte simple, s'ouvre dans le Bloc-notes, ou bouton *Réglages* de la fenêtre) : nom de l'application et chemin de son programme en ligne de commande (`app_name`, `cli`), langue, bibliothèque et racine des photos par défaut, mode des paires RAW + JPG (`raw_jpeg`), branches de mots-clés des lieux, dossier de sortie.
4. Facultatif mais pratique : donner à l'application un port de contrôle, avec la variable d'environnement `LIGHTCRAFT_CONTROL_PORT=7980` (`setx LIGHTCRAFT_CONTROL_PORT 7980`) ou en la lançant avec `--control 7980`, puis **relancer l'application**. Les scripts peuvent alors travailler **application ouverte**.
5. Double-cliquer sur `Launch-GUI.bat`, ou lancer `uv run lc_gui.py`. En haut de la fenêtre, choisir la **bibliothèque** et sa **racine des photos** : la fenêtre retient chaque bibliothèque utilisée, avec sa racine.

## Comment ils joignent l'application

Un seul programme à la fois peut ouvrir une bibliothèque.

- **Application ouverte** (et à l'écoute sur son port de contrôle) : les scripts lui envoient leurs commandes, et on voit les changements en direct. Ils vérifient d'abord que l'application a bien ouvert la bibliothèque choisie, et s'arrêtent sinon. Idéal pour les petits traitements. Ne pas se servir de l'application pendant qu'un script tourne, et garder sa fenêtre visible.
- **Application fermée** : les scripts ouvrent la bibliothèque eux-mêmes. Plus rapide pour les gros traitements sur toute la bibliothèque.

Le choix est automatique ; la première ligne affichée indique la voie prise (`connection` dans `config.txt` permet de la forcer). La fenêtre prévient quand l'application semble ouverte sans port de contrôle, car le script échouerait à ouvrir la bibliothèque.

## RAW + JPG : « compagnons » ou « séparé »

`raw_jpeg` dans `config.txt` dit comment l'application traite un raw et le JPG de même nom à côté :

- **`companions`** (défaut ; Chromaforge 26.49.1 et suivants) : le JPG appartient au raw, une photo, un sidecar. Le groupe « Raw + JPG » de la fenêtre est replié et l'enchaînement n'offre pas ses étapes.
- **`separate`** : deux photos à part. Le groupe est déplié et ses étapes (piles, miroir) sont offertes dans l'enchaînement.

Le groupe reste disponible, replié, en mode « compagnons » : il sert pour toute autre paire de fichiers qu'on aurait à traiter ensemble.

## Appliquer après un essai à blanc

L'essai à blanc des lieux, des mots-clés des personnes, du miroir, des piles ou des visages sans nom garde la liste exacte des modifications trouvées, avec le compteur de modifications du catalogue. Quand on clique ensuite sur *Appliquer* (ou qu'on lance avec `--apply --use-plan`), le script réutilise cette liste **seulement si le catalogue n'a pas changé du tout depuis** et que les réglages sont les mêmes ; il évite alors de relire chaque photo, ce qui fait gagner des minutes sur une grosse bibliothèque. Si quelque chose a changé entre-temps (une retouche, un autre script), il le signale et revérifie tout.

## Écriture des sidecars dans les gros traitements

Avec l'écriture automatique active, écrire le fichier `.xmp` prend l'essentiel du temps d'une modification (environ 80 % dans une mesure sur une vraie bibliothèque), et une écriture groupée à la fin coûte environ deux fois moins par photo. Les lieux, les mots-clés des personnes, le miroir et l'enchaînement **suspendent donc l'écriture automatique, retiennent chaque photo modifiée, écrivent leurs sidecars en une fois à la fin, et réactivent l'écriture automatique quoi qu'il arrive**. Une photo touchée par plusieurs étapes n'est écrite qu'une fois.

L'application ne rattrape rien d'elle-même quand on réactive l'écriture automatique : la liste des photos modifiées est donc gardée dans un petit fichier (dossier `.state`) pendant le traitement. Si un traitement est interrompu, le prochain script lancé termine l'écriture de ces sidecars et réactive l'écriture automatique avant toute chose ; la fenêtre le signale à son ouverture. Si l'écriture automatique était déjà coupée dans l'application, les scripts la laissent coupée et n'écrivent aucun sidecar.

## Fichiers produits

Les CSV et journaux vont dans le dossier de sortie (`output_folder`, `Output` par défaut), sans jamais s'écraser : `places_plan 2026-11-18 1.csv`, puis `… 2.csv`. Ils sont en UTF-8 avec séparateur `;` et s'ouvrent dans Excel.

Seuls les `output_keep` derniers fichiers de chaque type sont conservés (5 par défaut, moitié moins pour les fichiers de 5 Mo ou plus, `0` = tout garder) : les plus anciens sont supprimés quand un nouveau est écrit. Les zip `xmp_backup`, sauvegardes de sécurité des sidecars, ne le sont jamais.

## La table des lieux

`places_table.csv` (nom réglable par `places_table`) fait correspondre un mot-clé aux quatre champs de lieu :

```
keyword;location;city;state;country
Places|France|Porquerolles;Porquerolles;Hyères;Provence-Alpes-Côte d'Azur;France
Type|Museums|Louvre;Musée du Louvre;Paris;Île-de-France;France
```

Un mot-clé de musée l'emporte sur un mot-clé de lieu (le lieu devient le musée). Les photos dont les mots-clés manquent dans la table sont listées dans `places_to_check.csv` : ajouter des lignes, relancer. Les branches se règlent par `places_branch` et `museums_branch`.

## Traductions

Les textes sont écrits en anglais et traduits par `lang/<code>.json` (`lang/fr.json` est fourni). Pour ajouter une langue : copier `fr.json` en `it.json` par exemple, traduire la partie droite en gardant les `{noms}` entre accolades (dont `{app}`, le nom de l'application), et mettre `language = "it"` (ou `"auto"`). Un texte manquant reste en anglais.

## En ligne de commande

```
uv run lc_previews.py                                    # essai à blanc avec les valeurs écrites dans le script
uv run lc_previews.py --FOLDER="D:\Photos\2026\10" --SMART=0 --apply
```

## Licence

MIT. Voir `LICENSE`.
