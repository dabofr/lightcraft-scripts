# -*- coding: utf-8 -*-
r"""Writes the named faces exported by lc_faces_export.py into the photos' XMP sidecars, as standard
MWG face regions (the format Lightroom, digiKam, Chromaforge... read), with ExifTool: the faces then
live next to the photos, whatever the app. The originals are never touched. The regions already in
a sidecar (old Lightroom ones, for example) are REPLACED by those of the export; nothing else in
the sidecar changes. A missing sidecar is created.
Sidecar chosen as the apps name them: a raw (RAF, DNG...) -> NAME.xmp; a JPG -> NAME.JPG.xmp, or
NAME.xmp when it has no raw twin and only that one exists.
Before writing, every sidecar that will change is copied into a zip in the output folder.
    uv run lc_faces_to_xmp.py --selftest   FIRST: on copies of two photos (one turned, one raw),
                                           checks that Chromaforge reads the regions back in place
    uv run lc_faces_to_xmp.py              dry run
    uv run lc_faces_to_xmp.py --apply"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from lc_common import _, options, APPLY, CONNECTED, OUTPUT_DIR, output, run, batches, write_csv, dry_run_end

# ---------------------------------------------------------------------------------- settings
EXIFTOOL = r"C:\Program Files\Advanced Renamer\ExifTool\exiftool.exe"
EXPORT_FILE = ""     # file written by lc_faces_export.py; empty = the most recent one in the output folder
FOLDER = ""          # only the photos under this folder; empty = the whole export
FOLDERS = []         # or under any of these folders (several); empty = FOLDER only / the whole export
SELFTEST = False     # True: only the self-test on copies of two photos (same as --selftest)
RESYNC = True        # after writing: Chromaforge writes the same sidecars again (merge, regions kept) so
                     # that it does not re-read them on its own, which would drop the ignored faces
# -------------------------------------------------------------------------------------------
options(globals())   # settings possibly given on the command line (GUI)

SELFTEST = SELFTEST or "--selftest" in sys.argv
RAW = (".raf", ".dng", ".nef", ".cr2", ".cr3", ".arw", ".orf", ".rw2", ".pef", ".srw")
VIDEO = (".mov", ".mp4", ".m4v", ".avi", ".mts", ".m2ts", ".3gp")
IGNORED_TYPE = "IgnoredFace"                 # mwg-rs:Type of the ignored faces written in the sidecars
IGNORED_NOTE = "Ignored in Chromaforge"      # their mwg-rs:Description
_listing = {}


def export_file():
    if EXPORT_FILE:
        return EXPORT_FILE
    found = sorted(glob.glob(os.path.join(OUTPUT_DIR, "faces_*.json")), key=os.path.getmtime)
    if not found:
        sys.exit(_("STOP: no faces_*.json in the output folder: run lc_faces_export.py first."))
    return found[-1]


def export_source():
    with open(export_file(), encoding="utf-8") as f:
        return json.load(f).get("source")


def resync(ids):
    """Chromaforge writes the same sidecars again from its catalogue (it merges: the regions written
    above stay). The photos are then in sync: Chromaforge no longer sees a sidecar changed on disk, so it
    neither re-reads it on its own (which would drop the IGNORED faces of the catalogue, absent from
    the sidecar) nor counts it as a conflict."""
    if not ids:
        return
    print(_("Chromaforge writes the {count} sidecars again, to mark them in sync...", count=len(ids)))
    written = failed = 0
    for batch in batches(sorted(set(ids)), 50 if CONNECTED else 500):
        x = run([{"command": "photo.saveMetadataToFile", "params": {"ids": batch, "confirmed": True}}])[0]
        r = x.get("result") or {}
        written += len(r.get("written") or [])
        failed += len(r.get("failed") or []) if x.get("ok") else len(batch)
    print(_("In sync again: {written} sidecars, {failed} failures.", written=written, failed=failed))


def entries():
    path = export_file()
    print(_("Export file: {path}", path=os.path.relpath(path, OUTPUT_DIR)))
    with open(path, encoding="utf-8") as f:
        result = json.load(f)["photos"]
    scope = FOLDERS or ([FOLDER] if FOLDER else [])
    if scope:
        prefix = tuple(os.path.normcase(os.path.normpath(f)) + os.sep for f in scope)
        result = [e for e in result if os.path.normcase(os.path.normpath(e["path"])).startswith(prefix)]
    return result


def names_in(folder):
    """{lower-case file name: (modification time, size)} of a folder: one listing per folder, fast on
    an external disk (on Windows the listing gives the dates and sizes without opening the files)."""
    if folder not in _listing:
        try:
            with os.scandir(folder) as it:
                _listing[folder] = {d.name.lower(): (d.stat().st_mtime_ns, d.stat().st_size) for d in it}
        except OSError:
            _listing[folder] = None
    return _listing[folder]


def stamp(path):
    """(modification time, size) of a file, from the folder listing."""
    return (names_in(os.path.dirname(path)) or {}).get(os.path.basename(path).lower())


def on_disk(path):
    here = names_in(os.path.dirname(path))
    return bool(here) and os.path.basename(path).lower() in here


def sidecar_for(path):
    """(sidecar path, exists) following the naming of the existing sidecars."""
    folder, name = os.path.split(path)
    base, ext = os.path.splitext(name)
    here = names_in(folder) or set()
    full, stem = name + ".xmp", base + ".xmp"
    if ext.lower() in VIDEO:     # a video never takes NAME.xmp: that one belongs to its photo (Live Photos)
        pick = full
    elif ext.lower() in RAW:
        pick = full if (full.lower() in here and stem.lower() not in here) else stem
    elif full.lower() in here:
        pick = full
    else:
        twin = any((base + e).lower() in here for e in RAW)
        pick = stem if (not twin and stem.lower() in here) else full
    return os.path.join(folder, pick), pick.lower() in here


def esc(value):
    """Escapes a value inside an ExifTool structure."""
    value = str(value)
    for c in "|,]}":
        value = value.replace(c, "|" + c)
    return value


def region_info(entry):
    """The ExifTool assignment of the photo's MWG regions (boxes: centre + size, normalized)."""
    regions = []
    for f in entry["faces"]:
        r = f["rect"]
        area = "Area={X=%.6f,Y=%.6f,W=%.6f,H=%.6f,Unit=normalized}" % (
            (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2, r["x1"] - r["x0"], r["y1"] - r["y0"])
        if f.get("kind") == "ignored":
            # MWG has no "ignored" type: a type of our own (written raw with #, ExifTool's list does not
            # know it), which Chromaforge keeps as an "other" region: not a face, never detected again
            regions.append("{%s,Type#=%s,Description=%s}" % (area, IGNORED_TYPE, esc(IGNORED_NOTE)))
        else:
            regions.append("{%s,Name=%s,Type=%s}" % (area, esc(f["name"]), "Pet" if f.get("kind") == "pet" else "Face"))
    dims = ""
    if entry.get("width") and entry.get("height"):
        dims = "AppliedToDimensions={W=%d,H=%d,Unit=pixel}," % (entry["width"], entry["height"])
    return "-XMP-mwg-rs:RegionInfo={%sRegionList=[%s]}" % (dims, ",".join(regions))


def exiftool(blocks, extra=()):
    """blocks: [([arguments], file)], run by one ExifTool process -> CompletedProcess."""
    with tempfile.NamedTemporaryFile("w", suffix=".args", delete=False, encoding="utf-8") as f:
        for i, (args, path) in enumerate(blocks):
            if i:
                f.write("-execute\n")
            for a in args:
                f.write(a + "\n")
            f.write(path + "\n")
        argfile = f.name
    try:
        return subprocess.run([EXIFTOOL, "-charset", "filename=utf8", "-@", argfile, "-common_args",
                               "-charset", "filename=utf8", "-m"] + list(extra),
                              capture_output=True, encoding="utf-8", errors="replace")
    finally:
        os.unlink(argfile)


def overlap(a, b):
    w = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
    h = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a["x1"] - a["x0"]) * (a["y1"] - a["y0"]) + (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]) - inter)


