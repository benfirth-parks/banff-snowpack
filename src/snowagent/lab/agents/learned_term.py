"""One small learned term inside the column model's faceting (ADR-366; experimental, off by default).

Hybrid snow models that keep the physics and learn one closure term inside it are the cautious form of a learned
snowpack model (Charbonneau et al. 2026, as cited in the project's structure literature review, idea 8). Here the
term is a multiplier on the hourly faceting progress of each element, the process behind the main model's largest
pit error (false facets, pit-miss ranking of 2026-12-20). Everything else in the column is unchanged.

The multiplier is ``exp(LOG_LIMIT x tanh(net))`` of a net with ``HIDDEN`` tanh units and no output bias, so

- it can never be outside 1/3 to 3 (``LOG_LIMIT`` = ln 3), whatever the weights;
- all-zero output weights give exactly 1: the column model as it was;
- it sees three numbers of the element only, each clipped to -1..1: snow temperature, density and relative height
  in the snowpack. No plot, date, winter or pit data can reach it.

That is ``N_WEIGHTS`` = 10 numbers. They live in ``config/learned_facet_term.json`` (absent: the term is off even
where the switch is on); ``SNOWAGENT_LEARNTERM`` names another file (a check's fit without its held-out winters).
The genome switch is ``proc_sw_learnfacet`` (process families, fixed, default off). The weights are found by an
evolution strategy that runs the whole column model against training-winter pits (``scripts`` of the experiment's
report folder), because the column's grain-form changes are not differentiable.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from functools import lru_cache
from pathlib import Path

import numpy as np

DEFAULT_FILE = Path(__file__).resolve().parents[4] / "config" / "learned_facet_term.json"
N_IN, HIDDEN = 3, 2
N_WEIGHTS = N_IN * HIDDEN + HIDDEN + HIDDEN  # input weights, hidden biases, output weights
LOG_LIMIT = math.log(3.0)
OVERRIDE: np.ndarray | None = None  # a training driver sets the weights here in its worker processes


def term_file() -> Path:
    env = os.environ.get("SNOWAGENT_LEARNTERM")
    return Path(env) if env else DEFAULT_FILE


def term_hash() -> str:
    """sha256 (16 hex) of the weights file in use, '' when there is none."""
    f = term_file()
    return hashlib.sha256(f.read_bytes()).hexdigest()[:16] if f.is_file() else ""


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> np.ndarray | None:
    w = np.asarray(json.loads(Path(path).read_text())["weights"], dtype=float)
    if w.shape != (N_WEIGHTS,) or not np.isfinite(w).all():
        raise ValueError(f"{path}: the learned faceting term needs {N_WEIGHTS} finite weights")
    return w


def weights() -> np.ndarray | None:
    if OVERRIDE is not None:
        return OVERRIDE
    f = term_file()
    return _load(str(f), f.stat().st_mtime) if f.is_file() else None


def is_on(g: dict) -> bool:
    return str(g.get("proc_sw_learnfacet", "off")) == "on" and weights() is not None


def features(t_c: np.ndarray, rho: np.ndarray, rel_height: np.ndarray) -> np.ndarray:
    """(n, 3) inputs in -1..1: snow temperature (-20..0 degC), density (100..400 kg m-3), relative height (ground
    -1, surface +1)."""
    x = np.stack([(np.asarray(t_c, dtype=float) + 10.0) / 10.0, (np.asarray(rho, dtype=float) - 250.0) / 150.0,
                  2.0 * np.asarray(rel_height, dtype=float) - 1.0], axis=1)
    return np.clip(x, -1.0, 1.0)


def multiplier(w: np.ndarray, t_c: np.ndarray, rho: np.ndarray, rel_height: np.ndarray) -> np.ndarray:
    """The faceting-rate multiplier of each element, always within 1/3..3."""
    w = np.asarray(w, dtype=float)
    w_in = w[: N_IN * HIDDEN].reshape(HIDDEN, N_IN)
    b = w[N_IN * HIDDEN: N_IN * HIDDEN + HIDDEN]
    v = w[N_IN * HIDDEN + HIDDEN:]
    h = np.tanh(features(t_c, rho, rel_height) @ w_in.T + b)
    return np.exp(LOG_LIMIT * np.tanh(h @ v))


__all__ = ["HIDDEN", "LOG_LIMIT", "N_WEIGHTS", "features", "is_on", "multiplier", "term_file", "term_hash",
           "weights"]
