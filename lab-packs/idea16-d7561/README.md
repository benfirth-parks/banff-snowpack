# Idea 16 on the Mac (station winters only, 18 rounds, honest held-out draw 7561)
1. Worktree of banff-snowpack at main (defa618 or later). Data: data/lab and data/lab_jasper cases built (lab prepare / build-cases, jasper prepare-area; see held-out-recipe scripts/setup.sh).
2. cp lab-heldout.yaml lab_jasper-heldout.yaml <worktree>/config/ ; cp config/lab.yaml lab.yaml.orig ; cp config/lab-heldout.yaml config/lab.yaml  (restore after the run)
3. From the worktree root: O=<this folder>/inputs python <this folder>/train_station_mac.py   (resumable; ~5-7 h on 4 workers; WORKERS env to change)
4. Winner = top row of the last round's leaderboard in data/lab/outputs/training/tm-station-d7561-fold1of1 (save as genome json).
5. Score (optional on Mac, else send the winner json back): score.sh tmstation <inputs/hardfix-start.json> <winner.json> (edit its /home/user/ho paths), then herla.py runs (needs R + sarp.snowprofile.alignment).
Send the winner genome json (and sim parquets if scored) to the thread "Try new training methods".
