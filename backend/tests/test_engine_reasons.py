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
