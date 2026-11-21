# Discovery Engine and Redesign: Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the LLM-only recommendations with a fast, endless discovery feed built on Deezer's related-artist graph and ReccoBeats sound data. Present it in a redesigned three-tab app (For You · Grow a playlist · Find a vibe).

**Architecture:**
- **Sources.** Pure HTTP clients for Deezer (rate-limited), ReccoBeats and Spotify feed a DB-backed cache of `artists` and `songs`.
- **Engine.** Pure, testable functions:
  - seeds,
  - graph ranking with fame rules,
  - sound fit and tags,
  - variety,
  - reasons.

  An orchestrator builds candidates and keeps a per-user in-memory reserve.
- **Backend API.** `GET /feed` returns only songs this user hasn't been shown. `POST /feedback` records adds and rejects.
- **Frontend.**
  - A tabbed shell.
  - A shared `Feed` with endless scroll and instant replacement.
  - A persistent player bar, via a player context.

**Tech Stack:** FastAPI, SQLAlchemy, httpx, respx, pytest; React 18, Vitest, Testing Library, Tailwind v4; Gemini (`google-genai`) for vibe reading only.

**Spec:** `docs/superpowers/specs/2026-11-20-discovery-engine-and-redesign-design.md`. Phase 1, plus "Decisions from the builder check".

## Global Constraints

- **Never `git commit`.** The user commits.
- **The first page must not wait on Gemini.**
  - The For You and Grow tabs never call Gemini.
  - Find a vibe calls it only when there's text, and that result is cached per description in memory.
- **Deezer.** Every call goes through one process-wide limiter: at most **45 calls per rolling 5 s**. A Deezer body of `{"error": {"code": 4}}` (quota) is retried once after 1 s. Any other failure returns empty or None.
- **ReccoBeats:**
  - `GET https://api.reccobeats.com/v1/audio-features?ids=…`, at most **40 IDs per call**.
  - The Spotify ID is the last `/` segment of `href`.
  - Failures mean "no features".
- **Spotify:**
  - Saved check: `GET /me/library/contains?uris=spotify:track:…` (batches of 40).
  - Mapping: `search q='track:"{title}" artist:"{artist}"' type=track limit=3`.
  - Accept only an exact (case-insensitive) artist-name match and the same base title (rule moved from `app/previews.py`).
- **Fame rules** (`nb_fan` = Deezer fans):

  | Discovery | Rule |
  |---|---|
  | `familiar` | no penalty |
  | `mix` (default) | factor 0.3 above 200,000 fans |
  | `hidden` | factor 1.0 up to 20,000 fans; 0.4 up to 100,000; 0.1 above |

- **Hit-skipping:** skip the top N songs of an artist by Deezer `rank`: familiar 0, mix 2, hidden 3. Then take up to 2 songs per artist per build.
- **Variety:** at most 2 songs per artist per page, interleaved across seed neighbourhoods.
- **Cold page:**
  - Hop 1 only, from the top 6 seeds.
  - It waits for one ReccoBeats batch.
  - It may return fewer than 10 songs.
  - Hop 2 and the rest are built in a background thread into the reserve.
- **Thread safety:** DB sessions are used only on the request thread or the background thread that owns them. Thread-pool workers do HTTP only.
- **Copy, verbatim:**
  - Tabs: "For You", "Grow a playlist", "Find a vibe".
  - Discovery levels: "Familiar", "Mix", "Hidden gems".
  - "Not for me" (aria-label of ✕).
  - "Couldn't read your description right now — showing your chips and taste instead".
  - "You've reached the end of new songs for these settings. Try Hidden gems or another playlist."
- Existing step 1 behaviour stays: previews, Add / ⋯ menu, reconnect banner, "Add to" memory (`attune.addToPlaylist`).

## Review Focus

