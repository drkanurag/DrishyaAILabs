"""Historical rolling windows; timestamps tied at an instant are unordered."""

from collections import Counter
from heapq import merge
from itertools import groupby


def rolling_floods(times, window, threshold, start, end, *, sorted_times=False):
    """Return (start, end, peak) for runs with count > threshold in (t-W, t]."""
    if not times or start is None or end is None or start >= end:
        return []
    if sorted_times:
        counts = [(at, sum(1 for _ in group)) for at, group in groupby(times)]
    else:
        counts = sorted(Counter(times).items())
    changes = merge(
        counts, ((at + window, -count) for at, count in counts), [(start, 0)]
    )
    episodes = []
    level = peak = 0
    opened = None
    for at, group in groupby(changes, key=lambda item: item[0]):
        if at >= end:
            break
        level += sum(count for _, count in group)
        if level > threshold:
            if opened is None:
                opened, peak = at, level
            elif at <= start:
                # A prior peak outside the selected observation span isn't reported.
                peak = level
            else:
                peak = max(peak, level)
        elif opened is not None:
            if max(opened, start) < at:
                episodes.append((max(opened, start), at, peak))
            opened, peak = None, 0
    if opened is not None and max(opened, start) < end:
        episodes.append((max(opened, start), end, peak))
    return episodes


def repeated_episodes(times, window, threshold):
    """Count connected qualifying windows and unique participating observations."""
    left = offset = episodes = occurrences = peak = 0
    covered_through = -1
    for at, grouped in groupby(times):
        count = sum(1 for _ in grouped)
        right = offset + count - 1
        while left <= right and at - times[left] >= window:
            left += 1
        n = right - left + 1
        if n >= threshold:
            if left > covered_through:
                episodes += 1
            occurrences += right - max(left - 1, covered_through)
            covered_through = right
            peak = max(peak, n)
        offset += count
    return episodes, occurrences, peak
