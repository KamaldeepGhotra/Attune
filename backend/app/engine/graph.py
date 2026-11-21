"""Pick candidate artists by walking Deezer's "fans also like" links out from the user's artists."""

from dataclasses import dataclass, field

HOP2_FACTOR = 0.6
PENALTY_FACTOR = 0.3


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


def rank_artists(
    seeds: list[tuple[str, float, int]],
    related: dict[int, list[dict]],
    known_names: set[str],
    discovery: str,
    hop2: dict[int, list[dict]] | None = None,
    penalised_names: set[str] = frozenset(),
) -> list[CandidateArtist]:
    """Artists ranked by how many of the user's artists point to them, weighted by fame and distance.

    seeds are (name, weight, deezer_id); related maps a seed's deezer_id to its related artists;
    hop2 maps a hop-1 artist's id to its related artists.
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

    for artist_id, candidate in candidates.items():
        penalty = PENALTY_FACTOR if candidate.name.lower() in penalised_names else 1.0
        candidate.score = weights[artist_id] * fame_factor(candidate.nb_fan, discovery) * penalty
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