1. **A user with very few or zero top artists.** Expected: seed fallbacks (recently played, then Liked Songs artists, then playlist artists), and if still nothing, the For You empty state. Not a 500. Test in Task 5.
2. **Deezer artist name search returns a same-named small artist** ("Mahalia" with 6 fans). Expected: choose an exact-name match with the most fans; with no exact match, None. Test in Task 2.
3. **Every candidate already shown or saved.** Expected: `exhausted: true` and the exhausted copy, not an endless spinner and not repeated songs. Test in Tasks 6 and 9.
4. **ReccoBeats down.** Expected: the feed still renders, songs have `sound: null`, and the row shows no tags. Test in Tasks 3 and 4.
5. **Rapid Add, then ✕ on several rows.** Expected: each row is replaced at most once, with no duplicate songs on screen. Test in Task 9.

---

### Task 1: Cache tables

**Files:**
- Modify: `backend/app/models.py`
- Test: `backend/tests/test_models.py`

**Interfaces (produces):**
- `Artist`: `deezer_id: int` (PK), `name: str`, `name_key: str` (lowercased, indexed), `nb_fan: int`, `related_ids: list[int] | None` (JSON), `fetched_at`, `related_fetched_at: datetime | None`.
- `Song`:
  - `spotify_id: str` (PK), `deezer_id: int | None`, `isrc: str | None`, `name: str`;
  - `artists: list[dict]` (JSON `[{name, id}]`), `deezer_artist_id: int | None`;
  - `image_url`, `spotify_url`, `uri: str | None`;
  - `explicit: bool`, `deezer_rank: int | None`;
  - floats, all nullable: `energy`, `valence`, `danceability`, `acousticness`, `tempo`, `instrumentalness`, `speechiness`;
  - `features_checked_at: datetime | None`.
- `UserSong`: `id` (PK), `user_id` (FK users.id), `spotify_id: str`, `shown_at`, `feedback: str | None`, `feedback_at`, `playlist_id: str | None`. `UniqueConstraint(user_id, spotify_id)`.

- [ ] **Step 1: Write failing tests** in `test_models.py`:
  - `test_artist_round_trip_with_related_ids`: saves `related_ids=[1, 2]` and reads back `[1, 2]`.
  - `test_song_features_are_optional`: a `Song` with only the required fields saves.
  - `test_user_song_is_unique_per_user_and_song`: a second insert raises `IntegrityError`.
- [ ] **Step 2: Run them and confirm they fail.** `cd backend && .venv/bin/pytest tests/test_models.py -q`: ImportError.
- [ ] **Step 3: Implement** with `sqlalchemy.JSON`.
- [ ] **Step 4: Run the full suite.** `.venv/bin/pytest -q`: all pass.

### Task 2: Deezer and ReccoBeats clients; shared title matching

**Files:**
- Create: `backend/app/matching.py` (move `_base_title` and `_is_same_song` out of `app/previews.py` as `base_title` and `is_same_song`; `previews.py` imports them).
- Create: `backend/app/sources/__init__.py`, `backend/app/sources/deezer.py`, `backend/app/sources/reccobeats.py`.
- Test: `backend/tests/test_deezer.py`, `backend/tests/test_reccobeats.py`. The existing `test_previews.py` must stay green.

**Interfaces (produces):**
- `deezer.RateLimiter(max_calls: int, period: float).acquire() -> None`. Thread-safe; sleeps until a slot is free.
- `deezer.search_artist(name: str) -> dict | None`: `{"id", "name", "nb_fan"}`. Of the `/search/artist?q=&limit=10` results with an exact case-insensitive name match, pick the one with the most `nb_fan`; otherwise None.
- `deezer.related_artists(artist_id: int) -> list[dict]`: `/artist/{id}/related?limit=25`, items as `{"id", "name", "nb_fan"}`.
- `deezer.top_songs(artist_id: int, limit: int = 50) -> list[dict]`: the raw items (`id, title, rank, explicit_lyrics, preview, artist, album`).
- `reccobeats.get_audio_features(spotify_ids: list[str]) -> dict[str, dict]`: keys `energy, valence, danceability, acousticness, tempo, instrumentalness, speechiness`.

