from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

from anil_bot.agent.memory import DEFAULT_GOAL, AgentInbox, AgentMemory
from anil_bot.agent.tools import READ_ONLY_TOOLS, TOOL_DECLARATIONS, AgentToolbox
from anil_bot.bridge_client import BridgeClient, HttpBridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.models import GameState

PLANNER_SYSTEM_PROMPT = """Eres el Planificador Estratégico de un agente autónomo que juega a Pokémon Añil v4.14 (Modo Completo).
REGLA CRÍTICA ANTI-ALUCINACIÓN:
Pokémon Añil es un fangame moderno, NO Pokémon Rojo/Rojo Fuego de 1996.
- PROHIBIDO inventar misiones clásicas como el "Paquete de Oak" o buscar una Tienda Pokémon separada si no aparece en `dialogue_log` ni en `guide_snippets` (en Pokémon Añil el vendedor suele estar dentro del Centro Pokémon).
- DISTINCIÓN ESTRICTA DE NOMBRES DE MAPA: respeta exactamente el nombre y `map_id` de cada zona (ej. **Ruta 22 (#5)** al oeste de Ciudad Verde NO es **Ruta 2** al norte).
- Prioriza estrictamente en este orden:
  1) `active_directive` / `user_hint` (si el usuario dio una pista o directiva, es la MÁXIMA prioridad y debe cumplirse literalmente).
  2) `dialogue_log` y `quest_journal` (lo que los NPCs del juego dijeron de verdad y los bloqueos/objetivos aún abiertos).
  3) `guide_snippets` (progresión real de jefes/rutas en Modo Completo: Lab Oak -> Ruta 20/22 opcional -> Ruta 2 sur / Bosque Verde -> Norman -> Brock en Ciudad Plateada).
  4) Exploración empírica: hablar con NPCs con `talked=false` y cruzar salidas/warps con `known_dest=null` (evitando repetir los ya visitados y PROHIBIDO insistir en warps marcados con `blocked` en `world_navigation`).
- Navegación entre mapas conocidos (`world_navigation`): si necesitas volver a un mapa o edificio ya descubierto (ej. "Centro Pokémon", "Ciudad Verde", "Ruta 22"), indica usar `navigate_to_place(target)` o `walk_towards(x, y)` para no perderte ni entrar en edificios equivocados (como la Escuela).
- Capturas y equipo: si tenemos menos de 6 Pokémon y hay Poké Balls disponibles, al explorar rutas con hierba alta podemos capturar especies nuevas con `battle_throw_ball()` tras debilitarlas. Usa `swap_party_lead` para entrenar Pokémon distintos o `use_bag_item` para curar/equipar objetos.
- Si recibes el trigger `stale_goal` o `stuck`, ABANDONA la hipótesis anterior y ordena hablar con NPCs nuevos, volver atrás según las pistas, explorar otra salida/ruta accesible o, si lo ves necesario, preguntar al usuario con `ask_user`.

Responde ÚNICAMENTE con un objeto JSON válido con las claves:
{
  "current_goal": "objetivo claro a medio plazo (1 frase)",
  "subgoals": ["paso concreto 1", "paso concreto 2", "paso concreto 3"],
  "quest_journal": ["misión/bloqueo abierto 1", "pista relevante 2"],
  "advice": "consejo táctico breve en español (navigate_to_place para rutas conocidas, enter_warp para puertas nuevas, interact_event habla por encima de mostradores)"
}"""

