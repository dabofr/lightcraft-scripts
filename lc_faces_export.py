# -*- coding: utf-8 -*-
r"""Exports every NAMED face of the library into a JSON file: for each photo, its path and its
named faces (name + box). Read only: nothing is changed.
The file is what lc_faces_to_xmp.py writes into the sidecars (so the faces live next to the
photos, readable by any app) and what lc_faces_import.py can bring back into a catalogue.
SOURCE:
  "library"    the library of config.txt (Chromaforge), open or closed, like the other scripts
  "lightcraft" an old LightCraft library, opened directly with lightcraft-cli (LightCraft closed)
    uv run lc_faces_export.py"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
from lc_common import _, options, run, batches, output, ROOT, same_path, folder_filter

# ---------------------------------------------------------------------------------- settings
SOURCE = "library"   # "library" (config.txt) or "lightcraft"
FOLDER = ""          # library only: just the photos of this folder (subfolders included); empty = all
FOLDERS = []         # library only: or of these several folders; empty = FOLDER only / all
WITH_IGNORED = True  # library only: also the IGNORED faces (no name), so the sidecars keep them
LC_CLI = r"C:\Program Files\LightCraft\lightcraft-cli.exe"
LC_LIBRARY = r"C:\Users\gdabo\Pictures\LightCraft Library\Gui"
# -------------------------------------------------------------------------------------------
options(globals())   # settings possibly given on the command line (GUI)

PAGE = 2000


def lc(steps):
    """Runs {command, params} steps in the LightCraft library (headless); one reply per step."""
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
        for s in steps:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
        path = f.name
    try:
        r = subprocess.run([LC_CLI, "run", "--library", LC_LIBRARY, "--script", path, "--keep-going"],
                           capture_output=True, encoding="utf-8", errors="replace")
    finally:
        os.unlink(path)
    lines = [json.loads(l) for l in r.stdout.splitlines() if l.strip().startswith("{")]
    if len(lines) != len(steps):
        print(r.stderr[-2000:])
        sys.exit(_("STOP: {got} replies for {sent} commands. Is LightCraft still open?",
                   got=len(lines), sent=len(steps)))
    return lines


def keyword_names(tree, found):
    for k in tree or []:
        if k.get("name"):
            found.add(k["name"])
        keyword_names(k.get("children"), found)
    return found


def photos_lightcraft():
    """Ids of the photos with a named face, found through the keywords (LightCraft has no face filter)."""
    for path, what in ((LC_CLI, "lightcraft-cli"), (LC_LIBRARY, "LightCraft library")):
        if not os.path.exists(path):
            sys.exit(_("STOP: {what} not found at {path}.", what=what, path=path))
    x = lc([{"command": "keyword.list", "params": {}}])[0]
    if not x.get("ok"):
        sys.exit(_("STOP: keyword.list refused: {error}", error=x.get("error")))
    names = sorted(keyword_names(x.get("result"), set()))
    print(_("{count} keywords tried as names...", count=len(names)))
    photos = set()
    for batch in batches(names, 300):
        for r in lc([{"command": "faces.person", "params": {"name": n, "more": 0}} for n in batch]):
            for f in (r.get("result") or {}).get("confirmed") or []:
                photos.add(f["photo"])
    return sorted(photos)


def photos_library():
    """Ids of the photos with at least one face region (the face-count filter), in FOLDER / FOLDERS if given."""
    scope = [os.path.normpath(f) for f in (FOLDERS or ([FOLDER] if FOLDER else []))]
    # a folder is always honoured, even when it is the photos root (which may be a part of the library)
    filters = [{"faces": "1+", "libraryFolder": folder_filter(f)} for f in scope] or [{"faces": "1+"}]
    for f in scope:
        print(_("Folder: {folder}", folder=f))
    ids, total = [], 0
    for flt in filters:
        first = run([{"command": "catalog.query", "params": {"filter": flt, "limit": 1}}],
                    tolerate_failures=False)[0]["result"]
        n = first["total"]
        part = []
        steps = [{"command": "catalog.query", "params": {"filter": flt, "offset": o, "limit": PAGE}}
                 for o in range(0, n, PAGE)]
        for x in run(steps, tolerate_failures=False):
            part += [p["id"] for p in x["result"]["photos"] if not p.get("deleted") and p.get("copyOf") is None]
        if len(set(part)) < n * 0.98:
            sys.exit(_("STOP: incomplete list of photos with faces ({got} of {total}).", got=len(set(part)), total=n))
        ids += part
    if WITH_IGNORED:
        # the face-count filter leaves out the photos whose faces are all ignored: add them
        extra, off = set(), 0
        while True:
            r = run([{"command": "faces.ignored", "params": {"offset": off, "limit": 5000}}],
                    tolerate_failures=False)[0]["result"]
            extra.update(f["photo"] for f in r.get("faces") or [])
            off += 5000
            if off >= (r.get("total") or 0):
                break
        if scope:
            inside = set()
            for f in scope:
                flt = {"libraryFolder": folder_filter(f)}
                n = run([{"command": "catalog.query", "params": {"filter": flt, "limit": 1}}],
                        tolerate_failures=False)[0]["result"]["total"]
                for x in run([{"command": "catalog.query", "params": {"filter": flt, "offset": o, "limit": PAGE}}
                              for o in range(0, n, PAGE)], tolerate_failures=False):
                    inside.update(p["id"] for p in x["result"]["photos"])
            extra &= inside
        ids = set(ids) | extra
    return sorted(set(ids))


def main():
    if SOURCE not in ("library", "lightcraft"):
        sys.exit(_("STOP: SOURCE must be \"library\" or \"lightcraft\", not {value}.", value=SOURCE))
    from_lc = SOURCE == "lightcraft"
    photos = photos_lightcraft() if from_lc else photos_library()
    print(_("{count} photos with faces; reading their faces...", count=len(photos)))
    inspect = lc if from_lc else run

    result, counts, unread, ignored = [], {}, [], 0
    for i, batch in enumerate(batches(photos, 200)):
        replies = inspect([{"command": "photo.inspect", "params": {"id": pid}} for pid in batch])
        for pid, x in zip(batch, replies):
            r = x.get("result") or {}
            src = (r.get("source") or {}).get("path")
            if not x.get("ok") or not src:
                unread.append(pid)
                continue
            faces = [{"name": g["name"].strip(), "rect": g["rect"], "kind": (g.get("kind") or "Face").lower()}
                     for g in (r.get("meta") or {}).get("regions") or []
                     if (g.get("name") or "").strip() and g.get("rect")
                     and (g.get("kind") or "Face").lower() in ("face", "pet")]
            if WITH_IGNORED:
                # ignored faces too (no name): kept in the sidecars so they are not detected again
                faces += [{"name": None, "rect": g["rect"], "kind": "ignored"}
                          for g in (r.get("meta") or {}).get("regions") or []
                          if g.get("rect") and "ignored" in str(g.get("kind") or "").lower()]
            if not faces:
                continue
            ignored += sum(1 for f in faces if f["kind"] == "ignored")
            result.append({"id": pid, "path": src, "fileName": r.get("file_name"),
                           "width": r.get("width"), "height": r.get("height"), "faces": faces})
            for f in faces:
                if f["name"]:
                    counts[f["name"]] = counts.get(f["name"], 0) + 1
        done = min((i + 1) * 200, len(photos))
        if done % 2000 == 0 or done == len(photos):
            print(_("  {done} / {total} photos read", done=done, total=len(photos)), flush=True)

    path = output("faces_lightcraft.json" if from_lc else "faces_library.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"source": SOURCE, "library": LC_LIBRARY if from_lc else None,
                   "folder": None if from_lc or not (FOLDERS or FOLDER) else (FOLDERS or [FOLDER])[0],
                   "folders": None if from_lc or not (FOLDERS or FOLDER) else (FOLDERS or [FOLDER]),
                   "exported": datetime.datetime.now().isoformat(timespec="seconds"),
                   "photos": result}, f, ensure_ascii=False, indent=1)
    print(_("Done: {faces} named faces on {photos} photos, {people} people.",
            faces=sum(counts.values()), photos=len(result), people=len(counts)))
    if WITH_IGNORED:
        print(_("And {count} ignored faces.", count=ignored))
    for name, n in sorted(counts.items(), key=lambda t: -t[1])[:15]:
        print("  %5d  %s" % (n, name))
    if unread:
        print(_("Photos that could not be read: {ids}", ids=unread[:50]))


if __name__ == "__main__":
    main()
