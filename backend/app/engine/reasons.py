"""One-line explanations of why a song was suggested. Built from real data, so they're always true."""


def _names(via: list[str]) -> str:
    if len(via) == 1:
        return via[0]
    if len(via) == 2:
        return f"{via[0]} and {via[1]}"
    return f"{via[0]}, {via[1]} and others"


def for_you(via: list[str], artist: str) -> str:
    return f"Fans of {_names(via)} also listen to {artist}"


def for_playlist(playlist_name: str, tags: list[str]) -> str:
    qualities = [tag.lower() for tag in tags if not tag.endswith("BPM")][:2]
    return f"Fits {playlist_name}: {', '.join(qualities)}" if qualities else f"Fits {playlist_name}"


def for_vibe(via: list[str], artist: str) -> str:
    return f"Matches your vibe · fans of {_names(via)} also listen to {artist}"
