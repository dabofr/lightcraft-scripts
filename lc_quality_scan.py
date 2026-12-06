# -*- coding: utf-8 -*-
r"""Image Quality Scanner on a folder (subfolders included) or the whole library: a 0..100 technical
score per photo (blur, noise, exposure, JPEG artifacts), kept on the photo for sorting, filtering
and smart albums. Optionally writes Pick / Reject flags and star ratings from the score; your own
flags and ratings are never touched unless OVERWRITE.
Dry run: counts the photos in scope and those never scored. Apply: scans in the app's background
(progress shown here), then lists the rejected ones in quality_rejected.csv. Works with Chromaforge open
or closed (closed needs 26.49.3+; ALLOW_CLOSED = False brings the refusal back).
    uv run lc_quality_scan.py   then   uv run lc_quality_scan.py --apply

Chromaforge 26.49.3 changed the scanner, which this script follows:
  - FACE_AWARE: sharpness is measured inside the detected face boxes (a portrait with a blurred
    background is no longer penalised); the app's default is on. Scores made with it are not on the
    same footing as older ones: decide once, and RESCAN if you want a uniform library.
  - JPEGs larger than 512 px no longer get the "compression artifacts" factor (it read a clean 100 on
    the 512 px thumbnail the scan uses, which inflated their scores). Photos scored by an older version
    with such a value are measured again by an « unscanned only » scan: that is RECHECK_OLD.
Chromaforge < 26.49.3 does not know these changes: FACE_AWARE is then ignored."""
import os
import sys
import time
from lc_common import (_, options, APPLY, CONNECTED, ROOT, run, one, batches, same_path, folder_filter,
                       write_csv, dry_run_end, marks_in, changed_marks, command_doc)

# ---------------------------------------------------------------------------------- settings
FOLDER = r"S:\Photos\Lightroom"   # folder to scan, subfolders included (the photos root = the whole library)
RESCAN = False       # True: also the photos already scored (their score is replaced)
ACCEPTED = 70        # score at or above which a photo is "accepted" (Pick)
REJECTED = 25        # score at or below which a photo is "rejected" (Reject)
APPLY_FLAGS = False  # write Pick / Reject onto photos you have not flagged
AUTO_RATE = False    # write the stars the score asks for onto photos you have not rated
OVERWRITE = False    # DANGER: also replace the flags and ratings you set yourself
FACE_AWARE = True    # sharpness measured on the faces (Chromaforge 26.49.3+; the app's own default is on)
RECHECK_OLD = True   # 26.49.3+: an unscanned-only scan also redoes the photos scored before the JPEG fix
ALLOW_CLOSED = True  # scan with Chromaforge closed (library opened directly): works since 26.49.3,
                     # before it measured nothing. False: refuse unless Chromaforge is open
# -------------------------------------------------------------------------------------------
options(globals())   # settings possibly given on the command line (GUI)


def scope():
    # a folder given is always honoured (even when it is the photos root chosen in the window, which may
    # be a part of the library): only an empty FOLDER means the whole library
    whole = not FOLDER
    flt = {} if whole else {"libraryFolder": folder_filter(os.path.normpath(FOLDER))}
    params = {"scope": "catalog"} if whole else {"scope": "folder", "path": os.path.normpath(FOLDER),
                                                  "subfolders": True}
    return whole, flt, params


def count(flt):
    return run([{"command": "catalog.query", "params": {"filter": flt, "limit": 1}}],
               tolerate_failures=False)[0]["result"]["total"]


def unscanned_stills(flt):
    """([photos never scored, videos left out], number of videos never scored)."""
    f = dict(flt, quality="unscanned")
    n = count(f)
    photos = []
    for off in range(0, n, 2000):
        photos += one("catalog.query", {"filter": f, "offset": off, "limit": 2000})["photos"]
    stills = [p for p in photos if p.get("kind") != "video"]
    return stills, len(photos) - len(stills)


def supports_face_aware():
    """Does the installed Chromaforge know `faceAware` (26.49.3+)? Read from its own command documentation."""
    return "faceAware" in command_doc("photo.qualityScan")


