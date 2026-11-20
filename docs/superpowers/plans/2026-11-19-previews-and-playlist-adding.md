# Song Previews and Adding to Playlists Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let users play a ~30-second preview of each suggestion and add it to a Spotify playlist, either their chosen "Add to" playlist or any other playlist through a ⋯ menu, including a brand-new one.

**Architecture:**
- **Backend.** FastAPI gains three endpoints:
  - `GET /previews` resolves a Deezer preview URL by ISRC, with a guarded fallback to text search.
  - `POST /playlists` creates a playlist.
  - `POST /playlists/{id}/items` adds a song.
- **Frontend.** `Dashboard` becomes the owner of:
  - the playlist list,
  - the "Add to" choice,
  - the added-songs set,
  - a single shared audio player (a `usePreviewPlayer` hook).

  `TrackRow` gains a play/pause button over the album art, an Add button, and a ⋯ menu.

**Tech Stack:** FastAPI, httpx, respx, pytest; React 18, Vitest, Testing Library, Tailwind v4.

**Spec:** `docs/superpowers/specs/2026-11-19-previews-playlists-and-library-ranking-design.md`. This plan covers step 1 only.

## Global Constraints

- **Never run `git commit`.** The user commits. Tasks end with tests green and changes left unstaged.
- **Scopes become exactly:** `user-top-read user-library-read playlist-read-private playlist-modify-private playlist-modify-public user-read-recently-played`.
- **Spotify write endpoints:**
  - `POST https://api.spotify.com/v1/playlists/{id}/items` with JSON `{"uris": [uri]}`.
  - `POST https://api.spotify.com/v1/me/playlists` with JSON `{"name": name, "public": false}`.
- **Deezer:**
  - ISRC lookup: `GET https://api.deezer.com/track/isrc:{isrc}`.
  - Text search: `GET https://api.deezer.com/search?q={title} {artist}&limit=5`.
  - Timeout 5s.
  - Any Deezer failure means `{"url": null}`, never a 5xx.
- **Spotify 403 on a write:** HTTP 403 with `detail` exactly `"reconnect"`.
- **UI copy, verbatim:**
  - "Add to"
  - "+ New playlist…"
  - "✓ Added"
  - "No preview available"
  - "Reconnect Spotify to add songs"
  - "Open in Spotify"
- **localStorage key:** `attune.addToPlaylist`. Wrap every read and write in try/catch.
- **Live test data:** never print tokens. Spotify returns playlist contents only for owned playlists. `/playlists` already filters to owned.

## Review Focus

1. **A track with no `external_ids.isrc`.** Expected: skip the ISRC lookup, use text search, no crash. Test in Task 2.
2. **Deezer returns HTTP 200 with an `{"error": {...}}` body for an unknown ISRC.** Expected: treated as a miss and falls through to search. Test in Task 2.
3. **The user clicks play on song B while song A's preview URL is still loading.** Expected: A's late response must not start A; only B plays. Test in Task 3.
4. **The saved "Add to" playlist no longer exists** (deleted, or not in the owned list). Expected: treated as no choice; Add focuses the picker. Test in Task 4.
5. **A user with an old login (missing write scopes) adds or creates.** Expected: the reconnect banner shows, not a generic error, and the song is not marked added. Test in Task 4.

---

### Task 1: Spotify write calls and playlist endpoints

**Files:**
- Modify: `backend/app/spotify/oauth.py:10` (`SCOPES`)
- Modify: `backend/app/spotify/client.py`
- Modify: `backend/app/routers/playlists.py`
- Test: `backend/tests/test_oauth.py`, `backend/tests/test_spotify_client.py`, `backend/tests/test_playlists.py`

**Interfaces:**
- Produces (client):
  - `get_my_playlists(access_token: str) -> list[dict]`: now follows `next` until exhausted.
  - `add_items_to_playlist(access_token: str, playlist_id: str, uris: list[str]) -> None`
  - `create_playlist(access_token: str, name: str) -> dict`: returns the raw Spotify playlist object.
