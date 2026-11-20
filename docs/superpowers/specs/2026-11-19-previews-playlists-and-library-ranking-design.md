# Song previews, adding to playlists, and library-aware ranking

## Why

Attune exists to surface songs the user doesn't already know. Two gaps are left:

- **They can't act on a suggestion.** There's no way to hear a suggestion before committing, and no way to keep it.
- **Suggestions can still repeat songs they already have.** A suggested song may already be in one of their playlists or Liked Songs. That wastes a slot, and the app gives no hint that they already have it.

## Goals

- Hear a ~30-second clip of any suggestion by clicking its album art.
- Add a suggestion with one click to a chosen "Add to" playlist. Any song can also go to a different playlist, or to a new one, via a ⋯ menu.
- Rank songs the user already has below new songs. When a saved song does appear, label where they have it.
- Let the user hide songs they already have altogether.

## Non-goals

- Checking whether a song is already in the target playlist before adding.
- Removing songs from playlists.
- Full-song playback (Spotify Web Playback SDK).
- An exact "last played" date per song. Spotify doesn't expose one (see Constraints).

## Anti-goals

- A wrong song plays as the preview, such as a cover or a karaoke version. Showing no preview is better.
- Suggestions get noticeably slower because of the library check.

## Constraints (verified live, 2026-11-17 to 2026-11-19)

**Previews**
- Spotify track objects no longer include `preview_url`; the field is absent.
- Deezer's public API matches by ISRC: `GET https://api.deezer.com/track/isrc:{isrc}`, returning a `preview` field.
  - Coverage over 85 real tracks was 95%. For 2025–2026 releases it was 44 of 45.
  - Plain-text Deezer search (`/search?q=title artist`) recovered the recent miss. Field-syntax search (`artist:"" track:""`) returned nothing.
  - The Spotify-exclusive "Spotify Singles" recording was not on Deezer.
- Deezer preview URLs are signed and expire after about 12 minutes. Fetch them when the user presses play, never ahead of time.
- The Deezer API sends no CORS headers, so the frontend can't call it directly. The audio file itself plays fine in an `<audio>` element.

**Adding to playlists**
- Uses `POST /playlists/{id}/items` and `POST /me/playlists`. This needs the new scopes `playlist-modify-private` and `playlist-modify-public`.

**Recently played**
- `GET /me/player/recently-played` exists. It returns 403 "Insufficient client scope" without `user-read-recently-played`, and only covers the last 50 plays.

**Library size and cost**
- Owned playlists for the test account: 31 playlists, 962 songs.
- Reading them all at `limit=100` took 33 calls and about 10 seconds.
- Liked Songs: `GET /me/tracks` works with the existing scope; the test account has 1,176 songs, at 50 per page.
- Spotify only returns the contents of playlists the user owns. `/playlists` already filters to owned playlists.

**Login**
- Adding scopes means every existing user must log in once more. Old tokens keep working for everything except the new calls.

## Approaches

**Previews**
- **(a) Spotify's embed player:** official, no backend work, Spotify-styled widget.
- **(b) Deezer 30-second clips** behind our own play button.

Chosen: **(b)**, on the condition that coverage held up for recent releases. It did (see above). If Deezer coverage drops badly later, the fallback is (a).

**Ranking**
- Hide saved songs entirely, rank saved songs just below new ones, or rank them alongside new ones.

Chosen: **rank below new songs, with a label**, plus a user toggle to hide them.
- Reason: discovery is the point of the app.
- Saved songs not played lately still work as a fallback when a narrow vibe yields few new songs.

## Design

Two steps, each one a checkpoint the user tests and commits. All new scopes land in step 1, so there's only one re-login.

### Step 1: previews and adding to playlists

**Scopes.** `SCOPES` gains `playlist-modify-private playlist-modify-public user-read-recently-played`.

**Backend**
- `GET /previews?isrc=&title=&artist=` (login required) returns `{"url": str | null}`.
  - First, try the ISRC lookup.
  - Otherwise, run a Deezer plain-text search for `"{title} {artist}"` and accept the first result only if:
    - its artist name equals `artist` (case-insensitive), and
    - its title starts with `title` once "(feat. …)" and " - …" suffixes are stripped.
  - Deezer errors or timeouts (5s) return `{"url": null}`, never a 500.
