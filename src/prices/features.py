"""Price inputs per company and scoring date, from prices dated before the scoring date only."""

import numpy as np
import pandas as pd

from src.prices.match import OUT

FRESH = 90  # days within which the last price must fall
NEAR = 45  # a past price must be this close to the wanted day
NAMES = ["log_price", "price_age", "price_to_high", "return_3m", "return_1y", "volatility",
         "new_cusip", "price_days", "has_price"]


def past_price(rows: pd.DataFrame, prices: pd.DataFrame, days: int) -> pd.Series:
    """The price nearest to `days` before each row's last price, same CUSIP, or missing."""
    want = rows.assign(day=rows["last"] - pd.Timedelta(days=days)).sort_values("day")
    got = pd.merge_asof(want, prices.rename(columns={"price": "past"}).sort_values("date"),
                        left_on="day", right_on="date", by=["cik", "cusip"],
                        direction="nearest", tolerance=pd.Timedelta(days=NEAR))
    return got.set_index("row")["past"]


def price_inputs(rows: pd.DataFrame, prices: pd.DataFrame | None = None,
                 delay: int = 0, fresh: int = FRESH) -> pd.DataFrame:
    """NAMES, on the index of `rows` (needs `cik` and `scoring_date`).

    With a delay, only prices more than that many days before the scoring date are used.
    """
    if prices is None:
        prices = pd.read_parquet(OUT, columns=["cik", "date", "cusip", "price"])
    prices = prices.astype({"date": "datetime64[ns]"}).sort_values("date")
    r = pd.DataFrame({"row": rows.index, "cik": rows["cik"].to_numpy(),
                      "day": rows["scoring_date"].to_numpy().astype("datetime64[ns]")
                      - np.timedelta64(delay, "D")})
    r = pd.merge_asof(r.sort_values("day"),
                      prices.assign(last=prices["date"])[["cik", "date", "last", "cusip", "price"]],
                      left_on="day", right_on="date", by="cik", allow_exact_matches=False,
                      tolerance=pd.Timedelta(days=fresh)).drop(columns="date")
    seen = r.dropna(subset=["price"])
    base = seen[["row", "cik", "cusip", "last", "price"]]
    out = base.set_index("row")[["price"]]
    for name, days in (("return_3m", 91), ("return_1y", 365)):
        out[name] = np.log(out["price"] / past_price(base, prices, days))

    # Everything else looks at the year up to the last price.
    year = base[["row", "cik", "cusip", "last"]].merge(prices, on="cik", suffixes=("", "_then"))
    year = year[(year["date"] <= year["last"])
                & (year["date"] > year["last"] - pd.Timedelta(days=365))]
    same = year[year["cusip"] == year["cusip_then"]].sort_values(["row", "date"])
    group = same.groupby("row")
    step = np.log(same["price"]).groupby(same["row"]).diff()
    gap = group["date"].diff().dt.days
    scaled = (step / np.sqrt(gap)).where(gap <= 30)
    count = scaled.groupby(same["row"]).count()
    out["volatility"] = scaled.groupby(same["row"]).std().where(count >= 5)
    out["price_to_high"] = out["price"] / group["price"].max()
    out["price_days"] = group.size()
    changed = year["cusip"] != year["cusip_then"]
    out["new_cusip"] = changed.groupby(year["row"]).max().astype(float)
    out["log_price"] = np.log(out["price"])
    out["price_age"] = seen.set_index("row").eval("day - last").dt.days
    out["has_price"] = 1.0
    out = out.reindex(rows.index)
    out["has_price"] = out["has_price"].fillna(0.0)
    return out[NAMES].astype(float)
