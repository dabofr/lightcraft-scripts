# -*- coding: utf-8 -*-
# /// script
# dependencies = ["pywin32; sys_platform == 'win32'"]
# ///
"""Window to launch the photo scripts.
   double-click Launch-GUI.bat (no console), or  uv run lc_gui.py

It only launches the lc_*.py scripts of this folder with the chosen settings and shows what they
print. The scripts stay usable on their own, with the values written at their top. If the app
is running with its control port, the scripts go through it; otherwise they open the library."""
import ast
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import lc_common as C  # noqa: E402
    from lc_common import _  # noqa: E402
except SystemExit as e:      # invalid config.txt, or Python too old
    tk.Tk().withdraw()
    messagebox.showerror("Photo scripts", str(e))
    raise

# -------------------------------------------------------------------------------- the scripts
# folder: None (whole library), "one" (a single folder: the script writes one set of CSV files),
#         "several" (one run per folder, one after the other), "list" (the script takes them all and
#         writes one set of files for all)
# settings: (NAME, "bool", label) or (NAME, "choice", label, [(value, explanation), ...])
SCRIPTS = [
    # group None: the scripts are shown at the top, outside any group
    (None, [
        dict(file="lc_inventory.py", title=_("Inventory"), read_only=True, folder="list",
             summary=_("One line per photo: what the catalogue and the sidecar each hold (keywords, place "
                       "fields and GPS, named and ignored faces, rating, flag, colour label), whether they "
                       "agree and on what they differ, the sidecar missing, Chromaforge's sidecar status, "
                       "and for a raw its companion JPG.\nWhole library by default; or only the folders "
                       "chosen. Writes inventory.csv."),
             settings=[]),
        dict(file="lc_chain.py", title=_("Chain"), folder="several",
             summary=_("Runs the ticked steps in order on the folder, then writes the sidecars ONCE, only "
                       "for the photos really changed, and switches automatic writing back on.\nQuality "
                       "and culling use the settings of their own pages; the quality step also "
                       "works with Chromaforge closed (26.49.3+). The faces step (ExifTool) comes after the sidecars."),
             borrow=[("QUALITY_SETTINGS", "lc_quality_scan.py"), ("CULL_SETTINGS", "lc_cull.py")],
             settings=[("STEP_UNNAMED", "bool", _("Unnamed faces (ignored)"))] +
                      ([("STEP_STACKS", "bool", _("Stack RAW + JPG pairs")),
                        ("STEP_MIRROR", "bool", _("Mirror RAW ↔ JPG"))] if C.RAW_JPEG == "separate" else []) + [
                       ("STEP_PLACES", "bool", _("Place fields")),
                       ("STEP_PEOPLE", "bool", _("Keywords of the named people")),
                       ("STEP_QUALITY", "bool", _("Image Quality Scanner")),
                       ("STEP_CULL", "bool", _("Assisted Culling")),
                       ("STEP_XMP_FACES", "bool", _("Face regions into the sidecars (ExifTool)"))]),
    ]),
    (_("Faces"), [
        dict(file="lc_unnamed_faces.py", title=_("Ignore unnamed faces"), folder="several",
             summary=_("Ignores (or removes) the faces nobody named, in the chosen folder. Named faces "
                       "are never touched. An ignored face stays in the catalogue but is never detected "
                       "again and leaves People and the unnamed faces; it can be restored.\nA second run "
                       "only finds the new ones. Sidecars untouched."),
             settings=[("ACTION", "choice", _("Applied"),
                        [("ignore", _("ignore them (recommended)")),
                         ("remove", _("remove the regions (may come back)"))]),
                       ("ONLY_DETECTED", "bool", _("Only « Detected by » regions (keep checked)"))]),
        dict(file="lc_faces_small.py", title=_("Small named faces"), folder=None,
             summary=_("Finds the named faces too small to be good examples for recognition (from the "
                       "latest export: run « Export named faces » first). Lists them in faces_small.csv "
                       "and, applied, either gathers their photos in a review album, or adds the "
                       "person's keyword to the photo, removes the name and ignores the face.\nThen "
                       "rebuild the gallery of named faces (Face maintenance, rebuildNamed)."),
             settings=[("MIN_SIZE", "choice", _("Faces smaller than"),
                        [("60", "60 px"), ("80", "80 px"), ("100", "100 px"), ("120", "120 px")]),
                       ("ACTION", "choice", _("Applied"),
                        [("album", _("review album only")),
                         ("ignore", _("keyword on the photo + name removed + face ignored"))])]),
        dict(file="lc_faces_keywords.py", title=_("Keywords of the named people"), folder="several",
             summary=_("Adds to each photo the keyword of every person named on it, when it is missing "
                       "(keyword of the same name in the tree). Finds what is missing first, then changes "
                       "only those photos; sidecars paused, written once at the end, then automatic "
                       "writing back on.\nDry run: faces_keywords_plan.csv, plus names without keyword "
                       "or with several."),
             settings=[("ALL_TREE_NAMES", "bool", _("Try every keyword name (slow: only if the People list is partial)"))]),
        dict(file="lc_faces_to_xmp.py", title=_("Write faces into the sidecars"), folder="list",
             summary=_("Writes the faces of the latest export into the photos' XMP sidecars as "
                       "standard MWG face regions (read by Lightroom, digiKam, Chromaforge...), with "
                       "ExifTool. Originals are never touched; the regions already in a sidecar are "
                       "replaced. A zip of the sidecars is made first.\nThe self-test checks it on "
                       "copies of two photos: do it once after an app update."),
             settings=[("SELFTEST", "bool", _("Only the self-test (two copies, nothing else written)"))]),
        dict(file="cf_index_faces.py", title=_("Face fingerprints and thumbnails"), folder=None,
             summary=_("Computes, with Chromaforge closed, the face fingerprints still missing (recognition) "
                       "then the thumbnails of the People view. Waits for Chromaforge to close if it is "
                       "open. Can be stopped and launched again: it resumes where it was.\nDry run: counts "
                       "the photos still to index. The thumbnail size must be the one the People view asks for "
                       "(240 at most with the app's slider), else those thumbnails are never used. "
                       "Progress: Sorties\\ETAT.txt and Sorties\\nuit.log."),
             settings=[("STEP_INDEX", "bool", _("Fingerprints (recognition)")),
                       ("STEP_THUMBS", "bool", _("Thumbnails of the People view")),
                       ("EDGE", "choice", _("Thumbnail size (px)"),
                        [("240", _("240 (default: the People view's largest tile)")), ("208", "208"),
                         ("176", "176"), ("256", _("256 (the app's default without interface)"))]),
                       ("LANES", "choice", _("Thumbnail computing lanes"),
                        [("6", _("6 (default)")), ("4", "4"), ("8", "8"), ("2", "2")])]),
        dict(file="lc_faces_export.py", title=_("Export named faces"), read_only=True, folder="list",
             summary=_("Writes every named face of the library (photo path, name, box) into "
                       "faces_library.json in the output folder: a backup of the face work that "
                       "needs no app.\nRun it before « Write faces into the sidecars »."),
             settings=[("SOURCE", "choice", _("Faces read from"),
                        [("library", _("the library of config.txt (Chromaforge)")),
                         ("lightcraft", _("the old LightCraft library (LightCraft closed)"))])]),
        dict(file="lc_faces_import.py", title=_("Bring faces back into the catalogue"), folder=None,
             summary=_("Adds to the catalogue the faces of the latest export that it is missing "
                       "(photos matched by path). Faces already in place are left alone; a face with "
                       "another name at the same place is listed as a conflict, never changed."),
             settings=[]),
    ]),
    (_("Culling and quality"), [
        dict(file="lc_quality_scan.py", title=_("Image Quality Scanner"), folder="several",
             summary=_("Scores each photo 0..100 for technical quality (blur, noise, exposure, JPEG "
                       "artifacts) and keeps the score on it: sort by Quality or filter Quality = rejected "
                       "in Chromaforge to review. Can also write flags and stars, never over yours unless "
                       "« overwrite ».\nTechnical only: a fisheye, a portrait at f/1.2 or a dark photo on "
                       "purpose may score low. Since Chromaforge 26.49.3, sharpness is measured on the faces and large "
                       "JPEGs no longer get a (wrongly perfect) compression factor: scores from older versions "
                       "are not comparable. Dry run: counts only."),
             settings=[("ACCEPTED", "choice", _("Accepted from score"),
                        [("70", "70"), ("75", "75"), ("80", "80"), ("60", "60")]),
                       ("REJECTED", "choice", _("Rejected up to score"),
                        [("25", "25"), ("20", "20"), ("30", "30"), ("15", "15")]),
                       ("RESCAN", "bool", _("Also re-score the photos already scored")),
                       ("FACE_AWARE", "bool", _("Sharpness measured on the faces (26.49.3+)")),
                       ("RECHECK_OLD", "bool", _("Redo the photos scored before the JPEG fix (26.49.3+)")),
                       ("APPLY_FLAGS", "bool", _("Write Pick / Reject flags (not over yours)")),
                       ("AUTO_RATE", "bool", _("Write star ratings (not over yours)")),
                       ("OVERWRITE", "bool", _("DANGER: replace your own flags and ratings")),
                       ("ALLOW_CLOSED", "bool", _("Scan with Chromaforge closed (26.49.3+)"))]),
        dict(file="lc_cull.py", title=_("Assisted Culling"), folder="several",
             summary=_("In each folder, groups the look-alike shots taken close together, scores focus, "
                       "clipping, eyes open and aesthetic, marks the best of each group and suggests stars "
                       "and a flag. Scores are always kept on the photos; flags and stars are written only "
                       "when applied, never over yours.\nDry run: cull_plan.csv lists everything suggested. "
                       "Big folders: close Chromaforge first."),
             settings=[("MODE", "choice", _("Mode"),
                        [("scores", _("scores only (no flag, no star, even applied)")),
                         ("write", _("scores + what the boxes below ask for"))]),
                       ("BURST_GAP", "choice", _("Same group if taken within"),
                        [("10", _("10 s (default)")), ("5", "5 s"), ("30", "30 s"), ("60", _("1 min")),
                         ("300", _("5 min"))]),
                       ("SIMILARITY", "choice", _("Resemblance needed"),
                        [("93", _("93 % (default)")), ("90", "90 %"), ("96", "96 %")]),
                       ("REJECT_BELOW", "choice", _("Reject when sharpness is below"),
                        [("0", _("never")), ("20", "20"), ("30", "30"), ("40", "40")]),
                       ("RESCAN", "bool", _("Analyse again the folders already analysed")),
                       ("PICK_BEST", "bool", _("Flag the best of each group as Pick")),
                       ("APPLY_FLAGS", "bool", _("Write the suggested flags")),
                       ("APPLY_RATINGS", "bool", _("Write the suggested stars"))]),
    ]),
    (_("Paths and sidecars"), [
        dict(file="lc_sidecars.py", title=_("Write sidecars"), folder="several",
             summary=_("Writes the .xmp files from the catalogue (one way). {app} merges into the "
                       "existing sidecar.\nSeldom needed when automatic writing is on. Relink first."),
             settings=[("TARGET", "choice", _("Photos targeted"),
                        [("raw", _("raws only")),
                         ("all_but_twins", _("everything except the JPG twins of a raw")),
                         ("twins", _("only the JPG twins (creates IMG.JPG.xmp)")),
                         ("all", _("every photo (safe once relinked)"))]),
                       ("ONLY_CHANGED", "bool", _("Only the sidecars behind the catalogue (never those "
                                                  "changed on disk)"))]),
        dict(file="lc_xmp_conflicts.py", title=_("Sidecar conflicts"), folder="several",
             summary=_("For the sidecars in conflict with the catalogue, and those changed on disk, compares "
                       "field by field the catalogue and the sidecar (keywords, rating, label, title, caption, "
                       "places, GPS, face names) into xmp_conflicts.csv.\nApplied: those WITHOUT any "
                       "difference are written again from the catalogue (merged, face regions kept) and are "
                       "in sync again; the others are left alone."),
             settings=[("WITH_DISK", "bool", _("Also the sidecars changed on disk only")),
                       ("FILL", "bool", _("Also read the sidecars that only add to the catalogue (photo never "
                                          "retouched, all its faces named)"))]),
        dict(file="lc_reload.py", title=_("Reload from disk"), folder="several",
             summary=_("Reads the EXIF again to fill empty camera and lens fields. Keeps keywords and "
                       "edits; in Chromaforge also turns lens correction on for untouched photos.\nMay "
                       "bring unnamed faces back: the script counts them before and after."),
             settings=[("TARGET", "choice", _("Photos targeted"),
                        [("all", _("every photo")), ("raw", _("raws only"))]),
                       ("ONLY_MISSING", "bool", _("Only the photos without a camera name"))]),
    ]),
    (_("Miscellaneous"), [
        dict(file="lc_collapse_stacks.py", title=_("Collapse all stacks"), folder=None,
             summary=_("Collapses every expanded stack of the library (View > Stacks). Changes neither "
                       "their content nor their order."),
             settings=[]),
        dict(file="lc_previews.py", title=_("Build previews"), folder="several",
             summary=_("Builds the standard previews (grid and loupe) and/or the smart previews (compact "
                       "proxies: photos stay editable and exportable while their originals are offline). "
                       "Only what is missing is built; no original, sidecar or metadata is touched.\n"
                       "Dry run: counts the photos and the smart previews missing."),
             settings=[("STANDARD", "bool", _("Standard previews")),
                       ("SMART", "bool", _("Smart previews"))]),
        dict(file="lc_places.py", title=_("Place fields"), folder="several",
             summary=_("Fills location, city, state and country from the keywords and the places table. "
                       "Never replaces a value typed by hand, never empties a field.\nRun after the "
                       "mirror. A photo found settled (fields right for its keywords) is not read again next "
                       "time, which saves most of the time on a big library; tick the box if you changed "
                       "place fields by hand since. Dry run: read places_plan.csv and places_to_check.csv.\n"
                       "\"Force\" rewrites the four fields from the keywords even over values typed by hand "
                       "(each one replaced is listed in places_to_check.csv); a field is still never emptied."),
             settings=[("REREAD", "bool", _("Read every photo again (ignore the photos already settled)")),
                       ("FORCE", "bool", _("Force: rewrite the fields from the keywords, even over values "
                                           "typed by hand"))],
             open=[os.path.basename(C.PLACES_TABLE)]),
        dict(file="cf_jpg_xmp.py", title=_("Sidecar of a companion JPG"), folder="several",
             summary=_("For the JPGs beside a raw (companions), writes NAME.JPG.xmp from the raw's "
                       "sidecar, without the development settings (lc:settings, crs:), which do not "
                       "apply to an already processed JPG. Only when needed: to take a JPG out of "
                       "Chromaforge or give it to another program. Never touches a JPG; Chromaforge "
                       "not needed.\nDry run: jpg_xmp_plan.csv."),
             settings=[("OVERWRITE", "bool", _("Replace a NAME.JPG.xmp that already exists"))]),
    ]),
    # for JPGs kept as photos of their own (raw_jpeg = "separate" in config.txt): unfolded then
    (_("Raw + JPG (JPGs as separate photos)"), [
        dict(file="lc_relink.py", title=_("Relink paths"), folder="several",
             summary=_("Rewrites photo paths with backslashes, so that RAW and JPG are recognised as a "
                       "pair and do not write the same sidecar.\nTouches no file. Run after each import, "
                       "before writing sidecars."),
             settings=[("TARGET", "choice", _("Photos targeted"),
                        [("twins", _("only the JPG of pairs")),
                         ("all", _("every photo (advised after an import)"))])]),
        dict(file="lc_audit.py", title=_("RAW / JPG audit"), read_only=True, folder="list",
             summary=_("Compares each raw with its JPG (keywords, place, rating, flag) and finds photos "
                       "with a place keyword but neither city nor country.\nWrites audit_pairs.csv and "
                       "audit_places.csv. With places: slow on a whole library (a detailed read per photo)."),
             settings=[("PLACES", "bool", _("Also audit places (slower)"))]),
        dict(file="lc_stacks.py", title=_("Stack RAW + JPG pairs"), folder="several",
             summary=_("Puts each raw and its JPG in a collapsed stack, raw on top. Tests one pair "
                       "first and checks every stack."),
             settings=[]),
        dict(file="lc_mirror.py", title=_("Mirror RAW ↔ JPG"), folder="several",
             summary=_("Gives a raw and its JPG the same keywords (the more precise one wins), text, "
                       "place and GPS fields, rating, flag and colour label: a value filled on one side "
                       "only is copied to the other. Contradictions are left untouched.\nDry run: read "
                       "mirror_plan.csv and mirror_conflicts.csv before applying."),
             settings=[("KEYWORDS", "bool", _("Keywords")),
                       ("FIELDS", "bool", _("Text, place and GPS fields (slower)")),
                       ("RATING_FLAG_LABEL", "bool", _("Rating, flag and colour label"))]),
    ], C.RAW_JPEG == "separate"),
]
PRODUCTS = (".csv", ".txt", ".jsonl")
STATE_FILE = os.path.join(HERE, "gui_state.json")
CURRENT = {"root": C.ROOT}       # photos root of the library chosen in the window
FONT = ("Consolas", 10) if os.name == "nt" else ("Courier", 10)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# started without a console (pythonw), the GUI runs the scripts with python.exe, hidden as well
PYTHON = sys.executable
if os.path.basename(PYTHON).lower() == "pythonw.exe":
    _console = os.path.join(os.path.dirname(PYTHON), "python.exe")
    if os.path.exists(_console):
        PYTHON = _console
