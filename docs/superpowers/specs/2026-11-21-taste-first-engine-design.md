# Taste-first engine

Supersedes the **ranking and candidate parts** of `2026-11-20-discovery-engine-and-redesign-design.md`: "Candidate artists" (the rule that excludes every artist the user listens to), "Scoring rule", "The why line", and "Phase 2: taste learning". Everything else in that spec stays: the tabs, endless feed, reserve, previews, replacement on Add or ✕, honest errors, and the request budget.

## Why

The user didn't enjoy the phase 1 suggestions in any tab: "everything misses in the same way." Asking Find a vibe for "lowkey Drake songs" returned no Drake.

- Phase 1 ranked songs by how close their artist sits in Deezer's "fans also like" graph. That's what the data made easy, not what the user likes.
- A hard rule excluded every artist the user already listens to, so the songs most likely to be added (unsaved songs by favourite artists) could never appear.

A throwaway spike (2026-11-21) ranked candidates by how closely they sound like the user's own library instead. The user judged it "definitely better than what we had before". This spec makes that the engine.

## Principles (agreed 2026-11-21)

1. **Success means "songs I'd add".** Adds and ✕ are the scorecard. Every engine change gets a 20-song test list the user rates before it ships.
2. **The library is the core signal from day one.** It syncs in the background at login. Until it finishes, the first pages come from top artists and top songs, so nothing waits.
3. **Discovery means new songs, not only new artists.** Unsaved songs by artists the user already likes are a main source. The Discovery switch sets the mix. Artists named in a vibe are included.
4. **Rank by sound similarity to what the user keeps.** Grow a playlist uses that playlist's own songs as the reference.
5. **The "why" line speaks in the user's terms.**
6. **Keep the existing UX.** This is an engine change, not a redesign.

## Design

### Library sync

