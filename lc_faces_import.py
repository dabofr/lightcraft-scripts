# -*- coding: utf-8 -*-
r"""Carries the named faces exported by lc_faces_export.py into the library the scripts work on
(Chromaforge, see config.txt). The photos are matched by their file path. For each face:
  - the photo already has a face at the same place with this name: nothing to do;
  - it has a face at the same place WITHOUT a name (automatic detection): that face gets the name;
  - it has a face at the same place with ANOTHER name: left alone, listed as a conflict;
  - otherwise the face is added, with its name.
Changes the catalogue only (the sidecars are not rewritten). Photos not yet imported in the
library are listed and can be done later: run the script again after importing them.
    uv run lc_faces_import.py   then   uv run lc_faces_import.py --apply"""
import glob
import json
import os
import sys
from lc_common import (_, options, APPLY, ROOT, OUTPUT_DIR, run, batches, command_doc, dry_run_end,
                       photos_by_folder, write_csv)

# ---------------------------------------------------------------------------------- settings
EXPORT_FILE = ""     # file written by lc_faces_export.py; empty = the most recent one in the output folder
SAME_PLACE = 50      # % of overlap (intersection over union) from which two boxes are the same face
# -------------------------------------------------------------------------------------------
options(globals())   # settings possibly given on the command line (GUI)


def key(path):
    return os.path.normcase(os.path.normpath(path))


def overlap(a, b):
    w = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
    h = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    union = (a["x1"] - a["x0"]) * (a["y1"] - a["y0"]) + (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]) - inter
    return inter / union if union > 0 else 0.0


def export_file():
    if EXPORT_FILE:
        return EXPORT_FILE
    found = sorted(glob.glob(os.path.join(OUTPUT_DIR, "faces_*.json")), key=os.path.getmtime)
    if not found:
        sys.exit(_("STOP: no faces_*.json in the output folder: run lc_faces_export.py first."))
    return found[-1]


def plan():
    """(steps, report) for the faces of the export file."""
    path = export_file()
    print(_("Export file: {path}", path=os.path.relpath(path, OUTPUT_DIR)))
    with open(path, encoding="utf-8") as f:
        exported = json.load(f)["photos"]
    ids = {}
    for folder, photos in photos_by_folder(ROOT).items():
        for p in photos:
            ids[key(os.path.join(folder, p["fileName"]))] = p["id"]
    present = [(ids[key(e["path"])], e) for e in exported if key(e["path"]) in ids]
    missing = [e for e in exported if key(e["path"]) not in ids]
    print(_("{present} photos found in the library, {missing} not imported yet",
            present=len(present), missing=len(missing)))

    steps, report = [], {"ok": 0, "named": 0, "added": 0, "conflicts": [], "missing": missing}
    limit = SAME_PLACE / 100.0
    for batch in batches(present, 200):
        replies = run([{"command": "photo.inspect", "params": {"id": pid}} for pid, _e in batch])
        for (pid, e), x in zip(batch, replies):
            regions = ((x.get("result") or {}).get("meta") or {}).get("regions") or []
            used = set()
            for face in e["faces"]:
                if not face.get("name"):        # an ignored face of the export: nothing to name
                    continue
                best, score = None, 0.0
                for i, g in enumerate(regions):
                    s = overlap(face["rect"], g["rect"]) if i not in used and g.get("rect") else 0.0
                    if s > score:
                        best, score = i, s
                if best is not None and score >= limit:
                    used.add(best)
                    there = (regions[best].get("name") or "").strip()
                    if there == face["name"]:
                        report["ok"] += 1
                    elif not there:
                        report["named"] += 1
                        steps.append({"command": "faces.setName",
                                      "params": {"id": pid, "index": best, "name": face["name"]}})
                    else:
                        report["conflicts"].append((e["path"], face["name"], there))
                else:
                    report["added"] += 1
                    steps.append({"command": "photo.addRegion",
                                  "params": {"id": pid, "rect": face["rect"], "name": face["name"],
                                             "kind": "pet" if face.get("kind") == "pet" else "face"}})
    # names first: adding a face never moves the indexes of the faces already there
    steps.sort(key=lambda s: s["command"] != "faces.setName")
    return steps, report


def main():
    steps, report = plan()
    print(_("Faces already right: {ok} ; to name: {named} ; to add: {added} ; conflicts: {conflicts}",
            ok=report["ok"], named=report["named"], added=report["added"], conflicts=len(report["conflicts"])))
    if report["conflicts"]:
        write_csv("faces_conflicts.csv", ["photo", "name in LightCraft", "name here"], report["conflicts"])
    if report["missing"]:
        write_csv("faces_not_imported.csv", ["photo", "faces"],
                  [(e["path"], ", ".join(f["name"] for f in e["faces"])) for e in report["missing"]])
    if not APPLY:
        return dry_run_end()
    if not steps:
        return print(_("Nothing to do."))
    test = run(steps[:1])[0]
    if not test.get("ok"):
        print(_("{command} documentation in this version: {doc}",
                command=steps[0]["command"], doc=command_doc(steps[0]["command"])))
        sys.exit(_("STOP: the first change was refused ({error}).", error=test.get("error")))
    failed, done = 0, 1
    for batch in batches(steps[1:], 500):
        failed += sum(1 for x in run(batch) if not x.get("ok"))
        done += len(batch)
        print(_("  {done} / {total}  (refused: {failed})", done=done, total=len(steps), failed=failed))
    print(_("Done: {count} changes, {failed} refused. Then let the app index the faces "
            "(faces.index) so that recognition learns from them.", count=len(steps), failed=failed))


if __name__ == "__main__":
    main()
