# -*- coding: utf-8 -*-
r"""Chain: runs the chosen steps one after the other on a folder, and writes the sidecars ONCE at the
end, only for the photos really changed (a photo touched by three steps is written once).
   - unnamed faces (ignored)           [lc_unnamed_faces]
   - stack RAW + JPG pairs             [lc_stacks]   } only when raw_jpeg = "separate" in config.txt
   - mirror RAW <-> JPG                [lc_mirror]   } (JPGs kept as photos of their own)
   - place fields                      [lc_places]
   - keywords of the named people      [lc_faces_keywords]
   - Image Quality Scanner             [lc_quality_scan]   open or closed (26.49.3+)
   - Assisted Culling                  [lc_cull]
   -> sidecars of the changed photos, then automatic writing back on (whatever happens)
   - faces into the sidecars          [lc_faces_export then lc_faces_to_xmp, with ExifTool]
The quality and culling settings are those of their own pages in the window, at launch time.
    uv run lc_chain.py   then   uv run lc_chain.py --apply"""
import sys
import time
import lc_common
from lc_common import _, options, APPLY, CONNECTED, RAW_JPEG, recover_sidecars, DeferredSidecars

# ---------------------------------------------------------------------------------- settings
FOLDER = r"S:\Photos\Lightroom"   # folder to process, subfolders included
STEP_UNNAMED = False       # ignore the unnamed faces found by detection
STEP_STACKS = RAW_JPEG == "separate"   # stack RAW + JPG pairs (JPGs as photos of their own only)
STEP_MIRROR = RAW_JPEG == "separate"   # mirror RAW <-> JPG (same)
STEP_PLACES = True         # place fields
STEP_PEOPLE = True         # keywords of the named people
STEP_QUALITY = True        # Image Quality Scanner
STEP_CULL = True           # Assisted Culling
STEP_XMP_FACES = False     # face regions into the sidecars (ExifTool), after the sidecars
QUALITY_SETTINGS = ""      # "NAME=value;NAME=value" for lc_quality_scan (given by the window)
CULL_SETTINGS = ""         # same for lc_cull
# -------------------------------------------------------------------------------------------
options(globals())         # settings possibly given on the command line (GUI)


NUMBER = [0]


def title(text, numbered=True):
    if numbered:
        NUMBER[0] += 1
        text = "%d. %s" % (NUMBER[0], text)
    print("\n" + "=" * 78 + "\n%s  %s\n" % (time.strftime("%H:%M:%S"), text) + "=" * 78, flush=True)


def configure(module, settings):
    """Gives a module its folder and the settings of its page (typed like the module's own)."""
    module.FOLDER = FOLDER
    for item in (settings or "").split(";"):
        if "=" not in item:
            continue
        name, val = (s.strip() for s in item.split("=", 1))
        if not hasattr(module, name) or not name.isupper():
            print(_("  setting {name} unknown to {module}: ignored", name=name, module=module.__name__))
            continue
        current = getattr(module, name)
        if isinstance(current, bool):
            val = val.lower() in ("1", "true", "yes")
        elif isinstance(current, int):
            val = int(val)
        setattr(module, name, val)
    if settings:
        print(_("  settings: {settings}", settings=settings))


def main():
    steps = [n for n, on in (("unnamed", STEP_UNNAMED), ("stacks", STEP_STACKS), ("mirror", STEP_MIRROR),
                             ("places", STEP_PLACES),
                             ("people", STEP_PEOPLE), ("quality", STEP_QUALITY), ("cull", STEP_CULL),
                             ("xmp_faces", STEP_XMP_FACES)) if on]
    if not steps:
        sys.exit(_("STOP: no step chosen."))
    if APPLY and STEP_QUALITY and not CONNECTED:
        import lc_quality_scan as qs
        allow = qs.ALLOW_CLOSED
        for item in (QUALITY_SETTINGS or "").split(";"):     # the window may override it
            if item.split("=", 1)[0].strip() == "ALLOW_CLOSED":
                allow = item.split("=", 1)[-1].strip().lower() in ("1", "true", "yes")
        if not allow:
            sys.exit(_("STOP: the quality step needs Chromaforge open (window visible), or ALLOW_CLOSED "
                       "switched on: open it, or untick the step. Nothing was done."))
    print(_("Folder: {folder}", folder=FOLDER))
    lc_common.CACHE_LISTING = True   # the steps share one listing of the folder while the catalogue is unchanged
    recover_sidecars()
    with DeferredSidecars() as d:
        if STEP_UNNAMED:
            import lc_unnamed_faces as m
            title(_("Unnamed faces (ignored)"))
            configure(m, "ACTION=ignore")
            m.main()
        if STEP_STACKS:
            import lc_stacks as m
            title(_("Stack RAW + JPG pairs"))
            configure(m, "")
            m.main()
        if STEP_MIRROR:
            import lc_mirror as m
            title(_("Mirror RAW ↔ JPG"))
            configure(m, "")
            m.main(d)
        if STEP_PLACES:
            import lc_places as m
            title(_("Place fields"))
            configure(m, "")
            m.main(d)
        if STEP_PEOPLE:
            import lc_faces_keywords as m
            title(_("Keywords of the named people"))
            configure(m, "")
            m.main(d)
        if STEP_QUALITY:
            import lc_quality_scan as m
            title(_("Image Quality Scanner"))
            configure(m, QUALITY_SETTINGS)
            m.main(d)
        if STEP_CULL:
            import lc_cull as m
            title(_("Assisted Culling"))
            configure(m, CULL_SETTINGS)
            m.main(d)
        if APPLY and d.active:
            title(_("Sidecars of the changed photos"), numbered=False)
    if STEP_XMP_FACES:
        import lc_faces_export as e
        import lc_faces_to_xmp as x
        title(_("Face regions into the sidecars (ExifTool)"))
        e.SOURCE = "library"
        configure(e, "")
        e.main()
        configure(x, "")
        x.main()


if __name__ == "__main__":
    main()
