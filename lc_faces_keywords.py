# -*- coding: utf-8 -*-
r"""Gives each photo the keyword of every person NAMED on it (face or pet region), when the photo
does not have it yet. Finds first what is missing, then changes only those photos.
The keyword of a person is the keyword of the same name in the keyword tree (BRANCH, if given,
settles names found in several places). Names without a keyword are listed, never created.
Sidecars: automatic writing is paused during the changes, the sidecars of the changed photos are
written once at the end, then automatic writing is switched back on (whatever happens).
    uv run lc_faces_keywords.py   then   uv run lc_faces_keywords.py --apply"""
import os
from lc_common import (_, options, APPLY, run, one, batches, write_csv, dry_run_end, folder_filter,
                       recover_sidecars, DeferredSidecars, PAGE, catalog_seq, save_plan, load_plan,
                       forget_plan)

# ---------------------------------------------------------------------------------- settings
FOLDER = ""          # only the photos of this folder (subfolders included); empty = the whole library
BRANCH = ""          # e.g. "Personnes|": for a name found at several places of the tree, the one under
                     # this branch is used; empty = such names are only listed
SKIP = "Arty ?;Arty"  # names never turned into keywords, separated by ";" (placeholders...)
CHOOSE = "Europe=Arty|Europe"  # for a name found at several places of the tree, the keyword to use:
                     # "name=path;name=path"
ALL_TREE_NAMES = False  # False: only the people the app lists as named (one call each); True: also every
                     # keyword name of the tree is tried (thousands of calls, for a partial People list)
# -------------------------------------------------------------------------------------------
options(globals())   # settings possibly given on the command line (GUI)


def leaf(path):
    return path.split("|")[-1].strip()


def keyword_paths():
    """{name: [paths]} for every keyword of the tree."""
    found = {}

    def walk(nodes):
        for k in nodes or []:
            found.setdefault(k["name"], []).append(k["path"])
            walk(k.get("children"))
    walk(one("keyword.list"))
    return found


def photos_with_faces():
    """{id: photo} of the photos with at least one face region, in FOLDER if given."""
    flt = {"faces": "1+"}
    if FOLDER:
        flt["libraryFolder"] = folder_filter(os.path.normpath(FOLDER))
        print(_("Folder: {folder}", folder=FOLDER))
    total = one("catalog.query", {"filter": flt, "limit": 1})["total"]
    steps = [{"command": "catalog.query", "params": {"filter": flt, "offset": o, "limit": PAGE}}
             for o in range(0, total, PAGE)]
    photos = {}
    for x in run(steps, tolerate_failures=False):
        for p in x["result"]["photos"]:
            if not p.get("deleted") and p.get("copyOf") is None:
                photos[p["id"]] = p
    return photos


def people():
    """Names of the people named in the library."""
    facets = (one("library.facets", {"fields": ["person"], "limit": 2000}) or {}).get("person") or {}
    return sorted({v["value"] for v in facets.get("values") or [] if (v.get("value") or "").strip()})


