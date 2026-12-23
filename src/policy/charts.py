"""Two charts of the capacity curve. One measure each, so no chart has two scales."""

import matplotlib

from src.models.survival import GRID, INK, MUTED

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

DARK, LIGHT = "#0e3d7e", "#338ced"


def frame(title, ylabel, capacities):
    fig, ax = plt.subplots(figsize=(8, 4.8), layout="constrained")
    ax.set_title(title, loc="left", color=INK, fontsize=12, pad=12)
    ax.set_xscale("log")
    ax.set_xticks(capacities, [f"{100 * c:g}%" for c in capacities])
    ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xlabel("Share of companies reviewed on each date (log scale)", color=MUTED)
    ax.set_ylabel(ylabel, color=MUTED)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.tick_params(colors=MUTED, length=0)
    ax.set_axisbelow(True)
    for side, spine in ax.spines.items():
        spine.set_visible(side == "bottom")
        spine.set_color("#c2c2c2")
    return fig, ax


def line(ax, x, values, color, marker="o"):
    mid, low, high = zip(*values, strict=True)
    ax.fill_between(x, low, high, color=color, alpha=0.15, linewidth=0)
    ax.plot(x, mid, color=color, linewidth=2, marker=marker, markersize=8,
            markeredgecolor="white", markeredgewidth=1.5)
    return mid


def draw(found, out, base) -> None:
    x = list(found.index)
    at = x.index(base)
    fig, ax = frame("Failures caught by the length of the review list, 2015-2022",
                    "Failures caught", x)
    mid = line(ax, x, found["capture"], DARK)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(lambda v, _: f"{100 * v:.0f}%")
    ax.annotate(f"{100 * mid[at]:.0f}%", (base, mid[at]), xytext=(0, 12), ha="center",
                textcoords="offset points", color=INK, fontsize=10)
    fig.savefig(out / "capture_curve.png", dpi=200)

    fig, ax = frame("What a missed failure must cost for the last reviews to pay off, 2015-2022",
                    "Break-even, in reviews", x)
    for way, label, color, marker in (("once", "Each failure\ncounts once", LIGHT, "s"),
                                      ("every", "Every review\ncounts", DARK, "o")):
        values = [tuple(1 / p for p in (r[way][0], r[way][2], r[way][1])) for r in found["last"]]
        mid = line(ax, x, values, color, marker)
        ax.annotate(label, (x[-1], mid[-1]), xytext=(10, 0), textcoords="offset points",
                    va="center", color=INK, fontsize=9.5)
        ax.annotate(f"{mid[at]:.0f}", (base, mid[at]), xytext=(0, 10), ha="center",
                    textcoords="offset points", color=INK, fontsize=10)
    ax.set_ylim(0)
    fig.savefig(out / "break_even.png", dpi=200)
