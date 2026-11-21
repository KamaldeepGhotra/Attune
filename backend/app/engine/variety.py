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