def _region_key(name, kind, x, y, w, h):
    """One region in a comparable form: boxes rounded to a thousandth (rounding noise is no change)."""
    return (str(name or "").strip(), str(kind or "Face").strip().lower(),
            round(float(x), 3), round(float(y), 3), round(float(w), 3), round(float(h), 3))


def expected(entry):
    """The regions the export wants in the sidecar, sorted."""
    kinds = {"pet": "pet", "ignored": IGNORED_TYPE}
    return sorted(_region_key(f["name"], kinds.get(f.get("kind"), "face"),
                              (f["rect"]["x0"] + f["rect"]["x1"]) / 2, (f["rect"]["y0"] + f["rect"]["y1"]) / 2,
                              f["rect"]["x1"] - f["rect"]["x0"], f["rect"]["y1"] - f["rect"]["y0"])
                  for f in entry["faces"])


def same_regions(have, want, tolerance=0.002):
    """Same names and types, and boxes equal within 0.2 % of the picture: a value written as 0.0465 and
    read back as 0.046499 is no change (strict equality after rounding would see one)."""
    if have is None or len(have) != len(want):
        return False
    for a, b in zip(have, want):
        if len(a) != 6 or a[0] != b[0] or a[1] != b[1]:
            return False
        if any(abs(x - y) > tolerance for x, y in zip(a[2:], b[2:])):
            return False
    return True