# -------------------------------------------------------------------------------------------


def read_defaults(file):
    """Values written at the top of the script (module constants)."""
    try:
        with open(os.path.join(HERE, file), encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (OSError, SyntaxError):
        return {}
    result = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            try:
                result[n.targets[0].id] = ast.literal_eval(n.value)
            except ValueError:
                pass
    return result


def load_state():
    import json
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    import json
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def looks_like_library(path):
    return any(os.path.exists(os.path.join(path, n)) for n in ("catalog.snap", "catalog.log"))


def pick_folders(top, start, title):
    """The Windows folder selector (the one of the File Explorer) with several folders at once, through
    pywin32. Returns the folders chosen ([] if cancelled); raises ImportError without pywin32."""
    import pythoncom
    import pywintypes
    from win32com.shell import shell, shellcon
    dlg = pythoncom.CoCreateInstance(shell.CLSID_FileOpenDialog, None, pythoncom.CLSCTX_INPROC_SERVER,
                                     shell.IID_IFileOpenDialog)
    dlg.SetOptions(dlg.GetOptions() | shellcon.FOS_PICKFOLDERS | shellcon.FOS_ALLOWMULTISELECT
                   | shellcon.FOS_FORCEFILESYSTEM | shellcon.FOS_PATHMUSTEXIST)
    dlg.SetTitle(title)
    if start and os.path.isdir(start):
        dlg.SetFolder(shell.SHCreateItemFromParsingName(start, None, shell.IID_IShellItem))
    try:
        dlg.Show(int(top.wm_frame(), 16))
    except pywintypes.com_error as e:
        if e.hresult == -2147023673:        # ERROR_CANCELLED: the user closed the dialog
            return []
        raise
    items = dlg.GetResults()
    return [os.path.normpath(items.GetItemAt(i).GetDisplayName(shellcon.SIGDN_FILESYSPATH))
            for i in range(items.GetCount())]


def under_root(folder):
    r = os.path.normcase(os.path.normpath(CURRENT["root"]))
    d = os.path.normcase(os.path.normpath(folder))
    return d == r or d.startswith(r + os.sep)


def default_folder(value):
    """A script's default folder if it lies under the photos root, else the root itself."""
    root = CURRENT["root"]
    return value if value and root and under_root(value) else root


def app_processes():
    """Names of the running processes of the app itself, on Windows. Its command-line program and the
    copies started with --cli (the bridges of an MCP server in connect mode) are left out: they lock
    nothing. The app's name comes from config.txt (app_name)."""
    if os.name != "nt":
        return []
    key = C.APP.lower()
    found = set()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process | ForEach-Object { $_.Name + '|' + $_.CommandLine }"],
                           capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW, timeout=30)
        for line in r.stdout.splitlines():
            name, _sep, cmd = line.partition("|")
            if key in name.lower() and "cli" not in name.lower() and " --cli" not in (cmd or "").lower():
                found.add(name.strip())
        if r.returncode == 0:
            return sorted(found)
    except (OSError, subprocess.SubprocessError):
        pass
    try:                               # fallback: names only
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                           errors="replace", creationflags=NO_WINDOW)
    except OSError:
        return []
    names = {l.split('","')[0].strip('"') for l in r.stdout.splitlines() if l.strip()}
    return sorted(n for n in names if key in n.lower() and "cli" not in n.lower())


