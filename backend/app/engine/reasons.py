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


def _lead(featured: bool) -> str:
    # "With": the user's artist is featured on someone else's song.
    return "With" if featured else "More from"


def more_from_top(artist: str, featured: bool = False) -> str:
    return f"{_lead(featured)} {artist}, who you play a lot"


def more_from_saved(artist: str, saved: int, featured: bool = False) -> str:
    return f"{_lead(featured)} {artist} · {saved} of their songs are saved"


def more_from_playlist(artist: str, playlist_name: str, featured: bool = False) -> str:
    return f"{_lead(featured)} {artist}, who's in {playlist_name}"


def more_from_vibe(artist: str, featured: bool = False) -> str:
    return f"{_lead(featured)} {artist} · matches your vibe"


def sounds_like(song: str, label: str) -> str:
    """label is "saved" (the user's library), "top" (their top songs, before the library sync) or a playlist name."""
    if label == "saved":
        return f"Sounds like {song} (saved)"
    if label == "top":
        return f"Sounds like {song}, one of your top songs"
    return f"Sounds like {song} in {label}"
