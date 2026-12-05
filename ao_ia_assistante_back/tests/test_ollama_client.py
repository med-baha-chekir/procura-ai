# tests/test_ollama_client.py
#
# Tests unitaires du client Ollama. On injecte un httpx.MockTransport dans le client interne
# pour piloter les réponses HTTP sans réseau ni serveur Ollama réel.

import json

import httpx
import pytest

from providers.llm.ollama_client import OllamaClient, OllamaUnavailableError

pytestmark = pytest.mark.asyncio


def _client_with(handler, model: str = "mistral", **kwargs) -> OllamaClient:
    client = OllamaClient("http://ollama:11434", model, **kwargs)
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def _capturing_json_handler(store: dict):
    """Handler qui mémorise le payload JSON envoyé et répond un JSON minimal valide."""
    def handler(request: httpx.Request) -> httpx.Response:
        store["payload"] = json.loads(request.content)
        return httpx.Response(200, json={"response": "{}"})
    return handler


# ── ensure_available ─────────────────────────────────────────────────────────

async def test_ensure_available_ok_when_model_present():
    def handler(_request):
        return httpx.Response(200, json={"models": [{"name": "mistral:latest"}]})

    await _client_with(handler).ensure_available()  # ne doit pas lever


async def test_ensure_available_raises_when_model_absent():
    def handler(_request):
        return httpx.Response(200, json={"models": [{"name": "llama3:latest"}]})

    with pytest.raises(OllamaUnavailableError):
        await _client_with(handler).ensure_available()


async def test_ensure_available_raises_when_server_unreachable():
    def handler(_request):
        raise httpx.ConnectError("connexion refusée")

    with pytest.raises(OllamaUnavailableError):
        await _client_with(handler).ensure_available()


# ── generate_json ────────────────────────────────────────────────────────────

async def test_generate_json_parses_model_response():
    def handler(_request):
        return httpx.Response(200, json={"response": '{"action": "search", "tender_id": null}'})

    result = await _client_with(handler).generate_json("prompt")
    assert result == {"action": "search", "tender_id": None}


async def test_generate_json_returns_empty_dict_on_invalid_json():
    def handler(_request):
        return httpx.Response(200, json={"response": "ceci n'est pas du json"})

    assert await _client_with(handler).generate_json("prompt") == {}


async def test_generate_json_raises_on_http_error():
    def handler(_request):
        return httpx.Response(500)

    with pytest.raises(OllamaUnavailableError):
        await _client_with(handler).generate_json("prompt")


# ── options d'échantillonnage : décision reproductible ───────────────────────

async def test_generate_json_sends_temperature_zero_and_seed_by_default():
    # Défauts : décision déterministe (temperature 0, seed fixée) explicitement dans le payload.
    store: dict = {}
    await _client_with(_capturing_json_handler(store)).generate_json("prompt")

    options = store["payload"]["options"]
    assert options["temperature"] == 0.0
    assert options["seed"] == 0


async def test_generate_json_respects_configured_decision_params():
    # Les valeurs sont configurables via le provider (pas hardcodées dans les services).
    store: dict = {}
    client = _client_with(
        _capturing_json_handler(store), decision_temperature=0.05, decision_seed=42
    )
    await client.generate_json("prompt")

    options = store["payload"]["options"]
    assert options["temperature"] == 0.05
    assert options["seed"] == 42


async def test_generate_json_omits_seed_when_none():
    # seed=None -> on n'envoie PAS options.seed (comportement serveur par défaut).
    store: dict = {}
    await _client_with(_capturing_json_handler(store), decision_seed=None).generate_json("p")

    assert "seed" not in store["payload"]["options"]


async def test_generate_json_is_reproducible_same_payload_across_calls():
    # Régression : deux appels identiques doivent envoyer EXACTEMENT le même payload (mêmes
    # options d'échantillonnage), garantie que le client n'introduit aucun aléa par appel.
    payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"response": "{}"})

    client = _client_with(handler)
    await client.generate_json("même prompt")
    await client.generate_json("même prompt")

    assert payloads[0] == payloads[1]
    assert payloads[0]["options"] == {"temperature": 0.0, "seed": 0}


async def test_stream_generate_sends_answer_temperature_without_seed():
    store: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        store["payload"] = json.loads(request.content)
        return httpx.Response(200, text='{"response": "ok", "done": true}\n')

    client = _client_with(handler, answer_temperature=0.2)
    _ = [token async for token in client.stream_generate("prompt")]

    options = store["payload"]["options"]
    assert options["temperature"] == 0.2
    # Pas de seed pour la rédaction : une légère variabilité de formulation est acceptable.
    assert "seed" not in options


# ── stream_generate ──────────────────────────────────────────────────────────

async def test_stream_generate_yields_tokens_until_done():
    def handler(_request):
        body = (
            '{"response": "Bon", "done": false}\n'
            '{"response": "jour", "done": false}\n'
            '{"response": "", "done": true}\n'
        )
        return httpx.Response(200, text=body)

    tokens = [token async for token in _client_with(handler).stream_generate("prompt")]
    assert "".join(tokens) == "Bonjour"
