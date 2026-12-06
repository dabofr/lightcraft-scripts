# -*- coding: utf-8 -*-
r"""For the photos whose sidecar is in CONFLICT with the catalogue (changed on both sides), and
optionally those changed on disk only, compares field by field what the catalogue holds and what the
sidecar holds (read with ExifTool): keywords, rating, colour label, title, caption, place fields, GPS,
names of the face regions. Writes xmp_conflicts.csv (one line per difference) and a summary.
Applied: the sidecars WITHOUT any difference are written again by Chromaforge from its catalogue
(merged: face regions and other apps' data stay), so they are in sync again. Never re-read from the
file: that would drop the catalogue's ignored faces. The ones with differences are left alone.
    uv run lc_xmp_conflicts.py   then   --apply"""
import json
import os
import sys
from lc_common import _, options, APPLY, CONNECTED, run, one, batches, photos_by_folder, write_csv, dry_run_end
import lc_faces_to_xmp as fx

# ---------------------------------------------------------------------------------- settings
FOLDER = r"S:\Photos\Lightroom"   # folder to check, subfolders included
WITH_DISK = True     # also the sidecars changed on disk only (not in the catalogue)
FILL = True          # applied: also READ the sidecars that only add to the catalogue (photo never
                     # retouched, every face of the catalogue named): fills what the import missed
# -------------------------------------------------------------------------------------------
options(globals())   # settings possibly given on the command line (GUI)

FIELDS = [  # (name shown, catalogue key in meta, ExifTool tags)
    ("title", "title", ["XMP-dc:Title"]),
    ("caption", "caption", ["XMP-dc:Description"]),
    ("location", "location", ["XMP-iptcCore:Location"]),
    ("city", "city", ["XMP-photoshop:City"]),
    ("state", "state", ["XMP-photoshop:State"]),
    ("country", "country", ["XMP-photoshop:Country"]),
]
TAGS = ["XMP-lr:HierarchicalSubject", "XMP-dc:Subject", "XMP-xmp:Rating", "XMP-xmp:Label",
        "XMP-exif:GPSLatitude", "XMP-exif:GPSLongitude", "XMP-mwg-rs:RegionInfo"] + \
       [t for _f, _k, ts in FIELDS for t in ts]


def as_list(v):
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


def text(v):
    if isinstance(v, list):
        v = ", ".join(map(str, v))
    return "" if v is None else str(v).strip()


def gps_of(v):
    """(lat, lon) rounded, from "lat, lon", [lat, lon] or {lat, lon}."""
    try:
        if isinstance(v, str) and "," in v:
            v = [float(x) for x in v.split(",")[:2]]
        if isinstance(v, dict):
            v = [v.get("lat", v.get("latitude")), v.get("lon", v.get("longitude"))]
        if isinstance(v, (list, tuple)) and len(v) >= 2 and v[0] is not None:
            return (round(float(v[0]), 5), round(float(v[1]), 5))
    except (TypeError, ValueError):
        pass
    return None


def read_sidecars(paths):
    """{sidecar: {tag: value}} in one ExifTool run (-n: numbers as numbers)."""
    result = {}
    for batch in batches(paths, 300):
        # one block: the options, then every file of the batch -> one JSON array
        r = fx.exiftool([(["-j", "-n", "-G1", "-struct"] + ["-" + t for t in TAGS] + batch[:-1], batch[-1])])
        try:
            items = json.loads(r.stdout or "[]")
        except ValueError:
            print(r.stderr[-1000:])
            sys.exit(_("STOP: ExifTool output not understood."))
        for item in items:
            result[os.path.normcase(os.path.normpath(item.get("SourceFile", "")))] = item
    return result


def only_adds(diffs, fc, fs):
    """True when, on every field that differs, the sidecar only ADDS to an empty or smaller catalogue
    value: reading the sidecar then loses nothing of the catalogue's metadata."""
    from collections import Counter
    for name, vc, vs in diffs:
        if name == "keywords" and vc:                       # keywords only in the catalogue
            return False
        if name == "rating" and int(vc or 0) != 0:
            return False
        if name == "faces" and Counter(fc) - Counter(fs):   # a named face the sidecar lacks
            return False
        if name not in ("keywords", "rating", "faces") and text(vc):
            return False
    return True


def plain_regions(m):
    """No unnamed or ignored face in the catalogue (reading the sidecar would drop them)."""
    return all((g.get("name") or "").strip() and "ignored" not in (g.get("kind") or "").lower()
               for g in m.get("regions") or [])


def retouched(r):
    """Edited in the catalogue after its import (develop settings the sidecar may lack)."""
    e, i = r.get("edited"), r.get("imported")
    return bool(e) and bool(i) and e[:16] > i[:16]


def tag(item, name):
    group, short = name.split(":")
    return item.get(name, item.get(short))


def region_names(item):
    info = tag(item, "XMP-mwg-rs:RegionInfo") or {}
    return sorted(r.get("Name") for r in info.get("RegionList") or [] if r.get("Name"))


