# Attune

A Spotify recommendation engine that builds a taste profile from your real listening history and suggests songs based on the vibe you're in — not just more of the artists you already listen to.

## Local setup

1. Create an app at https://developer.spotify.com/dashboard, add `http://127.0.0.1:8000/auth/callback` as a redirect URI (Spotify requires the loopback IP literal `127.0.0.1`, not `localhost`), and add your own Spotify account under the app's User Management tab.
2. Copy `.env.example` to `.env` and fill in your Spotify Client ID/Secret.
3. Run `docker compose up --build`.
4. Visit http://127.0.0.1:5173 (use `127.0.0.1`, not `localhost`, so the session cookie set during login matches the origin the frontend calls).

## Free hosting (Render + Neon)

One container (the root `Dockerfile`) serves both the API and the frontend. Spotify's Development Mode allows 5 users, and the app owner needs Premium.

1. Create a Postgres database at https://neon.com and copy its connection string (it starts with `postgresql://`).
2. At https://render.com choose New > Blueprint and pick this repository; `render.yaml` describes the service. Fill in:
   - `DATABASE_URL`: the Neon connection string
   - `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, `GEMINI_API_KEY`: as in your `.env`
   - `FRONTEND_URL`: the service's address, such as `https://attune.onrender.com`, without a slash at the end
   - `SPOTIFY_REDIRECT_URI`: the same address followed by `/auth/callback`
3. If Render gives the service a different address, correct the last two values.
4. In the Spotify dashboard, add that redirect URI and add each friend under User Management.

Render creates `SESSION_SECRET` itself. It signs logins and encrypts Spotify tokens, so changing it logs everyone out. The free service sleeps after 15 idle minutes and takes about a minute to wake.

## ML pipeline

The heavy ML dependencies (pandas, scikit-learn, etc.) live in `backend/requirements-ml.txt` and are not installed by default. From `backend/`, after activating the venv, install them with:

```
pip install -r requirements-ml.txt
```

This is required before running the ML-related tests or the clustering pipeline itself.

To regenerate the clustering artifacts (`app/ml/data/track_clusters.json` and `cluster_centroids.json`), run from `backend/`:

```
python -m scripts.build_clusters
```

Note that k-means cluster IDs are arbitrary and not stable across re-runs — regenerating the artifacts will renumber clusters, which matters once anything downstream persists a cluster ID.
