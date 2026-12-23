# Second Tak Falls training (set B, draw 8823) on the Mac (ADR-382)

Same recipe as the 8823 baseline, plus Tak Falls' past pits (142 cases) and Tak's own snowfall and sensor-scale genes.
One run only; no variants. Setup is about 10 minutes beyond a worktree that already has `data/`.

1. New worktree at the commit named in the hand-over message (branch `claude/project-thread-pug0ii`), with its own copy
   of the honest worktree's `data/` (`cp -Rc` is instant on APFS) and of `profiles/`. `pip install -e .` (or
   PYTHONPATH=<worktree>/src) so this checkout's code runs, not another's. `config/lab-heldout.yaml` and
   `config/lab_jasper-heldout.yaml` are in the commit. `data/lab` needs the case set
   `loso_2009-2010+2017-2018+2021-2022` (built for the baseline; the run rebuilds it if missing).
2. Tak's cases. Pits come from `profiles/` and `observations/transcriptions`, Bosworth from `data/raw/fts360`, ERA5 from
   `data/interim/era5`: nothing needs copying. If ERA5 months are reported missing, that is fine (5 are missing in the
   cloud too: 2002-04, 2002-09 to 11, 2004-04).
       T="--config config/lab_tak_asis.yaml --data-root data/lab_tak_asis"
       snowagent lab prepare-area tak_asis --no-bundle
       snowagent lab init $T
       snowagent lab import $T --profiles-file data/lab_tak_asis/observed_profiles.jsonl
       snowagent lab build-cases $T
       python scripts/tak_training/combine.py                      # Parker + Tak -> data/lab_jtak
       python scripts/tak_training/fingerprint.py data/lab_jtak
   Must print PARK 227, TAK 190, ids 16e32f95aa75. `contents` is 02f28e92956a in the cloud; if only that differs, go on
   and send the value back. If the counts or ids differ, stop and tell me.
3. `cp config/lab-heldout.yaml config/lab.yaml` for the run; `git checkout config/lab.yaml` afterwards.
4. Train (resumable: same command). FRESH is the local copy of the fresh-hidden-winters pack (needs
   genomes/plain-start.json and genomes/gene-plan.json); HF is the start-of-run fix, not the winner's.
       DRAW=scripts/tak_training/draw-8823.json HF=<...>/hardfix-d8823.json FRESH=<pack> AREA_ROOT=data/lab_jtak \
       CHECK_ID=tak-d8823 WORKERS=6 caffeinate -i python scripts/tak_training/train_tak.py > tak-d8823.log 2>&1
   Expected in the log or run.json: 350 or so training-area cases, with 2009-10, 2017-18, 2021-22 and 2023-26 excluded.
   Safe under macOS spawn: checked with a spawned worker, which re-applies the held-out gene list on import.
5. Send back: round 12's population file and leaderboard (or the rank 1 genome as JSON), `result.json`, the log and the
   fingerprint line. The hardness refit and all scoring happen in the cloud.
