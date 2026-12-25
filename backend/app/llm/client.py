import logging

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)

# Separate models have separate capacity on the free tier, so one being overloaded rarely means all are.
MODEL_FALLBACK_CHAIN = ("gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")


class VibeReading(BaseModel):
    """A described vibe turned into artists to start from and a target sound (Spotify-style 0-1 scales)."""

    artists: list[str]
    energy: float
    valence: float
    danceability: float
    acousticness: float
    tempo: float
    wanted_artists: list[str] = []  # asked for by name ("lowkey Drake"), not just as a comparison ("like Drake")
    deep_cuts: bool = False


def read_vibe(description: str) -> VibeReading:
    prompt = (
        f'A listener wants music for this vibe: "{description}".\n'
        "1. Name up to 8 real artists whose music fits this vibe well. Only real artist names, never genres.\n"
        "2. Describe the target sound on these scales: energy, valence (happiness), danceability and "
        "acousticness from 0 to 1, and tempo in beats per minute.\n"
        '3. wanted_artists: artists the listener names because they want songs BY them ("lowkey Drake songs" -> Drake). '
        'Leave it empty if they name none, or only want music similar to them ("something like Drake").\n'
        "4. deep_cuts: true if they ask for lesser-known, underrated or lowkey songs rather than hits."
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
                config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=VibeReading),
            )
            if response.parsed is None:
                raise ValueError("the model's answer didn't match the expected format")
            return response.parsed
        except (errors.APIError, httpx.HTTPError, ValueError) as error:
            logger.warning("Gemini model %s failed (%s); trying the next model", model, error)
            last_error = error
    raise last_error