- Produces (HTTP):
  - `POST /playlists` with body `{"name": str}` → 201, `{id, name, image_url, track_count}`, the same shape as `GET /playlists`.
  - `POST /playlists/{playlist_id}/items` with body `{"uri": str}` → 201 `{"status": "added"}`.
  - Both return 403 `{"detail": "reconnect"}` on a Spotify 403.

- [ ] **Step 1: Write failing tests**
  - `test_oauth.py::test_build_authorize_url_requests_playlist_write_and_recently_played_scopes`: parse the URL's `scope` query param and assert it equals the exact Global Constraints string.
  - `test_spotify_client.py` (respx):
    - `test_get_my_playlists_follows_pagination`: page 1 has `next` set to page 2's URL. The result has the items of both pages in order.
    - `test_add_items_to_playlist_posts_uris`: route `POST .../playlists/p1/items` returns 201. Assert the request JSON is `{"uris": ["spotify:track:1"]}`.
    - `test_add_items_to_playlist_raises_on_403`: `pytest.raises(httpx.HTTPStatusError)`.
    - `test_create_playlist_posts_private_playlist`: assert the request JSON is `{"name": "Late Night", "public": False}` and that the returned dict is the response body.
  - `test_playlists.py` (patch `app.routers.playlists.<fn>`, `logged_in_client` fixture):
    - `test_create_playlist_returns_summary`: mock returns `{"id": "new", "name": "Late Night", "images": [], "items": {"total": 0}}`. Expect 201 and body `{"id": "new", "name": "Late Night", "image_url": None, "track_count": 0}`.
    - `test_create_playlist_rejects_blank_name`: `{"name": "   "}` → 422.
    - `test_add_item_adds_song_to_playlist`: expect 201, `{"status": "added"}`, and the mock called with `("abc", "p1", ["spotify:track:1"])`.
    - `test_add_item_returns_reconnect_when_spotify_forbids`: the mock raises `httpx.HTTPStatusError` with a 403 response. Expect 403 and `detail == "reconnect"`.
    - `test_create_playlist_returns_reconnect_when_spotify_forbids`: same, for create.

- [ ] **Step 2: Run them and confirm they fail**
  - Run: `cd backend && .venv/bin/pytest tests/test_oauth.py tests/test_spotify_client.py tests/test_playlists.py -q`
  - Expected: the new tests FAIL (ImportError or assertion).

- [ ] **Step 3: Implement**
  - `SCOPES` is the exact string above.
  - Pagination in `get_my_playlists`: loop on `response.json()["next"]`, using the full URL with no extra params.
  - In `playlists.py`:
    - Pydantic bodies: `NewPlaylist(name: str)`, with a validator that strips whitespace and rejects an empty name with 422 (`Field(min_length=1)` after stripping, or a `field_validator`). Also `NewItem(uri: str)`.
    - Extract the existing dict-building into `_summary(playlist: dict) -> dict`. Use `playlist.get("items", {}).get("total", 0)` so a freshly created playlist without an `items` total still works.
    - Wrap each write: `call_with_fresh_token(...)` inside `try/except httpx.HTTPStatusError` → on 403 raise `HTTPException(403, "reconnect")`, otherwise re-raise.
    - Set `status_code=201` on both routes.

- [ ] **Step 4: Run the full backend suite**
  - Run: `cd backend && .venv/bin/pytest -q`
  - Expected: all pass (64 existing plus the new ones).

### Task 2: Deezer preview lookup and `GET /previews`

**Files:**
- Create: `backend/app/previews.py`
- Create: `backend/app/routers/previews.py`
- Modify: `backend/app/main.py` (include the router)
- Test: `backend/tests/test_previews.py`

**Interfaces:**
- Produces:
  - `find_preview_url(isrc: str | None, title: str, artist: str) -> str | None` in `app/previews.py`.
  - `GET /previews?isrc=&title=&artist=`: login required. `title` and `artist` are required query params and `isrc` is optional. Returns `{"url": str | None}`.

