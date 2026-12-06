# Batch scripts for Chromaforge (and LightCraft)

Python scripts, with a small window to launch them, to put a big Chromaforge library (a fork of [LightCraft](https://github.com/storytold/lightcraft)) in order on Windows: sidecars, faces, keywords and place fields, culling and quality, previews, and — if you keep your JPGs as photos of their own — RAW + JPG pairs.

![Scripts window](LC%20Scripts%20GUI%20Fr.jpg)

**Provided as is, without support.** They were written for one library and are shared as a starting point: copy them, change them, keep what is useful to you. First written for LightCraft 0.21.1, used today with Chromaforge 26.49. A later version may change a command and break a script. For LightCraft, set `app_name` and `cli` accordingly in `config.txt`.

## What they do

The scripts are laid out in the window as below. All start with `lc_` (or `cf_` when they only serve Chromaforge).

**At the top**

| Script | Purpose |
|---|---|
| `lc_inventory.py` | Read only. One line per photo: what the catalogue and the sidecar each hold (keywords, place fields and GPS, named and ignored faces, rating, flag, colour label), whether they agree, the missing sidecar, the app's sidecar status, and for a raw its companion JPG. Writes `inventory.csv`. |
| `lc_chain.py` | The chain: runs the ticked steps in order on a folder, then writes the sidecars **once**, only for the photos really changed, and switches automatic writing back on. Steps: unnamed faces, places, keywords of the named people, quality, assisted culling, face regions into the sidecars (ExifTool); plus stacks and mirror in "separate" mode. The steps share one listing of the folder while the catalogue is unchanged. |

**Faces**

| Script | Purpose |
|---|---|
| `lc_unnamed_faces.py` | Ignores (or removes) the faces found by automatic detection that nobody named. Named faces are never touched. |
| `lc_faces_small.py` | Finds the named faces too small to be good examples for recognition (from the latest export); gathers them in a review album, or adds the person's keyword, removes the name and ignores the face. |
| `lc_faces_keywords.py` | Gives each photo the keyword of every person named on it, when it is missing. Changes only those photos; sidecars written once at the end. |
| `lc_faces_export.py` | Read only. Writes every named face into `faces_library.json`: a backup of the face work that needs no app. |
| `lc_faces_import.py` | Adds to the catalogue the faces of the latest export that it is missing; a face with another name at the same place is listed as a conflict, never changed. |
| `lc_faces_to_xmp.py` | Writes the faces of the latest export into the `.xmp` sidecars as standard MWG face regions (read by Lightroom, digiKam, Chromaforge…), with ExifTool. Originals are never touched; a zip of the sidecars is made first. A self-test on two copies is offered. |
| `cf_index_faces.py` | Computes, with the app closed, the face fingerprints still missing then the thumbnails of the People view; resumes where it stopped. |

**Culling and quality**

| Script | Purpose |
|---|---|
| `lc_quality_scan.py` | Scores each photo 0..100 for technical quality (blur, noise, exposure, JPEG artifacts), kept on the photo. Can write flags and stars, never over yours unless explicitly asked. Works with the app open or closed (closed: 26.49.3+, `ALLOW_CLOSED`, on by default). Chromaforge 26.49.3+: sharpness measured on the faces (`FACE_AWARE`), no compression factor for JPEGs over 512 px; scores from older versions are not comparable. |
| `lc_cull.py` | Assisted culling: groups look-alike shots taken close together, scores focus, clipping, eyes open and aesthetic, marks the best of each group and suggests stars and a flag. Scores are always kept; flags and stars are written only when asked, never over yours. |

**Paths and sidecars**

| Script | Purpose |
|---|---|
| `lc_sidecars.py` | Writes the `.xmp` sidecars from the catalogue (one way), only those that lag behind the catalogue. |
| `lc_xmp_conflicts.py` | Compares field by field the catalogue and the sidecars that are in conflict or changed on disk; rewrites those without any difference, leaves the others. |
| `lc_reload.py` | Bulk "Reload from disk", to fill empty camera and lens fields. |

**Miscellaneous**

| Script | Purpose |
|---|---|
| `lc_previews.py` | Builds the standard previews (grid and loupe) and/or the smart previews. Only the preview store is written. The app itself skips the standard previews already built (so they cannot be counted beforehand); missing smart previews are counted by the dry run. |
| `lc_places.py` | Fills location / city / state / country from keywords, through a table (`places_table.csv`). |
| `lc_collapse_stacks.py` | Collapses every expanded stack. |
| `cf_jpg_xmp.py` | For the JPGs beside a raw (companions), writes `NAME.JPG.xmp` from the raw's sidecar, without the development settings. Only when needed (taking a JPG out of Chromaforge, handing it to another program). |

**Raw + JPG (JPGs kept as photos of their own)**: a group folded in "companions" mode, unfolded in "separate" mode (see below).

| Script | Purpose |
|---|---|
| `lc_relink.py` | Re-points photos to their path written with backslashes, to work around a path comparison problem that can make the RAW and its JPG write the **same** sidecar on Windows. Touches no file. |
| `lc_audit.py` | Read only. Lists the pairs whose keywords, rating, flag or place fields differ, and the photos with a place keyword but neither city nor country. |
| `lc_stacks.py` | Stacks each RAW + JPG pair, raw on top, collapsed. |
| `lc_mirror.py` | Gives a raw and its JPG the same keywords, fields, place, GPS, rating, flag and colour label; contradictions are listed, not touched. |

`lc_gui.py` is the window: choose a script, folders and settings, then *Dry run* and *Apply*. Folders are added one by one (*Add…*) or several at once (*Add several…*: the Windows folder selector, where Ctrl or Shift picks several folders, say the months of a year; it needs `pywin32`, which `Launch-GUI.bat` installs on its first run, or `uv run lc_gui.py` fetches by itself; without it, the button offers the subfolders of a parent folder to tick). Scripts of the « several » kind run once per folder; the inventory, the audit and the two face scripts (export, write into the sidecars) take all the folders in a single run and write one set of files. `lc_common.py` holds what they all share.

## Safety first

- **Every script is a dry run by default**: it counts, lists and writes its CSV files, changing nothing. It acts only with `--apply` (or the *Apply* button, which asks for confirmation).
- **The catalogue is the reference**; sidecars are written from it, never read back in bulk. No script deletes a photo; the only files removed are the older CSV files and logs of the output folder (see below).
- **Back up your library** before the first real run, and read the CSV files of a dry run before applying.
- Places, keywords of the people and the mirror rest on **your** keyword hierarchy: set the branches in `config.txt`, and see these scripts as examples to adapt.

## Installation

1. Install [uv](https://docs.astral.sh/uv/) (or Python 3.11 or later). The scripts use only the standard library; ExifTool is needed only to write face regions into sidecars.
2. Put the files in a folder and run `uv run lc_inventory.py` once: it creates `config.txt` from `config.example.txt` and stops.
3. Fill in `config.txt` (plain text, opens in Notepad, or the window's *Settings* button): name and command-line program of the app (`app_name`, `cli`), language, default library and photos root, how RAW + JPG pairs are handled (`raw_jpeg`), place keyword branches, output folder.
4. Optional but handy: give the app a control port, with the environment variable `LIGHTCRAFT_CONTROL_PORT=7980` (`setx LIGHTCRAFT_CONTROL_PORT 7980`) or by starting it with `--control 7980`, then **restart the app**. The scripts can then work **with the app open**.
5. Double-click `Launch-GUI.bat`, or run `uv run lc_gui.py`. At the top of the window, choose the **library** and its **photos root**: the window remembers each library used, with its root.

## How they reach the app

Only one program at a time can open a library.

- **App open** (and listening on its control port): the scripts send it their commands, and you see the changes live. They first check that the app has opened the library you chose, and stop otherwise. Ideal for small jobs. Do not use the app while a script runs, and keep its window visible.
- **App closed**: the scripts open the library themselves. Faster for big jobs on the whole library.

The choice is automatic; the first line printed says which way was taken (`connection` in `config.txt` forces it). The window warns when the app seems to be open without a control port, since the script would fail to open the library.

## RAW + JPG: "companions" or "separate"

`raw_jpeg` in `config.txt` says how the app treats a raw and the JPG of the same name beside it:

- **`companions`** (default; Chromaforge 26.49.1 and later): the JPG belongs to its raw, one photo, one sidecar. The window's "Raw + JPG" group is folded and the chain does not offer its steps.
- **`separate`**: two photos of their own. The group is unfolded and its steps (stacks, mirror) are offered in the chain.

The group stays available, folded, in "companions" mode: it serves for any other pair of files you may need to handle together.

## Applying after a dry run

The dry run of places, keywords of the people, mirror, stacks or unnamed faces keeps the exact list of changes it found, with the catalogue's change counter. When you then click *Apply* (or run with `--apply --use-plan`), the script reuses that list **only if the catalogue has not changed at all since** and the settings are the same; it then avoids reading every photo again, which saves minutes on a big library. If something changed meanwhile (an edit, another script), it says so and checks everything again.

## Writing sidecars in big jobs

With automatic writing on, writing the `.xmp` file takes most of the time of a change (about 80 % in a measure on a real library), and one grouped write at the end costs about half as much per photo. Places, keywords of the people, the mirror and the chain therefore **pause automatic writing, remember each changed photo, write their sidecars in one go at the end, and switch automatic writing back on whatever happens**. A photo touched by several steps is written once.

The app does not catch up by itself when automatic writing is switched back on, so the list of changed photos is kept in a small file (`.state` folder) while a job runs. If a job is killed, the next script you run finishes writing those sidecars and switches automatic writing back on before doing anything else; the window warns you at start-up. If automatic writing was already off in the app, the scripts leave it off and write no sidecar.

## Output files

CSV files and logs go to the output folder (`output_folder`, `Output` by default), never overwriting one another: `places_plan 2026-11-18 1.csv`, then `… 2.csv`. They are UTF-8 with `;` separators and open in Excel.

Only the last `output_keep` files of each kind are kept (5 by default, half as many for files of 5 MB or more, `0` = keep everything): the older ones are removed when a new one is written. The `xmp_backup` zips, the safety backups of the sidecars, are never removed.

## The places table

`places_table.csv` (name set by `places_table`) maps a keyword to the four place fields:

```
keyword;location;city;state;country
Places|France|Porquerolles;Porquerolles;Hyères;Provence-Alpes-Côte d'Azur;France
Type|Museums|Louvre;Musée du Louvre;Paris;Île-de-France;France
```

A museum keyword wins over a place keyword (the location becomes the museum). Photos whose keywords are missing from the table are listed in `places_to_check.csv`: add lines, run again. The branches are set by `places_branch` and `museums_branch`.

## Translations

Texts are written in English and translated by `lang/<code>.json` (`lang/fr.json` is provided). To add a language: copy `fr.json` to `it.json` for instance, translate the right-hand side keeping the `{names}` between braces (including `{app}`, the app's name), and set `language = "it"` (or `"auto"`). A missing text stays in English.

## From the command line

```
uv run lc_previews.py                                    # dry run with the values written in the script
uv run lc_previews.py --FOLDER="D:\Photos\2026\10" --SMART=0 --apply
```

## License

MIT. See `LICENSE`.