- `POST /playlists/{playlist_id}/items` with body `{"uri": "spotify:track:…"}` adds one song.
- `POST /playlists` with body `{"name": str}` creates a private playlist and returns it in the same shape as `GET /playlists`.
- A Spotify 403 on either write returns 403 with `detail: "reconnect"`. Token refresh behaves as it does today.
- **Builder note:** `get_my_playlists` currently reads only the first 50 playlists. Paginate it.

**Frontend**
- **"Add to" picker.** It sits at the top of the results list, next to the "N new songs…" line.
  - Lists the user's playlists plus "+ New playlist…".
  - The choice is remembered in `localStorage`.
  - My call: placed by the results instead of in the header, so it sits near the buttons it controls and the state stays in `Dashboard`.
- **Album art as play/pause button.**
  - One shared audio player, so only one clip plays at a time.
  - A thin progress bar under the playing row.
  - Shows a spinner while the preview URL is being fetched.
  - When there's no preview, the art isn't clickable and its tooltip reads "No preview available".
- **Add button.**
  - Adds the song to the "Add to" playlist, then becomes a disabled "✓ Added".
  - Added state is tracked per (song, playlist) for the session.
  - If no playlist is chosen yet, clicking Add opens the "Add to" picker.
- **⋯ menu.** Lists the other playlists, then "+ New playlist…" (name prompt, create, add), then "Open in Spotify". The standalone "Open" button moves into this menu.
- **On a `reconnect` 403.** Show a banner: "Reconnect Spotify to add songs", with a button to `/auth/login`.
- **Shared playlist list.** Fetched once in `Dashboard` and shared by the taste picker, the "Add to" picker and the ⋯ menus. It's refreshed when a playlist is created.

### Step 2: library-aware ranking

**Library snapshot (backend, per user, in memory).** It maps each song key to the places it's saved: playlist names and/or "Liked Songs".
- Song key = the existing `_song_key` plus track ID, so the same song under another ID still matches.
- Built from all owned playlists and all Liked Songs.
- Built in a background thread the first time it's needed, then refreshed when it's older than 6 hours.
- Updated immediately when the user adds a song through Attune.
- Until the first build finishes (roughly 15–20 seconds after login), recommendations are returned unranked and unlabelled rather than waiting.
- It's lost on a restart, which is acceptable for now.

**"Heard lately"** = in the last 50 plays or in the `short_term` top tracks.

**Ranking**
- Ask Gemini for 8 artists instead of 5, which gives up to about 24 candidates.
- Stable-sort the candidates into three tiers:
  1. not saved,
  2. saved but not heard lately,
  3. saved and heard lately.
- Return the top 12. Within a tier, keep Gemini's order.

**Labels.** Each returned track gains `saved_in: [names]` and `heard_lately: bool`. The row shows a small grey line such as:
- "In your Gym playlist"
- "In Liked Songs and Car"
- "In Gym + 2 more · not played lately"

**"Only songs I don't have" toggle.**
- Sits in the taste panel, off by default, and is remembered in `localStorage`.
- Sends `exclude_saved=true`, and the backend drops tiers 2 and 3.
- If that leaves fewer than 5 songs, the subtitle adds: "Only N new songs matched — turn off 'Only songs I don't have' to see more."

**First-visit question (added 2026-11-19 at the user's request).** The first time a user lands on Discover, a one-time card above the taste panel asks:

- Question: "Should Attune include songs you already have in your playlists or Liked Songs?"
- Answers:
  - "Only new songs" turns the toggle on.
  - "Include them, labelled" leaves it off.

The answer sets the same toggle and is remembered the same way. The card never shows again, and the toggle stays available to change later. Until the user answers, the toggle defaults to off.

My call: the answer is kept in the browser (`localStorage`), like the toggle. A user on a new device is simply asked again. Storing it per account in the database is a later option if that becomes annoying.

## Left to the builder

- Exact component split.
- Styling within the existing Tailwind theme.
- Menu positioning and keyboard handling. The ⋯ menu must close on Escape and on outside click.
- Test structure. Follow the existing respx (backend) and `mockFetch` (frontend) patterns.