- [ ] **Step 1: Write failing tests** (respx on `https://api.deezer.com`)
  - `test_returns_preview_from_isrc_match`: `/track/isrc:USX1` → `{"preview": "https://cdnt-preview.dzcdn.net/a.mp3"}`. The result equals that URL, and `/search` is not called.
  - `test_falls_back_to_search_when_isrc_unknown`: the ISRC route returns 200 `{"error": {"code": 800}}`. `/search` returns:
    - `{"data": [{"title": "Are You Even Real", "artist": {"name": "Teddy Swims"}, "preview": "u"}]}`

    Call `find_preview_url("X", "Are You Even Real (feat. Givēon)", "Teddy Swims")` and expect `"u"`.
  - `test_search_skips_covers_by_other_artists`: `/search` data has the right title by artist "Sunfly House Band" → `None`.
  - `test_search_accepts_title_with_version_suffix`: Spotify title "Stubborn Love", Deezer title "Stubborn Love (Live from Wrigley Field)", same artist (case differs) → the URL.
  - `test_skips_isrc_lookup_when_track_has_no_isrc`: `isrc=None`. Only `/search` is called.
  - `test_returns_none_when_deezer_fails`: the ISRC route returns 500 and search raises `httpx.ConnectTimeout` → `None`.
  - `test_previews_endpoint_requires_login`: no cookie → 401.
  - `test_previews_endpoint_returns_url` (patch `app.routers.previews.find_preview_url`, `logged_in_client`): `GET /previews?isrc=X&title=T&artist=A` → 200 `{"url": "u"}`, and the mock is called with `("X", "T", "A")`.

- [ ] **Step 2: Run them and confirm they fail.** Run: `cd backend && .venv/bin/pytest tests/test_previews.py -q`. Expected: FAIL with ImportError.

- [ ] **Step 3: Implement**
  - Copy the `logged_in_client` fixture from `test_playlists.py` into the test file.
  - The router mirrors `routers/me.py`'s use of `get_current_user`.
  - The title match is the one non-obvious rule:

```python
def _base_title(title: str) -> str:
    title = title.lower()
    for marker in (" (feat", " (with", " - "):
        title = title.split(marker)[0]
    return title.strip()

# accept a search hit only if:
#   hit["artist"]["name"].lower() == artist.lower()
#   and _base_title(hit["title"]).startswith(_base_title(title))
#   and hit.get("preview")
```

  - Catch `httpx.HTTPError` and `ValueError` (bad JSON) around each Deezer call. Each call has its own 5s timeout.

- [ ] **Step 4: Run the full backend suite.** Run: `cd backend && .venv/bin/pytest -q`. Expected: all pass.

### Task 3: Frontend API calls and shared preview player

**Files:**
- Modify: `frontend/src/api/client.js`
- Create: `frontend/src/hooks/usePreviewPlayer.js`
- Modify: `frontend/src/components/TrackRow.jsx`
- Modify: `frontend/src/pages/Dashboard.jsx`
- Test: `frontend/src/hooks/__tests__/usePreviewPlayer.test.jsx`, `frontend/src/pages/__tests__/Dashboard.test.jsx`

**Interfaces:**
- Produces (`client.js`):
  - `fetchPreview(track)` → `Promise<{url: string|null}>`. Sends `isrc` = `track.external_ids?.isrc` (omitted if missing), `title` = `track.name`, `artist` = `track.artists[0].name`.
  - `addToPlaylist(playlistId, uri)` → POST JSON `{uri}`.
  - `createPlaylist(name)` → POST JSON `{name}`, resolving to the playlist summary.
  - Both POSTs send `headers: {"Content-Type": "application/json"}` and a `JSON.stringify` body.
- Produces (hook): `usePreviewPlayer()` returns `{playingId, loadingId, progress, isUnavailable(trackId), toggle(track)}`.
  - `progress` runs from 0 to 1.
  - It holds one `Audio` in a ref and pauses on unmount.
- Produces (`TrackRow` props, extended): `preview: {playing: bool, loading: bool, unavailable: bool, progress: number}` and `onTogglePreview()`.

