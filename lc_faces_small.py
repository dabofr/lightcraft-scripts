# -*- coding: utf-8 -*-
r"""Finds the NAMED faces that are too small to be good examples for face recognition (blurry or
background faces), from the latest export of lc_faces_export.py (run it first).
Size of a face = square root of its area in pixels (right even when the photo is turned).
ACTION:
  "album"  (default) puts their photos into an album "Small faces to review" and lists them in
           faces_small.csv: you review them in the app. Nothing else changes.
  "ignore" for each small face: adds the person's keyword to the photo (so it is still found under
           that name), removes the name from the face and ignores the face (kept in the catalogue,
           never detected again, out of People). One test face first, checked.
Afterwards, rebuild the gallery of named faces (faces.maintain mode rebuildNamed).
    uv run lc_faces_small.py   then   uv run lc_faces_small.py --apply"""
import glob
import json
import math
import os
import sys
from lc_common import _, options, APPLY, OUTPUT_DIR, run, one, batches, write_csv, dry_run_end

# ---------------------------------------------------------------------------------- settings
MIN_SIZE = 60        # in pixels: a named face smaller than this is a candidate
ACTION = "album"     # "album" or "ignore"
ALBUM = "Visages à revoir (petits)"
# -------------------------------------------------------------------------------------------
options(globals())   # settings possibly given on the command line (GUI)


def latest_export():
    found = sorted(glob.glob(os.path.join(OUTPUT_DIR, "faces_library*.json")), key=os.path.getmtime)
    if not found:
        sys.exit(_("STOP: no faces_library*.json: run « Export named faces » (source: the library) first."))
    print(_("Export file: {path}", path=os.path.basename(found[-1])))
    with open(found[-1], encoding="utf-8") as f:
        return json.load(f)["photos"]


def size(face, photo):
    r = face["rect"]
    area = (r["x1"] - r["x0"]) * (r["y1"] - r["y0"]) * (photo.get("width") or 0) * (photo.get("height") or 0)
    return math.sqrt(max(area, 0.0))


def overlap(a, b):
    w = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
    h = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a["x1"] - a["x0"]) * (a["y1"] - a["y0"]) + (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]) - inter)


def keyword_paths():
    """{person name: keyword path} from the keyword tree; ambiguous names (several paths) left out."""
    found = {}

    def walk(nodes):
        for k in nodes or []:
            found.setdefault(k["name"], set()).add(k["path"])
            walk(k.get("children"))
    walk(one("keyword.list"))
    return {name: next(iter(paths)) for name, paths in found.items() if len(paths) == 1}


def make_album(ids):
    albums = one("albums.list") or []
    flat = []

    def walk(nodes):
        for a in nodes or []:
            flat.append(a)
            walk(a.get("children"))
    walk(albums if isinstance(albums, list) else albums.get("albums"))
    existing = next((a for a in flat if a.get("name") == ALBUM), None)
    album_id = existing["id"] if existing else one("album.create", {"name": ALBUM})["id"]
    added = 0
    for batch in batches(ids, 1000):
        added += (one("album.addPhotos", {"id": album_id, "ids": batch}) or {}).get("added", 0)
    print(_("Album « {name} »: {added} photos added.", name=ALBUM, added=added))


def ignore_steps(candidates, keywords):
    """Commands for each small face, found again in the catalogue (index, same name, same box)."""
    steps, missing_kw, lost = [], set(), 0
    photos = sorted({c["id"] for c in candidates})
    by_photo = {}
    for c in candidates:
        by_photo.setdefault(c["id"], []).append(c)
    for batch in batches(photos, 200):
        for pid, x in zip(batch, run([{"command": "photo.inspect", "params": {"id": p}} for p in batch])):
            regions = ((x.get("result") or {}).get("meta") or {}).get("regions") or []
            for c in by_photo[pid]:
                index = next((i for i, g in enumerate(regions) if (g.get("name") or "").strip() == c["name"]
                              and g.get("rect") and overlap(g["rect"], c["rect"]) >= 0.9), None)
                if index is None:
                    lost += 1
                    continue
                kw = keywords.get(c["name"])
                if kw:
                    steps.append({"command": "photo.setMeta", "params": {"ids": [pid], "addKeywords": [kw]}})
                else:
                    missing_kw.add(c["name"])
                steps.append({"command": "faces.nameFaces", "params": {"faces": [{"photo": pid, "index": index}], "name": None}})
                steps.append({"command": "faces.ignore", "params": {"faces": [{"photo": pid, "index": index}]}})
    if lost:
        print(_("{count} faces changed since the export (left alone).", count=lost))
    if missing_kw:
        print(_("No single keyword found for: {names} (faces ignored, no keyword added).",
                names=", ".join(sorted(missing_kw))))
    return steps


def main():
    if ACTION not in ("album", "ignore"):
        sys.exit(_("STOP: ACTION must be \"album\" or \"ignore\", not {value}.", value=ACTION))
    candidates = []
    for p in latest_export():
        for f in p["faces"]:
            if not f.get("name"):                # ignored faces of the export
                continue
            s = size(f, p)
            if s and s < MIN_SIZE:
                candidates.append({"id": p["id"], "path": p["path"], "name": f["name"], "rect": f["rect"], "size": s})
    people = {}
    for c in candidates:
        people[c["name"]] = people.get(c["name"], 0) + 1
    print(_("{faces} named faces under {min} px, on {photos} photos.",
            faces=len(candidates), min=MIN_SIZE, photos=len({c["id"] for c in candidates})))
    for name, n in sorted(people.items(), key=lambda t: -t[1])[:15]:
        print("  %5d  %s" % (n, name))
    write_csv("faces_small.csv", ["photo", "person", "size (px)"],
              [(c["path"], c["name"], round(c["size"])) for c in sorted(candidates, key=lambda c: c["size"])])
    if not candidates:
        return print(_("Nothing to do."))
    if not APPLY:
        return dry_run_end()
    if ACTION == "album":
        return make_album(sorted({c["id"] for c in candidates}))

    steps = ignore_steps(candidates, keyword_paths())
    if not steps:
        return print(_("Nothing to do."))
    # test: the first face, then check it in the catalogue
    first = []
    for s in steps:
        first.append(s)
        if s["command"] == "faces.ignore":
            break
    for s, x in zip(first, run(first)):
        if not x.get("ok"):
            sys.exit(_("STOP: {command} refused on the test face: {error}", command=s["command"], error=x.get("error")))
    f = first[-1]["params"]["faces"][0]
    reg = ((one("photo.inspect", {"id": f["photo"]}) or {}).get("meta") or {}).get("regions") or []
    g = reg[f["index"]] if f["index"] < len(reg) else {}
    if (g.get("name") or "").strip() or "ignored" not in (g.get("kind") or "").lower():
        sys.exit(_("STOP: the test face is not as expected: {region}", region=g))
    print(_("Test face OK (name removed, ignored)."))
    failed, rest = 0, steps[len(first):]
    for i, batch in enumerate(batches(rest, 600)):
        failed += sum(1 for x in run(batch) if not x.get("ok"))
        print(_("  {done} / {total} commands (refused: {failed})", done=min((i + 1) * 600, len(rest)),
                total=len(rest), failed=failed), flush=True)
    print(_("Done. Then rebuild the gallery of named faces: faces.maintain mode rebuildNamed."))


if __name__ == "__main__":
    main()
