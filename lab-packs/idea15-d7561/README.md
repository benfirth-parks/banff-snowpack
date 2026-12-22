# Idea 15 on the Mac (worst-plot selection, 12 rounds, honest held-out draw 7561). Inputs, configs, score scripts: ../mac-idea16/
1. Worktree of banff-snowpack at main (defa618 or later). Data: data/lab and data/lab_jasper cases built (lab prepare / build-cases, jasper prepare-area; see held-out-recipe scripts/setup.sh).
2. cp lab-heldout.yaml lab_jasper-heldout.yaml <worktree>/config/ ; cp config/lab.yaml lab.yaml.orig ; cp config/lab-heldout.yaml config/lab.yaml  (restore after the run)
3. From the worktree root: O=<training-methods folder>/mac-idea16/inputs python <this folder>/train_plot_mac.py   (resumable; ~6 h on 4 workers; WORKERS env to change)
4. Winner = top row of the last round's leaderboard in data/lab/outputs/training/tm-plot-d7561-fold1of1 (save as genome json).
5. Score (optional on Mac, else send the winner json back): score.sh tmplot <inputs/hardfix-start.json> <winner.json> (edit its /home/user/ho paths), then herla.py runs (needs R + sarp.snowprofile.alignment).
Send the winner genome json (and sim parquets if scored) to the thread "Try new training methods".