def open_text(path):
    """Text files (config.txt) open in Notepad on Windows, whatever the file associations."""
    if os.name == "nt":
        try:
            subprocess.Popen(["notepad", path])
            return
        except OSError:
            pass
    open_path(path)


def open_path(path):
    try:
        os.startfile(path)  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        try:
            subprocess.Popen(["notepad", path])
        except OSError:
            messagebox.showerror(_("Cannot open"), path)


class Form(ttk.Frame):
    """Settings of one script: folder(s), choices, check boxes."""

    def __init__(self, parent, s):
        super().__init__(parent)
        self.s = s
        self.defaults = read_defaults(s["file"])
        self.vars = {}
        row = 0
        if s["folder"] == "one":
            ttk.Label(self, text=_("Folder (subfolders included):")).grid(row=row, column=0, sticky="w")
            self.v_folder = tk.StringVar(value=default_folder(self.defaults.get("FOLDER")))
            ttk.Entry(self, textvariable=self.v_folder, width=70).grid(row=row, column=1, sticky="we", padx=4)
            ttk.Button(self, text=_("Browse…"), command=self.choose_one).grid(row=row, column=2)
            row += 1
        elif s["folder"] in ("several", "list"):
            ttk.Label(self, text=_("Folders (subfolders included):")).grid(row=row, column=0, sticky="nw")
            self.list = tk.Listbox(self, height=4, width=70, selectmode="extended", exportselection=False)
            self.list.grid(row=row, column=1, sticky="we", padx=4)
            start = self.defaults.get("FOLDERS") or [self.defaults.get("FOLDER")]
            for d in dict.fromkeys(default_folder(x) for x in start):
                if d:
                    self.list.insert("end", d)
            buttons = ttk.Frame(self)
            buttons.grid(row=row, column=2, sticky="n")
            ttk.Button(buttons, text=_("Add…"), command=self.add).pack(fill="x")
            ttk.Button(buttons, text=_("Add several…"), command=self.add_several).pack(fill="x", pady=(2, 0))
            ttk.Button(buttons, text=_("Remove"), command=self.remove).pack(fill="x", pady=2)
            ttk.Button(buttons, text=_("Clear all"), command=lambda: self.list.delete(0, "end")).pack(fill="x")
            row += 1
            if s["folder"] == "several":
                ttk.Label(self, text=_("The script runs once per folder, one after the other."),
                          foreground="gray").grid(row=row, column=1, sticky="w", padx=4)
                row += 1
        else:
            ttk.Label(self, text=_("Works on the whole library: no folder to choose."),
                      foreground="gray").grid(row=row, column=0, columnspan=3, sticky="w")
            row += 1

        for r in s["settings"]:
            name, kind, label = r[0], r[1], r[2]
            if kind == "bool":
                v = tk.BooleanVar(value=bool(self.defaults.get(name, True)))
                ttk.Checkbutton(self, text=label, variable=v).grid(row=row, column=1, sticky="w", padx=4, pady=2)
                self.vars[name] = ("bool", v, None)
            else:
                choices = r[3]
                default = self.defaults.get(name, choices[0][0])
                pos = next((i for i, c in enumerate(choices) if c[0] == default), 0)
                ttk.Label(self, text=label + " :").grid(row=row, column=0, sticky="w")
                cb = ttk.Combobox(self, values=["%s — %s" % c for c in choices], state="readonly", width=60)
                cb.current(pos)
                cb.grid(row=row, column=1, sticky="w", padx=4, pady=2)
                self.vars[name] = ("choice", cb, choices)
            row += 1

        if s.get("open"):
            f = ttk.Frame(self)
            f.grid(row=row, column=1, sticky="w", padx=4, pady=4)
            for name in s["open"]:
                ttk.Button(f, text=_("Open {file}", file=name),
                           command=lambda n=name: open_path(os.path.join(HERE, n))).pack(side="left")
        self.columnconfigure(1, weight=1)

    def ask_folder(self, start):
        d = filedialog.askdirectory(initialdir=start if os.path.isdir(start) else CURRENT["root"],
                                    mustexist=True, title=_("Choose a photo folder"))
        if not d:
            return None
        d = os.path.normpath(d)          # backslashes: the spelling the app expects
        if not under_root(d):
            messagebox.showerror(_("Folder refused"), _("The folder must be under {root}.", root=CURRENT["root"]))
            return None
        return d

    def choose_one(self):
        d = self.ask_folder(self.v_folder.get())
        if d:
            self.v_folder.set(d)

    def add(self):
        existing = self.list.get(0, "end")
        d = self.ask_folder(existing[-1] if existing else CURRENT["root"])
        if d and d not in existing:
            self.list.insert("end", d)

    def add_several(self):
        """Several folders in one go: the Windows selector (pywin32), else the list of subfolders."""
        existing = self.list.get(0, "end")
        start = os.path.dirname(existing[-1]) if existing else CURRENT["root"]
        try:
            picked = pick_folders(self.winfo_toplevel(), start, _("Choose the folders (Ctrl or Shift for several)"))
        except ImportError:
            return self.add_from_list(existing, _("(Install pywin32 to get the Windows selector.)"))
        except Exception as e:                   # a COM fault: the list of subfolders still works
            return self.add_from_list(existing, _("(The Windows selector failed: {error}.)", error=e))
        outside = [d for d in picked if not under_root(d)]
        if outside:
            messagebox.showerror(_("Folder refused"), _("The folders must be under {root}:\n{folders}",
                                                         root=CURRENT["root"], folders="\n".join(outside)))
        have = {os.path.normcase(d) for d in existing}
        for d in picked:
            if d not in outside and os.path.normcase(d) not in have:
                have.add(os.path.normcase(d))
                self.list.insert("end", d)

    def add_from_list(self, existing, note=""):
        """Choose a parent folder, then tick any of its subfolders (months of a year, say) in one go."""
        parent = self.ask_folder(existing[-1] if existing else CURRENT["root"])
        if not parent:
            return
        try:
            subs = sorted(n for n in os.listdir(parent)
                          if os.path.isdir(os.path.join(parent, n)) and n[:1] not in (".", "$"))
        except OSError as e:
            messagebox.showerror(_("Folder refused"), str(e))
            return
        if not subs:
            messagebox.showinfo(_("Add several…"), _("No subfolder in {folder}.", folder=parent))
            return
        win = tk.Toplevel(self)
        win.title(_("Choose the subfolders of {folder}", folder=parent))
        win.transient(self.winfo_toplevel())
        ttk.Label(win, text=_("Click to pick, Ctrl or Shift to pick several. Folders already in the list "
                              "are not added twice.") + (" " + note if note else ""),
                  wraplength=420).pack(anchor="w", padx=8, pady=(8, 2))
        box = tk.Frame(win)
        box.pack(fill="both", expand=True, padx=8)
        lb = tk.Listbox(box, selectmode="extended", exportselection=False, height=min(max(len(subs), 6), 24),
                        width=50)
        sb = ttk.Scrollbar(box, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for n in subs:
            lb.insert("end", n)
        lb.selection_set(0, "end")
        chosen = []

        def ok():
            chosen.extend(os.path.normpath(os.path.join(parent, subs[i])) for i in lb.curselection())
            win.destroy()

        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text=_("Select all"), command=lambda: lb.selection_set(0, "end")).pack(side="left")
        ttk.Button(bar, text=_("Select none"), command=lambda: lb.selection_clear(0, "end")).pack(side="left", padx=4)
        ttk.Button(bar, text=_("Cancel"), command=win.destroy).pack(side="right")
        ttk.Button(bar, text=_("OK"), command=ok).pack(side="right", padx=4)
        win.grab_set()
        self.wait_window(win)
        have = {os.path.normcase(d) for d in self.list.get(0, "end")}
        for d in chosen:
            if os.path.normcase(d) not in have:
                self.list.insert("end", d)

    def remove(self):
        for i in reversed(self.list.curselection()):
            self.list.delete(i)

    def setting_args(self):
        """["--NAME=value", ...] for the settings shown (folders aside)."""
        args = []
        for name, (kind, w, choices) in self.vars.items():
            if kind == "bool":
                args.append("--%s=%d" % (name, 1 if w.get() else 0))
            else:
                args.append("--%s=%s" % (name, choices[w.current()][0]))
        return args

    def runs(self):
        """[(label, [arguments])], or raises ValueError with a message."""
        args = self.setting_args()
        kind = self.s["folder"]
        if kind is None:
            return [("", args)]
        folders = [self.v_folder.get().strip()] if kind == "one" else list(self.list.get(0, "end"))
        if not folders or not all(folders):
            raise ValueError(_("No folder chosen."))
        for d in folders:
            if not under_root(d):
                raise ValueError(_("Folder outside {root}:\n{folder}", root=CURRENT["root"], folder=d))
            if not os.path.isdir(d):
                raise ValueError(_("Folder not found (drive disconnected?):\n{folder}", folder=d))
        if kind == "list":
            return [("", ["--FOLDERS=%s" % d for d in folders] + args)]
        if kind == "one":
            return [("", ["--FOLDER=%s" % folders[0]] + args)]
        return [(d, ["--FOLDER=%s" % d] + args) for d in folders]


