from __future__ import annotations

from fastapi.testclient import TestClient

from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.server import create_app
from tests.test_bridge_and_skills import FakeAnilGameServer


def test_server_endpoints_and_guide_search() -> None:
    srv = FakeAnilGameServer()
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    guides = GuideSearch(
        pages=[
            {
                "source": "modo_completo",
                "page": 1,
                "text": "Inicio en Pueblo Paleta. El Profesor Oak te entrega la Pokédex y tu primer Pokémon.",
            },
            {
                "source": "modo_completo",
                "page": 5,
                "text": "En Ciudad Plateada el gimnasio de Brock usa Pokémon tipo Roca con nivel máximo 15.",
            },
        ]
    )
    app = create_app(client=bridge, guide_search=guides, poll_interval=0.005)
    http = TestClient(app)

    try:
        r_health = http.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["ok"] is True
        assert r_health.json()["guide_pages"] == 2

        r_state = http.get("/state")
        assert r_state.status_code == 200
        assert r_state.json()["player"]["map_name"] == "Pueblo Paleta"

        r_walk = http.post("/skills/walk-to", json={"x": 2, "y": 2})
        assert r_walk.status_code == 200
        walk_data = r_walk.json()
        assert walk_data["success"] is True
        assert walk_data["state"]["player"]["x"] == 2
        assert walk_data["state"]["player"]["y"] == 2

        r_guide = http.get("/guide/search", params={"q": "Ciudad Plateada Brock"})
        assert r_guide.status_code == 200
        hits = r_guide.json()["results"]
        assert len(hits) >= 1
        assert hits[0]["page"] == 5
        assert "Brock" in hits[0]["snippet"]
    finally:
        bridge.close()
        srv.stop()
