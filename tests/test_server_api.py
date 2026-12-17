from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from anil_bot.agent.memory import AgentMemory
from anil_bot.bridge_client import BridgeClient, HttpBridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.server import create_app
from anil_bot.skills.basic import BasicSkills
from tests.test_battle_skills import FakeBattleServer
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

        # Default press without specifying button uses USE
        r_press_default = http.post("/skills/press", json={})
        assert r_press_default.status_code == 200
        assert r_press_default.json()["data"]["button"] == "USE"

        # Invalid button literal returns HTTP 422 instead of 503
        r_press_invalid = http.post("/skills/press", json={"button": "string", "frames": 4})
        assert r_press_invalid.status_code == 422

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


def test_server_battle_endpoints() -> None:
    srv = FakeBattleServer(wild=True)
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    app = create_app(client=bridge, guide_search=GuideSearch(pages=[]), poll_interval=0.005)
    http = TestClient(app)
    try:
        r_status = http.get("/battle/status")
        assert r_status.status_code == 200
        data = r_status.json()
        assert data["success"] is True
        assert data["data"]["battle"]["player_active"][0]["moves"][2]["effectiveness"] == 4.0

        r_move = http.post("/skills/battle/use-move", json={"slot": 2})
        assert r_move.status_code == 200
        assert r_move.json()["success"] is True
        assert srv.last_used_move == 2
    finally:
        bridge.close()
        srv.stop()


def test_dashboard_html_and_snapshot(tmp_path: Path) -> None:
    srv = FakeAnilGameServer()
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    state_path = tmp_path / "agent_state.json"
    mem = AgentMemory(
        current_goal="Curar a gato con Joy",
        subgoals=["Hablar con Joy", "Salir a Ciudad Verde"],
        turn_count=12,
        stuck_counter=1,
    )
    mem.save(state_path)

    app = create_app(
        client=bridge,
        guide_search=GuideSearch(pages=[]),
        poll_interval=0.005,
        state_file=state_path,
    )
    http = TestClient(app)
    try:
        r_html = http.get("/")
        assert r_html.status_code == 200
        assert '<meta name="color-scheme" content="light dark">' in r_html.text
        assert "/dashboard/snapshot" in r_html.text

        r_snap = http.get("/dashboard/snapshot", params={"radius": 10})
        assert r_snap.status_code == 200
        snap = r_snap.json()
        assert snap["ok"] is True
        assert "@" in snap["ascii_map"]
        assert "north" in snap["frontiers"]
        assert snap["agent"]["current_goal"] == "Curar a gato con Joy"
        assert snap["agent"]["turn_count"] == 12

        r_hint = http.post("/agent/hint", json={"hint": "Ve hacia el Bosque Verde", "reset_goal": True})
        assert r_hint.status_code == 200
        assert r_hint.json()["ok"] is True
        assert r_hint.json()["user_hint"] == "Ve hacia el Bosque Verde"

        r_snap2 = http.get("/dashboard/snapshot", params={"radius": 10})
        assert r_snap2.json()["agent"]["user_hint"] == "Ve hacia el Bosque Verde"
    finally:
        bridge.close()
        srv.stop()


def test_http_bridge_client_via_server() -> None:
    srv = FakeAnilGameServer()
    srv.start()
    tcp_bridge = BridgeClient(port=srv.port, timeout=2.0)
    app = create_app(client=tcp_bridge, guide_search=GuideSearch(pages=[]), poll_interval=0.005)
    http = TestClient(app)
    hub_client = HttpBridgeClient(http_client=http)
    skills = BasicSkills(hub_client, poll_interval=0.005)  # type: ignore[arg-type]
    try:
        pong = hub_client.ping()
        assert pong["pong"] is True
        st = hub_client.get_state()
        assert st.player is not None
        assert st.player.map_name == "Pueblo Paleta"
        grid = hub_client.get_map_grid(radius=6)
        assert grid.grid_w == 6
        assert hub_client.release_all()["released"] is True

        walk = skills.walk_to(2, 2, max_steps=10)
        assert walk.success is True
        assert walk.state is not None
        assert (walk.state.player.x, walk.state.player.y) == (2, 2)
    finally:
        hub_client.close()
        tcp_bridge.close()
        srv.stop()