**What it reads** (Spotify, no search):
- Liked Songs: `GET /me/tracks?limit=50`, following `next`.
- Every playlist the user owns: `GET /me/playlists` (already paginated), then `GET /playlists/{id}/items?limit=50` for each, following `next`. Playlists owned by others are skipped (Spotify doesn't expose their contents since Feb 2026).
- Local files, null entries and non-track items are skipped (as `get_playlist_tracks` does today).

**What it stores:**
- Each song in the shared `songs` table (name, artists, ISRC, art, URI), via the existing `save_songs`.
- `library_songs`: user ID, Spotify ID, source (`liked` or a playlist ID). One row per song per source. A sync replaces the user's rows, so songs the user removed drop out.
- `library_syncs`: one row per user, with status (`running`, `done`, `failed`), song count, `started_at`, `finished_at`.
- Sound data for each library song from ReccoBeats `audio-features` (batches of 40), via the existing `fill_features`. Songs already checked are skipped, so a re-sync costs only the new songs.

**When it runs:**
- In a background thread right after login (`/auth/callback`).
- On a feed request, if there's no sync yet, the last one finished over 24 hours ago, or the last one failed over an hour ago. The check is one database read; the sync itself never blocks the request.
- At most one sync per user at a time.

**Spotify budget:** for the test account (about 1,180 liked songs, 31 owned playlists) that's about 24 + 1 + 40 ≈ 65 calls. They run **one at a time**, never in parallel, with a 0.2 s gap. At most one full sync per user per 24 hours. A 429 stops the sync and marks it `failed`; feeds carry on without it.

**ReccoBeats budget:** about 50 sequential calls (2,000 songs ÷ 40), about 45 s. Only on the first sync; later syncs only look up new songs.

**When it finishes,** the user's reserves are cleared, so the next pages are ranked with the full library.

### Taste reference

Ranking compares each candidate with a **reference set**: songs the user keeps.

| Tab | Reference, once synced | Before the sync finishes |
|---|---|---|
| For You | Every library song with sound data | The user's top 50 songs (`medium_term`) and top 20 (`short_term`) |
| Grow a playlist | That playlist's songs (all of them, from the library) | The playlist's first 50 songs, as today |
| Find a vibe | Every library song, blended with the vibe's target sound | Top songs, blended with the target |

### Taste score

- **Sound vector:** energy, valence, danceability, acousticness, tempo ÷ 200 (capped at 1), speechiness and instrumentalness. All 0–1. Missing values in either song are left out of that comparison.
- **Distance** between two songs: Euclidean distance over the shared keys, divided by √(number of keys), so it's 0–1.
- **Taste score:** 1 − the mean distance to the candidate's **10 nearest** reference songs (or all of them if fewer than 10). The single nearest song is kept for the "why" line.
- **Find a vibe:** 0.5 × taste score + 0.5 × the existing `sound.fit` against the vibe's target.
- **A song with no sound data** has no taste score. It ranks after scored songs from the same source, rather than being given a made-up middle score.
- Pure Python. About 2,000 × 60 × 7 operations per build, well under 50 ms.

### Candidates: two sources

**Direct: songs by artists the user already likes.**
- **Who:**
  - For You: the user's current top artists and their most-saved library artists (2 or more saved songs), **taking turns**: top #1, most-saved #1, top #2, most-saved #2, and so on, skipping repeats. Weight = 1 / √(position). Taking turns matters: the test account's library is years of rap, while its current top artists are mixed (Zach Bryan is #1), and a combined weight let the library drown out current taste.
  - A song where the user's artist is only featured (Deezer lists features in an artist's top songs) says "With J. Cole, who you play a lot" instead of "More from".
  - Grow a playlist: the playlist's artists, weighted by how many songs each has in it.
  - Find a vibe: the artists Gemini names for the description first (so "lowkey Drake" gets Drake), then the For You artists.
- **Which artists per build:** the first page takes the top-weighted artists. Refills take a weighted random sample from the top 30, so the feed rotates across the user's artists instead of always starting with the same one. Artists the user said "Not for me" to move to the end of the list.
- **Songs:** Deezer `/artist/{id}/top?limit=50`. Skip the artist's biggest hits using the existing `HITS_TO_SKIP` by Discovery level. Drop any song whose base title and artist match a library song **before** looking up its details, so no Deezer call is spent on songs the user has. Then `track_details` for the ISRC and ReccoBeats `lookup_by_isrc` for the Spotify ID and sound data, as today. Up to 2 songs per artist per build, like the graph source.

**Graph: songs by artists new to the user.** As in phase 1 (`rank_artists` + `pick_balanced` across seeds, fame rules, hop 2 in refills), with one change: "known" now means the For You seeds **plus** library artists with 2 or more saved songs (decision 4 of the 2026-11-20 spec). Up to 2 songs per artist per build.

**The Discovery switch sets the share of direct songs:**

| Level | Direct | Graph |
|---|---|---|
| Familiar | 80% | 20% |
| Mix (default) | 50% | 50% |
| Hidden gems | 20% | 80% |

The share decides both how many song lookups each source gets per build and the order of the final list.

### Filters (both sources)

- Never a song in the library: by Spotify ID, and by base title + artist (catches the single vs. album versions).
- Never a song already shown (`user_songs`).
- `GET /me/library/contains` still runs on each build's candidates (1 call per 40), catching songs saved since the last sync. Skipped on a 429, as today.
- No two versions of one song (`_song_key`).

### Ranking and order

1. Score every candidate with the taste score.
2. **Graph songs:** final score = 0.8 × taste score + 0.2 × normalised artist score, so graph closeness only breaks near-ties.
3. **Direct songs:** final score = taste score.
4. Sort each source best first; at most 2 songs per artist per build. Direct songs rotate across artists. Graph songs keep the existing neighbourhood interleave, so a mixed taste stays mixed.
5. **Merge** the two lists by the Discovery share: at each position, take from whichever source is furthest below its share so far. If one source runs out, the other fills in.

### The "why" line

Always true, built from data already in hand:
- **Direct, top artist:** "More from Shubh, who you play a lot"
- **Direct, library artist:** "More from Noah Kahan · 14 of their songs are saved"
- **Direct, named in a vibe:** "More from Drake · matches your vibe"
- **Direct, Grow a playlist:** "More from Drake, who's in Gym"
- **Graph, after the sync:** "Sounds like Heading South (saved)"
- **Graph, before the sync:** "Sounds like Heading South, one of your top songs"
- **Grow a playlist, graph:** "Sounds like Heading South in Gym"
- **Graph with no sound data:** the existing "Fans of Zach Bryan also listen to Sam Barber".

"More from" rather than "New from": the song may be old, and the line must stay true.

### API

- `GET /feed` is unchanged in shape. Each track gains `source: "direct" | "graph"`, for the test list and later learning.
- `GET /library/status` returns `{"status": "none"|"running"|"done"|"failed", "songs": int, "finished_at": str|null}`. Used by the status line in checkpoint B.

### Data (new tables, created by `create_all`)

- `library_songs`: `id`, `user_id` (indexed), `spotify_id`, `source`. Unique on (`user_id`, `spotify_id`, `source`).
- `library_syncs`: `user_id` (primary key), `status`, `songs`, `started_at`, `finished_at`.

No existing table changes.

## Request budget

| Service | Per action | Notes |
|---|---|---|
| Spotify, library sync | ~65 calls, sequential, 0.2 s apart | Once per user per 24 h; stops on a 429 |
| Spotify, cold feed page | 2 top-artist + 2 top-track + 1 `library/contains` | Top artists and songs cached 10 min |
| Spotify search | 0 | Unchanged: only on Add, only for unmapped songs |
| Deezer, cold page | ≤ ~45 | ~7 name lookups (shared by both sources), ~6 related lists, ~10 top-song lists, 20 song details split by the Discovery share |
| Deezer, refill | ≤ ~80 (40 song details), at the 15/5 s background rate | Unchanged limiter |
| ReccoBeats, sync | ~50 the first time | Then only new songs |
| ReccoBeats, page | 1–2 | ISRC lookup, as today |
| Gemini | 1 per new vibe text | Unchanged |

## Checkpoints

**A (this build):**
- Library sync (tables, background thread, trigger at login and on stale feeds, `GET /library/status`).
- Taste score and reference sets for all three tabs.
- The direct source, the widened "known" rule, the Discovery share, and the new "why" lines.
- A 20-song test list on the real account (For You, Mix, after the sync), rated by the user before commit.

**B (later):**
- The "Learning your taste…" status line in the UI.
- Learning from Adds and ✕: added songs join the reference set; ✕ songs push similar candidates down.
- The trained per-user model from the 2026-11-20 spec, on top of the taste score.

## Not in scope

- Any UI change in checkpoint A beyond the new "why" text.
- Analysing preview audio ourselves.
- Alembic.
