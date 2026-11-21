# Discovery engine, taste learning, and app redesign

Supersedes **step 2** of `2026-11-19-previews-playlists-and-library-ranking-design.md`, the library-aware ranking. Step 1 of that doc (previews and adding to playlists) is built and kept.

## Why

People open a music-discovery app to hear songs they have never heard and would want to keep. Most apps like this disappoint. Attune is the same today:
- It suggests famous songs people already know and chose not to save.
- The same choices give the same list every time.
- It runs out after about 10 songs.
- Two inputs (the "Based on" picker and the vibe chips) feed one list, which confuses people.

The first impression decides whether someone keeps using the app. **They must be hearing new music within seconds of logging in.** Background learning may take a minute or two, but nothing waits for it.

## Goals

- **Fast first results.** The first screen of new songs appears in about 5 seconds or less after the page loads, for a first-time user with no stored data.
- **Mostly unfamiliar music.** Most suggestions come from artists the user doesn't listen to and songs that aren't the artist's biggest hits. Some well-known songs are fine; a feed dominated by hits is a failure.
- **No end to the list.** The same choices keep producing new songs. A song shown once is never shown again to that user.
- **Three clear jobs, each with its own feed:**
  - **For You:** discover from your overall taste.
  - **Grow a playlist:** songs that fit one specific playlist; Add puts them straight into it.
  - **Find a vibe:** songs matching a mood or description, still within your taste.
- **Adding or rejecting a song replaces it** with a fresh one, instantly.
- **Attune learns each user's taste,** from songs they already keep (playlists and Liked Songs) and from what they add and reject in Attune. The ranking gets better from that.

## Non-goals

- Full-song playback.
- Social features and sharing.
- Removing songs from playlists.
- Mobile apps. The web app must still work at phone width.

## Anti-goals

- A blocking setup step or a "learning your taste…" wait before the first songs.
- A wrong song playing as a preview (still true from step 1).
- The feed repeating songs, or quietly falling back to the user's own songs without saying so.

## Constraints (verified live, 2026-11-17 to 2026-11-20)

### Spotify
- Spotify returns no popularity, followers, genres or audio features any more.
  - Artist objects contain only `external_urls, href, id, images, name, type, uri`.
- `GET /me/top/artists` and `GET /me/top/tracks` work. Top artists for the test user: Drake, Zach Bryan, Noah Kahan, Kanye West, Khalid, Olivia Dean, The Lumineers, Rainbow Kitten Surprise, Karan Aujla, AP Dhillon. That is a very mixed taste.
- `GET /me/library/contains?uris=spotify:track:…` works and returns booleans. `GET /me/tracks/contains` returns 403.
- Search `isrc:{code}` works for mapping a song back to Spotify. Search `limit` maximum is 10.
- Reading the user's whole library costs about 10 s for 31 playlists (962 songs) plus about 7 s for Liked Songs (1,176 songs).

### Deezer (free, no key)
- `GET /artist/{id}/related` returns about 20 related artists with `nb_fan`, in about 0.4 s.
  - Example: Zach Bryan → Sam Barber 12,676 fans, Wyatt Flores 3,038, The Red Clay Strays 12,452, Charles Wesley Godwin 2,349.
  - A second hop reaches artists with 150–500 fans.
- `GET /artist/{id}/top?limit=50` returns up to 50 songs with `rank`, a popularity score. For Sam Barber, ranks run from about 685k down to 173k.
- `GET /track/{id}` gives `isrc`, `release_date`, `gain` (loudness), `explicit_lyrics` and `rank`. `bpm` is always 0, so it's unusable.
- `GET /album/{id}` gives a broad genre.
- Each call takes about 0.3 s.
- **Rate limit:** about 50 requests per 5 seconds per IP. Measured 2026-11-20: a burst of 70 parallel requests got 57 through, then "quota" errors. So a cold first page must stay within about 45 Deezer calls. Further calls go through a shared limiter, and quota errors are retried after a short pause. Caching artists and related lists is what keeps repeat loads cheap.
- Artist search by name can mis-match common names (one "Mahalia" result had 6 fans).