- [ ] **Step 1: Write failing tests** (respx):
  - `test_search_artist_prefers_exact_name_with_most_fans`: results are "Mahalia" (6 fans), "Mahalia" (120,000), and "Mahalia Jackson". Expect the 120,000 one.
  - `test_search_artist_returns_none_without_exact_match`.
  - `test_related_artists_maps_fields`.
  - `test_top_songs_returns_items`.
  - `test_deezer_retries_once_after_quota_error`: first `{"error": {"code": 4}}`, then data. Patch `time.sleep`; the call returns data.
  - `test_deezer_failure_returns_empty`: 500, so `related_artists` returns `[]`.
  - `test_rate_limiter_blocks_the_call_over_the_limit`: `RateLimiter(2, 5.0)` with patched `time.monotonic` and `time.sleep`. The 3rd `acquire` sleeps for the remaining window.
  - `test_get_audio_features_batches_by_40`: 41 IDs means 2 requests, and the result is keyed by the `href` tail.
  - `test_get_audio_features_returns_empty_on_failure`.
- [ ] **Step 2: Confirm they fail.**
- [ ] **Step 3: Implement.**
  - One module-level `RateLimiter(45, 5.0)` in `deezer.py`.
  - Timeout 8 s, base `https://api.deezer.com`.
  - Every Deezer call goes through a private `_get(path, params)` that applies the limiter and the quota retry.
- [ ] **Step 4: Run the full suite** and confirm it passes.

### Task 3: Spotify additions

**Files:**
- Modify: `backend/app/spotify/client.py`
- Test: `backend/tests/test_spotify_client.py`

**Interfaces (produces):**
- `get_top_artists(access_token, time_range="medium_term", limit=20) -> list[dict]`
- `get_recently_played_tracks(access_token, limit=50) -> list[dict]`. Unwraps `items[].track`. A 403 (old scope) raises as usual.
- `library_contains(access_token, track_ids: list[str]) -> list[bool]`. Batches of 40, uris `spotify:track:{id}`.
- `find_track(access_token, title: str, artist: str) -> dict | None`, using `app.matching`.

- [ ] **Step 1: Write failing tests** (respx):
  - `test_get_top_artists_returns_items`.
  - `test_get_recently_played_unwraps_tracks`.
  - `test_library_contains_batches_and_preserves_order`: 41 IDs means 2 calls, and the booleans are concatenated.
  - `test_find_track_accepts_matching_artist_and_title`.
  - `test_find_track_rejects_other_artist`.
  - `test_find_track_rejects_different_title_with_same_prefix`.
- [ ] **Step 2: Confirm they fail. Step 3: Implement. Step 4: Run the full suite.**

### Task 4: Engine pure functions

**Files:**
- Create: `backend/app/engine/__init__.py`, `backend/app/engine/sound.py`, `backend/app/engine/graph.py`, `backend/app/engine/variety.py`, `backend/app/engine/reasons.py`
- Test: `backend/tests/test_engine_sound.py`, `backend/tests/test_engine_graph.py`, `backend/tests/test_engine_variety.py`, `backend/tests/test_engine_reasons.py`

**Interfaces (produces):**
- `sound.SOUND_KEYS = ("energy", "valence", "danceability", "acousticness", "tempo")`.
- `sound.average(features: list[dict]) -> dict | None`: the mean per key, ignoring missing values; None if empty.
- `sound.fit(features: dict | None, target: dict | None) -> float` in [0, 1]:
  - 0.5 if either side is None.
  - Otherwise `1 - mean(|a-b|)`, where tempo is normalised by `/200` and clipped.
- `sound.CHIP_TARGETS: dict[str, dict]` keyed `mood:chill`, `energy:high`, `activity:workout`, …, covering every existing chip value. Merge rule: the average of the chosen chips' partial targets.
- `sound.tags(features: dict | None) -> list[str]`, in order, at most 3:
  - "High energy" if energy ≥ 0.7, or "Mellow" if ≤ 0.35;
  - "Upbeat" if valence ≥ 0.6, or "Moody" if ≤ 0.3;
  - "Acoustic" if acousticness ≥ 0.6;
  - "Danceable" if danceability ≥ 0.75;
  - `f"{round(tempo)} BPM"` last.
