import logging

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)

# Separate models have separate capacity on the free tier, so one being overloaded rarely means all are.
MODEL_FALLBACK_CHAIN = ("gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")


class ArtistSuggestion(BaseModel):
    artist: str
    reason: str


class ArtistSuggestions(BaseModel):
    suggestions: list[ArtistSuggestion]


def suggest_artists(seed_tracks: list[dict], count: int = 5, vibe: str | None = None) -> list[ArtistSuggestion]:
    artist_names = sorted({artist["name"] for track in seed_tracks for artist in track.get("artists", [])})
    track_names = [track["name"] for track in seed_tracks]

    vibe_line = f"Right now they want music that fits: {vibe}.\n" if vibe else ""
    prompt = (
        f"A music listener's taste is represented by these tracks: {', '.join(track_names)}.\n"
        f"The artists in that taste are: {', '.join(artist_names)}.\n"
        f"{vibe_line}"
        f"Suggest {count} specific artists this listener would likely enjoy but is not already listening to.\n"
        f"Rules:\n"
        f"- Each suggestion must be one real artist's name, not a genre or a description.\n"
        f"- Never suggest any of the artists listed above.\n"
        f"- For each artist, give a reason under 12 words that connects it to an artist they already like"
        f"{' and to the requested vibe' if vibe else ''}."
    )

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(
            timeout=12_000,
            retry_options=types.HttpRetryOptions(attempts=2, http_status_codes=[429, 500, 503, 504]),
        ),
    )
    last_error = None
    for model in MODEL_FALLBACK_CHAIN:
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ArtistSuggestions,
                ),
            )
            return response.parsed.suggestions
        except (errors.APIError, httpx.HTTPError) as error:
            logger.warning("Gemini model %s failed (%s); trying the next model", model, error)
            last_error = error
    raise last_error