CACHE = os.path.join(OUTPUT_DIR, ".state", "faces_xmp_cache.json")


def load_cache():
    try:
        with open(CACHE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_cache(cache):
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    tmp = CACHE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    os.replace(tmp, CACHE)


def current_regions(paths, cache):
    """{sidecar (normcase): its MWG regions, sorted}. A sidecar unchanged since the last run (same date
    and size) is taken from the cache; only the others are read with ExifTool, 2000 per call."""
    result, to_read = {}, []
    for p in paths:
        key = os.path.normcase(os.path.normpath(p))
        st = stamp(p)
        hit = cache.get(key)
        if st and hit and list(st) == hit[0]:
            result[key] = [tuple(r) for r in hit[1]]
        else:
            to_read.append(p)
    print(_("{cached} sidecars unchanged since the last run, {read} to read.",
            cached=len(paths) - len(to_read), read=len(to_read)), flush=True)
    paths = to_read
    for i, batch in enumerate(batches(paths, 2000)):
        lst = os.path.join(tempfile.gettempdir(), "lc_faces_read.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.write("\n".join(batch))
        r = subprocess.run([EXIFTOOL, "-charset", "filename=utf8", "-j", "-struct", "-n",
                            "-XMP-mwg-rs:RegionInfo", "-@", lst],
                           capture_output=True, encoding="utf-8", errors="replace")
        os.unlink(lst)
        try:
            items = json.loads(r.stdout or "[]")
        except ValueError:
            items = []
        for x in items:
            regions = []
            for g in ((x.get("RegionInfo") or {}).get("RegionList") or []):
                a = g.get("Area") or {}
                try:
                    regions.append(_region_key(g.get("Name"), g.get("Type"), a["X"], a["Y"], a["W"], a["H"]))
                except (KeyError, TypeError, ValueError):
                    regions.append(("?",))      # an unreadable region: the sidecar is rewritten
            key = os.path.normcase(os.path.normpath(x["SourceFile"]))
            result[key] = sorted(regions)
            st = stamp(x["SourceFile"])
            if st and ("?",) not in regions:
                cache[key] = [list(st), result[key]]
        print(_("  {done} / {total} sidecars read", done=min((i + 1) * 2000, len(paths)), total=len(paths)), flush=True)
    return result


def selftest():
    """Copies a turned JPG and a raw of the export into a temporary folder, writes their regions,
    has Chromaforge import the copies, compares the boxes it reads with the export, then removes
    the copies from the library and from the disk. The originals and their sidecars are not touched."""
    ex = [e for e in entries() if on_disk(e["path"])]
    jpgs = [e for e in ex if os.path.splitext(e["path"])[1].lower() in (".jpg", ".jpeg")][:400]
    turned = None
    if jpgs:
        lst = os.path.join(tempfile.gettempdir(), "lc_selftest_list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.write("\n".join(e["path"] for e in jpgs))
        r = subprocess.run([EXIFTOOL, "-charset", "filename=utf8", "-j", "-n", "-Orientation", "-@", lst],
                           capture_output=True, encoding="utf-8", errors="replace")
        os.unlink(lst)
        orient = {os.path.normcase(os.path.normpath(x["SourceFile"])): x.get("Orientation")
                  for x in json.loads(r.stdout or "[]")}
        turned = next((e for e in jpgs if orient.get(os.path.normcase(os.path.normpath(e["path"]))) in (3, 6, 8)), None)
    raw = next((e for e in ex if os.path.splitext(e["path"])[1].lower() in RAW), None)
    samples = [e for e in (turned, raw) if e]
    if not samples:
        sys.exit(_("STOP: no photo of the export found on disk for the test."))
    if not turned:
        print(_("No turned JPG among the first photos: only a raw is tested."))

    root = os.path.join(tempfile.gettempdir(), "lc_selftest")
    shutil.rmtree(root, ignore_errors=True)
    copies = []
    for i, e in enumerate(samples):
        folder = os.path.join(root, str(i))
        os.makedirs(folder)
        dst = os.path.join(folder, "selftest_" + os.path.basename(e["path"]))
        shutil.copyfile(e["path"], dst)
        with open(dst, "ab") as f:      # a different file for the duplicate check, same picture
            f.write(b"\0" * 16)
        copy = dict(e, path=dst)
        side, _x = sidecar_for(dst)
        r = exiftool([([region_info(copy)], side)])
        if not os.path.exists(side):
            print(r.stdout, r.stderr)
            sys.exit(_("STOP: ExifTool did not write {path}.", path=side))
        copies.append((e, copy, folder))

    ids = []
    try:
        x = run([{"command": "library.import", "params": {"paths": [root]}}])[0]
        if not x.get("ok"):
            sys.exit(_("STOP: library.import refused: {error}", error=x.get("error")))
        verdict = True
        for e, copy, folder in copies:
            q = run([{"command": "catalog.query",
                      "params": {"filter": {"libraryFolder": folder.replace("\\", "/")}, "limit": 5}}])[0]
            photos = (q.get("result") or {}).get("photos") or []
            if not photos:
                print(_("  {name}: not imported ({result})", name=os.path.basename(e["path"]), result=x.get("result")))
                verdict = False
                continue
            pid = photos[0]["id"]
            ids.append(pid)
            info = run([{"command": "photo.inspect", "params": {"id": pid}}])[0].get("result") or {}
            read = [g for g in (info.get("meta") or {}).get("regions") or [] if g.get("name")]
            print(_("  {name} (orientation {o}): {n} faces written, {m} read back",
                    name=os.path.basename(e["path"]), o=(info.get("develop") or {}).get("orientation"),
                    n=len(e["faces"]), m=len(read)))
            for f in e["faces"]:
                if not f.get("name"):
                    continue
                best = max((overlap(f["rect"], g["rect"]) for g in read if g["name"] == f["name"]), default=0.0)
                ok = best >= 0.9
                verdict = verdict and ok
                print("     %s %-20s %3d %%" % ("OK " if ok else "!! ", f["name"], round(best * 100)))
                if not ok:
                    print("        " + _("export: {a}", a=f["rect"]))
                    print("        " + _("read  : {b}", b=[g["rect"] for g in read if g["name"] == f["name"]]))
        print(_("TEST PASSED: the regions come back in place.") if verdict else
              _("TEST FAILED: do NOT run --apply; send the lines above to Claude."))
    finally:
        if ids:
            run([{"command": "photo.removeFromCatalog", "params": {"ids": ids}}])
        run([{"command": "library.removeFolder", "params": {"path": root}}])
        shutil.rmtree(root, ignore_errors=True)


def main():
    if not os.path.isfile(EXIFTOOL):
        sys.exit(_("STOP: ExifTool not found at {path}. Set EXIFTOOL at the top of the script.", path=EXIFTOOL))
    if SELFTEST:
        return selftest()
    plan, gone, seen = [], [], {}
    for e in entries():
        if not on_disk(e["path"]):
            gone.append(e)
            continue
        side, exists = sidecar_for(e["path"])
        key = os.path.normcase(side)
        if key in seen:              # two photos sharing one sidecar (a raw and a DNG of the same name)
            if len(e["faces"]) > len(plan[seen[key]][0]["faces"]):
                plan[seen[key]] = (e, side, exists)
            continue
        seen[key] = len(plan)
        plan.append((e, side, exists))
    if gone:
        write_csv("faces_xmp_not_found.csv", ["photo"], [(e["path"],) for e in gone])

    # only the sidecars whose face regions really differ from the export
    print(_("Reading the face regions already in {count} sidecars...", count=sum(1 for p in plan if p[2])))
    cache = load_cache()
    current = current_regions([side for e, side, exists in plan if exists], cache)
    save_cache(cache)           # kept even after a dry run: the apply run reads only what changed since
    def up_to_date(p):
        return p[2] and same_regions(current.get(os.path.normcase(os.path.normpath(p[1]))), expected(p[0]))
    same = [p for p in plan if up_to_date(p)]
    plan = [p for p in plan if not up_to_date(p)]
    create = sum(1 for p in plan if not p[2])
    print(_("{photos} photos with named faces on disk: {same} sidecars already up to date, {update} to "
            "update, {create} to create; {gone} photos not found",
            photos=len(plan) + len(same), same=len(same), update=len(plan) - create, create=create, gone=len(gone)))
    if not plan:
        return print(_("Nothing to do."))
    if not APPLY:
        return dry_run_end()

    backup = output("xmp_backup.zip")
    with zipfile.ZipFile(backup, "w", zipfile.ZIP_DEFLATED) as z:
        for e, side, exists in plan:
            if exists:
                z.write(side, os.path.splitdrive(side)[1].lstrip("\\/"))
    print(_("Sidecars saved before writing: {count}", count=len(plan) - create))

    done, errors = 0, []
    for batch in batches(plan, 500):
        r = exiftool([([region_info(e)], side) for e, side, _x in batch], ["-overwrite_original"])
        done += r.stdout.count("1 image files updated") + r.stdout.count("1 image files created")
        if r.stderr.strip():
            errors.append(r.stderr.strip())
        print(_("  {done} / {total} sidecars written", done=done, total=len(plan)))
    if RESYNC and export_source() == "library":
        resync([e["id"] for e, _s, _x in plan if e.get("id") is not None])
    # the sidecars just written now hold the export's regions: remember them with their new date
    for e, side, _x in plan:
        try:
            st = os.stat(side)
        except OSError:
            continue
        before = stamp(side)            # the folder listing was made before the writing
        if before and before[0] == st.st_mtime_ns:
            continue                    # not rewritten (an ExifTool error): read again next time
        cache[os.path.normcase(os.path.normpath(side))] = [[st.st_mtime_ns, st.st_size], expected(e)]
    save_cache(cache)
    if errors:
        with open(output("faces_xmp_errors.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(errors))
    print(_("Done: {done} sidecars written out of {total}.", done=done, total=len(plan)))


if __name__ == "__main__":
    main()
