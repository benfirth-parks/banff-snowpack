# Retrain with the pit second-opinion rule on (12 rounds, honest held-out draw 7561). Needs main at ad96b2a or later (PR 256).
Same set-up as ../../training-methods-2026-12-22/mac-idea15, with this folder's two yaml files and start genome.
1. Worktree of banff-snowpack at main (ad96b2a or later). Data: data/lab and data/lab_jasper cases built.
2. cp lab-heldout-so.yaml lab_jasper-heldout-so.yaml <worktree>/config/ ; cp config/lab.yaml lab.yaml.orig ; cp config/lab-heldout-so.yaml config/lab.yaml  (restore after the run)
3. From the worktree root: O=<training-methods-2026-12-22>/mac-idea16/inputs python <this folder>/train_so_mac.py   (plain-start-so.json must sit beside the script; resumable; WORKERS env). Each round runs the model twice per case, so expect about 3x the usual round time (roughly 4 to 5 h in all).
4. Winner = top row of the last round's leaderboard in data/lab/outputs/training/so-pits-d7561-fold1of1 (save as genome json).
5. Send the winner genome json to the thread "Test ideas from the snowpack literature review". Scoring is done there (cloud), including the control: the 21 Dec honest winner with the rule switched on.