def main(deferred=None):
    """deferred: a DeferredSidecars of a calling chain (then the chain writes the sidecars)."""
    if deferred is None:
        recover_sidecars()
    key = {"folder": FOLDER, "branch": BRANCH, "skip": SKIP, "choose": CHOOSE, "all": ALL_TREE_NAMES}
    saved = load_plan("lc_faces_keywords", key)
    if saved:
        apply_steps(saved["steps"], saved["summary"]["rows"], deferred)
        return forget_plan("lc_faces_keywords", key)
    seq = catalog_seq()
    skip = {s.strip() for s in SKIP.split(";") if s.strip()}
    photos = photos_with_faces()
    tree = keyword_paths()
    # the people named in the app (its facets follow the app's view: a filter on, the list may be
    # partial: then use ALL_TREE_NAMES). Only those really named on faces are kept below.
    named = set(people())
    if not named and not ALL_TREE_NAMES:
        print(_("The app lists no named person: every keyword name of the tree is tried."))
    names = sorted((named | (set(tree) if ALL_TREE_NAMES or not named else set())) - skip)
    print(_("{count} names to look up.", count=len(names)))

    # where each name is on a face: faces.person gives the photos where the person is named
    on_photos = {}
    for batch in batches(names, 300):
        rep = run([{"command": "faces.person", "params": {"name": n, "more": 0}} for n in batch])
        for n, x in zip(batch, rep):
            ids = {f["photo"] for f in (x.get("result") or {}).get("confirmed") or []} & set(photos)
            if ids:                                 # outside FOLDER or in the trash: left out
                on_photos[n] = sorted(ids)
    print(_("{photos} photos with faces; {people} people named on them.", photos=len(photos),
            people=len(on_photos)))

    chosen = dict(tuple(s.strip() for s in c.split("=", 1)) for c in CHOOSE.split(";") if "=" in c)
    keyword, missing, ambiguous = {}, [], []
    for n in sorted(on_photos):
        paths = tree.get(n) or []
        if n in chosen and chosen[n] in paths:
            paths = [chosen[n]]
        if BRANCH and len(paths) > 1:
            paths = [p for p in paths if p.startswith(BRANCH)] or paths
        if len(paths) == 1:
            keyword[n] = paths[0]
        elif paths:
            ambiguous.append((n, paths))
        else:
            missing.append(n)

    plan, rows = {}, []
    for n, kw in sorted(keyword.items()):
        for pid in on_photos[n]:
            p = photos[pid]
            have = p.get("keywords") or []
            if kw in have or any(leaf(k) == n for k in have):
                continue
            plan.setdefault(kw, []).append(pid)
            rows.append((p.get("path") or p.get("fileName"), n, kw))

    changed = sorted({i for ids in plan.values() for i in ids})
    print(_("{links} keywords to add on {photos} photos ({people} people concerned).",
            links=len(rows), photos=len(changed), people=len(plan)))
    for kw, ids in sorted(plan.items(), key=lambda t: -len(t[1]))[:15]:
        print("  %5d  %s" % (len(ids), kw))
    if missing:
        print(_("No keyword for {count} names (left alone): {names}", count=len(missing),
                names=", ".join(missing)))
    if ambiguous:
        print(_("Several keywords for {count} names (left alone, see BRANCH): {names}", count=len(ambiguous),
                names=" ; ".join("%s → %s" % (n, " / ".join(p)) for n, p in ambiguous)))
    write_csv("faces_keywords_plan.csv", ["photo", "person", "keyword added"], sorted(rows))
    if not rows:
        return print(_("Nothing to do."))
    steps = [{"command": "photo.setMeta", "params": {"ids": batch, "addKeywords": [kw]}}
             for kw, ids in sorted(plan.items()) for batch in batches(ids, 500)]
    if not APPLY:
        save_plan("lc_faces_keywords", key, seq, steps, {"rows": len(rows), "photos": len(changed)})
        return dry_run_end()
    apply_steps(steps, len(rows), deferred)
    forget_plan("lc_faces_keywords", key)


def apply_steps(steps, rows, deferred=None):
    """One command per person and per 500 photos; sidecars written once at the end (by `deferred`
    of a calling chain, else by one of our own)."""
    if deferred is None:
        with DeferredSidecars() as d:
            return apply_steps(steps, rows, d)
    changed = sorted({i for s in steps for i in s["params"]["ids"]})
    deferred.add(changed)
    failed = done = 0
    for s in steps:
        x = run([s])[0]
        n = len(s["params"]["ids"])
        if not x.get("ok"):
            failed += n
            print(_("  {keyword}: refused ({error})", keyword=s["params"]["addKeywords"][0], error=x.get("error")))
        done += n
        print(_("  {done} / {total}", done=done, total=rows), flush=True)
    print(_("Done: {added} keywords added on {photos} photos, {failed} refused.",
            added=rows - failed, photos=len(changed), failed=failed))


if __name__ == "__main__":
    main()
