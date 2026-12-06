# -*- coding: utf-8 -*-
r"""Inventory (read only): one line per photo with what the CATALOGUE holds and what its SIDECAR
(.xmp) holds, side by side: keywords, place fields and GPS, named and ignored faces, rating, flag and
colour label. Says when there is no sidecar, whether catalogue and sidecar agree (and on what they
differ), Chromaforge's sidecar status, and for a raw the name of its companion JPG.
Whole library in one run, or only the chosen folders (subfolders included).
Writes inventory.csv (one line per photo) and prints a summary.
    uv run lc_inventory.py
    uv run lc_inventory.py --FOLDERS="S:\Photos\Lightroom\20's" --FOLDERS="..."   (several folders)"""
import os
import re
from collections import Counter
import lc_common as C
from lc_common import _, options, write_csv, run, one, batches, photos_by_folder
import lc_faces_to_xmp as fx
import lc_xmp_conflicts as xc

# ---------------------------------------------------------------------------------- settings
FOLDERS = []               # folders to inventory (subfolders included); empty = the whole library
# -------------------------------------------------------------------------------------------
options(globals())         # settings possibly given on the command line (GUI)

FLAG_RX = re.compile(r"lc:flag\s*=\s*[\"']([^\"']*)|<lc:flag>([^<]*)</lc:flag>")
PLACES = ("location", "city", "state", "country")
PLACE_TAGS = {"location": "XMP-iptcCore:Location", "city": "XMP-photoshop:City",
              "state": "XMP-photoshop:State", "country": "XMP-photoshop:Country"}


def flag_of(v):
    v = str(v or "").strip().lower()
    if v in ("pick", "picked", "1", "flagged"):
        return "pick"
    if v in ("reject", "rejected", "-1"):
        return "reject"
    return ""


