# Fold G: not valid, do not use

The leakage check before scoring failed (log: fold.log, line "leakage ... hits 5"), so this fold was not scored.
Parker training included 5 cases from the hidden winter 2002-03: PARK_20030116T1600Z_H72, PARK_20030223T1830Z_H72,
PARK_20030223T1830Z_NP, PARK_20030427T1700Z_H72 and PARK_20030427T1700Z_NP. The run excluded 2004-05, 2005-06 and the
locked winters from the area, but not 2002-03. 2002-03 has no Banff cases in the case set (ERA5 months missing), and the
area exclusion seems to cover only the hidden winters that Banff has.
The winner and fix in this folder were trained with those pits and must not be judged on fold G. Banff training was clean.
