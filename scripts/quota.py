"""Quota helpers shared by collect.py and runs.py (no I/O).

cluster_resets  : one weekly window per reset, tolerant of resets_at jitter between samples.
credit_usage    : credits spent, from a noisy multi-session balance stream.
"""
import collections

RESET_TOLERANCE_SECONDS = 900


def cluster_resets(values, tolerance=RESET_TOLERANCE_SECONDS):
    """Map every observed resets_at to one canonical value per weekly window.

    The CLI reports the same reset with a jitter of seconds to minutes between
    samples, so exact equality splits one window into many. Values whose sorted
    neighbours are within ``tolerance`` seconds form one window; the most common
    value (ties: the earliest) represents it. An early reset produces a resets_at
    far from the old one and therefore stays its own window.
    """
    counts = collections.Counter(int(v) for v in values)
    mapping = {}
    cluster = []
    def close():
        if cluster:
            canonical = max(cluster, key=lambda v: (counts[v], -v))
            for v in cluster:
                mapping[v] = canonical
    for value in sorted(counts):
        if cluster and value - cluster[-1] > tolerance:
            close(); cluster = []
        cluster.append(value)
    close()
    return mapping


def credit_usage(observations):
    """Credits spent from (timestamp, balance, weekly_used_percent) observations of one account.

    Concurrent sessions report stale balances, so summing every drop between
    consecutive samples overcounts. Spending is the decrease of the running
    minimum of the balance over time; a balance above the running minimum is a
    stale report. A balance above every earlier observation is a top-up: the
    running minimum restarts there, and afterwards a balance equal to one already
    observed before the top-up is a stale report from an older session (it is the
    value that session last received), not spending.

    Each decrease is attributed to the weekly used percent of the sample that
    showed it: ``spent_at_or_over_100`` (weekly quota exhausted) or ``spent_below_100``.
    Returns totals, ``events`` [(timestamp, credits, used)] and ``possible_topups``.
    """
    events = []; topups = []
    floor = peak = first = None
    seen = set(); stale = set()
    for ts, balance, used in sorted(observations, key=lambda item: item[0]):
        if balance is None:
            continue
        key = round(balance, 6)
        if floor is None:
            floor = peak = first = balance; seen.add(key)
            continue
        if key in stale:
            continue
        if balance > peak + 1e-9:
            topups.append((ts, balance - floor))
            stale |= seen
            peak = floor = balance; seen.add(key)
            continue
        seen.add(key)
        if balance < floor - 1e-9:
            events.append((ts, floor - balance, used))
            floor = balance
    over = sum(a for _, a, u in events if u is not None and u >= 100)
    total = sum(a for _, a, _u in events)
    return {'first_balance': first, 'lowest_balance': floor, 'spent': round(total, 4),
            'spent_at_or_over_100': round(over, 4), 'spent_below_100': round(total - over, 4),
            'possible_topups': [{'at_utc': ts, 'amount': round(a, 4)} for ts, a in topups],
            'events': events}


def split_events(events, start, end=None):
    """Sum credit events with start <= timestamp < end (end None = open)."""
    chosen = [(a, u) for ts, a, u in events if ts >= start and (end is None or ts < end)]
    over = sum(a for a, u in chosen if u is not None and u >= 100)
    total = sum(a for a, _u in chosen)
    return {'spent': round(total, 4), 'spent_at_or_over_100': round(over, 4), 'spent_below_100': round(total - over, 4)}
