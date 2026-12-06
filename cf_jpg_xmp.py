# -*- coding: utf-8 -*-
"""Recreates the XMP sidecar of a companion JPG (NAME.JPG.xmp) from its raw's sidecar, without the
development settings (Chromaforge's lc:settings and Adobe's crs:), which would make no sense on an
already processed JPG. Everything else is copied as is: keywords, rating, flag, places, title,
GPS, face regions. Never touches a JPG nor the raw's sidecar; does not need Chromaforge.
   uv run cf_jpg_xmp.py            dry run: lists what would be written
   uv run cf_jpg_xmp.py --apply    writes the NAME.JPG.xmp files
The raw's sidecar is NAME.xmp or NAME.RAF.xmp (the most recent one if both exist).
Writes jpg_xmp_plan.csv."""
import os
import re
import sys
from xml.dom import minidom
import lc_common as C
from lc_common import _, options, write_csv, APPLY, dry_run_end

# ---------------------------------------------------------------------------------- settings
FOLDER = r"D:\Photos"     # folder to process, subfolders included
OVERWRITE = False          # True: replace a NAME.JPG.xmp that already exists
# -------------------------------------------------------------------------------------------
# settings possibly given on the command line (GUI); read as a module so that the line about the
# link to the library is not printed: this script never opens the library
_g = {"__name__": "cf_jpg_xmp", "FOLDER": FOLDER, "OVERWRITE": OVERWRITE}
options(_g)
FOLDER, OVERWRITE = _g["FOLDER"], _g["OVERWRITE"]
if any(a.startswith("--FOLDER=") or a.startswith("--OVERWRITE=") for a in sys.argv):
    print(_("Settings given: {settings}", settings="FOLDER = %s, OVERWRITE = %s" % (FOLDER, OVERWRITE)))


def relative(folder):
    try:
        return C.relative(folder)
    except ValueError:      # another drive than the photos' root
        return folder

RAW_EXT = {".raf", ".nef", ".cr2", ".cr3", ".dng", ".arw", ".orf", ".rw2", ".pef", ".srw"}
JPG_EXT = {".jpg", ".jpeg"}

# development settings: Adobe's crs: (attributes, elements with their content) and lc:settings
DEV = [
    re.compile(r"\s+crs:[\w.-]+\s*=\s*(\"[^\"]*\"|'[^']*')"),
    re.compile(r"\s*<crs:([\w.-]+)\b[^>]*/>"),
    re.compile(r"\s*<crs:([\w.-]+)\b[^>]*>.*?</crs:\1\s*>", re.S),
    re.compile(r"\s+lc:settings\s*=\s*(\"[^\"]*\"|'[^']*')"),
    re.compile(r"\s*<lc:settings\b[^>]*/>"),
    re.compile(r"\s*<lc:settings\b[^>]*>.*?</lc:settings\s*>", re.S),
]


def strip_develop(text):
    for rx in DEV:
        text = rx.sub("", text)
    return text


def raw_sidecar(folder, stem, raw_name):
    found = [p for p in (os.path.join(folder, stem + ".xmp"), os.path.join(folder, raw_name + ".xmp"))
             if os.path.isfile(p)]
    return max(found, key=os.path.getmtime) if found else None


def main():
    folder = os.path.normpath(FOLDER)
    if not os.path.isdir(folder):
        sys.exit(_("STOP: {folder} not found (drive disconnected?)", folder=folder))
    rows, todo = [], []
    for d, _dirs, files in os.walk(folder):
        by_stem = {}
        for f in files:
            stem, ext = os.path.splitext(f)
            by_stem.setdefault(stem.lower(), []).append((f, ext.lower()))
        for group in by_stem.values():
            raws = sorted(f for f, e in group if e in RAW_EXT)
            jpgs = [f for f, e in group if e in JPG_EXT]
            if not raws or not jpgs:
                continue
            for jpg in jpgs:
                target = os.path.join(d, jpg + ".xmp")
                src = raw_sidecar(d, os.path.splitext(jpg)[0], raws[0])
                if os.path.exists(target) and not OVERWRITE:
                    rows.append([relative(d), jpg, "", _("already has its sidecar: kept")])
                elif not src:
                    rows.append([relative(d), jpg, "", _("the raw has no sidecar")])
                else:
                    todo.append((d, jpg, src, target))
    written = failed = 0
    for d, jpg, src, target in todo:
        with open(src, encoding="utf-8") as f:
            text = strip_develop(f.read())
        try:
            minidom.parseString(text.encode("utf-8"))
        except Exception as e:
            rows.append([relative(d), jpg, os.path.basename(src), _("NOT written: invalid result ({error})", error=e)])
            failed += 1
            continue
        if re.search(r"\bcrs:\w+\s*[=>]|lc:settings", text):
            rows.append([relative(d), jpg, os.path.basename(src), _("NOT written: development settings left")])
            failed += 1
            continue
        action = _("written") if APPLY else _("to write")
        if APPLY:
            with open(target, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            written += 1
        rows.append([relative(d), jpg, os.path.basename(src), action])
    write_csv("jpg_xmp_plan.csv", [_("Folder"), "JPG", _("Raw sidecar"), _("Action")], rows)
    print(_("JPG with a raw beside them: {n}; sidecars to write: {todo}; written: {written}; refused: {failed}",
            n=len(rows), todo=len(todo) - failed, written=written, failed=failed))
    if not APPLY:
        dry_run_end()


if __name__ == "__main__":
    main()