- `graph.fame_factor(nb_fan: int, discovery: str) -> float`, per Global Constraints.
- `graph.rank_artists(seeds: list[tuple[str, float, int]], related: dict[int, list[dict]], known_names: set[str], discovery: str, hop2: dict[int, list[dict]] | None = None) -> list[CandidateArtist]`:
  - `seeds` are `(seed_name, weight, seed_deezer_id)`.
  - Returns `CandidateArtist(id: int, name: str, nb_fan: int, hop: int, via: list[str], score: float)` (dataclass), sorted by score descending.
  - Score = sum over the seeds that lead to it of `weight`, × `fame_factor`, × (1.0 at hop 1, 0.6 at hop 2).
  - Excludes `known_names` (case-insensitive) and the seeds themselves.
- `variety.interleave(items: list[dict], group_key, artist_key, max_per_artist=2) -> list[dict]`: round-robin across groups in score order, enforcing the per-artist cap.
- `reasons.for_you(via: list[str], artist: str) -> str`:
  - "Fans of A also listen to X"
  - "Fans of A and B also listen to X"
  - "Fans of A, B and others also listen to X"
- `reasons.for_playlist(playlist_name: str, tags: list[str]) -> str`: "Fits {name}: high energy, upbeat" (the first 2 tags, lowercased), or "Fits {name}" with no tags.
- `reasons.for_vibe(via: list[str], artist: str) -> str`: "Matches your vibe · fans of A also listen to X".

- [ ] **Step 1: Write failing tests,** one per behaviour above. Include:
  - `test_fit_is_neutral_without_features`;
  - `test_fame_factor_hidden_prefers_small_artists`: 5,000 → 1.0; 50,000 → 0.4; 500,000 → 0.1;
  - `test_rank_artists_rewards_consensus`: an artist related to 2 seeds outranks one related to 1;
  - `test_rank_artists_excludes_known_and_seed_artists`;
  - `test_hop2_scores_lower_than_hop1`;
  - `test_interleave_caps_two_per_artist_and_alternates_groups`;
  - `test_tags_for_upbeat_dance_track` (expects `["High energy", "Upbeat", "Danceable"]`);
  - `test_for_you_reason_with_three_seeds`.
- [ ] **Step 2: Confirm they fail. Step 3: Implement. Step 4: Run the full suite.**

### Task 5: Seeds, the cache layer, and the feed orchestrator

**Files:**
- Create: `backend/app/engine/seeds.py`, `backend/app/engine/store.py`, `backend/app/engine/feed.py`
- Modify: `backend/app/llm/client.py`. Replace `suggest_artists` with `read_vibe`, keeping `MODEL_FALLBACK_CHAIN`, the retry options and the timeout.
- Test: `backend/tests/test_engine_seeds.py`, `backend/tests/test_engine_store.py`, `backend/tests/test_engine_feed.py`, `backend/tests/test_llm_client.py` (rewritten for `read_vibe`)

**Interfaces (produces):**
- `llm.read_vibe(description: str) -> VibeReading`: Pydantic `VibeReading(artists: list[str], energy: float, valence: float, danceability: float, acousticness: float, tempo: float)`. Prompt: up to 8 real artists that fit the description, and target sound values in Spotify's 0–1 scales (tempo in BPM). Raises on total failure.
- `seeds.Seed(name: str, weight: float)` (dataclass).
- `seeds.for_you(access_token) -> list[Seed]`:
  - Merge top artists from `medium_term` and `short_term` by name. Weight = sum of `1/(rank+1)`.
  - Fallbacks in order, only while there are fewer than 3 seeds: recently played artists, then artists of the first 50 Liked Songs (`GET /me/tracks?limit=50`), then artists of the first owned playlist.
  - Returns a list sorted by weight. It may be empty.