### ReccoBeats (free, no key)
- `GET https://api.reccobeats.com/v1/audio-features?ids=<spotify ids>` takes at most 40 IDs; 100 returns 400.
- Each item contains `acousticness, danceability, energy, instrumentalness, liveness, loudness, speechiness, tempo, valence, key, mode, isrc, href`. The Spotify ID is the last segment of `href`.
- About 0.7–0.9 s per batch.
- Coverage was 78% on a sample of 200 of the test user's Liked Songs. It includes very small artists (Dom Ellis, 258 Deezer fans).
- It's an unofficial third party with no guarantee. Every result gets cached, and the app must work with features missing.

### Gemini
- Free tier, often overloaded. Takes about 5 s per call when it works.
- **It must not be on the path to the first screen of songs.**

### Infrastructure
- Single FastAPI process and Postgres via Docker Compose.
- Tables come from `create_all`. New tables are fine; altering existing tables is not, because there's no Alembic yet.

## Approaches considered

- **(1) Smarter LLM-only suggestions:** ask for less-known artists and exclude repeats.
  - Rejected: slow (5 s+ per batch), it still leans to famous artists, it repeats itself, and it's the least reliable dependency.
- **(2) Related-artist graph and sound data, with the LLM only for the vibe tab:** walk Deezer's related-artist graph out from the user's artists, filter by fame, pick deeper songs, and rank using ReccoBeats sound data.
  - Fast, endlessly varied, grounded in real listening data. **Chosen.**
- **(3) A per-user trained ranking model:** trained on the user's library (songs kept) against neighbouring songs they didn't keep, plus Attune adds and rejects.
  - **Chosen, as the third phase, on top of (2).** Until a user's model exists, ranking uses an explicit scoring rule.
- **Analysing the audio of preview clips ourselves:**
  - Rejected for now. ReccoBeats gives the same features for free without downloads.
  - Possible later fallback for the 22% of songs it doesn't cover.

## Design

### Phases

Each phase is a checkpoint the user tests and commits.

1. **Engine and redesign:** the graph engine, shared song and artist caches, the three-tab UI, the endless feed, replace on add or reject, and the scoring rule. This is the big visible change, and it has to impress on its own.
2. **Taste learning:** a background sync of the user's library into the database, songs they already have excluded everywhere, and playlist sound profiles for Grow a playlist.
3. **Ranking model:** a per-user model, retrained as feedback arrives, replacing the scoring rule.

### How a feed page is built (phase 1)

**Seeds** decide where the graph walk starts:
- **For You:** the user's top artists, `medium_term` and `short_term` merged, about 10 artists, weighted by rank.
- **Grow a playlist:** the artists in that playlist, weighted by how many songs each has in it.
- **Find a vibe:** the For You seeds, plus artists Gemini suggests for the description (cached per description). The vibe also sets a target sound (below).

**Candidate artists:**
- Resolve each seed to a Deezer artist ID, cached.
- Fetch its related artists (hop 1) and, for some of those, their related artists (hop 2).
- Score each candidate artist by:
  - **consensus:** how many seed artists lead to it, weighted by seed weight;
  - **hop distance;**
  - **fame fit** against the Discovery level:

| Discovery level | Fame rule |
|---|---|
| Familiar | Allows big artists; prefers hop 1. |
| Mix (default) | Penalises artists above about 200k fans. Allows hop 2. |
| Hidden gems | Strongly prefers under 20k fans, and hop 2. |

- Exclude artists the user already listens to, meaning the seeds plus top artists.

**Candidate songs:**
- For each chosen artist, take songs from Deezer `/artist/{id}/top?limit=50`. Skip the top few by `rank` at Mix and Hidden gems, so a famous artist's biggest hits don't dominate.
- Map each song to Spotify by searching `isrc:` (the Deezer track object includes the ISRC). Drop songs Spotify can't find.

**Filters:**
- Drop songs already shown to this user (stored, see Data).
- Drop songs in the user's library. In phase 1, use `GET /me/library/contains` on the page's candidates; it's cheap. Phase 2 adds playlist membership from the synced library.
- Drop the same song under another ID, using the existing `_song_key`.