- [ ] **Step 1: Write failing tests**
  - In the hook tests:
    - Stub `window.HTMLMediaElement.prototype.play` (resolving) and `pause` with `vi.spyOn`, since jsdom doesn't implement them.
    - Use `renderHook` from `@testing-library/react`, plus `mockFetch` for `GET /previews`.
  - Hook tests:
    - `toggle starts playing a track once its preview URL arrives`: after it resolves, `playingId === "1"` and `play` was called.
    - `toggle on the playing track pauses it`: `playingId === null` and `pause` was called.
    - `a track with no preview is marked unavailable and does not play`: `/previews` returns `{url: null}`, so `isUnavailable("1")` is true and `play` is not called.
    - `switching tracks while the first is loading plays only the second` (Review Focus 3):
      - The first `/previews` call resolves after a deferred promise; the second resolves immediately.
      - Toggle A, then B, then resolve A.
      - Expect `playingId === "B"` and the audio `src` to be B's URL.
  - Dashboard tests:
    - `clicking album art plays the preview`: the art button has accessible name `Play preview of Would That I`. Clicking it calls `GET /previews` with `title=Would+That+I`.
    - Update the existing "renders each track…" test: the Open link is now inside the ⋯ menu (Task 4). In this task, keep the standalone Open link; Task 4 updates that assertion.

- [ ] **Step 2: Run them and confirm they fail.** Run: `cd frontend && npx vitest run`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement**
  - **Album-art button.** The album art becomes a `<button>`:
    - `aria-label`: `Play preview of {name}`, or `Pause preview of {name}` while playing.
    - Overlay ▶, ❚❚ or a spinner.
    - `disabled` with `title="No preview available"` when unavailable.
  - **Progress bar.** A 2px green bar at the bottom of the row while playing, width `progress * 100%`.
  - **Race guard in `toggle`.** Keep a `requestedId` ref. Ignore a resolved fetch whose track ID isn't the latest requested one.
  - **Audio events.** `ended` sets `playingId` to null. `timeupdate` sets `progress = currentTime / duration`.
  - **Dashboard.** Calls the hook once and passes each row its `preview` state and `onTogglePreview={() => toggle(track)}`.

- [ ] **Step 4: Run the full frontend suite.** Run: `cd frontend && npx vitest run`. Expected: all pass, output clean.

### Task 4: "Add to" picker, Add button, ⋯ menu, new playlist, reconnect banner

**Files:**
- Create: `frontend/src/components/AddToPicker.jsx`, `frontend/src/components/TrackMenu.jsx`, `frontend/src/components/NewPlaylistForm.jsx`
- Modify: `frontend/src/components/TrackRow.jsx`, `frontend/src/components/TastePanel.jsx`, `frontend/src/pages/Dashboard.jsx`
- Test: `frontend/src/components/__tests__/TrackMenu.test.jsx`, `frontend/src/components/__tests__/TastePanel.test.jsx`, `frontend/src/pages/__tests__/Dashboard.test.jsx`

**Interfaces:**
- Consumes: `addToPlaylist` and `createPlaylist` (Task 3), plus the `TrackRow` preview props (Task 3).
- Produces:
  - `TastePanel` props become `{onSubmit, disabled, playlists}`. `playlists` is `null` while loading, and TastePanel no longer fetches.
  - `AddToPicker({playlists, value, onChange, onCreate, selectRef})`: a `<select aria-label="Add to">` with the playlists plus a `+ New playlist…` option (value `"__new__"`). Choosing it swaps in `NewPlaylistForm`.
  - `NewPlaylistForm({onCreate(name), onCancel})`:
    - a text input with `aria-label="New playlist name"`;
    - a "Create" button, disabled while the trimmed name is empty;
    - Escape cancels.
  - `TrackMenu({track, playlists, excludeId, isAdded(playlistId), onAdd(playlistId), onCreate(name)})`:
    - The trigger is a button with `aria-label="More options for {name}"`.
    - Items:
      - `Add to {playlist name}` for each playlist except `excludeId` (shows "✓ " and is disabled if already added);
      - `+ New playlist…`;
      - an `Open in Spotify` link (`target="_blank"`, `rel="noopener noreferrer"`).
    - The list scrolls past ~8 items. It closes on Escape, on outside click, and after an action.
  - `TrackRow` extra props: `{added: bool, onAdd(), menu: <TrackMenu …/>}`. Add button label: "Add", or "✓ Added" (disabled).