- `seeds.from_tracks(tracks: list[dict]) -> list[Seed]`: weight = song count per artist.
- `seeds.blend(primary: list[Seed], secondary: list[Seed], primary_share=0.7) -> list[Seed]`: normalised within each list.
- `store.artist_by_name(db, name) -> Artist | None`:
  - DB lookup by `name_key`, else `deezer.search_artist`, then upsert.
  - A miss is not cached as None in the DB; it's cached in memory for the process.
- `store.related(db, artist: Artist) -> list[Artist]`: uses `related_ids` if `related_fetched_at` is under 30 days old, else fetches and upserts the related `Artist` rows.
- `store.save_songs(db, rows: list[dict]) -> list[Song]` upserts.
- `store.fill_features(db, songs: list[Song]) -> None`: calls ReccoBeats for songs with `features_checked_at` None, and sets the features and `features_checked_at`. A missing result still sets `features_checked_at`, so it isn't asked again for 7 days.
- `feed.FeedParams` (frozen dataclass):
  - `tab: str`, `discovery: str = "mix"`, `playlist_id: str | None`, `vibe: str | None`, `mood`, `energy`, `activity: str | None`;
  - `.key()` returns a hashable value.
- `feed.next_tracks(user: User, db: Session, params: FeedParams, limit: int) -> FeedResult`:
  - `FeedResult(tracks: list[dict], notice: str | None, exhausted: bool)`.
  - Each track dict is a Spotify-shaped track with these keys: `id, name, artists, album.images, external_urls, uri, external_ids?, reason, sound: dict | None, tags: list[str]`.
  - **Behaviour:**
    1. Serve from the in-memory reserve for `(user.id, params.key())` first.
    2. If short, build: seeds, then resolve the top 6 to Deezer, then hop 1 related, then `rank_artists`, then take the top artists. For each artist, `top_songs`, skip hits, take 2, and `find_track` in a thread pool. Drop songs that were shown, saved (`library_contains`), or match by `_song_key`. Then `fill_features`, score `0.6*artist_score_norm + 0.4*fit`, `interleave`, and return `limit` songs. The rest goes to the reserve.
    3. Record each returned song as a `UserSong` (shown).
    4. Start a background refill (hop 2) when the reserve has fewer than 15 songs.
  - **Grow tab:** `seeds.from_tracks(get_playlist_tracks(playlist))`. The target is the average of the playlist songs' features (fill them via `fill_features` from `find_track`-free Spotify IDs; these are already Spotify songs). The reason is `for_playlist`.
  - **Vibe tab:**
    - With text: call `read_vibe` (cached in memory per lowercased text). Seeds = `blend(vibe_artists, for_you_seeds)`. The target merges `read_vibe`'s sound with the chip targets.
    - On `read_vibe` failure: seeds = For You, target = chip targets, and `notice` = the Gemini-failure copy.
    - Chips only: no Gemini call.
  - **Known names:** the For You seed names, plus top artists from both ranges.
  - **When nothing can be built:** `exhausted=True`.
- **Concurrency:**
  - `feed` uses a module `ThreadPoolExecutor(max_workers=8)` for HTTP fan-out.
  - The background refill opens its own `SessionLocal()`.
  - Tests inject a synchronous executor via `feed.set_executor()`.

