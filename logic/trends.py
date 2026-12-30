import pandas as pd

import config

PERIODS = ["morning", "afternoon", "evening", "night"]


def period_of_hour(hour):
    """Map an hour (0-23) to morning/afternoon/evening/night using config."""
    buckets = (
        ("morning", config.MORNING),
        ("afternoon", config.AFTERNOON),
        ("evening", config.EVENING),
    )
    for name, (start, end) in buckets:
        if start <= hour < end:
            return name
    return "night"


def counts_by_period(events):
    """Total deaths per period. Returns {'morning': n, 'afternoon': n, ...}."""
    counts = {p: 0 for p in PERIODS}
    for e in events:
        counts[period_of_hour(e["hour"])] += 1
    return counts


def daily_table(events):
    """A table with one row per date and one column per period, plus total."""
    if not events:
        return pd.DataFrame(columns=PERIODS + ["total"])

    df = pd.DataFrame(events)
    df["date"] = df["detected_at"].str[:10]
    df["period"] = df["hour"].apply(period_of_hour)

    table = df.groupby(["date", "period"]).size().unstack(fill_value=0)
    table = table.reindex(columns=PERIODS, fill_value=0)
    table["total"] = table.sum(axis=1)
    return table.sort_index()


def peak_period(events):
    """The period with the most deaths, or None if there are no events."""
    counts = counts_by_period(events)
    if sum(counts.values()) == 0:
        return None
    return max(PERIODS, key=lambda p: counts[p])