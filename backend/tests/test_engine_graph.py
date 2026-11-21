from app.engine.graph import fame_factor, rank_artists


def _artist(artist_id: int, name: str, fans: int = 1000) -> dict:
    return {"id": artist_id, "name": name, "nb_fan": fans}


def test_fame_factor_hidden_prefers_small_artists():
    assert fame_factor(5_000, "hidden") == 1.0
    assert fame_factor(50_000, "hidden") == 0.4
    assert fame_factor(500_000, "hidden") == 0.1


def test_fame_factor_mix_penalises_only_big_artists():
    assert fame_factor(150_000, "mix") == 1.0
    assert fame_factor(250_000, "mix") == 0.3
    assert fame_factor(5_000_000, "familiar") == 1.0


def test_rank_artists_rewards_consensus():
    seeds = [("Zach Bryan", 1.0, 1), ("Noah Kahan", 1.0, 2)]
    related = {1: [_artist(10, "Sam Barber"), _artist(11, "Wyatt Flores")], 2: [_artist(10, "Sam Barber")]}

    ranked = rank_artists(seeds, related, known_names=set(), discovery="mix")

    assert [artist.name for artist in ranked] == ["Sam Barber", "Wyatt Flores"]
    assert ranked[0].via == ["Zach Bryan", "Noah Kahan"]
    assert ranked[0].hop == 1


def test_rank_artists_excludes_known_and_seed_artists():
    seeds = [("Zach Bryan", 1.0, 1), ("Noah Kahan", 1.0, 2)]
    related = {1: [_artist(2, "Noah Kahan"), _artist(12, "The Lumineers"), _artist(10, "Sam Barber")]}

    ranked = rank_artists(seeds, related, known_names={"the lumineers"}, discovery="mix")

    assert [artist.name for artist in ranked] == ["Sam Barber"]


def test_hop2_scores_lower_than_hop1():
    seeds = [("Zach Bryan", 1.0, 1)]
    related = {1: [_artist(10, "Sam Barber"), _artist(11, "Wyatt Flores")]}
    hop2 = {10: [_artist(20, "Dom Ellis"), _artist(11, "Wyatt Flores")]}

    ranked = rank_artists(seeds, related, known_names=set(), discovery="mix", hop2=hop2)

    by_name = {artist.name: artist for artist in ranked}
    assert by_name["Dom Ellis"].hop == 2
    assert by_name["Dom Ellis"].score < by_name["Sam Barber"].score
    assert by_name["Wyatt Flores"].hop == 1
    assert by_name["Dom Ellis"].via == ["Zach Bryan"]


def test_rejected_artists_are_penalised():
    seeds = [("Zach Bryan", 1.0, 1)]
    related = {1: [_artist(10, "Sam Barber"), _artist(11, "Wyatt Flores")]}

    ranked = rank_artists(seeds, related, known_names=set(), discovery="mix", penalised_names={"sam barber"})

    assert [artist.name for artist in ranked] == ["Wyatt Flores", "Sam Barber"]