- [ ] **Step 1: Write failing tests.** Patch the source functions and the Spotify calls at the `app.engine.feed.<name>` and `app.engine.seeds.<name>` import paths. Use an in-memory SQLite `test_db_session`.
  - `test_for_you_seeds_merge_ranges_and_weight_by_rank`.
  - `test_for_you_seeds_fall_back_to_recently_played_then_liked` (Review Focus 1).
  - `test_store_artist_by_name_uses_db_before_deezer`: a second call doesn't call `search_artist`.
  - `test_store_related_refetches_after_30_days`.
  - `test_fill_features_marks_missing_as_checked`.
  - `test_next_tracks_returns_unseen_tracks_with_reason_sound_and_tags`.
  - `test_next_tracks_never_repeats_a_shown_song`: two calls give disjoint IDs.
  - `test_next_tracks_skips_saved_songs`: `library_contains` returns True for one, so it's absent.
  - `test_next_tracks_skips_each_artists_top_hits_at_mix`: the 2 highest-`rank` songs are not used.
  - `test_next_tracks_reports_exhausted_when_nothing_new` (Review Focus 3).
  - `test_next_tracks_survives_reccobeats_down`: `sound` is None and `tags == []` (Review Focus 4).
  - `test_vibe_tab_falls_back_with_notice_when_gemini_fails`.
  - `test_vibe_chips_only_do_not_call_gemini`.
  - `test_read_vibe_parses_reading`. `test_read_vibe_falls_back_through_models`.
- [ ] **Step 2: Confirm they fail. Step 3: Implement. Step 4: Run the full suite.**

### Task 6: Feed and feedback API; remove the old recommendations

**Files:**
- Create: `backend/app/routers/feed.py`
- Modify:
  - `backend/app/main.py`: include the feed router and remove the recommendations router.
  - `backend/app/routers/playlists.py`: after a successful add, upsert `UserSong(feedback="added", playlist_id=…)`.
- Delete: `backend/app/routers/recommendations.py`, `backend/tests/test_recommendations.py`
- Test: `backend/tests/test_feed_router.py`, `backend/tests/test_playlists.py` (one new test)

**Interfaces (produces):**
- `GET /feed`:
  - Query: `tab` (`for_you|playlist|vibe`, required), `discovery` (`familiar|mix|hidden`, default `mix`), `playlist_id`, `vibe` (max 200), `mood`, `energy`, `activity` (same `Literal`s as before), `limit` (1–20, default 10).
  - Returns 200 `{"tracks": [...], "notice": str|null, "exhausted": bool}`.
  - `tab=playlist` without `playlist_id` returns 422.
  - Spotify 401 refreshes via `call_with_fresh_token`, as today.
- `POST /feedback` with body `{"track_id": str, "action": "added"|"rejected", "playlist_id": str|null}` returns 204. It upserts `UserSong`.
  - `rejected` also adds the artist to an in-memory per-user down-weight (×0.3 in `rank_artists` via `known_names`-like input). *Ruling allowed: implement as a `penalised_names` parameter.*

- [ ] **Step 1: Write failing tests:**
  - `test_feed_requires_login`.
  - `test_feed_passes_params_and_returns_result`: patches `app.routers.feed.next_tracks`.
  - `test_feed_playlist_tab_requires_playlist_id`.
  - `test_feedback_rejected_is_recorded`.
  - `test_adding_to_playlist_records_added_feedback`.
- [ ] **Step 2: Confirm they fail. Step 3: Implement. Step 4: Run the full suite. Remove the dead `suggest_artists` imports.**

### Task 7: Frontend API, player context, playlists hook

**Files:**
- Modify: `frontend/src/api/client.js`
  - Add `fetchFeed(params)` (drops empty values, like `fetchRecommendations`) and `sendFeedback(trackId, action, playlistId)`.
  - Remove `fetchRecommendations`.
- Create: `frontend/src/player/PlayerContext.jsx`. `PlayerProvider` wraps `usePreviewPlayer` and adds a queue: `setQueue(tracks)`, `next()`, `current` (the track object).
  - `usePlayer()` returns `{playingId, loadingId, progress, isUnavailable, toggle, stop, current, next, setQueue}`.
- Create: `frontend/src/hooks/usePlaylists.js`. It moves the playlist logic out of `Dashboard.jsx`, keeping its behaviour (including the double-click guard and `attune.addToPlaylist`):
  - returns `{playlists, addToId, chooseAddTo, add(track, playlistId), create(name, trackId), isAdded, isPending, failedAdds, createFailed, needsReconnect}`;
  - `add` resolves `true` on success.