# ------------------------------------------------------------------------------ settings window
def toml_value(v):
    """A value as config.txt writes it: numbers bare, paths and texts between quotes."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    v = str(v)
    if "\\" in v and "'" not in v and "\n" not in v:
        return "'%s'" % v                      # a path: literal string, backslashes kept as they are
    return '"%s"' % v.replace("\\", "\\\\").replace('"', '\\"')


def write_config(path, values):
    """Replaces the value of each key in config.txt (comments and order kept); a key that is not
    there yet is added at the end. Checks that the result is still valid before saving."""
    import re
    import tomllib
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for key, value in values.items():
        line = "%s = %s" % (key, toml_value(value))
        rx = re.compile(r"^%s\s*=.*$" % re.escape(key), re.M)
        if rx.search(text):
            text = rx.sub(lambda _m: line, text, count=1)
        else:
            text = text.rstrip("\n") + "\n" + line + "\n"
    tomllib.loads(text)                        # raises if something went wrong
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


class SettingsDialog(tk.Toplevel):
    """config.txt as a form: folder and file pickers, lists for the choices."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title(_("Settings (config.txt)"))
        self.transient(app)
        self.resizable(True, False)
        cfg = dict(C.CONFIG)
        langs = ["auto", "en"] + sorted(os.path.splitext(n)[0] for n in os.listdir(os.path.join(HERE, "lang"))
                                         if n.endswith(".json"))
        self.fields = {}
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        self.row = 0
        self.section(body, _("Chromaforge"))
        self.entry(body, "app_name", _("Name of the app (in the messages)"), cfg.get("app_name", "Chromaforge"), 24)
        self.path(body, "cli", _("Command-line program (chromaforge-cli.exe)"), cfg.get("cli", ""), "file",
                  _("Installed next to the app, e.g. C:\\Program Files\\Chromaforge\\chromaforge-cli.exe"))
        self.path(body, "library", _("Default library"), cfg.get("library", ""), "folder",
                  _("The folder that holds catalog.snap. The main window can choose another one."))
        self.path(body, "photos_root", _("Photos root"), cfg.get("photos_root", ""), "folder",
                  _("The folder that holds all the photos: the scripts only work below it."))
        self.choice(body, "connection", _("How the scripts reach the app"), cfg.get("connection", "auto"),
                    [("auto", _("auto: through the open app if it listens, else the library directly")),
                     ("app", _("app: always through the open app")),
                     ("library", _("library: always the library directly (app closed)"))])
        self.entry(body, "control_port", _("Control port"), cfg.get("control_port", 7980), 8,
                   _("The app listens on it when started with --control PORT (7980 by default)."))
        self.section(body, _("Photos"))
        self.choice(body, "raw_jpeg", _("A raw and the JPG of the same name"), cfg.get("raw_jpeg", "companions"),
                    [("companions", _("companions: the JPG belongs to its raw (one photo, one sidecar)")),
                     ("separate", _("separate: two photos of their own (Raw + JPG scripts offered)"))])
        self.entry(body, "places_branch", _("Places keyword branch"), cfg.get("places_branch", "Places|"), 30,
                   _("With the trailing |, e.g. 0 Lieux|"))
        self.entry(body, "museums_branch", _("Museums keyword branch"), cfg.get("museums_branch", "Type|Museums|"),
                   30, _("With the trailing |"))
        self.path(body, "places_table", _("Places table"), cfg.get("places_table", "places_table.csv"), "csv",
                  _("CSV file: keyword → location, city, state, country"))
        self.section(body, _("Window and outputs"))
        self.choice(body, "language", _("Language"), cfg.get("language", "auto"),
                    [(l, _("Windows language") if l == "auto" else l) for l in langs])
        self.path(body, "output_folder", _("Output folder (CSV files and logs)"), cfg.get("output_folder", "Output"),
                  "folder", _("A name alone means a folder next to the scripts."))
        self.entry(body, "output_keep", _("Output files kept per kind (0 = keep all)"), cfg.get("output_keep", 5), 6,
                   _("The older ones are removed when a new one is written; xmp_backup zips are never removed."))

        buttons = ttk.Frame(self, padding=(12, 0, 12, 12))
        buttons.pack(fill="x")
        ttk.Button(buttons, text=_("Save"), command=self.save).pack(side="right")
        ttk.Button(buttons, text=_("Cancel"), command=self.destroy).pack(side="right", padx=6)
        ttk.Button(buttons, text=_("Open config.txt in Notepad"),
                   command=lambda: open_text(C.CONFIG_FILE)).pack(side="left")
        self.grab_set()

    # --- building blocks
    def section(self, body, text):
        ttk.Label(body, text=text, font=("Segoe UI", 10, "bold")).grid(
            row=self.row, column=0, columnspan=3, sticky="w", pady=(10 if self.row else 0, 2))
        self.row += 1

    def hint(self, body, text):
        if text:
            ttk.Label(body, text=text, foreground="gray").grid(row=self.row, column=1, columnspan=2, sticky="w", padx=4)
            self.row += 1

    def entry(self, body, key, label, value, width, hint=""):
        ttk.Label(body, text=label + " :").grid(row=self.row, column=0, sticky="w")
        v = tk.StringVar(value=str(value))
        ttk.Entry(body, textvariable=v, width=width).grid(row=self.row, column=1, sticky="w", padx=4, pady=2)
        self.fields[key] = ("int" if isinstance(value, int) else "text", v)
        self.row += 1
        self.hint(body, hint)

    def path(self, body, key, label, value, kind, hint=""):
        ttk.Label(body, text=label + " :").grid(row=self.row, column=0, sticky="w")
        v = tk.StringVar(value=str(value))
        ttk.Entry(body, textvariable=v, width=70).grid(row=self.row, column=1, sticky="we", padx=4, pady=2)
        ttk.Button(body, text=_("Browse…"), command=lambda: self.browse(v, kind)).grid(row=self.row, column=2)
        self.fields[key] = (kind, v)
        self.row += 1
        self.hint(body, hint)

    def choice(self, body, key, label, value, choices, hint=""):
        ttk.Label(body, text=label + " :").grid(row=self.row, column=0, sticky="w")
        cb = ttk.Combobox(body, values=[c[1] for c in choices], state="readonly", width=68)
        cb.current(next((i for i, c in enumerate(choices) if c[0] == value), 0))
        cb.grid(row=self.row, column=1, sticky="w", padx=4, pady=2)
        self.fields[key] = ("choice", (cb, choices))
        self.row += 1
        self.hint(body, hint)

    def browse(self, var, kind):
        start = var.get().strip()
        if kind in ("file", "csv") and start and not os.path.isabs(start):
            start = os.path.join(HERE, start)
        if kind == "folder":
            if start and not os.path.isabs(start):
                start = os.path.join(HERE, start)
            d = filedialog.askdirectory(parent=self, mustexist=False,
                                        initialdir=start if os.path.isdir(start) else HERE)
        else:
            types = [(_("Programs"), "*.exe")] if kind == "file" else [(_("CSV files"), "*.csv")]
            d = filedialog.askopenfilename(parent=self, filetypes=types + [(_("All files"), "*.*")],
                                           initialdir=os.path.dirname(start) if start else HERE)
        if not d:
            return
        d = os.path.normpath(d)
        # a file or folder next to the scripts is kept as a plain name, as config.txt does
        if os.path.normcase(os.path.dirname(d)) == os.path.normcase(HERE) and kind in ("csv", "folder"):
            d = os.path.basename(d)
        var.set(d)

    def save(self):
        values = {}
        for key, (kind, w) in self.fields.items():
            if kind == "choice":
                cb, choices = w
                values[key] = choices[cb.current()][0]
                continue
            val = w.get().strip()
            if kind == "int":
                try:
                    val = int(val)
                except ValueError:
                    return messagebox.showerror(_("Settings"), _("{field}: a whole number is expected.",
                                                                 field=key), parent=self)
            elif kind == "folder" and key in ("library", "photos_root") and val and not val.endswith("\\"):
                val += "\\"                     # the form config.txt uses for these two folders
            values[key] = val
        problems = []
        if values["cli"] and not os.path.isfile(values["cli"]):
            problems.append(_("Command-line program not found: {path}", path=values["cli"]))
        for key in ("library", "photos_root"):
            if values[key] and not os.path.isdir(values[key]):
                problems.append(_("Folder not found: {path}", path=values[key]))
        if problems and not messagebox.askyesno(_("Settings"), "\n".join(problems) + "\n\n" + _("Save anyway?"),
                                                icon="warning", default="no", parent=self):
            return
        try:
            write_config(C.CONFIG_FILE, values)
        except Exception as e:
            return messagebox.showerror(_("Settings"), _("Not saved: {error}", error=e), parent=self)
        self.destroy()
        if self.app.proc is not None:
            return messagebox.showinfo(_("Settings"), _("Saved. They apply when the window is opened again "
                                                        "(a script is running: close it afterwards)."))
        if messagebox.askyesno(_("Settings"), _("Saved. Open the window again now so that they apply?")):
            subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=HERE,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.app.destroy()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(_("{app} scripts"))
        self.geometry("1180x780")
        self.minsize(900, 600)
        self.proc = None
        self.queue_runs = []
        self.stream = queue.Queue()
        self.dry_ok = set()
        self.signature = None
        self.applying = False
        self.start = 0.0

        self.state_data = load_state()
        self.build_library_bar()
        top = ttk.Frame(self, padding=6)
        top.pack(fill="both", expand=False)
        self.tree = ttk.Treeview(top, show="tree", height=17, selectmode="browse")
        self.tree.column("#0", width=290)
        self.tree.pack(side="left", fill="y")
        self.forms, self.specs = {}, {}
        right = ttk.Frame(top, padding=(10, 0))
        right.pack(side="left", fill="both", expand=True)
        for group, items, *unfold in SCRIPTS:
            g = "" if group is None else self.tree.insert("", "end", text=group,
                                                          open=unfold[0] if unfold else True)
            for s in items:
                if os.path.exists(os.path.join(HERE, s["file"])):
                    self.tree.insert(g, "end", text=s["title"], iid=s["file"])
                    self.specs[s["file"]] = s
        self.tree.bind("<<TreeviewSelect>>", self.select)

        self.v_title = tk.StringVar()
        ttk.Label(right, textvariable=self.v_title, font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.v_summary = tk.StringVar()
        ttk.Label(right, textvariable=self.v_summary, wraplength=820, justify="left").pack(anchor="w", pady=(2, 8))
        self.form_frame = ttk.Frame(right)
        self.form_frame.pack(fill="x")
        buttons = ttk.Frame(right, padding=(0, 10, 0, 0))
        buttons.pack(fill="x")
        self.b_dry = ttk.Button(buttons, text=_("Dry run"), command=lambda: self.launch(False))
        self.b_dry.pack(side="left")
        self.b_apply = ttk.Button(buttons, text=_("Apply"), command=lambda: self.launch(True))
        self.b_apply.pack(side="left", padx=6)
        self.b_stop = ttk.Button(buttons, text=_("Stop"), command=self.stop, state="disabled")
        self.b_stop.pack(side="left")
        ttk.Button(buttons, text=_("Help"), command=self.help).pack(side="right")
        ttk.Button(buttons, text=_("Settings"), command=lambda: SettingsDialog(self)).pack(side="right", padx=6)
        ttk.Button(buttons, text=_("Output folder"), command=self.open_output).pack(side="right")
        self.v_state = tk.StringVar(value=_("Ready."))
        ttk.Label(buttons, textvariable=self.v_state, foreground="gray").pack(side="left", padx=12)

        bottom = ttk.Frame(self, padding=(6, 0, 6, 6))
        bottom.pack(fill="both", expand=True)
        self.out = ScrolledText(bottom, font=FONT, wrap="word", height=18)
        self.out.pack(fill="both", expand=True)
        self.out.tag_config("title", foreground="#1f4e9e", font=FONT + ("bold",))
        self.out.tag_config("stop", foreground="#b00020", font=FONT + ("bold",))
        self.out.tag_config("done", foreground="#1b7a2f", font=FONT + ("bold",))
        self.out.configure(state="disabled")
        foot = ttk.Frame(bottom)
        foot.pack(fill="x", pady=(4, 0))
        ttk.Label(foot, text=_("Files written (double-click to open):")).pack(side="left", anchor="n")
        self.products = tk.Listbox(foot, height=3)
        self.products.pack(side="left", fill="x", expand=True, padx=6)
        self.products.bind("<Double-Button-1>", self.open_product)
        ttk.Button(foot, text=_("Clear the display"), command=self.clear).pack(side="right", anchor="n")

        self.protocol("WM_DELETE_WINDOW", self.close)
        first = next(iter(self.specs), None)
        if first:
            self.tree.selection_set(first)
        self.after(100, self.poll)
        self.after(500, self.interrupted_run)
        if C.CONFIG_CREATED or not os.path.isfile(C.CLI):
            self.after(300, self.first_run)

    def interrupted_run(self):
        if os.path.isdir(C.STATE_DIR) and any(n.startswith("sidecars-") for n in os.listdir(C.STATE_DIR)):
            messagebox.showwarning(
                _("Sidecars to finish"),
                _("A previous run was interrupted while sidecar writing was paused: some sidecars are "
                  "not written yet, and automatic writing may still be off in {app}.\n\nRun any "
                  "script (the Inventory, for instance): it finishes the job before anything else."))

    def first_run(self):
        messagebox.showinfo(_("Settings needed"),
                            _("Fill in config.txt ({app} CLI, language, and the default library and photos root), "
                              "save it, then restart this window.\n\nIt will open now."))
        open_text(C.CONFIG_FILE)

    # --- library and photos root, remembered between sessions
    def build_library_bar(self):
        bar = ttk.Frame(self, padding=(6, 6, 6, 0))
        bar.pack(fill="x")
        libs = self.state_data.get("libraries") or []
        last = self.state_data.get("last") or C.LIBRARY
        root = next((l.get("root") for l in libs if l.get("path") == last), None) or C.ROOT
        ttk.Label(bar, text=_("Library:")).grid(row=0, column=0, sticky="w")
        self.v_library = tk.StringVar(value=last)
        self.cb_library = ttk.Combobox(bar, textvariable=self.v_library, width=60,
                                       values=[l.get("path") for l in libs if l.get("path")])
        self.cb_library.grid(row=0, column=1, sticky="we", padx=4)
        self.cb_library.bind("<<ComboboxSelected>>", self.library_chosen)
        ttk.Button(bar, text=_("Browse…"), command=self.browse_library).grid(row=0, column=2)
        ttk.Label(bar, text=_("Photos root:")).grid(row=0, column=3, sticky="w", padx=(12, 0))
        self.v_root = tk.StringVar(value=root)
        ttk.Entry(bar, textvariable=self.v_root, width=34).grid(row=0, column=4, sticky="we", padx=4)
        ttk.Button(bar, text=_("Browse…"), command=self.browse_root).grid(row=0, column=5)
        bar.columnconfigure(1, weight=2)
        bar.columnconfigure(4, weight=1)
        CURRENT["root"] = root
        self.v_root.trace_add("write", lambda *a: self.root_changed())

    def library_chosen(self, _evt=None):
        for l in self.state_data.get("libraries") or []:
            if l.get("path") == self.v_library.get() and l.get("root"):
                self.v_root.set(l["root"])

    def browse_library(self):
        d = filedialog.askdirectory(title=_("Choose a {app} library"), mustexist=True,
                                    initialdir=self.v_library.get() or os.path.expanduser("~"))
        if d:
            self.v_library.set(os.path.normpath(d))
            self.library_chosen()

    def browse_root(self):
        d = filedialog.askdirectory(title=_("Choose the folder that holds the photos"), mustexist=True,
                                    initialdir=self.v_root.get() or os.path.expanduser("~"))
        if d:
            self.v_root.set(os.path.normpath(d))

    def root_changed(self):
        CURRENT["root"] = os.path.normpath(self.v_root.get().strip()) if self.v_root.get().strip() else ""
        # forms keep folders of the old root: rebuild them with the new one
        for f in self.forms.values():
            f.destroy()
        self.forms.clear()
        self.select()

    def remember_library(self, lib, root):
        libs = [l for l in self.state_data.get("libraries") or [] if l.get("path") != lib]
        self.state_data["libraries"] = ([{"path": lib, "root": root}] + libs)[:12]
        self.state_data["last"] = lib
        save_state(self.state_data)
        self.cb_library.configure(values=[l["path"] for l in self.state_data["libraries"]])

    def check_library(self):
        """(library, root) chosen in the window, or None after telling what is wrong."""
        lib = os.path.normpath(self.v_library.get().strip()) if self.v_library.get().strip() else ""
        root = CURRENT["root"]
        if not lib or not os.path.isdir(lib):
            messagebox.showerror(_("Library"), _("Library folder not found:\n{path}", path=lib))
            return None
        if not looks_like_library(lib) and not messagebox.askyesno(
                _("Library"), _("This folder does not look like a {app} library (no catalog.snap):"
                                "\n{path}\n\nUse it anyway?", path=lib), icon="warning", default="no"):
            return None
        if not root or not os.path.isdir(root):
            messagebox.showerror(_("Photos root"), _("Photos root not found:\n{path}", path=root))
            return None
        return lib, root

    def help(self):
        for name in ("README.%s.md" % C.LANGUAGE, "README.md"):
            if os.path.exists(os.path.join(HERE, name)):
                return open_path(os.path.join(HERE, name))

    def select(self, _evt=None):
        sel = self.tree.selection()
        if not sel or sel[0] not in self.specs:
            return
        s = self.specs[sel[0]]
        for f in self.forms.values():
            f.pack_forget()
        if sel[0] not in self.forms:
            self.forms[sel[0]] = Form(self.form_frame, s)
        self.forms[sel[0]].pack(fill="x")
        self.v_title.set("%s   (%s)" % (s["title"], s["file"]))
        self.v_summary.set(s["summary"])
        self.update_buttons()

    def current(self):
        sel = self.tree.selection()
        return sel[0] if sel and sel[0] in self.specs else None

    def borrowed(self, file):
        """"NAME=value;..." of the settings shown on another script's page (its defaults if never opened)."""
        iid = next((i for i, s in self.specs.items() if s["file"] == file), None)
        if iid is None:
            return ""
        if iid not in self.forms:
            self.forms[iid] = Form(self.form_frame, self.specs[iid])     # built, not shown
        return ";".join(a[2:] for a in self.forms[iid].setting_args())

    def update_buttons(self):
        busy = self.proc is not None
        iid = self.current()
        ro = bool(iid and self.specs[iid].get("read_only"))
        self.b_dry.configure(text=_("Run (read only)") if ro else _("Dry run"),
                             state="disabled" if busy or not iid else "normal")
        self.b_apply.configure(state="disabled" if busy or ro or not iid else "normal")
        self.b_stop.configure(state="normal" if busy else "disabled")
        self.tree.state(["disabled"] if busy else ["!disabled"])

    def launch(self, apply):
        iid = self.current()
        if not iid or self.proc is not None:
            return
        s = self.specs[iid]
        chosen = self.check_library()
        if not chosen:
            return
        self.lib_env = {"LC_LIBRARY": chosen[0], "LC_PHOTOS_ROOT": chosen[1]}
        try:
            runs = self.forms[iid].runs()
        except ValueError as e:
            messagebox.showerror(_("Incomplete settings"), str(e))
            return
        # settings taken from other pages at launch time (the chain uses those of quality and culling)
        extra = ["--%s=%s" % (name, self.borrowed(file)) for name, file in s.get("borrow", [])]
        runs = [(label, args + extra) for label, args in runs]
        signature = (iid, chosen, tuple(tuple(a) for _l, a in runs))
        via_app = C.CONNECTION != "library" and C.app_running()
        running = [] if via_app else app_processes()
        if running and not messagebox.askyesno(
                _("{app} seems to be open"),
                _("Running: {names}\n\n{app} does not answer on its control port ({port}): the "
                  "script will open the library itself, which fails while it is open elsewhere.\n\n"
                  "Run anyway?", names=", ".join(running), port=C.PORT[1]), icon="warning", default="no"):
            return
        if apply:
            details = "\n".join("  " + " ".join(a) for _l, a in runs) or "  " + _("(no setting)")
            text = (_("Apply {title}?", title=s["title"]) + "\n\n" + _("Library: {path}", path=chosen[0])
                    + "\n\n" + details + "\n")
            if signature not in self.dry_ok:
                text += "\n⚠ " + _("No successful dry run with exactly these settings since this window "
                                   "was opened.") + "\n"
            else:
                text += "\n" + _("If the catalogue has not changed since the dry run, its plan is reused "
                                  "without reading the photos again.") + "\n"
            text += "\n" + _("This time, the catalogue will be changed.")
            if not messagebox.askyesno(_("Confirm"), text, icon="warning", default="no"):
                return
        self.remember_library(*chosen)
        self.applying, self.signature, self.start = apply, signature, time.time()
        self.products.delete(0, "end")
        script = os.path.join(HERE, s["file"])
        # --use-plan: the script reuses its dry run's plan if the catalogue has not changed since
        self.queue_runs = [(label, [PYTHON, "-u", script] + args + (["--apply", "--use-plan"] if apply else []))
                           for label, args in runs]
        mode = _("APPLY") if apply else (_("READ") if s.get("read_only") else _("DRY RUN"))
        way = _("through the open {app}") if via_app else _("library opened directly")
        self.write("\n%s  %s — %s  (%s)\n" % (time.strftime("%H:%M:%S"), mode, s["title"], way), "title")
        self.next_run()

    def next_run(self):
        if not self.queue_runs:
            return self.finish(True)
        label, cmd = self.queue_runs.pop(0)
        if label:
            self.write("--- %s\n" % label, "title")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", **self.lib_env)
        try:
            self.proc = subprocess.Popen(cmd, cwd=HERE, env=env, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         encoding="utf-8", errors="replace", bufsize=1,
                                         creationflags=NO_WINDOW)
        except OSError as e:
            self.write(_("Cannot start: {error}", error=e) + "\n", "stop")
            return self.finish(False)
        self.v_state.set(_("Running…"))
        self.update_buttons()
        threading.Thread(target=self.read, args=(self.proc,), daemon=True).start()

    def read(self, proc):
        for line in proc.stdout:
            self.stream.put(("line", line))
        proc.wait()
        self.stream.put(("end", proc.returncode))

    def poll(self):
        try:
            while True:
                kind, val = self.stream.get_nowait()
                if kind == "line":
                    tag = "stop" if val.startswith((_("STOP"), "STOP", "Traceback")) else (
                        "done" if val.startswith((_("Done"), _("Finished"))) else None)
                    self.write(val, tag)
                else:
                    self.proc = None
                    if val != 0:
                        self.write(_("The script stopped (code {code}).", code=val) + "\n", "stop")
                        self.queue_runs = []
                        self.finish(False)
                    else:
                        self.next_run()
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def finish(self, ok):
        self.proc = None
        if ok and not self.applying:
            self.dry_ok.add(self.signature)
        self.v_state.set(_("Finished.") if ok else _("Stopped."))
        secs = int(time.time() - (getattr(self, "start", None) or time.time()))
        took = "%d h %02d min %02d s" % (secs // 3600, secs // 60 % 60, secs % 60) if secs >= 3600 else \
            "%d min %02d s" % (secs // 60, secs % 60)
        when = time.strftime("%H:%M:%S")
        if ok:
            self.write(_("Finished at {time} (duration {duration}).", time=when, duration=took) + "\n", "done")
        else:
            self.write(_("Stopped at {time} (duration {duration}).", time=when, duration=took) + "\n", "stop")
        self.list_products()
        self.update_buttons()

    def stop(self):
        if self.proc is None:
            return
        if not messagebox.askyesno(_("Stop"), _("Stop the running script?\n\nCommands already sent to "
                                                "{app} will complete; run a dry run afterwards to "
                                                "see where things stand."), icon="warning", default="no"):
            return
        self.queue_runs = []
        try:
            self.proc.terminate()
        except OSError:
            pass

    def write(self, text, tag=None):
        self.out.configure(state="normal")
        self.out.insert("end", text, tag)
        self.out.see("end")
        self.out.configure(state="disabled")

    def clear(self):
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        self.out.configure(state="disabled")

    def list_products(self):
        self.products.delete(0, "end")
        if not os.path.isdir(C.OUTPUT_DIR):
            return
        for name in sorted(os.listdir(C.OUTPUT_DIR)):
            p = os.path.join(C.OUTPUT_DIR, name)
            if name.lower().endswith(PRODUCTS) and os.path.getmtime(p) >= self.start - 1:
                self.products.insert("end", os.path.relpath(p, HERE))

    def open_output(self):
        os.makedirs(C.OUTPUT_DIR, exist_ok=True)
        open_path(C.OUTPUT_DIR)

    def open_product(self, _evt=None):
        sel = self.products.curselection()
        if sel:
            open_path(os.path.join(HERE, self.products.get(sel[0])))

    def close(self):
        if self.proc is not None and not messagebox.askyesno(
                _("Script running"), _("A script is still running. Close anyway (it will be stopped)?"),
                icon="warning", default="no"):
            return
        if self.proc is not None:
            try:
                self.proc.terminate()
            except OSError:
                pass
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