**Sound data:** fetch ReccoBeats features for the candidates (batches of 40), cached forever per song.

**Scoring rule** (phase 1; phase 3 replaces it with the model):
- Artist score.
- **Sound fit:** closeness of the song's energy, valence, danceability, acousticness and tempo to the **target sound**:
  - For You: the average of the user's top tracks.
  - Grow a playlist: the playlist's average.
  - Find a vibe: the target Gemini gives for the description.
  - A song with no sound data gets a neutral fit, not zero.
- **Variety:** no more than 2 songs per artist per page. Interleave seed neighbourhoods so a mixed taste (rap, country and Punjabi) shows up mixed.

**The "why" line** comes from the graph, so it's always true and costs nothing:
- "Fans of Zach Bryan and Noah Kahan also listen to Sam Barber"
- "Fits No Bogeys on Aux: high energy, upbeat"

Gemini reasons are optional and never block a page.

**Speed:**
- Seeds, Deezer lookups and Spotify ISRC searches run in parallel.
- Deezer artist data and related lists are cached in Postgres, so repeat users and shared artists are instant.
- **Budget:** first page of 10 songs in about 5 s or less, cold.
- Build more candidates than one page needs and keep the rest as the user's **reserve**, so the next page and replacements are instant.
- When the reserve drops below about 15 songs, refill it in the background.

### API (phase 1)

- `GET /feed?tab=for_you|playlist|vibe&playlist_id=&vibe=&mood=&energy=&activity=&discovery=familiar|mix|hidden&cursor=` returns `{"tracks": [...], "cursor": str|null}`.
  - Each track includes `reason` and `sound` (`{energy, valence, tempo, acousticness}` or null).
  - The same parameters with the next `cursor` give the next page.
  - The server records every returned song as shown.
- `POST /feedback` with body `{"track_id", "action": "added"|"rejected", "playlist_id"?}`. Rejected songs are never shown again, and their artist is down-weighted for that user.
- `POST /playlists/{id}/items` (exists): when a song is added through Attune, it also records an `added` feedback.
- `GET /feed/replacement?<same params>` returns 1 song from the reserve, used when a song is added or rejected. *(Builder may fold this into `/feed` with `limit=1`.)*
- The old `GET /recommendations` and the Gemini artist-suggestion path are removed once `/feed` replaces them.

### Data (new tables, all created by `create_all`)

- `artists`: Deezer ID, name, `nb_fan`, `related_ids` (JSON), `fetched_at`. Shared by all users; refreshed after 30 days.
- `songs`: Spotify ID (primary key), ISRC, Deezer ID, name, artist names (JSON), Deezer artist ID, album art URL, Spotify URL/URI, release year, genre, explicit, Deezer rank, ReccoBeats features (nullable columns), `features_checked_at`. Shared by all users.
- `user_songs`: user ID, Spotify ID, `shown_at`, `feedback` (null / `added` / `rejected`), `feedback_at`, `playlist_id`. Records "never show again" and the training labels.
- *(phase 2)* `library_songs`: user ID, Spotify ID, source (`liked` or a playlist ID). `library_syncs`: user ID, status, progress, `finished_at`.

### Phase 2: taste learning

- **When it runs:** on login, and when the last sync is more than 24 hours old, a background thread reads all owned playlists and Liked Songs into `library_songs`, then fills in `songs` features for them.
- **Budget:** under 2 minutes for about 2,100 songs (Spotify paging plus ReccoBeats batches). Deezer details for library songs are optional for phase 2.
- **Until it finishes,** feeds work exactly as in phase 1. After it finishes, every library song is excluded. Songs the user has but hasn't played lately are not shown either: the user's goal is new music.
- **Grow a playlist** uses the playlist's sound profile (average and spread of its songs' features) as the target sound.
- **A small status line** shows while learning runs: "Learning your taste from 2,138 songs…", then "Tuned to your library". It never blocks anything.

### Phase 3: ranking model

