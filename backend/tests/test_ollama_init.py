import json

import httpx
import pytest

import ollama_init


def test_existing_model_is_not_downloaded():
    paths = []

    def handle(request):
        paths.append(request.url.path)
        return httpx.Response(200, json={})

    with httpx.Client(base_url="http://ollama:11434", transport=httpx.MockTransport(handle)) as client:
        ollama_init.prepare_model(client, "gemma3:4b-it-q4_K_M")
    assert paths == ["/api/tags", "/api/show"]


def test_only_configured_model_is_prepared():
    models = []

    def handle(request):
        if request.url.path == "/api/show":
            models.append(request.content)
        return httpx.Response(200, json={})

    with httpx.Client(base_url="http://ollama:11434", transport=httpx.MockTransport(handle)) as client:
        ollama_init.prepare_models(client, "gemma3:4b-it-q4_K_M")

    assert [json.loads(model) for model in models] == [{"model": "gemma3:4b-it-q4_K_M"}]


def test_missing_model_is_downloaded_and_verified():
    paths = []
    shows = 0

    def handle(request):
        nonlocal shows
        paths.append(request.url.path)
        if request.url.path == "/api/show":
            shows += 1
            return httpx.Response(404 if shows == 1 else 200, json={})
        if request.url.path == "/api/pull":
            assert b"gemma3:4b-it-q4_K_M" in request.content
            return httpx.Response(200, content=b'{"status":"downloading"}\n{"status":"success"}\n')
        return httpx.Response(200, json={})

    with httpx.Client(base_url="http://ollama:11434", transport=httpx.MockTransport(handle)) as client:
        ollama_init.prepare_model(client, "gemma3:4b-it-q4_K_M")
    assert paths == ["/api/tags", "/api/show", "/api/pull", "/api/show"]


@pytest.mark.parametrize("body", [
    b'{"error":"download failed"}\n',
    b'{"status":"downloading"}\n',
    b'invalid json\n',
])
def test_failed_or_interrupted_download_is_not_reported_as_success(body):
    def handle(request):
        if request.url.path == "/api/show":
            return httpx.Response(404)
        if request.url.path == "/api/pull":
            return httpx.Response(200, content=body)
        return httpx.Response(200, json={})

    with httpx.Client(base_url="http://ollama:11434", transport=httpx.MockTransport(handle)) as client:
        with pytest.raises((RuntimeError, ValueError)):
            ollama_init.prepare_model(client, "gemma3:4b-it-q4_K_M")


def test_retries_until_ollama_starts(monkeypatch):
    calls = 0
    monkeypatch.setattr(ollama_init.time, "sleep", lambda seconds: None)

    def handle(request):
        nonlocal calls
        if request.url.path == "/api/tags":
            calls += 1
            if calls == 1:
                raise httpx.ConnectError("not ready", request=request)
        return httpx.Response(200, json={})

    with httpx.Client(base_url="http://ollama:11434", transport=httpx.MockTransport(handle)) as client:
        ollama_init.prepare_model(client, "gemma3:4b-it-q4_K_M")
    assert calls == 2
