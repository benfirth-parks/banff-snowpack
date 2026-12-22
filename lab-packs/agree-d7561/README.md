# Idea 4 on the Mac: train on pits the previous pit agrees with (12 rounds, honest held-out draw 7561)
Same set-up as ../../training-methods-2026-12-22/mac-idea15 (worktree, configs, inputs); only the script differs.
1. Worktree of banff-snowpack at main. Data: data/lab and data/lab_jasper cases built.
2. cp lab-heldout.yaml lab_jasper-heldout.yaml <worktree>/config/ ; cp config/lab.yaml lab.yaml.orig ; cp config/lab-heldout.yaml config/lab.yaml  (restore after the run). The two yaml files are in training-methods-2026-12-22/mac-idea16/.
3. From the worktree root: O=<training-methods-2026-12-22>/mac-idea16/inputs python <this folder>/train_agree_mac.py   (agree-weights.csv must sit beside the script; resumable; WORKERS env)
4. Winner = top row of the last round's leaderboard in data/lab/outputs/training/agree-d7561-fold1of1 (save as genome json).
5. Score as idea 15 (score.sh + herla.py), or send the winner json back.
Send the winner genome json (and sim parquets if scored) to the thread "Test ideas from the snowpack literature review".
