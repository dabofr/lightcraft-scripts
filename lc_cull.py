# -*- coding: utf-8 -*-
r"""Assisted Culling on a folder (subfolders included, each one on its own): groups the look-alike
shots taken close together (bursts, several tries of one subject), scores each photo for focus,
clipping, eyes open (faces known), aesthetic, marks the sharpest of each group and suggests stars and
a Pick / Reject flag. Scores are always kept on the photos (smart albums, sorting).
Dry run: scores and groups only, no flag or rating written, and cull_plan.csv lists every photo with
what is suggested. Apply: also writes what you chose below onto photos you have not flagged or rated
yourself (never over your own flags and ratings).
Big folders: close Chromaforge first (the library is then opened directly, without freezing the app).
    uv run lc_cull.py   then   uv run lc_cull.py --apply"""
import os
import sys
from lc_common import _, options, APPLY, CONNECTED, run, photos_by_folder, relative, write_csv, dry_run_end, \
    batches, changed_marks, marks_in

# ---------------------------------------------------------------------------------- settings
FOLDER = r"S:\Photos\Lightroom"   # folder to cull, subfolders included (each folder on its own)
MODE = "scores"      # "scores": only the scores (focus, clipping, eyes open, aesthetic...), never a flag or
                     #           a star, even applied; "write": also what the boxes below ask for
BURST_GAP = 10       # seconds: shots further apart are never the same group
SIMILARITY = 93      # % of resemblance for "the same scene" (93 = the app's default)
RESCAN = False       # False: a folder whose photos all have their culling scores already is skipped
                     # (unless flags or stars are to be written); a folder with new photos is analysed
                     # whole again, since its groups may change
REJECT_BELOW = 0     # sharpness 0..100 under which a photo is rejected (0 = never)
PICK_BEST = False    # flag the best of each group as Pick
APPLY_FLAGS = False  # write the suggested Pick / Reject flags
APPLY_RATINGS = False  # write the suggested stars
# -------------------------------------------------------------------------------------------
options(globals())   # settings possibly given on the command line (GUI)


def has_cull_score(x):
    """True when a photo.inspect reply holds a culling score (analysis.cull_score in 26.49)."""
    a = (x or {}).get("analysis") or {}
    return a.get("cull_score", a.get("cullScore")) is not None


def already_scored(ids):
    """Ids among these that already carry a culling score."""
    done = set()
    for batch in batches(ids, 200):
        rep = run([{"command": "photo.inspect", "params": {"id": i}} for i in batch])
        done.update(i for i, x in zip(batch, rep) if has_cull_score(x.get("result")))
    return done


def main(deferred=None):
    """deferred: a DeferredSidecars of a calling chain, told which photos got new stars or flags."""
    if MODE not in ("scores", "write"):
        sys.exit(_("STOP: MODE must be \"scores\" or \"write\", not {value}.", value=MODE))
    write = APPLY and MODE == "write"
    if MODE == "scores":
        print(_("Mode: scores only — no flag and no star is written, even applied."))
    elif not (PICK_BEST or APPLY_FLAGS or APPLY_RATINGS or REJECT_BELOW):
        print(_("Mode « write », but no box is checked: only the scores will be kept."))
    if CONNECTED:
        print(_("Chromaforge is open: each folder is analysed in the app, which does not respond meanwhile. "
                "For a big folder, close it first."))
    # explicit "no" by default: nothing written unless the mode and the boxes say so
    params = {"burstGap": BURST_GAP, "similarity": SIMILARITY / 100.0,
              "pickBest": False, "applyFlags": False, "applyRatings": False}
    if write:
        params.update({"pickBest": PICK_BEST, "applyFlags": APPLY_FLAGS, "applyRatings": APPLY_RATINGS})
        if REJECT_BELOW:
            params["rejectBelow"] = REJECT_BELOW
    rows, totals = [], {"photos": 0, "groups": 0, "rejected": 0, "picked": 0, "rated": 0, "flagged": 0}
    skipped = 0
    for folder, photos in sorted(photos_by_folder(FOLDER).items()):
        stills = [p for p in photos if p.get("kind") != "video"]
        if not stills:
            continue
        names = {p["id"]: p["fileName"] for p in stills}
        if not RESCAN and not write:
            done = already_scored(list(names))
            if len(done) == len(names):
                skipped += 1
                print(_("  {folder}: already analysed ({photos} photos), skipped", folder=relative(folder),
                        photos=len(stills)), flush=True)
                continue
            if done:
                print(_("  {folder}: {new} new photos out of {photos}, the whole folder is analysed again",
                        folder=relative(folder), new=len(names) - len(done), photos=len(stills)), flush=True)
        x = run([{"command": "photo.analyze", "params": dict(params, ids=list(names))}])[0]
        if not x.get("ok"):
            print(_("  {folder}: refused ({error})", folder=relative(folder), error=x.get("error")))
            continue
        if write and deferred is not None:
            # stars and flags go into the sidecar: the chain writes those of the photos really changed
            before = {p["id"]: (p.get("rating"), p.get("flag")) for p in stills}
            after = {i: m for i, m in marks_in(folder).items() if i in names}
            deferred.add(changed_marks(before, after))
        r = x["result"]
        for k in totals:
            v = len(stills) if k == "photos" else r.get(k, 0)
            totals[k] += v if isinstance(v, int) else len(v or [])
        for p in r.get("photos") or []:
            rows.append((relative(folder), names.get(p["id"], p["id"]), p.get("group"), "x" if p.get("best") else "",
                         round(p.get("sharpness") or 0), p.get("clipped"), p.get("eyesOpen"),
                         round(p.get("aesthetic") or 0, 2), round(p.get("cullScore") or 0, 2),
                         p.get("suggestedStars"), p.get("suggestedFlag")))
        print(_("  {folder}: {photos} photos, {groups} groups", folder=relative(folder), photos=len(stills),
                groups=r.get("groups") if isinstance(r.get("groups"), int) else len(r.get("groups") or [])), flush=True)
    write_csv("cull_plan.csv", ["folder", "file", "group", "best of group", "sharpness", "clipped", "eyes open",
                                "aesthetic", "cull score", "suggested stars", "suggested flag"], rows)
    print(_("Done: {photos} photos, {groups} groups; rejected {rejected}, picked {picked}, flags written "
            "{flagged}, ratings written {rated}.", **totals))
    if skipped:
        print(_("{count} folders already analysed were skipped (not in cull_plan.csv). To analyse them "
                "again, tick « Analyse again ».", count=skipped))
    if not APPLY:
        return dry_run_end()


if __name__ == "__main__":
    main()