def sidecar_flag(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = FLAG_RX.search(f.read())
    except OSError:
        return ""
    return flag_of((m.group(1) or m.group(2)) if m else "")


def joined(values):
    return " ; ".join(sorted(values))


def main():
    folders = [os.path.normpath(f) for f in (FOLDERS or [C.ROOT])]
    photos = {}
    for f in folders:
        for d, ps in photos_by_folder(f).items():
            for p in ps:
                photos[p["id"]] = (d, p)
    ids = sorted(photos)
    print(_("{count} photos to inventory.", count=len(ids)), flush=True)

    info = {}
    for n, batch in enumerate(batches(ids, 400)):
        for i, x in zip(batch, run([{"command": "photo.inspect", "params": {"id": i}} for i in batch])):
            info[i] = x.get("result") or {}
        if n % 10 == 9:
            print(_("  catalogue read: {done} / {total}", done=min((n + 1) * 400, len(ids)), total=len(ids)),
                  flush=True)
    status = {}
    for batch in batches(ids, 1000):
        for p in (one("photo.xmpStatus", {"ids": batch}) or {}).get("photos") or []:
            status[p["id"]] = p.get("status") or ""

    sidecar = {}
    for i in ids:
        path = (info[i].get("source") or {}).get("path") or os.path.join(photos[i][0], photos[i][1]["fileName"])
        sidecar[i] = fx.sidecar_for(path)
    present = sorted({s for s, ok in sidecar.values() if ok})
    print(_("  reading {count} sidecars with ExifTool…", count=len(present)), flush=True)
    disk = xc.read_sidecars(present)

    rows, count, fields = [], Counter(), Counter()
    for i in ids:
        d, p = photos[i]
        r = info[i]
        m = r.get("meta") or {}
        kind = r.get("kind") or p.get("kind") or ""
        companion = os.path.basename(r.get("companion_jpeg") or "")
        count["photos"] += 1
        count["kind " + kind] += 1
        if kind == "raw" and companion:
            count["raws with a companion JPG"] += 1
        # catalogue
        kc = {str(k) for k in xc.as_list(m.get("keywords"))}
        pc = {k: xc.text(m.get(k)) for k in PLACES}
        gc = xc.gps_of(m.get("gps"))
        regs = m.get("regions") or []
        fc = sorted(g["name"] for g in regs if (g.get("name") or "").strip()
                    and "ignored" not in (g.get("kind") or "").lower())
        ic = sum(1 for g in regs if "ignored" in (g.get("kind") or "").lower())
        rc, flc, lc = int(r.get("rating") or 0), flag_of(r.get("flag")), xc.text(r.get("label")).lower()
        # sidecar
        spath, exists = sidecar[i]
        item = disk.get(os.path.normcase(os.path.normpath(spath))) if exists else None
        row = {"folder": C.relative(d), "file": p["fileName"], "kind": kind, "companion": companion,
               "sidecar": os.path.basename(spath) if exists else _("NONE"), "status": status.get(i, ""),
               "kw_c": joined(kc), "places_c": " / ".join(pc[k] for k in PLACES), "gps_c": gc or "",
               "faces_c": joined(fc), "ignored_c": ic, "rating_c": rc, "flag_c": flc, "label_c": lc}
        if item is None:
            count["without sidecar" if not exists else "sidecar unreadable"] += 1
            row.update(aligned=_("no sidecar") if not exists else _("sidecar unreadable"), diff="")
            rows.append(row)
            continue
        ks = {str(k) for k in xc.as_list(xc.tag(item, "XMP-lr:HierarchicalSubject"))}
        kcc = kc
        if not ks:              # no hierarchy in the sidecar: compare the last level only
            kcc = {k.split("|")[-1] for k in kc}
            ks = {str(k) for k in xc.as_list(xc.tag(item, "XMP-dc:Subject"))}
        ps_ = {k: xc.text(xc.tag(item, PLACE_TAGS[k])) for k in PLACES}
        lat, lon = xc.tag(item, "XMP-exif:GPSLatitude"), xc.tag(item, "XMP-exif:GPSLongitude")
        gs = xc.gps_of([lat, lon]) if lat is not None else None
        rl = (xc.tag(item, "XMP-mwg-rs:RegionInfo") or {}).get("RegionList") or []
        fs = sorted(g["Name"] for g in rl if g.get("Name") and g.get("Type") != fx.IGNORED_TYPE)
        is_ = sum(1 for g in rl if g.get("Type") == fx.IGNORED_TYPE)
        rs = int(xc.tag(item, "XMP-xmp:Rating") or 0)
        fls = sidecar_flag(spath)
        ls = xc.text(xc.tag(item, "XMP-xmp:Label")).lower()
        diff = []
        if kcc != ks:
            diff.append("keywords")
        if pc != ps_:
            diff.append("places")
        if gc != gs and not (gc and gs and abs(gc[0] - gs[0]) < 1e-4 and abs(gc[1] - gs[1]) < 1e-4):
            diff.append("gps")
        if fc != fs:
            diff.append("faces")
        if ic != is_:
            diff.append("ignored faces")
        if rc != rs:
            diff.append("rating")
        if flc != fls:
            diff.append("flag")
        if lc != ls:
            diff.append("label")
        for f in diff:
            fields[f] += 1
        count["aligned" if not diff else "not aligned"] += 1
        row.update(kw_s=joined(ks), places_s=" / ".join(ps_[k] for k in PLACES), gps_s=gs or "",
                   faces_s=joined(fs), ignored_s=is_, rating_s=rs, flag_s=fls, label_s=ls,
                   aligned=_("yes") if not diff else _("no"), diff=", ".join(diff))
        rows.append(row)

    cols = [("folder", _("folder")), ("file", _("file")), ("kind", _("kind")),
            ("companion", _("companion JPG")), ("sidecar", _("sidecar")),
            ("status", _("Chromaforge status")), ("aligned", _("aligned")), ("diff", _("differences")),
            ("kw_c", _("keywords (catalogue)")), ("kw_s", _("keywords (sidecar)")),
            ("places_c", _("location / city / state / country (catalogue)")),
            ("places_s", _("location / city / state / country (sidecar)")),
            ("gps_c", _("GPS (catalogue)")), ("gps_s", _("GPS (sidecar)")),
            ("faces_c", _("named faces (catalogue)")), ("faces_s", _("named faces (sidecar)")),
            ("ignored_c", _("ignored faces (catalogue)")), ("ignored_s", _("ignored faces (sidecar)")),
            ("rating_c", _("rating (catalogue)")), ("rating_s", _("rating (sidecar)")),
            ("flag_c", _("flag (catalogue)")), ("flag_s", _("flag (sidecar)")),
            ("label_c", _("label (catalogue)")), ("label_s", _("label (sidecar)"))]
    write_csv("inventory.csv", [c[1] for c in cols], [[row.get(k, "") for k, _l in cols] for row in rows])
    print()
    print(_("{photos} photos: {kinds}", photos=count["photos"],
            kinds=", ".join("%s %d" % (k[5:], v) for k, v in sorted(count.items()) if k.startswith("kind "))))
    print(_("Raws with a companion JPG: {count}", count=count["raws with a companion JPG"]))
    print(_("Without sidecar: {none}; unreadable: {bad}", none=count["without sidecar"],
            bad=count["sidecar unreadable"]))
    print(_("Catalogue and sidecar aligned: {ok}; not aligned: {ko}", ok=count["aligned"], ko=count["not aligned"]))
    if fields:
        print(_("Differences by field: {fields}", fields=", ".join("%s %d" % kv for kv in fields.most_common())))
    st = Counter(status.get(i, "") for i in ids)
    print(_("Chromaforge sidecar status: {state}", state=", ".join("%s %d" % kv for kv in st.most_common())))


if __name__ == "__main__":
    main()