- **Per user,** retrained in the background after the library sync and after every 20 new feedback events. It takes under a second.
- **Positives:** songs in the user's library, plus songs added through Attune.
- **Negatives:**
  - songs rejected in Attune;
  - songs from the same artists' Deezer top lists, and from hop-1 related artists, that the user has never saved, sampled about 2:1 against positives;
  - songs shown in Attune but never added, weighted lightly.
- **Features:**
  - ReccoBeats sound features;
  - release year, explicit, Deezer rank, artist fans;
  - hop distance and consensus from the user's seeds;
  - genre (one-hot, top genres);
  - sound distance from the user's average and, in Grow a playlist, from the playlist's average.
- **Model:** scikit-learn `HistGradientBoostingClassifier` (handles missing features natively). scikit-learn moves into runtime requirements.
- **Use:** the model's score replaces the phase 1 scoring rule. The variety and fame rules still apply after scoring.
- **Fallback:** a user with too little data (under about 50 positives) keeps the scoring rule.
- **Check:** a holdout check per training run. If the model doesn't beat the scoring rule on held-out positives, keep the rule.

### UI / UX (my call, delegated by the user)

**Top bar:** ♪ Attune, the tabs **For You · Grow a playlist · Find a vibe**, and an avatar menu with the name and Log out.

**For You (the landing tab):** the feed starts loading immediately, with a skeleton.

**Above every feed:** the Discovery switch, **Familiar · Mix · Hidden gems**. Changing it reloads the feed (debounced 500 ms).

**Grow a playlist:**
- Pick a playlist (cards or a select with cover art).
- A one-line sound summary of it, e.g. "Mostly high energy, upbeat, ~125 BPM", once known.
- Its feed, where **Add** goes straight into that playlist.
- The ⋯ menu still offers other playlists and "+ New playlist…".

**Find a vibe:**
- A text box plus the mood, energy and activity chips. Results update as choices change, debounced about 800 ms. There's no "Find songs" button.
- The first vibe request shows "Tuning to your vibe…" for the ~5 s Gemini call.
- Chips alone, with no text, map to target sounds without Gemini, so they're instant.

**Each song row:**
- album art (play/pause preview);
- title and artist;
- the "why" line;
- small sound tags (e.g. "Upbeat · 128 BPM · Acoustic");
- **+ Add**, **✕** (Not for me), and **⋯** (other playlists, new playlist, Open in Spotify).

**Add or ✕:** the row animates out and a replacement from the reserve takes its place.

**For You's Add:** goes to the "Add to" playlist chosen in a small picker above the feed, remembered as today.

**Endless scroll:** loads the next page near the bottom. If the reserve and graph are truly exhausted for these settings, say so, and offer a Discovery level with more room.

**Bottom player bar,** visible once a preview plays:
- art, title, play/pause, progress;
- **Next**, which plays the next song's preview, so users can listen through the feed quickly;
- **+ Add** for the playing song.

**Songs you already have:** not shown, because the goal is new music. This replaces the earlier "Only songs I don't have" toggle and the first-visit question, which would delay the first impression for little value. *(My call. Reverse if the user still wants the toggle.)*

**Errors and fallbacks:**
- If a source fails (Deezer down, ReccoBeats down), the feed still renders from what's available, and the row reads "Sound details unavailable".
- If everything fails, show an error with Try again.
- Never silently show the user's own songs. The old `fallback` behaviour goes away.

**Width:** works at phone width; tabs scroll horizontally.

## Decisions from the builder check (2026-11-20)

The user delegated these decisions ("go ahead and start building"). Each is my call.

