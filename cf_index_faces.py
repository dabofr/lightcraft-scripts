# -*- coding: utf-8 -*-
"""Visages de Chromaforge sans interface : 1) empreintes AuraFace (faces.index, par tranches de 10 min, jusqu'à
ce qu'il ne reste rien), 2) vignettes de la vue Personnes (faces.buildThumbnails). Attend que Chromaforge soit fermé.
Suivi : Sorties\\ETAT.txt et Sorties\\nuit.log. Relançable : il reprend où il en était.
    uv run cf_index_faces.py                  les deux
    uv run cf_index_faces.py --thumbs-only    seulement les vignettes
    uv run cf_index_faces.py --no-thumbs      seulement les empreintes
Depuis l'interface : sans --apply, il dit seulement ce qui reste à faire ; réglages --STEP_INDEX=0/1,
--STEP_THUMBS=0/1, --LANES=n, --EDGE=n (taille des vignettes, 240 par défaut)."""
import datetime
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "Sorties")
CLI = r"C:\Program Files\Chromaforge\chromaforge-cli.exe"
LIBRARY = os.environ.get("LC_LIBRARY") or r"C:\Users\gdabo\Pictures\Chromaforge Library"
SLICE_MS = 600000          # 10 minutes par appel
LANES = 6                  # voies de calcul pour les vignettes (1 à 8)
# Taille des vignettes, en pixels. Elle doit être CELLE QUE LA VUE PERSONNES DEMANDE, sinon les vignettes
# fabriquées ici ne servent à rien (la vue en refait à sa taille). Chromaforge la prend sur l'interface :
# sans interface elle vaut 256 par défaut, alors que le curseur de l'interface plafonne chez toi à 240.
# Pour la connaître : ouvre Chromaforge, lance « Construire les vignettes de visages » et lis `edge`
# (commande faces.buildThumbnails avec status=true).
EDGE = 240
STEP_INDEX = True
STEP_THUMBS = True
FROM_GUI = any(a.startswith("--STEP_") or a.startswith("--LANES=") or a.startswith("--EDGE=") or a == "--apply" for a in sys.argv[1:])
APPLY = "--apply" in sys.argv or not FROM_GUI   # lancé à la main sans réglage : il travaille, comme avant
for _a in sys.argv[1:]:
    if _a.startswith("--") and "=" in _a:
        _n, _v = _a[2:].split("=", 1)
        if _n in ("STEP_INDEX", "STEP_THUMBS"):
            globals()[_n] = _v.lower() in ("1", "true", "yes")
        elif _n == "LANES":
            LANES = max(1, min(8, int(_v)))
        elif _n == "EDGE":
            EDGE = max(64, min(1024, int(_v)))
if "--thumbs-only" in sys.argv:
    STEP_INDEX = False
if "--no-thumbs" in sys.argv:
    STEP_THUMBS = False


def log(msg):
    line = "%s  %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    with open(os.path.join(OUT, "nuit.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def state(msg):
    with open(os.path.join(OUT, "ETAT.txt"), "w", encoding="utf-8") as f:
        f.write("%s - %s\n" % (datetime.datetime.now().strftime("%H:%M"), msg))
    log("ETAT: " + msg)


def app_open():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "@(Get-CimInstance Win32_Process -Filter \"Name='chromaforge.exe'\" | "
                        "Where-Object { $_.CommandLine -notmatch '--cli' }).Count"],
                       capture_output=True, text=True)
    return r.stdout.strip() not in ("", "0")


def index(budget):
    import json
    r = subprocess.run([CLI, "run", "--library", LIBRARY, "faces.index", "budgetMs=%d" % budget],
                       capture_output=True, encoding="utf-8", errors="replace")
    for line in r.stdout.splitlines():
        if line.startswith("{"):
            x = json.loads(line)
            if x.get("ok"):
                return x["result"]
            log("refusé : %s" % x.get("error"))
            return None
    log("pas de réponse : %s" % r.stderr[-500:])
    return None


