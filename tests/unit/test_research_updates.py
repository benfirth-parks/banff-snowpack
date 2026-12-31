"""The research page's "Latest updates" (ADR-340): the file's contract, the daily writer, and the page hooks."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from snowagent.ops.deploy import STATIC_FILES
from snowagent.web import research_updates as ru

ROOT = Path(__file__).resolve().parents[2]
MAIN, PREV, LABELS = ROOT / ru.MAIN, ROOT / ru.PREVIOUS, ROOT / ru.LABELS
NOW = datetime(2026, 12, 22, 14, 0, tzinfo=UTC)
ITEM = {"kind": "test", "text": "Tried a new idea on past winters; it tied with the main model.", "verdict": "no gain"}


def _add(path, day, items=(ITEM,)):
    return ru.add_day(day, list(items), path, now=NOW, main=MAIN, prior=PREV, labels=LABELS)


def test_the_committed_file_is_valid_and_on_the_page():
    data = ru.load(ROOT / ru.UPDATES)
    assert data.days, "the seed entry is missing"
    assert data.label.startswith("EXPERIMENTAL") and "not an avalanche forecast" in data.label
    assert "research-data/updates.json" in STATIC_FILES
    html = (ROOT / "web" / "test-record.html").read_text()
    assert 'id="updates"' in html and 'id="up-list"' in html and 'href="#updates"' in html
    assert "research-data/updates.json" in (ROOT / "web" / "research.js").read_text()


def test_a_day_is_added_newest_first_and_a_rerun_replaces_it(tmp_path):
    f = tmp_path / "updates.json"
    _add(f, date(2026, 12, 22))
    _add(f, date(2026, 12, 24))
    data = _add(f, date(2026, 12, 23))
    assert [d.date for d in data.days] == [date(2026, 12, 24), date(2026, 12, 23), date(2026, 12, 22)]
    again = _add(f, date(2026, 12, 23), [ITEM, {**ITEM, "kind": "score", "verdict": None}])
    assert len(again.days) == 3 and len(again.days[1].items) == 2
    assert ru.load(f) == again


def test_the_main_model_and_its_changed_settings_are_filled_in(tmp_path):
    _, gid = ru._genome(MAIN)
    _, old_id = ru._genome(PREV)
    genes = json.loads(MAIN.read_text())["genome"]["genes"]
    old = json.loads(PREV.read_text())["genome"]["genes"]
    f = tmp_path / "updates.json"
    first = _add(f, date(2026, 12, 1)).days[0].main_model  # a first entry, not on the day the model was chosen
    assert first.genome_id == gid and not first.changed and first.settings_fingerprint == ru.settings_fingerprint(genes)
    f.write_text(f.read_text().replace(gid, old_id))  # pretend the last entry ran the previous main model
    note = _add(f, date(2026, 12, 2)).days[0].main_model
    assert note.changed and note.previous_id == old_id
    assert {c.key for c in note.settings_changed} == {k for k in set(genes) | set(old) if genes.get(k) != old.get(k)}
    assert all(c.label for c in note.settings_changed)
    assert not _add(f, date(2026, 12, 3)).days[0].main_model.changed


@pytest.mark.parametrize("text", ["The rule (ADR-278) went live today on the site.", "Main model 7ab692eacb is live now.",
                                  "Turned proc_pit_second on for the main model.", "See report.md for the details of it."])
def test_items_carry_no_internal_identifiers(tmp_path, text):
    with pytest.raises(ValidationError):
        _add(tmp_path / "u.json", date(2026, 12, 22), [{**ITEM, "text": text}])


def test_days_out_of_order_are_refused():
    day = json.loads((ROOT / ru.UPDATES).read_text())["days"][0]
    with pytest.raises(ValidationError):
        ru.UpdatesFile.model_validate({"days": [{**day, "date": "2026-12-01"}, {**day, "date": "2026-12-02"}]})


def test_references_and_sources_are_kept(tmp_path):
    ref = "Herla, F., Horton, S., Mair, P., and Haegeli, P. (2021). Geoscientific Model Development, 14, 239-258."
    f = tmp_path / "u.json"
    data = ru.add_day(date(2026, 12, 22), [{**ITEM, "source": "some-report-2026-12-22"}], f, now=NOW, main=MAIN,
                      prior=PREV, labels=LABELS, references=[ref])
    assert data.days[0].references == [ref] and data.days[0].items[0].source == "some-report-2026-12-22"
    assert ru.load(f) == data
    with pytest.raises(ValidationError):
        ru.add_day(date(2026, 12, 23), [ITEM], f, now=NOW, main=MAIN, prior=PREV, labels=LABELS, references=["short"])


def test_the_committed_entries_cite_what_they_reference():
    for d in ru.load(ROOT / ru.UPDATES).days:
        text = " ".join(i.text for i in d.items)
        for author in {r.split(",")[0] for r in d.references}:
            assert author in text, f"{d.date}: {author} is referenced but not cited"


PAIR = {"plot": "Banff", "run": "pit", "winters": "past", "measure": "ours", "n": 877, "before": 66.33, "after": 66.90, "change": 0.57}


def test_the_current_main_model_has_its_before_and_after_scores():
    """A change of config/site_main_model.json brings its scores (docs/operations.md step 4c, ADR-530)."""
    newest = ru.load_changes(ROOT / ru.CHANGES).changes[0]
    now = ru.main_model_note(newest.date, None, ROOT / ru.MAIN, ROOT / ru.PREVIOUS, ROOT / ru.LABELS).genome_id
    assert newest.genome_id == now, f"add the scores of main model {now} to {ru.CHANGES}"


def test_the_days_that_changed_the_main_model_find_their_scores():
    ids = {c.genome_id for c in ru.load_changes(ROOT / ru.CHANGES).changes}
    for d in ru.load(ROOT / ru.UPDATES).days:
        assert not d.main_model.changed or d.main_model.genome_id in ids, d.date


@pytest.mark.parametrize("bad", [{"change": 0.7}, {"before": None}, {"measure": "other"}, {"after": 101.0, "change": 34.67}])
def test_scores_that_do_not_agree_are_refused(bad):
    ru.ScorePair.model_validate(PAIR)
    ru.ScorePair.model_validate({**PAIR, "before": None, "after": None})
    with pytest.raises(ValidationError):
        ru.ScorePair.model_validate({**PAIR, **bad})


def test_a_run_is_scored_once_and_not_also_unchanged():
    change = {"date": "2026-12-22", "title": "A change to the model", "text": "What the change does.",
              "genome_id": "0123456789", "scores": [PAIR], "source": "report"}
    ru.ModelChange.model_validate(change)
    for bad in ({"scores": [PAIR, PAIR]}, {"unchanged": [{"plot": "Banff", "run": "pit"}]}, {"text": "See ADR-278 for it."}):
        with pytest.raises(ValidationError):
            ru.ModelChange.model_validate({**change, **bad})


def test_the_page_shows_the_scores():
    html, js = (ROOT / "web" / "research.html").read_text(), (ROOT / "web" / "research.js").read_text()
    assert 'id="chg-list"' in html and "research-data/model_changes.json" in js
