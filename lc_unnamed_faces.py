# -*- coding: utf-8 -*-
"""Deals with the UNNAMED faces of a folder (or of the whole library). Named faces are never touched.
ACTION:
  "ignore" (default) the faces are ignored: kept in the catalogue, never detected again, left out of
           People and of the unnamed faces. Can be undone (faces.ignore with ignored: false).
  "remove" the regions are deleted. Face detection may find them again later, and reading the
           sidecar brings back those that came from it.
Already ignored faces are not listed by the app, so a second run only finds the new ones.
Changes the catalogue only (sidecars untouched).   uv run lc_unnamed_faces.py   then   --apply"""
import json
import os
import sys
from lc_common import (_, options, APPLY, run, one, batches, command_doc, dry_run_end, folder_filter, PAGE,
                       catalog_seq, save_plan, load_plan, forget_plan)

# ---------------------------------------------------------------------------------- settings
FOLDER = ""                # only the photos of this folder (subfolders included); empty = whole library
ACTION = "ignore"          # "ignore" or "remove"
ONLY_DETECTED = True       # True: only "Detected by ..." regions; False: every region without a name
# -------------------------------------------------------------------------------------------
options(globals())         # settings possibly given on the command line (GUI)


def photo_id(face):
    for k in ("photo", "photoId", "photo_id", "id"):
        if isinstance(face.get(k), int):
            return face[k]
    return None


def photos_in(folder):
    """Ids of the photos with a face region in this folder (subfolders included)."""
    flt = {"faces": "1+", "libraryFolder": folder_filter(os.path.normpath(folder))}
    total = one("catalog.query", {"filter": flt, "limit": 1})["total"]
    ids = set()
    steps = [{"command": "catalog.query", "params": {"filter": flt, "offset": o, "limit": PAGE}}
             for o in range(0, total, PAGE)]
    for x in run(steps, tolerate_failures=False):
        ids.update(p["id"] for p in x["result"]["photos"])
    return ids


def regions_to_treat(photos):
    """{photo: [index of each unnamed region to treat]}, read in batches of 200."""
    plan, done = {}, 0
    for batch in batches(photos, 200):
        rep = run([{"command": "photo.inspect", "params": {"id": p}} for p in batch])
        for pid, x in zip(batch, rep):
            regs = (((x.get("result") or {}).get("meta") or {}).get("regions")) or []
            idx = []
            for i, r in enumerate(regs):
                if (r.get("name") or "").strip() or "ignored" in (r.get("kind") or "").lower():
                    continue
                if ONLY_DETECTED and not (r.get("description") or "").startswith("Detected by"):
                    continue
                idx.append(i)
            if idx:
                plan[pid] = idx
        done += len(batch)
        print(_("  read: {done} / {total}", done=done, total=len(photos)), flush=True)
    return plan


def make_steps(plan):
    if ACTION == "remove":
        # from the last index to the first, so the remaining indexes do not shift
        return [{"command": "photo.removeRegion", "params": {"id": p, "index": i}}
                for p, idx in plan.items() for i in sorted(idx, reverse=True)]
    faces = [{"photo": p, "index": i} for p, idx in plan.items() for i in idx]
    # the first face alone (checked), then the rest by 500 faces per command (one undo step each)
    return [{"command": "faces.ignore", "params": {"faces": faces[:1]}}] + \
           [{"command": "faces.ignore", "params": {"faces": b}} for b in batches(faces[1:], 500)]


def check_test(step):
    """After the first ignore: the face must be ignored in the catalogue."""
    f = step["params"]["faces"][0]
    reg = ((one("photo.inspect", {"id": f["photo"]}) or {}).get("meta") or {}).get("regions") or []
    g = reg[f["index"]] if f["index"] < len(reg) else {}
    if "ignored" not in json.dumps(g, ensure_ascii=False).lower():
        sys.exit(_("STOP: the test face is not as expected: {region}", region=g))
    print(_("Test face OK (ignored)."))


def treat(steps):
    if not steps:
        return print(_("Nothing to do."))
    command = steps[0]["command"]
    test = run(steps[:1])[0]
    if not test.get("ok"):
        print(_("{command} documentation in this version: {doc}", command=command, doc=command_doc(command)))
        sys.exit(_("STOP: the first change was refused ({error}).", error=test.get("error")))
    if command == "faces.ignore":
        check_test(steps[0])
    failed = 0
    for batch in batches(steps[1:], 500 if command == "photo.removeRegion" else 20):
        failed += sum(1 for x in run(batch) if not x.get("ok"))
    left = (one("faces.unnamed", {"limit": 1, "budgetMs": 0}) or {}).get("total")
    print(_("Done: {count} commands ({action}), {failed} refused. Unnamed faces left: {left}",
            count=len(steps), action=_("ignore") if ACTION == "ignore" else _("remove"), failed=failed,
            left=left))
    if left and command == "photo.removeRegion":
        print(_("Some are left: run the script again (a removal does not always succeed the first time)."))


def main():
    if ACTION not in ("ignore", "remove"):
        sys.exit(_("STOP: ACTION must be \"ignore\" or \"remove\", not {value}.", value=ACTION))
    key = {"only_detected": ONLY_DETECTED, "action": ACTION, "folder": FOLDER}
    plan_saved = load_plan("lc_unnamed_faces", key)
    if plan_saved:
        treat(plan_saved["steps"])
        return forget_plan("lc_unnamed_faces", key)
    seq = catalog_seq()
    # without an explicit limit, the app returns only 600
    state = one("faces.unnamed", {"limit": 100000, "budgetMs": 0}) or {}
    faces = state.get("faces") or []
    print(_("Unnamed faces: {count}", count=state.get("total")))
    if not faces:
        return print(_("Nothing to do."))
    photos = sorted({photo_id(f) for f in faces} - {None})
    if not photos:
        print(json.dumps(faces[0], ensure_ascii=False)[:600])
        sys.exit(_("STOP: format of faces.unnamed not recognised."))
    if FOLDER:
        inside = photos_in(FOLDER)
        photos = [p for p in photos if p in inside]
        faces = [f for f in faces if photo_id(f) in inside]
        print(_("In {folder}: {faces} unnamed faces on {photos} photos.", folder=FOLDER, faces=len(faces),
                photos=len(photos)))
        if not photos:
            return print(_("Nothing to do."))
    if ONLY_DETECTED:
        plan = regions_to_treat(photos)
    else:            # every unnamed face listed by the app: no need to read the photos
        plan = {}
        for f in faces:
            if photo_id(f) is not None and isinstance(f.get("index"), int):
                plan.setdefault(photo_id(f), []).append(f["index"])
    total = sum(len(v) for v in plan.values())
    print(_("{regions} regions to {action} on {photos} photos", regions=total,
            action=_("ignore") if ACTION == "ignore" else _("remove"), photos=len(plan)))
    steps = make_steps(plan) if total else []
    if not APPLY:
        save_plan("lc_unnamed_faces", key, seq, steps, {"regions": total})
        return dry_run_end()
    treat(steps)
    forget_plan("lc_unnamed_faces", key)


if __name__ == "__main__":
    main()
