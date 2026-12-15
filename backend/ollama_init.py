import json
import os
import time

import httpx


def prepare_model(client: httpx.Client, model: str) -> None:
    if not model or len(model) > 100:
        raise ValueError("OLLAMA_MODEL ist nicht korrekt konfiguriert.")

    for attempt in range(60):
        try:
            response = client.get("/api/tags")
            response.raise_for_status()
            break
        except httpx.TransportError:
            if attempt == 59:
                raise
            time.sleep(2)

    response = client.post("/api/show", json={"model": model})
    if response.status_code == 200:
        print(f"Ollama-Modell {model} ist bereits vorhanden.", flush=True)
        return
    if response.status_code != 404:
        response.raise_for_status()

    print(f"Ollama-Modell {model} wird heruntergeladen.", flush=True)
    completed = False
    with client.stream("POST", "/api/pull", json={"model": model, "stream": True}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("Ungültige Ollama-Downloadantwort.")
            if event.get("error"):
                raise RuntimeError(f"Ollama-Modell konnte nicht heruntergeladen werden: {event['error']}")
            if event.get("status") == "success":
                completed = True
    if not completed:
        raise RuntimeError("Ollama-Modell-Download wurde unterbrochen.")
    client.post("/api/show", json={"model": model}).raise_for_status()
    print(f"Ollama-Modell {model} ist bereit.", flush=True)


def prepare_models(client: httpx.Client, model: str) -> None:
    prepare_model(client, model)
    prepare_model(client, "moondream")


if __name__ == "__main__":
    model = os.environ.get("OLLAMA_MODEL", "gemma3:4b").strip()
    timeout = httpx.Timeout(connect=5.0, read=300.0, write=30.0, pool=5.0)
    with httpx.Client(base_url="http://ollama:11434", timeout=timeout, trust_env=False) as client:
        prepare_models(client, model)
