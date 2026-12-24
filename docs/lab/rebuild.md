# From the raw files to the scores in one command (ADR-760)

Research and decision support only, not an avalanche forecast.

```bash
git clone https://github.com/benfirth-parks/banff-snowpack.git && cd banff-snowpack
bash scripts/rebuild_scores.sh
```

From a clone already in use, `bash scripts/rebuild_scores.sh --into <new folder>` copies the current commit to a new
folder and rebuilds there, so nothing built earlier is reused.

It makes the Python environment with pinned package versions, restores the raw files, builds every test case, runs the
site's main model on them and compares each score with the stored one. The last line of the summary is the answer:
**every score exactly the same**, or not. The command succeeds (exit 0) only when they are all the same.

## What is compared

The site's main model (`config/site_main_model.json`) on the open past winters, 1997-98 to 2022-23: the forecasts at the
three Banff plots and at Parker Ridge, each run from the last pit and weather-only. Every score field of every
forecast is compared, not only the average. The stored scores (`config/rebuild_reference.csv.gz`) hold case ids (plot
and time) and numbers: no pit content, no names.

The check winters (2023-26) and the winter under way are never scored by this command.

## Where the raw files come from

| Input | Source |
|---|---|
| Original pit files | the private store (`SNOWAGENT_PITS_STORE`), else this clone's own history (needs a full clone, not a shallow one; checked to give the same pits); never committed (ADR-165) |
| Pit transcriptions, station files | this repository (`observations/`, `archive/`) |
| ERA5 weather, Banff | the repository's extracted copy (branch `claude/lab-era5-box`), or the public mirror with `--era5-from-mirror` (hours) |
| ERA5 weather and stations, Parker Ridge | the repository's prepared copy (branch `claude/lab-jasper-data`) |

So "raw" stops at the extracted copy for ERA5 (by default) and at the converted tables for Parker Ridge's stations.

## Reading the result

`data/rebuild/report.md` has the summary, `report.json` the same for programs, `scores.csv.gz` every rebuilt score and
the `.log` files each step. When scores differ, the report lists the first differences and says which input group or
package differs from the reference.

"Same except for the last decimals" can happen on another kind of processor or package version. It still counts as not
exact (exit 1).

First run, 24 December 2026, in a fresh folder on a 4-core Linux cloud computer: 16 minutes, 2,160 forecasts and 82,080
numbers, all exactly the same as scores stored earlier that day by a separate test.

## After the main model or a rule changes

The stored scores belong to one model and one version of the code. When the main model has changed, the command stops and says so.
To repeat an old result, check out the commit it was made on. To store new reference scores, run
`bash scripts/rebuild_scores.sh --into <new folder> --write-reference` and copy the two `config/rebuild_reference.*`
files back. Say in the pull request why the scores moved.

## Not covered

- SNOWPACK's own scores and the published similarity measure, which need the engine and R.
- Training: the model's settings are taken as they are in `config/site_main_model.json`.
