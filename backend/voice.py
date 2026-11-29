import asyncio
import hashlib
import json
import os
import tempfile
from urllib.parse import quote

import httpx

from . import config, db


def enabled_languages():
    verified = set(os.getenv("ELEVENLABS_LANGUAGES", "").split(","))
    return sorted(verified & {"en", "hi", "gu"})


async def speech(text, lang, *, prime=False):
    key = os.getenv("ELEVENLABS_API_KEY")
    voice_id = os.getenv("ELEVENLABS_VOICE_ID")
    identifier = json.dumps([text, lang, voice_id, config.VOICE_MODEL], ensure_ascii=False)
    path = config.VOICE_CACHE / (hashlib.sha256(identifier.encode("utf-8")).hexdigest() + ".mp3")
    if not prime and lang not in enabled_languages():
        raise LookupError("Voice is unavailable for this language")
    if path.is_file():
        return path
    if config.REPLAY:
        raise LookupError("This update has no saved audio. Generate its audio with replay off.")
    if not key or not voice_id:
        raise LookupError("Set the ElevenLabs key and voice ID in .env, then restart the backend.")
    async with httpx.AsyncClient(timeout=config.VOICE_TIMEOUT_SECONDS) as client:
        response = await client.post(
            "https://api.elevenlabs.io/v1/text-to-speech/" + quote(voice_id, safe=""),
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": key, "Accept": "audio/mpeg"},
            json={"text": text, "model_id": config.VOICE_MODEL, "language_code": lang},
        )
        if response.status_code == 404:
            raise LookupError("ElevenLabs could not find this voice. Copy its ID from My Voices in the workspace that issued your API key, then restart the backend.")
        response.raise_for_status()
    if not response.content or not response.headers.get("content-type", "").startswith("audio/"):
        raise ValueError("Speech provider did not return audio")

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        output.write(response.content)
    os.replace(output.name, path)
    return path


async def prime_notifications():
    db.initialize()
    with db.connect() as conn:
        notes = conn.execute("SELECT DISTINCT text, language FROM notifications").fetchall()
    if not notes:
        print("Run the scripted scenarios first to generate notifications.")
        return
    for note in notes:
        try:
            path = await speech(note["text"], note["language"], prime=True)
            print(f'{note["language"]}: {path.name}')
        except LookupError as error:
            print(f'{note["language"]}: {error}')
        except (httpx.HTTPError, ValueError) as error:
            print(f'{note["language"]}: audio unavailable ({type(error).__name__})')


if __name__ == "__main__":
    asyncio.run(prime_notifications())
