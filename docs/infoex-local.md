# InfoEx checks on your own computer (ADR-280)

These tools check the snowpack model against InfoEx records. They are for you to run yourself, on your Mac. InfoEx
records never go to any AI tool or cloud service, and the tools are built so that they cannot quietly do so.

The AI assistant wrote and tested the tools on made-up sample files only. It has never seen an InfoEx record and
never should.

## The rules the tools enforce

- Records are read only from your **vault**: an encrypted disk image that macOS locks with a password.
- The tools refuse to read real records if an AI coding tool is running them (Claude Code, Remote Control, Codex,
  Cursor and others), if they are not run from a Terminal window you typed into, if the vault sits inside the code
  folder or a cloud folder (iCloud Drive, Dropbox, Google Drive, OneDrive), or if the vault is not encrypted.
- Only the fields the checks need are read. Observer names, comments and any other columns are skipped as the file
  is read and are never kept.
- Fatality-related records are left out. You list the dates in the vault, and nothing is scored until you have filled in
  the list (`[]` if there are none).
- Results are written inside the vault only. The one exception is the trained model settings, which you copy out yourself. The screen shows nothing about them unless you add `--show`.
- A shareable summary is switched off. Only you can switch it on (in the vault's `settings.yaml`), and even then it
  holds aggregate numbers only, hides any number built from fewer than 10 records, and stays in the vault until you
  read it and decide what to do with it.
- This winter (2026-27) is left out until the season is over, because it is the blind test winter.

## Good habits that the tools cannot enforce

- Keep the vault **closed** whenever an AI tool is working on your Mac (a Remote Control session, Claude Code,
  Claude with computer use or folder access). Open it only to run a check, then close it.
- Never give any AI tool access to `/Volumes/InfoEx` or the disk image file.
- Do not paste results, screenshots or file contents into any chat. If you choose to share an aggregate summary,
  use only the file from `export-summary`, after reading it.
- Type the vault password only into the macOS prompt.

## First time

In Terminal, from the code folder, with the lab's Python set up as usual:

1. Try everything on made-up data first:
   `snowagent-infoex make-samples ~/infoex-sample` then `snowagent-infoex score ~/infoex-sample --show`.
2. Create the encrypted vault (macOS asks you to choose a password):
   `snowagent-infoex vault create ~/InfoEx.sparsebundle`
   Keep the image outside the code folder and outside any cloud folder; your home folder is fine.
3. Open it: `snowagent-infoex vault open ~/InfoEx.sparsebundle` (it appears at `/Volumes/InfoEx`).
4. Set it up: `snowagent-infoex vault init /Volumes/InfoEx`
5. Put the InfoEx CSV exports in `/Volumes/InfoEx/incoming/` (Finder is fine).
6. In `/Volumes/InfoEx/settings.yaml`, fill in the fatality list (next section).
7. See how each file was read: `snowagent-infoex check /Volumes/InfoEx`
   This lists each file's table type, row count and any column headings it did not use. If a heading the checks
   need is listed (for example your export calls slab thickness something else), add it under `columns:` in
   `/Volumes/InfoEx/settings.yaml`; the file explains how.
   InfoEx's own download (`operationData.csv`, several tables in one file) needs no headings mapped. For it, `check`
   shows how many records each table has and how much of each key column was understood.
8. Match places to plots: `snowagent-infoex locations /Volumes/InfoEx` lists the place names in your files, most used
   first, in `/Volumes/InfoEx/locations.yaml`. Open that file and write `bow_summit`, `goats_eye`, `simpson`,
   `parker_ridge` or `all` after the places that stand for a plot. Leave the rest blank. Running it again keeps your
   answers. Avalanches, tests and weather at a blank place are not scored; weak layers and hazard assessments at a blank
   place count for the plots in `region_wide_plots`. Do not share this file: it holds place names.

## Leaving out fatality-related records

The tools cannot recognise these records, because they never read comments. In the vault's `settings.yaml`, list the
dates under `fatality_exclusions:`, including the days of any site investigation:

```yaml
fatality_exclusions:
  - date: 2001-01-01
  - {first: 2001-02-01, last: 2001-02-04, place: "Example Location Name"}
```

- Write `fatality_exclusions: []` if there are none. If your `settings.yaml` was made before this was added, add the line.
- An entry without a place leaves out everything on those days, in every table. This is the safest choice.
- An entry with a place (a plot name or an InfoEx location name) leaves out that place only. Records on those days with
  no place, or one that cannot be told apart, are left out too.
- With a list, records without a readable date are left out, because they cannot be checked against it.
- Listed days are taken out of the avalanche comparison, so they are not counted as days without avalanches.
- A related record on a day you did not list stays in. Add its date.

`check` and `score` print how many records each entry left out, without its dates or place. Zero means the dates or place
may be wrong. Results made before you filled in or changed the list still include the old records: delete those folders
from `results/` and run `score` again. The list stays in the vault. Do not paste it, or the counts, into any chat.

## Each time

1. `snowagent-infoex vault open ~/InfoEx.sparsebundle`
2. `snowagent-infoex score /Volumes/InfoEx` (add `--show` to read the summary on screen)
3. Read `/Volumes/InfoEx/results/<time>/summary.md`
4. `snowagent-infoex vault close`

## Training with the records (ADR-790)

The records can help choose between versions of the model. You run it; no AI sees a record or a score.

1. Unzip the training pack (public pits and weather, no InfoEx data) in your home folder.
2. Open the vault, then start: `caffeinate -i snowagent-infoex train /Volumes/InfoEx --pack ~/infoex-training-pack`
   It shows progress only. Ctrl-C stops it. The same command carries on from the last finished round.
3. Copy out the trained settings: `snowagent-infoex train-export /Volumes/InfoEx --pack ~/infoex-training-pack --out ~/Downloads/infoex-settings.json`
4. Close the vault.

`infoex-settings.json` holds model settings only: no record, score or count. They were chosen partly by the records. On invented records, someone with this file and the training pack could guess
recorded weak layers better than from public data alone (31% against 22%), so keep it private. Sharing it is your choice. The scores stay in the vault's `training` folder.
Winters from 2023-24 on, and everything on the fatality list, are left out. Changing the files or the list starts a new training.

## Do the records rank models as hidden pits do? (ADR-795)

`caffeinate -i snowagent-infoex bank /Volumes/InfoEx --pack ~/infoex-training-pack --models ~/infoex-model-bank.json`

It scores about 100 stored models against your weak layers and snow depths, and compares their order with their order on pits they never
trained on. If the two don't go together, choosing versions on the records cannot help. Ctrl-C stops it, and the same command carries on.
The answer is written to the vault's `bank` folder. Add `--show` to read it on screen. It is for you: nothing asks you to share it.

## Do the records favour the freeze pieces? (ADR-866)

`snowagent-infoex pieces /Volumes/InfoEx --versions ~/freeze-pieces.json --show`

It compares past winters run with and without the pieces in the frozen model of 25 December with your weak layers and snow depths. It takes under a
minute and trains nothing. The first row decides: for, against, or can't tell. The answer is written to the vault's `pieces` folder, and
`--show` also prints it. It is for you: nothing asks you to share it.

## Does the instability measure learn from your avalanche days? (ADR-886)

`snowagent-infoex instability /Volumes/InfoEx --show`

It needs `infoex-instability-pack.npz` (public, no InfoEx data) in your Downloads folder, or give its place with `--file`. It refits what counts as
a dangerous buried layer on your persistent avalanche days (size 2 and up) and slab thicknesses in the winters 2012-13 to 2021-22, then judges the refit on winters
it had not seen, against plain weather and against the numbers learned from Swiss pits. It takes a few minutes. The first line says better, no
better or can't tell. The answer and the refitted numbers stay in the vault's `instability` folder, and no command copies them out. It is for you:
nothing asks you to share it. Days on your fatality list are not counted as avalanche days or as quiet days, anywhere.
This is a separate version. The one fixed on 25 December 2026 for a single test in July 2027 stays as it is.

## Weak layers without a name (ADR-795)

InfoEx's layer table can come with a blank name column. The tools then look for each layer's date in the other tables: first by the
layer's ID, where a cell holds both the ID and the name, then by the days it was in use. The second way is an inference, used only when one
name fits clearly best. `check` says how many layers were dated each way, and how many were left without a date and not used.

## Several tests in one go (ADR-835)

1. Unzip the run folder (`run.json` and public model files, no InfoEx data) as `~/infoex-run`. The training pack stays in `~/infoex-training-pack`.
2. Close every AI tool, open the vault, then: `caffeinate -i snowagent-infoex run-all /Volumes/InfoEx`
   It first checks that everything is in place, then shows progress only. Add `--only-check` to do just the first part.
3. At the end it writes `~/infoex-run-settings.json` (model settings only) and closes the vault. If it says the vault is still open, close it yourself.
   Ctrl-C ends the run the same way. To carry on, open the vault and give the same command.
4. Some answers stay in the vault, for you alone. With every AI tool closed, open the vault and give: `snowagent-infoex answers /Volumes/InfoEx`

The settings hold no record, but they were chosen partly by your records and help someone guess them a little better than public data does, more so with
every side that comes out. Keep the file private. So the controls, and any side `run.json` does not list under `export`, stay in the vault. To add one
later: `snowagent-infoex run-export /Volumes/InfoEx Fx`. It also closes the vault.

A side of the training with fewer than all its starts finished is not copied out. Each side can have a control, trained on another winter's records:
if the control does as well, the gain was not from what your records say.

## Private reports (ADR-898)

With every AI tool closed and the vault open: `snowagent-infoex reports /Volumes/InfoEx`. It takes a few seconds and needs no other files.

It writes `0-summary.txt`, `1-wrong-depth.txt`, `2-worst-winters.txt` and `3-missed-layers.txt` to the vault's `reports` folder and opens them one after the
other: space or arrows to move, `q` to finish. Then it closes the vault. Add `--last` to read the newest reports again, or `--keep-open` to leave the vault
open. The reports name your layers and their dates, so they are for you alone: nothing asks for them and nothing copies them out.

## Pattern finder (ADR-900)

With every AI tool closed and the vault open: `snowagent-infoex patterns /Volumes/InfoEx`. It takes a few seconds and needs no other files.

It checks ten possible model mistakes, writes one page to the vault's `patterns` folder, opens it (`q` to finish) and closes the vault. `--last` reads the
newest page again and `--keep-open` leaves the vault open. Up to three letters marked STANDS OUT may be passed on, if the owner wants to. Nothing else
on the page leaves the vault.

## After the season: does the frozen model fit this winter's records? (ADR-893)

From 1 July 2027, with 2026-27 downloaded into the vault: `snowagent-infoex spring /Volumes/InfoEx --model ~/spring-model.json --show`

Its rules were fixed in December 2026. It is read once, and giving the command again shows the same answer. The answer is weak evidence either way:
on invented records a good model passed only 2 to 3 times in ten, and luck passed once in ten. It is for you: nothing asks you to share it.

## After the season: did the instability measure pick out this winter's avalanche days? (ADR-960)

From 1 July 2027, with 2026-27 downloaded into the vault: `snowagent-infoex second-judge /Volumes/InfoEx --show`

It needs `infoex-second-judge.json` in Downloads, which is made from public weather in July. It is read once. If you change the fatality list afterwards, the
command makes the answer again. One winter will mostly say "can't tell", even if the measure works. It is for you: nothing asks you to share it.

### The four earlier winters (ADR-961)

Open now: `snowagent-infoex second-judge /Volumes/InfoEx --earlier --show`, with `infoex-second-judge-earlier.json` in Downloads. The same check on 2022-23 to
2025-26, read once and apart from July's.

## What the checks measure

| Check | InfoEx records | Model | Measure |
|---|---|---|---|
| Persistent weak layers | Weak layer tracking | Weak layer tracker | Share of InfoEx layers the model formed within 3 days of the burial date (same grain, or any weak layer), against the share found by chance; share of model weak layers InfoEx never named; how much earlier or later the model lets a layer go than InfoEx marks it dormant |
| Stability tests | Test failures and their depths | Weak layer depths that day | Share of failures within 10 cm of a model weak layer, against the share of the column the model's weak layers cover (chance) |
| Avalanches | Size 2+ persistent, 2.5+ deep persistent, size 2+ natural | Deep slab flags, weak layer counts and depths, any extra daily signal (for example the instability graph) | How well the daily number separates avalanche days from other days (0.5 = no better than chance, 1 = perfect), with a range from resampling whole winters |
| Hazard assessments | Persistent and deep persistent problems, likelihood | Same daily numbers | Same measure, by elevation band, plus whether higher numbers go with higher likelihood |
| Profiles | Layers and snow depth | Model profile that day | Snow depth difference; share of observed facets, depth hoar and surface hoar layers the model has nearby, against chance |
| Weather | Snow depth at study plots | Model snow depth | Average difference |

Matching distances, size thresholds and the lead time are in `settings.yaml` under `matching:`.

## Model files

The checks read the model's public files: `weak_layers/` and `deep_slab/` folders, and any daily signal CSVs
(`plot,date,value`) in a `signals/` folder beside them. Files for past winters (2012-13 to 2024-25) are built by
`scripts/build_infoex_model_files.py` from public weather alone, with no restarts from pits (pits may be among the
InfoEx records, and weather alone is the fair test). The copy built on 21 Dec 2026 is in the project folder
`lab/infoex-model-files-2026-12-21/` (48 plot-winters; Parker Ridge 2014-15 to 2017-18 are missing because the site
has no weather for them). Copy that folder to your Mac (outside the vault is fine: it holds no InfoEx data) and set
`model_dir:` in `settings.yaml` to it, or pass `--model-dir`.

Research and decision support only. Not an avalanche forecast.

## Our readings against your own hazard ratings (`ratings`, ADR-1026)

Once, for the winters 2012-13 to 2025-26 (2026-27 is not read): does each of three readings (SK38-CCL across the alpine start zones, the persistent and
deep slab measure, a size reading) help a fuller weather line put a winter's days in the order your own alpine hazard ratings do? The readings come from
a public file made in the cloud from public weather (`infoex-hazard-readings.npz`, saved to Downloads). No model runs in the vault.

```
snowagent-infoex ratings /Volumes/InfoEx --columns   # which rating columns were found and how many days have a value; nothing is scored
snowagent-infoex ratings /Volumes/InfoEx --show      # the single look: the answer is written in the vault's hazard-ratings folder
```

The rating columns of InfoEx's download are found by their names. If `--columns` names the wrong ones, or none, list the right headings in
`settings.yaml` and run `--columns` again:

```
columns:
  hazard:
    rating_alp: ["the alpine rating heading"]
```

The answer is yes, no or can't tell for each reading. It stays in the vault and is for you alone. Research and decision support only, not an avalanche
forecast.
