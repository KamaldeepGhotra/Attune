from app.engine.variety import interleave


def test_interleave_caps_two_per_artist_and_alternates_groups():
    items = [
        {"id": 1, "group": "rap", "artist": "A"},
        {"id": 2, "group": "rap", "artist": "A"},
        {"id": 3, "group": "rap", "artist": "A"},
        {"id": 4, "group": "rap", "artist": "B"},
        {"id": 5, "group": "country", "artist": "C"},
        {"id": 6, "group": "country", "artist": "D"},
    ]

    result = interleave(items, group_key=lambda item: item["group"], artist_key=lambda item: item["artist"])

    assert [item["id"] for item in result] == [1, 5, 2, 6, 4]
