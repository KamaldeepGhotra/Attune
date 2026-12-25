# Taste-first engine, checkpoint A

Spec: `docs/superpowers/specs/2026-11-21-taste-first-engine-design.md`.

**Goal:** the feed ranks songs by how they sound next to the user's library, and includes unsaved songs by artists the user already likes. Done when the full test suite passes and the user has rated a 20-song test list from their real account.

Executed inline with TDD. Nothing is committed; the user commits.

## Task 1: Paginated Spotify reads

- `spotify/client.py`: `get_all_saved_tracks(token)` and `get_all_playlist_tracks(token, playlist_id)`. Both follow `next` and skip local, null and non-track entries.
- Tests (respx): two pages are joined; skipped entries are dropped.

## Task 2: Library tables

- `models.py`: `LibrarySong` (`user_id`, `spotify_id`, `source`, unique together) and `LibrarySync` (`user_id` primary key, `status`, `songs`, `started_at`, `finished_at`).
- Test: both tables are created and the unique constraint holds.

## Task 3: Library sync

`engine/library.py`:
- `sync_library(db, user)`: Liked Songs, then each owned playlist, one Spotify call at a time with a 0.2 s gap. Saves songs, replaces the user's `library_songs`, fills sound data, marks the sync `done`. A Spotify error marks it `failed`.
- `start_if_stale(user_id)`: starts a background sync if none exists, the last `done` is over 24 h old, or the last `failed` is over 1 h old. One per user at a time.
- `Library` snapshot: Spotify IDs, base-title + artist keys, songs with sound data (name, artists, vector), saved-song count per artist, and per-playlist song IDs. Cached per user until the next sync finishes.
- `status(db, user_id)`.
- Wiring: `/auth/callback` calls `start_if_stale`; the feed calls it on each request; `GET /library/status` in a new `routers/library.py`.
- Tests: reads liked + owned playlists only, across pages; replaces old rows; fills features; a 429 marks `failed`; staleness rules; the snapshot's keys and counts.

## Task 4: Taste score

`engine/taste.py`:
- `vector(features)`: the 7 keys, tempo ÷ 200 capped at 1.
- `distance(a, b)`: Euclidean over shared keys ÷ √(keys).
- `score(candidate, reference, k=10)` → `(score, nearest)` or `None` without sound data.
- Tests: identical song scores 1.0; nearer reference wins; missing data gives `None`; fewer than k references works.

## Task 5: Feed engine

`engine/feed.py`, `engine/reasons.py`, `engine/variety.py`:
- `_Plan` gains `reference` (list of reference songs), `direct` (weighted artists for the direct source) and `reference_label` (`saved`, `top`, or a playlist name).
- For You reference: library songs once synced, else top 50 `medium_term` + top 20 `short_term`.
- Known names = seeds + library artists with ≥ 2 saved songs.
- `_build` splits its song budget by `DIRECT_SHARE` (0.8 / 0.5 / 0.2), runs the direct source and the graph source, filters library songs (ID and key, the key check before `track_details`), scores, and merges with `variety.merge_by_share`.
- New reasons per the spec. Tracks gain `source`.
- Tests: direct songs appear for known artists; library songs never appear (by ID or by matching title); Familiar gives mostly direct, Hidden gems mostly graph; graph songs never come from known artists; a song closer to the library ranks first; reasons; vibe-named artists appear.

## Task 6: 20-song test list

- Run the sync for the real account, then build one For You page at Mix (dry run: nothing recorded as shown) and print 20 songs with source, reason, score and Spotify link.
- The user rates it before committing.
