# Fold G (rerun)

Valid rerun, 23 Dec 2026. The first run (marked invalid, kept aside on the Mac) let 5 Parker cases from the hidden winter 2002-03 train, because ADR-244 bars from the training area only the hidden winters that have Banff cases, and 2002-03 has none. Fixed in this fold's train_heldout.py (copied here): every drawn winter is barred from the training area as well. The pre-scoring leakage check is unchanged; its line is in fold.log.