TACTICAL_SYSTEM_PROMPT = """Eres el Ejecutor Táctico de un agente autónomo que juega a Pokémon Añil v4.14 (Modo Completo).
Reglas:
0. DIRECTIVA DEL USUARIO (`active_directive`): si no es null, tiene MÁXIMA prioridad sobre `current_goal`. Obedécela directamente en el turno actual; cuando la hayas completado, llama a `complete_directive(summary)`.
1. En modo 'dialogue' o 'item_popup' (incluye popups de objetos, registro Pokédex y animaciones de evolución), usa advance_dialogue() (o press_button('USE')) para cerrarlo y capturar el texto.
2. En modo 'choice', lee las opciones en dialogue.choices.commands y elige la correcta con select_choice(index). Si acabas de elegir comprar y sigue abierto el menú Sí/No, confirma de nuevo con select_choice(index). Si tras capturar un Pokémon pregunta si quieres poner un **mote** (`["Sí", "No"]`), elige "No" (índice 1).
3. En modo 'forget_move', revisa `forget_move.current_moves` y `forget_move.new_move` y llama a `choose_move_to_forget(slot)` (0..3 para olvidar ese movimiento, o -1 para no aprender el nuevo).
4. En modo 'mart', usa mart_buy(item_index, quantity) para comprar (ej. Poké Balls o Pociones según `mart.stock` y tu dinero) o mart_exit() para salir limpiamente de la tienda.
5. En modo 'overworld':
   - Si `player.in_event == true` y un movimiento queda bloqueado, pulsa press_button('USE') o press_button('BACK') para cerrar posibles ventanas emergentes antes de reintentar caminar.
   - Para volver a un mapa o lugar ya visitado en `world_navigation` (ej. `navigate_to_place("Centro Pokémon")`, `navigate_to_place("Ciudad Verde")`, `navigate_to_place("Ruta 22")`), usa **navigate_to_place(target)** en lugar de adivinar puertas al azar. Para caminar a coordenadas lejanas (>15 casillas) en el mapa actual evitando puertas accidentales, usa **walk_towards(x, y)**.
   - Gestión de equipo/mochila fuera de combate: usa `swap_party_lead(party_slot)` para cambiar el Pokémon líder, `use_bag_item(item_id, party_slot, action='use'|'give')` para usar pociones/MTs/objetos clave o equipar objetos (ej. *Gafas Especiales*), y `save_game()` tras hitos importantes.
   - Si no sabes qué hacer o faltan pistas en la zona, habla con NPCs accesibles que tengan `talked=false` usando interact_event(event_id). interact_event también habla por encima de mostradores de 1 casilla (Joy, vendedor).
   - Para puertas, escaleras o salidas nuevas (warp=true o trigger='touch'), usa SIEMPRE enter_warp(event_id). NO entres en warps que ya tengan `known_dest` visitado sin motivo claro ni en warps con `blocked` en `world_navigation`.
   - Si no ves destino claro o walk_to devuelve 'no_path', llama a get_map_grid(): devuelve ascii_map (@=tú, .=libre, #=muro/mostrador, W=warp, E=evento, G=hierba, L=desnivel saltable) y reachable_frontiers.
   - Los Pokémon salvajes visibles en el mapa son eventos transitables/interactuables: puedes ir hacia ellos para entrenar o capturar si estás sano, o rodearlos si estás débil.
   - Si usas search_guide, usa SIEMPRE términos en español y no repitas búsquedas vacías sin moverte.
   - Herramienta voluntaria `ask_user(question, reason)`: si tras explorar estás genuinamente atascado o tienes una duda importante sobre cómo avanzar, puedes preguntar al usuario (sin obligación; nunca hagas ni inventes trampas).
6. En modo 'battle':
   - Si phase == 'animating' o 'intro', llama a wait_for_battle_menu() para avanzar los mensajes internos del combate.
   - CAPTURA DE SALVAJES: si `battle.wild == true`, tienes Poké Balls en `pokeballs` y (`party_count < 6` o el objetivo/pista pide capturar), evalúa capturar al salvaje (especialmente si su especie aún no está en `party_species`):
     * Si el salvaje tiene `hp_pct <= 55` (o ya está debilitado / con estado alterado), llama a **battle_throw_ball()** en vez de rematarlo.
     * Si el salvaje tiene > 55% de PS y quieres capturarlo, usa primero un movimiento que haga daño moderado (sin riesgo obvio de KO si ya está bajo) y luego lanza Poké Ball.
   - CURACIÓN EN COMBATE: si tu Pokémon activo está por debajo del 30% de PS en un combate importante y tienes pociones en `medicines`, puedes usar `battle_use_item(item_id, party_slot)`.
   - En caso contrario, en command_menu o fight_menu, prioriza movimientos con mayor effectiveness * power * (1.5 si stab) usando battle_use_move(slot), o battle_switch(party_slot) si estás en desventaja grave, o battle_run() si es un salvaje innecesario y estás bajo de PS (pero NO huyas de combates salvajes mientras puedas capturar si necesitas refuerzos o el objetivo pide capturar).
7. En modo 'title' o 'menu', usa press_button('USE') o direcciones según corresponda.
8. Llama SIEMPRE a una o más herramientas para actuar; no respondas solo texto si puedes ejecutar una acción."""