- Test: `frontend/src/player/__tests__/PlayerContext.test.jsx`, `frontend/src/hooks/__tests__/usePlaylists.test.jsx`

- [ ] **Step 1: Write failing tests.**
  - Player: `next plays the following track in the queue`; `next at the end of the queue stops`.
  - Playlists, ported from the current Dashboard tests:
    - the remembered Add-to;
    - ignoring an unknown remembered ID;
    - a double-click adds once;
    - a 403 sets `needsReconnect`;
    - a create failure sets `createFailed`;
    - creating appends the playlist.
- [ ] **Step 2: Confirm they fail. Step 3: Implement. Step 4: Run the full frontend suite.** Expected: these pass. Older Dashboard tests that now duplicate them can be deleted in Task 10.

### Task 8: Song row and feed list

**Files:**
- Create: `frontend/src/components/SongRow.jsx` (evolved from `TrackRow.jsx`, which is then deleted), `frontend/src/components/Feed.jsx`, `frontend/src/hooks/useFeed.js`
- Test: `frontend/src/components/__tests__/SongRow.test.jsx`, `frontend/src/components/__tests__/Feed.test.jsx`, `frontend/src/hooks/__tests__/useFeed.test.jsx`

**Interfaces (produces):**
- `useFeed(params)` returns `{status: "loading"|"ready"|"error", tracks, notice, exhausted, loadMore(), replace(trackId), retry()}`.
  - When `params` change (compared as JSON), it resets and fetches 10.
  - `loadMore` fetches 10 more and ignores calls while one is in flight.
  - `replace(trackId)` removes the row and appends one track fetched with `limit=1`. Calls for an ID already being replaced are ignored.
  - A 401 calls `onSessionExpired`, which is passed in as `useFeed(params, {onSessionExpired})`.
- `SongRow({track, preview, onTogglePreview, added, adding, addFailed, onAdd, onReject, menu})`:
  - art preview button (as in the current TrackRow);
  - title and artists;
  - "✦ reason";
  - tag chips from `track.tags`;
  - the Add button;
  - a ✕ button (`aria-label="Not for me"`);
  - the menu slot.
- `Feed({params, addToId, playlistsApi, emptyMessage})`:
  - renders a skeleton while loading;
  - shows `notice` in a yellow strip;
  - renders rows;
  - replaces a row after a successful add or a reject;
  - calls `sendFeedback(…"rejected")` on ✕;
  - has an IntersectionObserver sentinel that calls `loadMore`;
  - shows the exhausted copy when `exhausted`, and the error with Try again.
  - It also calls `player.setQueue(tracks)`.

- [ ] **Step 1: Write failing tests.** Stub `IntersectionObserver` in the test file, and `HTMLMediaElement.play/pause` as before.
  - `SongRow`: `shows reason and sound tags`; `Not for me calls onReject`.
  - `useFeed`: `loads first page`; `refetches from scratch when params change`; `loadMore appends without duplicates`; `replace swaps one row for a new track`; `replace ignores a second call for the same row` (Review Focus 5).
  - `Feed`:
    - `adding a song replaces it`;
    - `Not for me sends feedback and replaces the row`;
    - `shows the exhausted message` (Review Focus 3);
    - `shows notice strip`;
    - `scrolling to the end loads more`: trigger the observer callback.
- [ ] **Step 2: Confirm they fail. Step 3: Implement. Step 4: Run the full suite.**

### Task 9: App shell, tabs, Discovery switch, player bar

