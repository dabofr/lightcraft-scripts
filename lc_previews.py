# -*- coding: utf-8 -*-
r"""Builds the previews of the library's photos: STANDARD previews (grid thumbnail and loupe view,
library.buildPreviews) and/or SMART previews (compact proxies that keep photos editable and
exportable while their originals are offline, library.smartPreviews). Neither touches an original,
a sidecar or a metadata field: only the library's preview store is written.
   uv run lc_previews.py   then   uv run lc_previews.py --apply

Only what is missing is built: the app itself skips the standard previews that are already there
(and big enough), and the smart previews are checked photo by photo beforehand (photo.smartPreview),
so a second run costs next to nothing. A photo whose original is not on the disk is left out."""
import os
from lc_common import _, options, CONNECTED, APPLY, run, photos_by_folder, batches, dry_run_end

# ---------------------------------------------------------------------------------- settings
FOLDER = r"D:\Photos"     # folder to process, subfolders included
STANDARD = True            # standard previews (grid and loupe)
SMART = True               # smart previews (compact editable proxies)
# -------------------------------------------------------------------------------------------
options(globals())         # settings possibly given on the command line (GUI)
# through the open app each command must finish within 60 s: small batches there. Rendering is
# slow, reading and writing a proxy is faster.
BATCH_STANDARD = 20 if CONNECTED else 100
BATCH_SMART = 40 if CONNECTED else 200
BATCH_CHECK = 200 if CONNECTED else 1000


def counter(result, key):
    v = (result or {}).get(key, 0)
    return len(v) if isinstance(v, list) else (v if isinstance(v, int) else 0)


def photos_on_disk():
    """[(id)] of the photos of FOLDER whose original file exists (an offline original can be neither
    rendered nor turned into a proxy), and how many were left out."""
    ids, absent = [], 0
    for d, photos in photos_by_folder(FOLDER).items():
        for p in photos:
            if os.path.isfile(os.path.join(d, p["fileName"])):
                ids.append(p["id"])
            else:
                absent += 1
    return sorted(ids), absent


def missing_smart(ids):
    """The ids without a smart preview yet."""
    missing, done = [], 0
    for batch in batches(ids, BATCH_CHECK):
        rep = run([{"command": "photo.smartPreview", "params": {"id": i}} for i in batch])
        for i, x in zip(batch, rep):
            r = x.get("result") if x.get("ok") else None
            if not (isinstance(r, dict) and r.get("smartPreview")):
                missing.append(i)
        done += len(batch)
        print(_("  smart previews checked: {done} / {total}", done=done, total=len(ids)), flush=True)
    return missing


def build_standard(ids):
    total = {"done": 0, "failed": 0, "skipped": 0}
    done = 0
    for batch in batches(ids, BATCH_STANDARD):
        x = run([{"command": "library.buildPreviews",
                  "params": {"size": "standard", "ids": batch, "wait": True}}])[0]
        done += len(batch)
        if x.get("ok"):
            for k in total:
                total[k] += counter(x.get("result"), k)
        else:
            total["failed"] += len(batch)
            print(_("  batch FAILED: {error}", error=x.get("error")))
        print(_("  standard previews: {done} / {total}", done=done, total=len(ids)), flush=True)
    print(_("Standard previews: {done} built, {skipped} already there, {failed} failures.", **total))


def build_smart(ids):
    total = {"built": 0, "repaired": 0, "failed": 0}
    done = 0
    for batch in batches(ids, BATCH_SMART):
        x = run([{"command": "library.smartPreviews", "params": {"ids": batch}}])[0]
        done += len(batch)
        if x.get("ok"):
            for k in total:
                total[k] += counter(x.get("result"), k)
        else:
            total["failed"] += len(batch)
            print(_("  batch FAILED: {error}", error=x.get("error")))
        print(_("  smart previews: {done} / {total}", done=done, total=len(ids)), flush=True)
    print(_("Smart previews: {built} built, {repaired} repaired, {failed} failures.", **total))


def main():
    if not (STANDARD or SMART):
        raise SystemExit(_("STOP: no kind of preview chosen."))
    ids, absent = photos_on_disk()
    print(_("{count} photos with their original on the disk, {absent} left out (file not found).",
            count=len(ids), absent=absent))
    smart_ids = []
    if SMART:
        smart_ids = missing_smart(ids)
        print(_("Smart previews: {count} missing.", count=len(smart_ids)))
    if STANDARD:
        print(_("Standard previews: {count} photos would be examined. The app gives no per-photo state, so "
                "those already built cannot be counted beforehand: it skips them on its own.", count=len(ids)))
    if not APPLY:
        return dry_run_end()
    if STANDARD:
        build_standard(ids)
    if SMART:
        build_smart(smart_ids)


if __name__ == "__main__":
    main()