def main(deferred=None):
    """deferred: a DeferredSidecars of a calling chain, told which photos got new stars or flags."""
    if REJECTED >= ACCEPTED:
        sys.exit(_("STOP: REJECTED ({r}) must be below ACCEPTED ({a}).", r=REJECTED, a=ACCEPTED))
    whole, flt, params = scope()
    print(_("Scope: {scope}", scope=_("the whole library") if whole else FOLDER))
    total = count(flt)
    stills_before, videos = unscanned_stills(flt)
    unscanned = len(stills_before)
    print(_("{total} photos in scope, {unscanned} never scored; {todo} to measure.",
            total=total, unscanned=unscanned, todo=total if RESCAN else unscanned))
    if videos:
        print(_("({count} videos are never scored: the scanner only measures photos.)", count=videos))
    recheck = RECHECK_OLD and supports_face_aware()
    if recheck and not RESCAN:
        print(_("Chromaforge also redoes the photos scored before 26.49.3 with a JPEG compression value that "
                "is no longer measured: they are not counted above, the scan says how many it measured."))
    if not unscanned and not RESCAN and not recheck:
        return print(_("Nothing to do."))
    if OVERWRITE and (APPLY_FLAGS or AUTO_RATE):
        print(_("WARNING: OVERWRITE replaces the flags and ratings you set yourself."))
    if not APPLY:
        return dry_run_end()

    if not CONNECTED and not ALLOW_CLOSED:
        # Chromaforge 26.49, library opened directly: with `wait` the scan of more than a few photos
        # starts in the background and dies with the command (« done, 0 measured »). The open app works.
        # 26.49.3 reworked `wait` (real progress, 30 min limit) and it works: ALLOW_CLOSED is on by default.
        sys.exit(_("STOP: open Chromaforge (window visible) first, or switch ALLOW_CLOSED on: before "
                   "Chromaforge 26.49.3, its quality scan without the app stopped at once without "
                   "measuring anything."))
    params.update({"accepted": ACCEPTED, "rejected": REJECTED, "applyFlags": APPLY_FLAGS, "rescan": RESCAN,
                   "autoRate": AUTO_RATE, "overwriteMetadata": OVERWRITE})
    if supports_face_aware():
        params["faceAware"] = FACE_AWARE
        print(_("Face-aware sharpness: {state}.", state=_("on") if FACE_AWARE else _("off")))
    elif FACE_AWARE:
        print(_("(This Chromaforge version has no face-aware sharpness: the setting is ignored.)"))
    track = deferred is not None and not whole and (APPLY_FLAGS or AUTO_RATE)
    before = marks_in(FOLDER) if track else None
    if CONNECTED:
        busy = one("photo.qualityScan", {"status": True}) or {}
        if busy.get("active"):
            sys.exit(_("STOP: a quality scan is already running in Chromaforge ({measured} measured, {remaining} "
                       "left). Run this again when it has finished.", measured=busy.get("measured"),
                       remaining=busy.get("remaining")))
        # the app scans in its background (the window stays usable); progress is asked for here
        x = run([{"command": "photo.qualityScan", "params": params}])[0]
        if not x.get("ok"):
            sys.exit(_("STOP: photo.qualityScan refused: {error}", error=x.get("error")))
        r = x.get("result") or {}
        if r.get("started") or r.get("active"):
            while True:
                time.sleep(15)
                r = one("photo.qualityScan", {"status": True}) or {}
                if not r.get("active"):
                    break           # finished (or stopped by hand): the status then gives the last run
                print(_("  {measured} measured, {remaining} left", measured=r.get("measured", "?"),
                        remaining=r.get("remaining", "?")), flush=True)
    else:
        print(_("Scanning (library opened directly: the run ends with the scan)..."), flush=True)
        r = one("photo.qualityScan", dict(params, wait=True)) or {}
        if r.get("timedOut") or not r.get("measured"):
            print(_("WARNING: the scan with Chromaforge closed measured {measured} photos (done: {done}, "
                    "timed out: {timed}). If this is not what you expected, close nothing else, open "
                    "Chromaforge and run again: it resumes where it stopped.",
                    measured=r.get("measured", 0), done=r.get("done"), timed=bool(r.get("timedOut"))))
    left, _v = unscanned_stills(flt)
    if r.get("measured") is None:
        # the status after a background run does not always give the summary: counted from the catalogue
        if recheck or RESCAN:
            # photos measured again are not visible from the "never scored" count
            print(_("Done: {before} photos were never scored, {left} still are (photos measured again are "
                    "not counted here; see the activity row of Chromaforge).", before=unscanned, left=len(left)))
        else:
            print(_("Done: {measured} photos scored, {left} still never scored.",
                    measured=unscanned - len(left), left=len(left)))
    else:
        print(_("Done: {measured} measured — accepted {acc}, to review {pend}, rejected {rej}; "
                "flags written {flagged}, ratings written {rated}, failures {failed}.",
                measured=r.get("measured"), acc=r.get("accepted"), pend=r.get("pending"), rej=r.get("rejected"),
                flagged=r.get("flagged"), rated=r.get("rated"), failed=r.get("failed")))
    if left:
        write_csv("quality_failed.csv", ["id", "file", "format"], [(p["id"], p["fileName"], p.get("format")) for p in left])
        print(_("{count} photos could not be scored (unreadable file?): see quality_failed.csv; the app's "
                "activity row gives the reason.", count=len(left)))
    if track:
        changed = changed_marks(before, marks_in(FOLDER))
        deferred.add(changed)
        print(_("{count} photos with new stars or flags: their sidecars are written at the end.",
                count=len(changed)))

    rejected = []
    n = count(dict(flt, quality="rejected"))
    for off in range(0, n, 2000):
        res = one("catalog.query", {"filter": dict(flt, quality="rejected"), "offset": off, "limit": 2000})
        rejected += res["photos"]
    write_csv("quality_rejected.csv", ["file", "captured", "rating", "flag"],
              [(p["fileName"], p.get("captured"), p.get("rating"), p.get("flag")) for p in rejected])
    print(_("In Chromaforge: sort by Quality, or filter Quality = rejected, to review them."))


if __name__ == "__main__":
    main()
