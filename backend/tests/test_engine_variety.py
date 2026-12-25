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


def test_merge_by_share_keeps_the_share_and_fills_in_when_one_runs_out():
    from app.engine.variety import merge_by_share

    assert merge_by_share(["d1", "d2", "d3"], ["g1", "g2", "g3"], 0.5) == ["d1", "g1", "d2", "g2", "d3", "g3"]
    assert merge_by_share(["d1", "d2", "d3", "d4"], ["g1"], 0.8)[:5] == ["d1", "d2", "d3", "d4", "g1"]
    assert merge_by_share(["d1", "d2"], ["g1", "g2", "g3", "g4", "g5", "g6", "g7", "g8"], 0.2) == ["d1", "g1", "g2", "g3", "g4", "d2", "g5", "g6", "g7", "g8"]
    assert merge_by_share([], ["g1"], 0.5) == ["g1"]
