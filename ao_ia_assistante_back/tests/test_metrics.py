# tests/test_metrics.py
#
# Endpoint Prometheus /metrics : accessible sans JWT (lu par Prometheus), et les requêtes
# vers l'API y sont comptées par route, méthode et classe de statut.

import pytest

pytestmark = pytest.mark.asyncio


async def test_metrics_is_public_and_counts_api_requests(anon_client):
    # Requête refusée (pas de jeton) : elle doit quand même apparaître dans les métriques.
    await anon_client.get("/api/tenders/")

    response = await anon_client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    body = response.text
    assert "http_requests_total" in body
    assert 'handler="/api/tenders/"' in body
    assert 'status="4xx"' in body


async def test_metrics_endpoint_excluded_from_its_own_counters(anon_client):
    await anon_client.get("/metrics")
    response = await anon_client.get("/metrics")

    assert 'handler="/metrics"' not in response.text