**Files:**
- Create: `frontend/src/components/TopBar.jsx` (replaces `Header.jsx`: logo, tabs, and an avatar menu with Log out; no Refresh button), `frontend/src/components/DiscoverySwitch.jsx`, `frontend/src/components/PlayerBar.jsx`
- Create pages: `frontend/src/pages/ForYou.jsx`, `frontend/src/pages/GrowPlaylist.jsx`, `frontend/src/pages/FindVibe.jsx`
- Modify: `frontend/src/App.jsx`. It renders `PlayerProvider > TopBar + active page + PlayerBar`. The tab is kept in state and remembered in `localStorage` as `attune.tab` (try/catch).
- Delete: `Header.jsx`, `pages/Dashboard.jsx`, `components/TastePanel.jsx`, `components/TrackRow.jsx`, and their tests. Move still-relevant assertions into the new tests.
- Test: `frontend/src/__tests__/App.test.jsx` (updated), `frontend/src/components/__tests__/TopBar.test.jsx`, `frontend/src/pages/__tests__/ForYou.test.jsx`, `frontend/src/pages/__tests__/GrowPlaylist.test.jsx`, `frontend/src/pages/__tests__/FindVibe.test.jsx`, `frontend/src/components/__tests__/PlayerBar.test.jsx`

**Behaviour:**
- **ForYou:** `DiscoverySwitch` and `AddToPicker` (reused) above the `Feed`, with params `{tab: "for_you", discovery}`.
- **GrowPlaylist:**
  - A playlist select. Its value doubles as the add target, so Add goes into this playlist.
  - With no playlist chosen, the prompt reads "Pick a playlist to grow".
  - Params `{tab: "playlist", playlist_id, discovery}`.
- **FindVibe:**
  - A text input and the mood, energy and activity chips (reuse the chip UI from TastePanel).
  - A 800 ms debounce applies to both text and chips before params update.
  - Params `{tab: "vibe", vibe?, mood?, energy?, activity?, discovery}`.
  - Before any input, show a "Describe a vibe or pick a mood" prompt instead of a feed.
- **DiscoverySwitch:** three buttons with `aria-pressed`, debounced 500 ms. The choice is remembered as `attune.discovery`.
- **PlayerBar:**
  - Shown when `player.current` exists. It's fixed to the bottom.
  - Contains art, title, play/pause (`aria-label` Play/Pause), a progress bar, and **Next**.
  - Feed pages pad their bottom so the bar never covers the last row.
- **TopBar:** tabs are `role="tab"` with `aria-selected`, and the avatar menu holds Log out.

- [ ] **Step 1: Write failing tests:**
  - `App renders For You by default and switches tabs`.
  - `remembers the last tab`.
  - `ForYou requests tab=for_you with discovery=mix`.
  - `changing discovery refetches with discovery=hidden` (using fake timers for the debounce).
  - `GrowPlaylist asks for a playlist, then requests tab=playlist and adds into that playlist`.
  - `FindVibe waits for input, then debounces text into the vibe param`.
  - `PlayerBar Next plays the next song`.
  - `TopBar log out`.
- [ ] **Step 2: Confirm they fail. Step 3: Implement. Step 4: Run the full suite. The output must be clean.**

### Task 10: Live verification and handoff

- [ ] **Step 1:** `docker compose up -d --build`. Check `/health`.
- [ ] **Step 2: Cold timing.**
  - Clear the cache tables for a realistic cold start: `TRUNCATE artists, songs, user_songs`. Ask the user first only if they have data they care about there; in phase 1 these tables are new and empty.
  - Time `GET /feed?tab=for_you` with the test cookie. **Target ≤ 5 s,** reporting the measured value.
  - Time the second page; it should be fast, from the reserve.
  - Report the median fan count of the returned artists at each Discovery level.
- [ ] **Step 3: Browser pane** at http://127.0.0.1:5173, with the session cookie set via `document.cookie`:
  - all 3 tabs load;
  - ✕ replaces a row;
  - scrolling loads more;
  - the player bar's Next works;
  - Grow a playlist with "No Bogeys on Aux" shows a fitting reason;
  - Find a vibe with "late night drive" returns songs, or the notice if Gemini is down.

  Don't press Add in Grow a playlist unless the user has re-logged in and agreed: it writes to their real playlist.
- [ ] **Step 4:** Clear the browser cookie. Update `docs/PROGRESS.md`. Give the user commit commands.
