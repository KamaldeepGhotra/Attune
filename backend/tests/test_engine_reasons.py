from app.engine import reasons


def test_for_you_reason_with_one_two_and_three_seeds():
    assert reasons.for_you(["Zach Bryan"], "Sam Barber") == "Fans of Zach Bryan also listen to Sam Barber"
    assert (
        reasons.for_you(["Zach Bryan", "Noah Kahan"], "Sam Barber")
        == "Fans of Zach Bryan and Noah Kahan also listen to Sam Barber"
    )
    assert (
        reasons.for_you(["Zach Bryan", "Noah Kahan", "Drake"], "Sam Barber")
        == "Fans of Zach Bryan, Noah Kahan and others also listen to Sam Barber"
    )


def test_for_playlist_reason_uses_first_two_tags():
    assert reasons.for_playlist("Gym", ["High energy", "Upbeat", "128 BPM"]) == "Fits Gym: high energy, upbeat"
    assert reasons.for_playlist("Gym", []) == "Fits Gym"


def test_for_vibe_reason():
    assert reasons.for_vibe(["Zach Bryan"], "Sam Barber") == "Matches your vibe · fans of Zach Bryan also listen to Sam Barber"


def test_taste_first_reasons():
    from app.engine import reasons

    assert reasons.more_from_top("Shubh") == "More from Shubh, who you play a lot"
    assert reasons.more_from_saved("Noah Kahan", 14) == "More from Noah Kahan · 14 of their songs are saved"
    assert reasons.more_from_playlist("Drake", "Gym") == "More from Drake, who's in Gym"
    assert reasons.more_from_vibe("Drake") == "More from Drake · matches your vibe"
    assert reasons.sounds_like("Heading South", "saved") == "Sounds like Heading South (saved)"
    assert reasons.sounds_like("Heading South", "top") == "Sounds like Heading South, one of your top songs"
    assert reasons.sounds_like("Heading South", "Gym") == "Sounds like Heading South in Gym"


def test_featured_artist_reasons_say_with():
    from app.engine import reasons

    assert reasons.more_from_saved("Lil Wayne", 60, featured=True) == "With Lil Wayne · 60 of their songs are saved"
    assert reasons.more_from_top("J. Cole", featured=True) == "With J. Cole, who you play a lot"
