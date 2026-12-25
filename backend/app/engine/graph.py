"""Pick candidate artists by walking Deezer's "fans also like" links out from the user's artists."""

from dataclasses import dataclass, field

HOP2_FACTOR = 0.6
PENALTY_FACTOR = 0.3
CURRENT_ARTIST_LINK = 2.4  # a link from an artist the user plays now counts like one from an artist with 10 saved songs
IGNORED_HALFWAY = 4  # an artist with this many ignored songs counts half
LINK_HALFWAY = 3.0  # links adding up to this give a closeness of 0.5


@dataclass
class CandidateArtist:
    id: int
    name: str
    nb_fan: int
    hop: int
    via: list[str] = field(default_factory=list)
    score: float = 0.0


def fame_factor(nb_fan: int, discovery: str) -> float:
    """How much to keep an artist of this size at the chosen Discovery level."""
    if discovery == "hidden":
        if nb_fan <= 20_000:
            return 1.0
        return 0.4 if nb_fan <= 100_000 else 0.1
    if discovery == "mix":
        return 0.3 if nb_fan > 200_000 else 1.0
    return 1.0


def closeness(link_strength: float) -> float:
    """0 for no link to the user's artists, towards 1 for many strong ones."""
    return link_strength / (link_strength + LINK_HALFWAY)


def rank_artists(
    seeds: list[tuple[str, float, int]],
    related: dict[int, list[dict]],
    known_names: set[str],
    discovery: str,
    hop2: dict[int, list[dict]] | None = None,
    penalised_names: set[str] = frozenset(),
    links: dict[int, float] | None = None,
    ignored: dict[int, int] | None = None,
) -> list[CandidateArtist]:
    """Artists ranked by how many of the user's artists point to them, weighted by fame and distance.

    seeds are (name, weight, deezer_id); related maps a seed's deezer_id to its related artists;
    hop2 maps a hop-1 artist's id to its related artists.
    links (artist id -> how strongly the user's library points to them) replaces the seed weights when given:
    in the user's own data it separates artists they keep from the rest far better. Artists two steps out with
    no link to the library are then dropped.
    ignored (artist id -> songs shown and not added) moves artists the user keeps passing on down the list.
    """
    excluded_ids = {seed_id for _, _, seed_id in seeds}
    excluded_names = {name.lower() for name in known_names} | {name.lower() for name, _, _ in seeds}

    def allowed(artist: dict) -> bool:
        return artist["id"] not in excluded_ids and artist["name"].lower() not in excluded_names

    weights: dict[int, float] = {}
    candidates: dict[int, CandidateArtist] = {}
    for seed_name, seed_weight, seed_id in seeds:
        for artist in related.get(seed_id, []):
            if not allowed(artist):
                continue
            candidate = candidates.setdefault(
                artist["id"], CandidateArtist(artist["id"], artist["name"], artist.get("nb_fan", 0), hop=1)
            )
            weights[artist["id"]] = weights.get(artist["id"], 0.0) + seed_weight
            if seed_name not in candidate.via:
                candidate.via.append(seed_name)

    hop1_ids = set(candidates)
    for parent_id, children in (hop2 or {}).items():
        parent = candidates.get(parent_id)
        if parent is None or parent.hop != 1:
            continue
        for artist in children:
            if artist["id"] in hop1_ids or not allowed(artist):
                continue
            candidate = candidates.setdefault(
                artist["id"], CandidateArtist(artist["id"], artist["name"], artist.get("nb_fan", 0), hop=2)
            )
            weights[artist["id"]] = weights.get(artist["id"], 0.0) + weights[parent_id] * HOP2_FACTOR
            for seed_name in parent.via:
                if seed_name not in candidate.via:
                    candidate.via.append(seed_name)

    if links:
        for artist_id, candidate in candidates.items():
            current = CURRENT_ARTIST_LINK * len(candidate.via) if candidate.hop == 1 else 0.0
            weights[artist_id] = closeness(links.get(artist_id, 0.0) + current)
        candidates = {artist_id: candidate for artist_id, candidate in candidates.items() if weights[artist_id] > 0}

    for artist_id, candidate in candidates.items():
        penalty = PENALTY_FACTOR if candidate.name.lower() in penalised_names else 1.0
        candidate.score = weights[artist_id] * fame_factor(candidate.nb_fan, discovery) * penalty
        candidate.score *= IGNORED_HALFWAY / (IGNORED_HALFWAY + (ignored or {}).get(artist_id, 0))
    return sorted(candidates.values(), key=lambda candidate: candidate.score, reverse=True)


def pick_balanced(ranked: list[CandidateArtist], seed_order: list[str], count: int) -> list[tuple[CandidateArtist, str]]:
    """Take artists round-robin across the user's seed artists, best first within each, so one big
    neighbourhood (say, country) can't crowd out the others (say, rap). Returns (artist, seed it was taken for)."""
    queues = {seed: [artist for artist in ranked if seed in artist.via] for seed in seed_order}
    chosen: list[tuple[CandidateArtist, str]] = []
    used: set[int] = set()
    while len(chosen) < count and any(queues.values()):
        for seed in seed_order:
            queue = queues[seed]
            while queue and queue[0].id in used:
                queue.pop(0)
            if queue and len(chosen) < count:
                artist = queue.pop(0)
                used.add(artist.id)
                chosen.append((artist, seed))
    return chosen
