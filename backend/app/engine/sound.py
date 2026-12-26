"""How a song sounds (from ReccoBeats), how close it is to a target sound, and short labels for it."""

SOUND_KEYS = ("energy", "valence", "danceability", "acousticness", "tempo")
TEMPO_RANGE = 200.0

# What each vibe chip means as a sound. A chip only sets the qualities it's about.
CHIP_TARGETS: dict[str, dict] = {
    "mood:chill": {"energy": 0.3, "valence": 0.5, "acousticness": 0.5},
    "mood:happy": {"energy": 0.6, "valence": 0.8},
    "mood:melancholic": {"energy": 0.3, "valence": 0.2},
    "mood:aggressive": {"energy": 0.9, "valence": 0.3},
    "mood:romantic": {"energy": 0.4, "valence": 0.6, "acousticness": 0.4},
    "mood:energetic": {"energy": 0.85, "danceability": 0.7},
    "energy:low": {"energy": 0.25},
    "energy:medium": {"energy": 0.55},
    "energy:high": {"energy": 0.85},
    "activity:workout": {"energy": 0.85, "danceability": 0.7, "tempo": 130},
    "activity:study": {"energy": 0.25, "acousticness": 0.6},
    "activity:relax": {"energy": 0.25, "valence": 0.5, "acousticness": 0.6},
    "activity:party": {"energy": 0.8, "valence": 0.7, "danceability": 0.8},
    "activity:commute": {"energy": 0.55, "valence": 0.55},
}

# The energy a song must have when an energy chip is chosen. The ranges overlap, because the borders are a matter of taste.
ENERGY_RANGES = {"low": (0.0, 0.5), "medium": (0.35, 0.75), "high": (0.65, 1.0)}


def merge(*targets: dict | None) -> dict | None:
    present = [target for target in targets if target]
    if not present:
        return None
    keys = {key for target in present for key in target}
    return {key: sum(t[key] for t in present if key in t) / sum(1 for t in present if key in t) for key in keys}


def chip_target(mood: str | None, energy: str | None, activity: str | None) -> dict | None:
    chosen = [CHIP_TARGETS[f"{group}:{value}"] for group, value in (("mood", mood), ("energy", energy), ("activity", activity)) if value]
    return merge(*chosen)


def matches_energy(features: dict | None, energy: str) -> bool:
    low, high = ENERGY_RANGES[energy]
    value = (features or {}).get("energy")
    return value is not None and low <= value <= high


def _scaled(key: str, value: float) -> float:
    return min(value / TEMPO_RANGE, 1.0) if key == "tempo" else value


def fit(features: dict | None, target: dict | None) -> float:
    """1.0 is a perfect match, 0.0 is opposite. Unknown sound is neutral (0.5), not a bad match."""
    if not features or not target:
        return 0.5
    differences = [
        abs(_scaled(key, features[key]) - _scaled(key, target[key]))
        for key in SOUND_KEYS
        if features.get(key) is not None and target.get(key) is not None
    ]
    if not differences:
        return 0.5
    return max(0.0, 1.0 - sum(differences) / len(differences))


def tags(features: dict | None) -> list[str]:
    if not features:
        return []
    labels = []
    energy, valence = features.get("energy"), features.get("valence")
    if energy is not None and energy >= 0.7:
        labels.append("High energy")
    elif energy is not None and energy <= 0.35:
        labels.append("Mellow")
    if valence is not None and valence >= 0.6:
        labels.append("Upbeat")
    elif valence is not None and valence <= 0.3:
        labels.append("Moody")
    if (features.get("acousticness") or 0) >= 0.6:
        labels.append("Acoustic")
    if (features.get("danceability") or 0) >= 0.75:
        labels.append("Danceable")
    if features.get("tempo"):
        labels.append(f"{round(features['tempo'])} BPM")
    return labels[:3]