def main():
    pf = photos_by_folder(FOLDER)
    ids = [p["id"] for ps in pf.values() for p in ps]
    wanted = {"conflict"} | ({"changedOnDisk"} if WITH_DISK else set())
    status = {}
    for batch in batches(ids, 1000):
        for p in (one("photo.xmpStatus", {"ids": batch}) or {}).get("photos") or []:
            if p.get("status") in wanted:
                status[p["id"]] = p["status"]
    print(_("{count} sidecars to compare ({kinds}).", count=len(status), kinds=", ".join(sorted(wanted))))
    if not status:
        return print(_("Nothing to do."))

    info, first = {}, True
    for batch in batches(sorted(status), 200):
        for i, x in zip(batch, run([{"command": "photo.inspect", "params": {"id": i}} for i in batch])):
            r = x.get("result") or {}
            info[i] = r
            if first:
                print("photo.inspect xmp: %s" % json.dumps(r.get("xmp"), ensure_ascii=False)[:600])
                first = False
    sidecar = {i: fx.sidecar_for((r.get("source") or {}).get("path") or "")[0] for i, r in info.items()}
    disk = read_sidecars(sorted(set(sidecar.values())))

    rows, per_field, nodiff, same_ids, richer_ids = [], {}, [], [], []
    for i in sorted(status):
        r, m = info[i], (info[i].get("meta") or {})
        path = (r.get("source") or {}).get("path") or r.get("file_name")
        item = disk.get(os.path.normcase(os.path.normpath(sidecar[i])))
        if item is None:
            rows.append((path, status[i], "sidecar", _("unreadable or missing"), ""))
            continue
        diffs = []
        kc = {str(k) for k in as_list(m.get("keywords"))}
        ks = {str(k) for k in as_list(tag(item, "XMP-lr:HierarchicalSubject"))}
        if not ks:                       # no hierarchy in the sidecar: compare the last level only
            kc = {k.split("|")[-1] for k in kc}
            ks = {str(k) for k in as_list(tag(item, "XMP-dc:Subject"))}
        if kc != ks:
            diffs.append(("keywords", "; ".join(sorted(kc - ks)), "; ".join(sorted(ks - kc))))
        rc, rs = r.get("rating") or 0, tag(item, "XMP-xmp:Rating") or 0
        if int(rc) != int(rs):
            diffs.append(("rating", rc, rs))
        lc, ls = text(r.get("label")).lower(), text(tag(item, "XMP-xmp:Label")).lower()
        if lc != ls:
            diffs.append(("label", lc, ls))
        for name, key, tags in FIELDS:
            vc, vs = text(m.get(key)), text(tag(item, tags[0]))
            if vc != vs:
                diffs.append((name, vc, vs))
        gc = gps_of(m.get("gps"))
        lat, lon = tag(item, "XMP-exif:GPSLatitude"), tag(item, "XMP-exif:GPSLongitude")
        gs = gps_of([lat, lon]) if lat is not None else None
        if gc != gs and not (gc and gs and abs(gc[0] - gs[0]) < 1e-4 and abs(gc[1] - gs[1]) < 1e-4):
            diffs.append(("gps", gc, gs))
        fc = sorted(g.get("name") for g in m.get("regions") or [] if (g.get("name") or "").strip()
                    and "ignored" not in (g.get("kind") or "").lower())
        fs = region_names(item)
        if fc != fs:
            diffs.append(("faces", "; ".join(fc), "; ".join(fs)))
        if not diffs:
            nodiff.append(path)
            same_ids.append(i)
            rows.append((path, status[i], "-", _("no metadata difference (develop settings or dates)"), ""))
        elif only_adds(diffs, fc, fs) and plain_regions(m) and not retouched(r):
            richer_ids.append(i)
        for name, vc, vs in diffs:
            per_field[name] = per_field.get(name, 0) + 1
            rows.append((path, status[i], name, text(vc), text(vs)))
    write_csv("xmp_conflicts.csv", ["photo", "status", "field", "catalogue", "sidecar"], rows)
    print(_("Differences by field: {fields}", fields=", ".join("%s %d" % kv for kv in
                                                              sorted(per_field.items(), key=lambda t: -t[1]))))
    print(_("{count} sidecars without any metadata difference (develop settings or dates only).",
            count=len(nodiff)))
    print(_("{count} sidecars that only ADD to the catalogue (photo never retouched, no unnamed or ignored "
            "face): read from the file.", count=len(richer_ids) if FILL else 0))
    left = len(status) - len(same_ids) - (len(richer_ids) if FILL else 0)
    print(_("{count} left alone (see xmp_conflicts.csv).", count=left))
    if not same_ids and not (FILL and richer_ids):
        return
    if not APPLY:
        print(_("Applied, Chromaforge writes these {count} sidecars from its catalogue (merged: the face "
                "regions and the other apps' data stay): they are then in sync. The ones with differences "
                "are left alone.", count=len(same_ids)))
        return dry_run_end()
    written = failed = 0
    for batch in batches(same_ids, 50 if CONNECTED else 500):
        x = run([{"command": "photo.saveMetadataToFile", "params": {"ids": batch, "confirmed": True}}])[0]
        r = x.get("result") or {}
        written += len(r.get("written") or [])
        failed += len(r.get("failed") or []) if x.get("ok") else len(batch)
    read = rfailed = 0
    for batch in batches(richer_ids if FILL else [], 200):
        x = run([{"command": "photo.readMetadataFromFile", "params": {"ids": batch, "confirmed": True}}])[0]
        r = x.get("result") or {}
        read += len(r.get("read") or [])
        rfailed += len(r.get("failed") or []) if x.get("ok") else len(batch)
    after = {}
    for batch in batches(same_ids + (richer_ids if FILL else []), 1000):
        for p in (one("photo.xmpStatus", {"ids": batch}) or {}).get("photos") or []:
            after[p["status"]] = after.get(p["status"], 0) + 1
    print(_("Written from the catalogue: {written}, failures {failed}. State now: {state}", written=written,
            failed=failed, state=", ".join("%s %d" % kv for kv in sorted(after.items()))))
    if FILL and richer_ids:
        print(_("Read from the sidecar: {read}, failures {failed}.", read=read, failed=rfailed))


if __name__ == "__main__":
    main()
