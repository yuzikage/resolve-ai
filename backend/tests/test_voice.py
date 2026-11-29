import asyncio

import httpx
import pytest

from backend import config, voice


def test_voice_caches_audio_and_hides_unverified_languages(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VOICE_CACHE", tmp_path)
    monkeypatch.setattr(config, "REPLAY", False)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice")
    monkeypatch.setenv("ELEVENLABS_LANGUAGES", "hi")
    calls = []

    async def speak(self, url, **options):
        calls.append((url, options["json"]["language_code"]))
        return httpx.Response(200, request=httpx.Request("POST", url), content=b"mock mp3",
                              headers={"Content-Type": "audio/mpeg"})

    monkeypatch.setattr(httpx.AsyncClient, "post", speak)

    async def scenario():
        assert (await voice.speech("जाँच", "hi")).read_bytes() == b"mock mp3"
        monkeypatch.setattr(config, "REPLAY", True)
        assert (await voice.speech("जाँच", "hi")).read_bytes() == b"mock mp3"
        with pytest.raises(LookupError):
            await voice.speech("તપાસ", "gu")

    asyncio.run(scenario())
    assert len(calls) == 1


def test_missing_provider_voice_gives_configuration_instructions(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VOICE_CACHE", tmp_path)
    monkeypatch.setattr(config, "REPLAY", False)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "missing")

    async def missing(self, url, **options):
        return httpx.Response(404)

    monkeypatch.setattr(httpx.AsyncClient, "post", missing)
    with pytest.raises(LookupError, match="Copy its ID from My Voices"):
        asyncio.run(voice.speech("Checking", "en", prime=True))
