def base_title(title: str) -> str:
    # "Song (feat. X)" and "Song - Radio Edit" are the same song for matching purposes.
    title = title.lower()
    for marker in (" (feat", " (with", " - "):
        title = title.split(marker)[0]
    return title.strip()


def is_same_song(candidate_title: str, wanted_title: str) -> bool:
    """Compare two base titles. "Stubborn Love (Live ...)" is "Stubborn Love"; "Lovely" is not "Love"."""
    if not candidate_title.startswith(wanted_title):
        return False
    rest = candidate_title[len(wanted_title):]
    return rest == "" or rest.startswith((" (", " ["))
