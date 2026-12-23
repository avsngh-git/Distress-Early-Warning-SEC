"""The main model's scores for BF Borgers clients in 2023-2024, which the final test left out.

Same model, settings, training rows and dates as `src/models/vault.py`: clients never enter
training. Every other company must get the score already stored, or this stops. No capture rate is
computed, so the final test is not repeated.
"""

import numpy as np
import pandas as pd

from src.ingest.common import ROOT
from src.models import evaluate as ev
from src.models.ladder import xgb_with_prices
from src.models.run import SCORES as ROLLING
from src.models.vault import SCORES as VAULT
from src.models.vault import Test, borgers_clients, price_inputs_in_parts
from src.policy.run import MODEL
from src.prices.match import VAULT as PRICES

STORED = ROOT / "data" / "marts" / "shock" / "scores.parquet"
KEYS = ["scoring_date", "cik"]


def build(cfg: dict) -> pd.DataFrame:
    """Score every at-risk company on the 2023-2024 dates, clients included."""
    t = Test(cfg, cfg["vault_start"], cfg["vault_end"])
    rows = t.rows[t.rows["at_risk"]]
    left_out = rows["cik"].isin(borgers_clients()) & rows["scoring_date"].isin(t.dates)

    def training(rows, date, window):
        return ev.training_rows(rows, date, window) & ~left_out

    inputs = price_inputs_in_parts(rows, pd.read_parquet(PRICES))
    found = t.score(rows, {MODEL: xgb_with_prices(inputs, device=cfg["device"])}, jobs=2,
                    train_mask=training)
    out = rows.loc[found.index, KEYS].assign(score=found[MODEL], left_out=left_out)
    old = pd.read_parquet(VAULT, columns=[*KEYS, MODEL])
    both = out.merge(old, on=KEYS, how="outer", validate="one_to_one")
    others = both[~both["left_out"].astype(bool)]
    assert others[["score", MODEL]].notna().all(axis=None) and len(others) == len(old)
    assert np.abs(others["score"] - others[MODEL]).max() < 1e-6, "not the stored model"
    return out.drop(columns="left_out").reset_index(drop=True)


def all_scores(cfg: dict) -> pd.DataFrame:
    """Scores from 2022 on, with each company's percentile and place on the 2% list per date."""
    if not STORED.exists():
        STORED.parent.mkdir(parents=True, exist_ok=True)
        build(cfg).to_parquet(STORED, index=False)
    old = pd.read_parquet(ROLLING, columns=[*KEYS, MODEL]).rename(columns={MODEL: "score"})
    rows = pd.concat([old[old["scoring_date"] >= "2022-01-01"], pd.read_parquet(STORED)],
                     ignore_index=True)
    rows["listed"] = ev.review_list(rows, rows["score"], cfg["capacity"], cfg["seed"]).astype(float)
    rows["percentile"] = 100 * rows.groupby("scoring_date")["score"].rank(pct=True)
    return rows
