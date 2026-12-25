import math
from collections.abc import Callable


def interleave(items: list, group_key: Callable, artist_key: Callable, max_per_artist: int = 2) -> list:
    """Alternate between taste neighbourhoods (in score order) with at most max_per_artist songs per artist."""
    groups: dict = {}
    for item in items:
        groups.setdefault(group_key(item), []).append(item)

    per_artist: dict = {}
    result = []
    queues = list(groups.values())
    while any(queues):
        for queue in queues:
            while queue:
                item = queue.pop(0)
                artist = artist_key(item)
                if per_artist.get(artist, 0) < max_per_artist:
                    per_artist[artist] = per_artist.get(artist, 0) + 1
                    result.append(item)
                    break
    return result


def merge_by_share(first: list, second: list, first_share: float) -> list:
    """One list from two, with first_share of every stretch from the first list, first list leading.
    When one list runs out, the other fills in."""
    first, second, result = list(first), list(second), []
    taken_first = 0
    while first or second:
        due_first = math.ceil(first_share * (len(result) + 1) - 1e-9)
        if first and (not second or taken_first < due_first):
            result.append(first.pop(0))
            taken_first += 1
        else:
            result.append(second.pop(0))
    return result