1. **Cold first page, staged.**
   - **What it uses:** hop 1 only, from the top ~6 seeds. That's about 6 name lookups, 6 related lists and about 12 top-song lists, roughly 25–30 Deezer calls, under the ~45 budget.
   - **Hop 2 goes to the reserve.** It's built in the background right after the first page returns. Hidden gems on a cold page uses the smallest hop-1 artists, which are already small: most of Zach Bryan's related artists have under 15k fans.
   - **The first page waits for its one ReccoBeats batch** (about 1 s), so sound tags show from the start.
   - **It may return fewer than 10 songs** rather than miss the time budget.
   - **Deezer's `/artist/top` list has no ISRC** (verified). Songs are mapped to Spotify with a Spotify search, `track:"{title}" artist:"{artist}"` (limit 3), accepting only an exact match on the artist name and on the base title, using the same rule as previews. This costs no Deezer calls per song.
   - **Load:** design for a handful of concurrent users. Spotify Development Mode allows 5 users plus the demo. One process-wide Deezer limiter: 45 calls per rolling 5 s, with a quota error retried once after 1 s.
2. **Find a vibe.**
   - **Seeds:** the vibe's seeds (Gemini artists) get about 70% of the seed weight, For You seeds about 30%. A genre-specific vibe ("Punjabi wedding", "90s shoegaze") therefore follows the vibe.
   - **Gemini artists stay eligible.** They are only excluded if the user already listens to them.
   - **If Gemini fails on a text vibe:** use the chip targets and For You seeds, and show a visible notice: "Couldn't read your description right now — showing your chips and taste instead", with Retry.
3. **Phase 3 features.**
   - **Hop distance and consensus are not model features,** since library positives have no natural value for them. The model uses song content only: sound features, year, explicit, Deezer rank, artist fans and genre.
   - **Final score:** model probability × artist graph score, then the variety and fame rules.
   - **Positives:** all library songs. **Negatives:** as listed above.
   - **Metric:** ROC AUC on a 20% holdout (held-out positives against held-out sampled negatives). The model is used only if its AUC beats the phase 1 sound-fit-and-fame score on the same holdout.
4. **After the phase 2 sync, artists with 2 or more saved songs count as "known".**
   - At Mix and Hidden gems they are excluded as candidate artists.
   - At Familiar they're allowed, but their saved songs are still excluded.
   - In phase 3, negative sampling never draws from known artists' songs that are in the library.
5. **Seeds for users with few or no top artists:** fall back to recently played artists, then Liked Songs artists (the first 50 songs), then playlist artists. If there's still nothing, For You shows a friendly empty state pointing to Find a vibe.
6. **Free preview from Deezer.** Deezer's `/artist/top` items include a `preview` URL. The feed may pass it through, with its link-expiry caveat, but the existing `/previews` lookup stays the source of truth on play.

## Request budget (added 2026-11-20 after a Spotify rate-limit block)

**What happened.** The first build mapped every candidate song to Spotify with Spotify's search: about 25 searches per page, plus about 60 per background refill. Quick switching of tabs and settings got the app's search blocked for about 16 hours (`Retry-After: 58398`). Spotify's Development Mode limits are low.

**Rule.** Feeds never use Spotify search. The budget per feed page, cold:

| Service | Calls per cold page | Notes |
|---|---|---|
| Spotify | 2 top-artist calls + 1 top-tracks call | Cached 10 min per user |
| Spotify | + 1 `/me/library/contains` | Per ≤40 songs |
| Spotify | + 2 playlist calls | Grow a playlist only |
| Spotify search | 0 | Search runs once per Add, only for songs ReccoBeats couldn't map |
| Deezer | ≤ ~50 | Shared limiter 45/5 s; background refills hold themselves to 15/5 s |
| ReccoBeats | 1–2 | ISRC lookups give the Spotify ID and the sound data together |
| Gemini | 1 per new vibe text | Cached; the description must be at least 3 characters, after a 1.2 s typing pause |

**Errors.**
- A Spotify 429 becomes HTTP 503 `spotify_busy`, with `Retry-After` passed through. The UI says "Spotify is limiting requests right now".
- The saved-song check is skipped on a 429 rather than failing the page.

## Left to the builder

- Exact hop and fame thresholds and score weights, as long as they meet the goals above. Tune against the test account and say what was chosen.
- Concurrency mechanism: a thread pool or async httpx.
- Reserve storage: in memory per user is acceptable in phase 1.
- Component split, styling within the existing dark theme, and animations.
- How the playlist sound summary is worded.