def main():
    if app_open():
        state("indexation des visages : en attente de la fermeture de Chromaforge...")
        while app_open():
            time.sleep(10)
        time.sleep(5)
    log("=== indexation des visages")
    first = index(0)
    if not first:
        sys.exit("STOP")
    total = first["pendingPhotos"]
    start, faces = time.time(), first["indexedFaces"]
    state("indexation des visages : %d photos à faire" % total)
    while True:
        r = index(SLICE_MS)
        if not r:
            break
        left = r["pendingPhotos"]
        done = total - left
        rate = done / max(1.0, time.time() - start)
        end = datetime.datetime.now() + datetime.timedelta(seconds=left / rate if rate else 0)
        state("indexation des visages : %d / %d photos (%d %%) - %d visages indexés, échecs %s - fin estimée vers %s"
              % (done, total, 100 * done // max(1, total), r["indexedFaces"], r.get("failed", 0),
                 end.strftime("%H:%M")))
        if left == 0:
            break
    log("=== fin de l'indexation")


def thumbnails():
    """Vignettes de la vue Personnes (faces.buildThumbnails), en une fois : sans `wait`, le travail partirait en
    arrière-plan et mourrait avec la commande, comme l'analyse de qualité."""
    import json
    log("=== vignettes des visages (%d voies, tuiles de %d px)" % (LANES, EDGE))
    state("vignettes des visages : en cours depuis %s (pas de progression détaillée ; compter 1 à 3 h)"
          % datetime.datetime.now().strftime("%H:%M"))
    t = time.time()
    r = subprocess.run([CLI, "run", "--library", LIBRARY, "faces.buildThumbnails", "wait=true",
                        "lanes=%d" % LANES, "edge=%d" % EDGE], capture_output=True, encoding="utf-8", errors="replace")
    res = next((json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")), None)
    log("vignettes : %s en %d min" % (json.dumps((res or {}).get("result") or (res or {}).get("error")
                                                 or r.stderr[-300:], ensure_ascii=False), (time.time() - t) / 60))


def dry_run():
    """Sans --apply : compte ce qui reste, sans rien calculer (budgetMs=0)."""
    import json
    print("Simulation : rien n'est calculé.", flush=True)
    if STEP_INDEX:
        how = ["--connect"] if app_open() else ["--library", LIBRARY]
        r = subprocess.run([CLI, "run"] + how + ["faces.index", "budgetMs=0"],
                           capture_output=True, encoding="utf-8", errors="replace")
        x = next((json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")), None)
        if x and x.get("ok"):
            left = x["result"].get("pendingPhotos", 0)
            print("Empreintes : %d photos restent à indexer." % left, flush=True)
        elif "Close it there first" in (r.stdout + r.stderr):
            print("Empreintes : la bibliothèque est déjà tenue par un calcul sans interface (sans doute ce "
                  "script, lancé ailleurs). Suis-le dans Sorties\\ETAT.txt.", flush=True)
        else:
            print("Empreintes : pas de réponse de Chromaforge (%s)."
                  % ((x or {}).get("error") or r.stderr.strip()[-200:]), flush=True)
    if STEP_THUMBS:
        print("Vignettes : %d voies, tuiles de %d px ; celles déjà faites à cette taille sont sautées "
              "(pas de décompte possible à l'avance)." % (LANES, EDGE), flush=True)
    if app_open():
        print("Chromaforge est ouvert : en application, le script attendra sa fermeture.", flush=True)
    print("Dry run: nothing was changed. Run again with --apply.", flush=True)


def run_all():
    if not APPLY:
        return dry_run()
    if app_open():
        state("visages : en attente de la fermeture de Chromaforge...")
        while app_open():
            time.sleep(10)
        time.sleep(5)
    if STEP_INDEX:
        main()
    if STEP_THUMBS:
        thumbnails()
    state("TERMINÉ (empreintes et vignettes des visages). Tu peux rouvrir Chromaforge.")


if __name__ == "__main__":
    run_all()
