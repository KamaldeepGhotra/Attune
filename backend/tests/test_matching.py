import pytest

from app.matching import is_christmas


@pytest.mark.parametrize("title", ["Blue Christmas", "The Christmas Song", "Santa Tell Me", "Jingle Bell Rock", "Let It Snow!", "Fairytale of New York"])
def test_christmas_songs_are_recognised(title):
    assert is_christmas(title)


@pytest.mark.parametrize("title", ["Santa Monica Dream", "Snow On The Beach", "Bells", "Winter"])
def test_other_songs_are_not(title):
    assert not is_christmas(title)