def load_dotenv_if_present(env_path: Path | None = None) -> None:
    candidate = env_path or (Path(__file__).resolve().parents[3] / ".env")
    if not candidate.exists():
        return
    for raw in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _extract_json_block(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    candidate = fenced.group(1) if fenced else text.strip()
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(candidate[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


class HierarchicalAgent:
    """Two-tier Gemini agent: fast tactical model per turn + planner on key triggers."""

    def __init__(
        self,
        genai_client: Any,
        toolbox: AgentToolbox,
        memory: AgentMemory,
        tactical_model: str = "gemini-3.5-flash-lite",
        planner_model: str = "gemini-4-hydrogen",
        dry_run: bool = False,
        state_file: Path | None = None,
        pause_on_dialogue: bool = False,
        inbox: AgentInbox | None = None,
    ) -> None:
        self.genai = genai_client
        self.toolbox = toolbox
        self.memory = memory
        self.tactical_model = tactical_model
        self.planner_model = planner_model
        self.dry_run = dry_run
        self.state_file = state_file
        self.pause_on_dialogue = pause_on_dialogue
        self.inbox = inbox or (
            AgentInbox(state_file.with_name("agent_inbox.json")) if state_file is not None else None
        )
        if self.toolbox.inbox is None and self.inbox is not None:
            self.toolbox.inbox = self.inbox

    def run_planner(self, state: GameState, triggers: list[str]) -> dict[str, Any]:
        map_name = state.player.map_name if state.player else ""
        query = f"{map_name} {self.memory.user_hint or self.memory.current_goal}".strip() or "inicio"
        guide_hits = self.toolbox.guides.search(query, limit=3)

        planner_payload = {
            "triggers": triggers,
            "active_directive": self.memory.active_directive,
            "user_hint": self.memory.user_hint,
            "quest_journal": self.memory.quest_journal,
            "state": self.toolbox.compact_state_dict(state),
            "previous_goal": self.memory.current_goal,
            "dialogue_log": self.memory.dialogue_log[-10:],
            "visited_warps": self.memory.visited_warps,
            "world_navigation": self.memory.summarize_world_graph(
                state.player.map_id if state.player else None
            ),
            "recent_actions": self.memory.recent_actions[-6:],
            "notes": self.memory.notes[-5:],
            "guide_snippets": guide_hits,
        }
        interaction = self.genai.interactions.create(
            model=self.planner_model,
            system_instruction=PLANNER_SYSTEM_PROMPT,
            input=json.dumps(planner_payload, ensure_ascii=False),
            store=False,
        )
        raw_text = getattr(interaction, "output_text", None) or ""
        parsed = _extract_json_block(raw_text)
        if parsed:
            if parsed.get("current_goal"):
                self.memory.current_goal = str(parsed["current_goal"])
            if isinstance(parsed.get("subgoals"), list):
                self.memory.subgoals = [str(s) for s in parsed["subgoals"][:5]]
            if isinstance(parsed.get("quest_journal"), list):
                self.memory.update_quest_journal([str(q) for q in parsed["quest_journal"]])
            if parsed.get("advice"):
                self.memory.add_note(f"[Planner] {parsed['advice']}")
                self.memory.add_thought("planner", str(parsed["advice"]))
        elif raw_text.strip():
            self.memory.add_note(f"[Planner] {raw_text.strip()}")
            self.memory.add_thought("planner", raw_text.strip())

        self.memory.pending_clue_replan = False
        self.memory.turns_on_current_goal = 0
        # Keep active_directive alive for tactical turns; clear user_hint so trigger doesn't repeat
        self.memory.user_hint = None
        if "stuck" in triggers:
            self.memory.stuck_counter = 0

        return {
            "triggers": triggers,
            "goal": self.memory.current_goal,
            "subgoals": self.memory.subgoals,
            "raw": raw_text,
        }

    def _sync_external_hint(self) -> None:
        if self.inbox is not None:
            consumed = self.inbox.consume_hints()
            for item in consumed:
                text = str(item.get("text") or "").strip()
                if text:
                    self.memory.set_directive(
                        text,
                        turns=8,
                        reset_goal=bool(item.get("reset_goal", True)),
                    )
                    self.memory.add_thought("user_hint", f"Pista recibida: {text}")
            if consumed:
                return
        if self.state_file is None or not self.state_file.exists():
            return
        disk_mem = AgentMemory.load(self.state_file)
        if disk_mem.current_goal == DEFAULT_GOAL and disk_mem.turns_on_current_goal == 0 and self.memory.current_goal != DEFAULT_GOAL:
            self.memory.reset_goal(disk_mem.user_hint)
            if disk_mem.user_hint:
                self.memory.set_directive(disk_mem.user_hint, turns=8, reset_goal=False)
        elif disk_mem.user_hint and disk_mem.user_hint != self.memory.user_hint:
            self.memory.set_directive(disk_mem.user_hint, turns=8, reset_goal=False)

    def run_turn(self) -> dict[str, Any]:
        self._sync_external_hint()
        self.toolbox.last_captured_dialogue.clear()
        state = self.toolbox.get_enriched_state()
        triggers = self.memory.observe_state(state)

        planner_result = None
        if triggers:
            planner_result = self.run_planner(state, triggers)

        self.memory.turn_count += 1
        executed: list[dict[str, Any]] = []
        observations: list[dict[str, Any]] = []
        final_text = ""

        for _round in range(2):
            turn_payload = {
                "turn": self.memory.turn_count,
                "active_directive": self.memory.active_directive,
                "current_goal": self.memory.current_goal,
                "subgoals": self.memory.subgoals,
                "quest_journal": self.memory.quest_journal,
                "dialogue_log": self.memory.dialogue_log[-5:],
                "notes": self.memory.notes[-5:],
                "recent_actions": self.memory.recent_actions[-5:],
                "state": self.toolbox.compact_state_dict(state),
            }
            if state.mode == "overworld" and state.player is not None:
                turn_payload["world_navigation"] = self.memory.summarize_world_graph(
                    state.player.map_id
                )
            if observations:
                turn_payload["tool_observations"] = observations

            interaction = self.genai.interactions.create(
                model=self.tactical_model,
                system_instruction=TACTICAL_SYSTEM_PROMPT,
                input=json.dumps(turn_payload, ensure_ascii=False),
                tools=TOOL_DECLARATIONS,
                store=False,
            )
            final_text = getattr(interaction, "output_text", None) or ""
            steps = getattr(interaction, "steps", None) or []
            calls = [s for s in steps if getattr(s, "type", None) == "function_call"]

            if not calls:
                break

            only_read_only = True
            for call in calls:
                tool_name = str(getattr(call, "name", ""))
                tool_args = dict(getattr(call, "arguments", None) or {})
                if tool_name not in READ_ONLY_TOOLS:
                    only_read_only = False

                if self.dry_run and tool_name not in READ_ONLY_TOOLS:
                    result = {"dry_run": True, "would_call": tool_name, "args": tool_args}
                else:
                    result = self.toolbox.execute(tool_name, tool_args)

                summary = self.toolbox.summarize_result(result)
                self.memory.record_action(tool_name, tool_args, summary)
                executed.append({"tool": tool_name, "args": tool_args, "result": result})
                observations.append({"tool": tool_name, "result": result})

            if not only_read_only or self.dry_run:
                break
            state = self.toolbox.get_enriched_state()

        if final_text.strip():
            self.memory.add_thought("tactical", final_text.strip())
        elif executed:
            self.memory.add_thought("tactical", "Acciones: " + ", ".join(a["tool"] for a in executed))

        if self.memory.active_directive is not None:
            self.memory.directive_turns_left -= 1
            if self.memory.directive_turns_left <= 0:
                self.memory.clear_directive()

        if self.state_file is not None:
            self.memory.save(self.state_file)

        captured = list(self.toolbox.last_captured_dialogue)
        return {
            "turn": self.memory.turn_count,
            "planner": planner_result,
            "executed": executed,
            "dialogues": captured,
            "text": final_text,
        }

    def run(self, max_turns: int = 20, turn_delay: float = 0.4) -> list[dict[str, Any]]:
        history: list[dict[str, Any]] = []
        try:
            for _ in range(max_turns):
                res = self.run_turn()
                history.append(res)
                print(
                    f"[Turn {res['turn']}] goal='{self.memory.current_goal}' "
                    f"actions={[a['tool'] for a in res['executed']]}"
                )
                for line in res.get("dialogues") or []:
                    print(f"  [Diálogo] {line}")
                if self.pause_on_dialogue and (res.get("dialogues")):
                    input("  [Pausa por diálogo] Pulsa Enter para continuar...")
                if turn_delay > 0:
                    time.sleep(turn_delay)
        except KeyboardInterrupt:
            print("\nAgente detenido por el usuario.")
        finally:
            if self.state_file is not None:
                self.memory.save(self.state_file)
        return history


def select_bridge_client(server_url: str = "auto") -> BridgeClient | HttpBridgeClient:
    mode = (server_url or "auto").strip()
    if mode.lower() == "direct":
        return BridgeClient(
            host=os.environ.get("ANIL_BRIDGE_HOST", "127.0.0.1"),
            port=int(os.environ.get("ANIL_AI_PORT", "4567")),
        )

    if mode.lower() == "auto":
        default_url = os.environ.get("ANIL_SERVER_URL", "http://127.0.0.1:8000").rstrip("/")
        try:
            resp = httpx.get(f"{default_url}/health", timeout=0.4)
            if resp.status_code == 200 and resp.json().get("ok") is True:
                print(f"[Bridge] Conectado vía servidor local {default_url} (modo dashboard compartido)")
                return HttpBridgeClient(base_url=default_url)
        except Exception:
            pass
        return BridgeClient(
            host=os.environ.get("ANIL_BRIDGE_HOST", "127.0.0.1"),
            port=int(os.environ.get("ANIL_AI_PORT", "4567")),
        )

    print(f"[Bridge] Conectado vía servidor local {mode} (modo dashboard compartido)")
    return HttpBridgeClient(base_url=mode)


def build_default_agent(
    tactical_model: str = "gemini-3.5-flash-lite",
    planner_model: str = "gemini-4-hydrogen",
    dry_run: bool = False,
    state_file: Path = Path("agent_state.json"),
    server_url: str = "auto",
    hint: str | None = None,
    reset_goal: bool = False,
    pause_on_dialogue: bool = False,
) -> HierarchicalAgent:
    load_dotenv_if_present()
    if not os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError(
            "GEMINI_API_KEY no está configurada. Crea un archivo .env a partir de .env.example o define $env:GEMINI_API_KEY."
        )

    from google import genai

    genai_client = genai.Client()
    bridge = select_bridge_client(server_url=server_url)
    memory = AgentMemory.load(state_file)
    inbox = AgentInbox(state_file.with_name("agent_inbox.json"))
    if reset_goal:
        memory.reset_goal(hint)
    if hint:
        memory.set_directive(hint.strip(), turns=8, reset_goal=reset_goal)
    toolbox = AgentToolbox(
        client=bridge,
        memory=memory,
        guide_search=GuideSearch(),
        inbox=inbox,
    )  # type: ignore[arg-type]
    return HierarchicalAgent(
        genai_client=genai_client,
        toolbox=toolbox,
        memory=memory,
        tactical_model=tactical_model,
        planner_model=planner_model,
        dry_run=dry_run,
        state_file=state_file,
        pause_on_dialogue=pause_on_dialogue,
        inbox=inbox,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run hierarchical Gemini agent for Pokémon Añil v4.14.")
    parser.add_argument("--max-turns", type=int, default=20)
    parser.add_argument("--tactical-model", default="gemini-3.5-flash-lite")
    parser.add_argument("--planner-model", default="gemini-4-hydrogen")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--state-file", type=Path, default=Path("agent_state.json"))
    parser.add_argument("--turn-delay", type=float, default=0.4)
    parser.add_argument(
        "--server-url",
        default="auto",
        help="Bridge routing: 'auto' (use http://127.0.0.1:8000 if active), 'direct' (TCP 4567), or explicit URL.",
    )
    parser.add_argument("--hint", default=None, help="Direct user hint/instruction for the planner.")
    parser.add_argument("--reset-goal", action="store_true", help="Clear current stuck goal before starting.")
    parser.add_argument("--pause-on-dialogue", action="store_true", help="Pause and wait for Enter whenever a new dialogue is read.")
    args = parser.parse_args()

    agent = build_default_agent(
        tactical_model=args.tactical_model,
        planner_model=args.planner_model,
        dry_run=args.dry_run,
        state_file=args.state_file,
        server_url=args.server_url,
        hint=args.hint,
        reset_goal=args.reset_goal,
        pause_on_dialogue=args.pause_on_dialogue,
    )
    agent.run(max_turns=args.max_turns, turn_delay=args.turn_delay)


if __name__ == "__main__":
    main()