- [ ] **Step 1: Write failing tests**
  - `TastePanel.test.jsx`: replace the `mockFetch` setup with a `playlists` prop. Existing assertions stay the same.
  - `TrackMenu.test.jsx`:
    - `lists other playlists, new playlist and Open in Spotify`: `excludeId="p1"` means "Add to Gym" is absent while "Add to Car" is present.
    - `closes on Escape`.
    - `closes when clicking outside`.
    - `creating a playlist from the menu calls onCreate with the trimmed name`.
  - `Dashboard.test.jsx`:
    - Routes: `GET /playlists`, `GET /recommendations`, `POST /playlists/p1/items`, `POST /playlists`.
    - `Add sends the song to the chosen Add to playlist and shows Added`:
      - Choose "Gym" in the `Add to` select, then click "Add".
      - The fetch body is `{"uri": "spotify:track:1"}` to `/playlists/p1/items`.
      - The button now reads "✓ Added" and is disabled.
      - `localStorage.getItem("attune.addToPlaylist") === "p1"`.
    - `remembers the Add to playlist across visits`: preset localStorage to `"p1"`, and the select's value is `"p1"`.
    - `ignores a remembered playlist that no longer exists` (Review Focus 4): preset `"gone"`. The select value is `""`, and clicking Add focuses the `Add to` select without calling POST.
    - `adds to a different playlist from the menu`: open "More options for Would That I", then click "Add to Car". POST goes to `/playlists/p2/items`.
    - `creates a new playlist and adds the song to it`: menu, then "+ New playlist…", type "Late Night", then Create. Expect `POST /playlists` with `{"name": "Late Night"}`, then POST items to the new ID. "Add to Late Night" then appears in other rows' menus.
    - `shows reconnect banner when Spotify forbids adding` (Review Focus 5):
      - The items POST returns 403 `{"detail": "reconnect"}`.
      - Expect the text "Reconnect Spotify to add songs" and a link whose href ends with `/auth/login`.
      - The button still reads "Add".
    - Update the "renders each track…" test: open the menu to find the `Open in Spotify` link.
  - Add the new routes to the `mockFetch` calls in existing Dashboard tests where needed (`GET /playlists` → `[]`).

- [ ] **Step 2: Run them and confirm they fail.** Run: `cd frontend && npx vitest run`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement**
  - **Dashboard state:**
    - `playlists` (fetched once on mount; on failure → `[]`).
    - `addToId`, initialised from localStorage only if that ID is in `playlists` once loaded.
    - `added`, a `Set` of `` `${trackId}:${playlistId}` ``.
    - `needsReconnect`.
  - **Shared `add(track, playlistId)`:**
    - on success, add to the set;
    - on `ApiError` status 403, set `needsReconnect`;
    - on 401, call `onSessionExpired`;
    - otherwise show a short inline error on that row.
  - **Shared `createAndAdd(track, name)`:** `createPlaylist`, append the result to `playlists`, then `add`.
  - **`AddToPicker` new-playlist flow:** create the playlist and select it as `addToId`.
  - **Placement:** `AddToPicker` sits on the same line as the subtitle, right-aligned on wide screens and wrapping below on narrow ones.
  - **TrackRow:** remove the standalone Open link.
  - **Reconnect banner:** sits above the list, styled like the existing fallback notice, with a green "Reconnect" link to `getLoginUrl()`.

- [ ] **Step 4: Run both suites.** Run `cd frontend && npx vitest run` and `cd backend && .venv/bin/pytest -q`. Expected: all pass, output clean.

- [ ] **Step 5: Live check** (`docker compose up -d --build`, browser at http://127.0.0.1:5173)
  - Before the user re-logs in, an Add shows the reconnect banner.
  - After re-login:
    - the preview plays and pauses;
    - only one plays at a time;
    - Add puts the song in the chosen playlist (check in the Spotify app);
    - the ⋯ menu adds to another playlist;
    - "+ New playlist…" creates a private playlist containing the song.
  - Confirm a new playlist's `GET /playlists` `track_count` is right.
  - Update `docs/PROGRESS.md`. Hand the user the commit commands.
