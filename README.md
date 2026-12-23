# Pokémon Añil AI Bot (`anil-ai-bot`) — `v0.5.0`

Arquitectura tipo **Mineflayer + Servidor Local / MCP + Agente Jerárquico Gemini** para jugar **Pokémon Añil v4.14** (Pokémon Essentials v21.1 + Deluxe Battle Kit sobre `mkxp-z`) sin OCR ni captura de píxeles.

---

## 1. Arranque rápido (volver a jugar en 3 pasos)

### Paso 1: Abrir el juego
Abre **`e:\PokemonAñil IA\Pokemon Anil v4.14\Game.exe` normal** (sin `debug`, para mantener activos los *Level Caps*) y carga tu partida.

### Paso 2: Terminal 1 — Servidor local + Dashboard
```powershell
cd "E:\PokemonAñil IA\anil-ai-bot"
$env:PYTHONPATH = "src"
python -m anil_bot.server
```
Abre **[http://127.0.0.1:8000/](http://127.0.0.1:8000/)** en el navegador para ver el **Dashboard Live Radar** (mapa ASCII coloreado, eventos, `Mapa Conocido / Rutas`, equipo, combate, tienda, historial de diálogos y envío de pistas en directo).

### Paso 3: Terminal 2 — Agente en vivo
```powershell
cd "E:\PokemonAñil IA\anil-ai-bot"
$env:PYTHONPATH = "src"
python -m anil_bot.agent.loop --max-turns 40
```

> **⚠️ Importante:** NO añadas `--dry-run` si quieres jugar en vivo. El flag `--dry-run` activa el modo simulación: el agente decide y registra `{"dry_run": true, "would_call": ...}`, pero **no envía pulsaciones reales** a `Game.exe`.

> Con `anil_bot.server` encendido, el agente se conecta automáticamente a través del hub local (`--server-url auto`), compartiendo la única conexión TCP con `Game.exe:4567`.

---

## 2. Enviar pistas y controlar al agente en marcha

### Desde el navegador (sin parar el bot)
En **`http://127.0.0.1:8000/`**, usa el formulario **"Enviar pista al agente"** (llama a `POST /agent/hint`). Marca la casilla *"Reiniciar objetivo actual"* si quieres que olvide un objetivo atascado y replanifique con tu pista en el siguiente turno.

### Opciones y flags de consola (`src/anil_bot/agent/loop.py`)
```powershell
python -m anil_bot.agent.loop `
  --max-turns 40 `
  --hint "Sal de la Ruta 22 hacia el este para ir a Ciudad Verde" `
  --reset-goal
```

| Flag | Descripción |
| --- | --- |
| `--max-turns 40` | Número de turnos del bucle autónomo (por defecto `20`). |
| `--hint "..."` | Pista o instrucción directa de máxima prioridad para el planificador. |
| `--reset-goal` | Limpia el objetivo/subobjetivos/atasco previos antes de empezar. |
| `--pause-on-dialogue` | Pausa y espera `Enter` cada vez que se captura un diálogo nuevo. |
| `--tactical-model` | Modelo ejecutor rápido (por defecto `gemini-3.5-flash-lite`). |
| `--planner-model` | Modelo planificador estratégico (por defecto `gemini-4-hydrogen`; también admite `gemini-4-neon`). |
| `--server-url` | Enrutado del bridge: `auto` (usa `http://127.0.0.1:8000` si está activo), `direct` (TCP `4567`) o una URL explícita. |
| `--state-file` | Archivo de memoria persistente (por defecto `agent_state.json`). |
| `--turn-delay` | Pausa en segundos entre turnos (por defecto `0.4`). |
| `--dry-run` | Solo simulación: **no pulsa botones reales** en el juego. |

Visores y APIs adicionales:
- **Visor ANSI en terminal separada**: `python -m anil_bot.viewer`
- **Swagger UI (API HTTP local)**: `http://127.0.0.1:8000/docs`
- **Servidor MCP (`stdio`)**: `python -m anil_bot.mcp_server`

---

## 3. Capacidades actuales (`v0.5.0`)

### Plugin Bridge Ruby (`plugin/AnilAIBridge/` v0.5.0)
- Socket TCP local no bloqueante (`127.0.0.1:4567`, protocolo JSON-Lines) e inyección virtual en `Input` sin necesidad de foco de ventana ni macros de teclado.
- Modos detectados en tiempo real: `overworld`, `dialogue`, `choice`, `item_popup`, `mart`, `battle`, `bag`, `pause_menu`, `party_menu`, `forget_move`, `title`, `menu`.
- **Hooks de UI y combate**:
  - Ventanas explicativas de objetos recibidos (`PokemonItemFind_Scene`, `GetKeyItemScene`), registro de Pokédex (`PokemonPokedexInfo_Scene#pbSceneBrief`) y evoluciones (`PokemonEvolutionScene#pbEvolution`).
  - Menú de pausa (`PokemonPauseMenu_Scene`), equipo (`PokemonParty_Scene`, navegación de 2 columnas con `RIGHT`/`LEFT`), aprender 5.º movimiento (`PokemonSummary_Scene#pbChooseMoveToForget`).
  - Tienda Pokémon (`PokemonMart_Scene`: lista de compra, cantidad, confirmaciones y texto pausado).
  - Combate (`Battle::Scene`: fase de menú, cursor, Pokémon activos, tipos, stats, movimientos y PP).
  - Mochila y equipo en combate (`PokemonBag_Scene`, `PokemonParty_Scene`) exponiendo `bag_menu` (`pocket`, `cursor_index`, `ball_pocket`, `items`) con prioridad correcta de bolsillos en Añil (**3** *Poké Balls*, **2** *Medicinas*, **1** *Objetos*, **8** *Obj. Clave*).

### Canal bidireccional Humano ↔ Agente (`agent_inbox.json`)
- Buzón atómico separado (`agent_inbox.json`) para que tus pistas del Dashboard **nunca se pierdan** si el agente termina un turno al mismo tiempo.
- **Directiva activa (`active_directive`)** visible directamente tanto para el Planificador como para el Ejecutor táctico (y botón `complete_directive` cuando la cumple).
- **Pregunta voluntaria `ask_user(question, reason)`**: si el agente está genuinamente bloqueado, puede pausar y preguntarte en el Dashboard (**"El agente te pregunta"**, `POST /agent/answer`).
- **`quest_journal` y `thought_log`**: cuaderno de misiones/bloqueos abiertos y diario de razonamiento en vivo en el Dashboard.

### Navegación, Overworld, Equipo/Mochila y Tienda (`BasicSkills` + `MenuSkills`)
- `walk_to(x, y)`: **A\*** sobre bitmasks direccionales reales del mapa (con opción `avoid_warps=True` y **saltos de 2 casillas por desniveles `L`**).
- `walk_towards(x, y)`: navegación de largo alcance por tramos cuando el destino está fuera de la ventana local (`radius=18`), evitando puertas/warps accidentales.
- `swap_party_lead(party_slot)`: cambia el Pokémon líder fuera de combate (`Pausa → Pokémon`).
- `use_bag_item(item_id, party_slot, action)`: usa pociones/MTs/objetos clave o equipa objetos (`action="give"`, ej. *Gafas Especiales*) fuera de combate.
- `save_game()` y `choose_move_to_forget(slot)`.
- `enter_warp(event_id)`: cruza puertas, alfombras de salida o escaleras (tanto transitables como sólidas).
- `interact_event(event_id)`: habla con NPCs y carteles, **también por encima de mostradores de 1 casilla** (Enfermera Joy, dependiente).
- `advance_dialogue(max_presses)`: avanza diálogos y cierra popups de objetos (`item_popup`) capturando todo el texto.
- `select_choice(index)`: selecciona opciones con reintento automático si el texto letra a letra absorbe la primera pulsación.
- `mart_buy(item_index, quantity)` y `mart_exit()`: compra y salida limpia de la tienda Pokémon.
- Primitivas adicionales: `get_state`, `get_map_grid` (con `ascii_map` y `reachable_frontiers`), `step`, `turn`, `press_button`.

### Memoria de rutas entre mapas (`world_graph`)
- Guarda automáticamente en `agent_state.json` cada mapa visitado (`map_id`, `name`), warps con coordenadas exactas `(x, y)` y destino, transiciones por borde sin evento explícito, puertas/salidas bloqueadas (`blocked_reason`) y carteles/puntos de referencia (`landmarks`).
- `navigate_to_place(target)`: ruta multi-salto por BFS entre mapas o landmarks conocidos (ej. `navigate_to_place("Centro Pokémon")`, `"Ciudad Verde"`, `"Ruta 22"`), con coincidencia estricta por límites de palabra para **no confundir `Ruta 2` con `Ruta 22`**.
- `remember_landmark(label)`: guarda la posición actual como punto de referencia.
- Visualización en vivo en la tarjeta **"Mapa Conocido / Rutas"** del Dashboard.

### Combate y Captura (`BattleSkills` + `TypeChart`)
- `battle_status`: estado enriquecido con **STAB** y efectividad real (`0x`, `0.5x`, `1x`, `2x`, `4x`) leída de `PBS/types.txt`.
- `wait_for_battle_menu`: avanza textos/animaciones hasta que el menú de combate está listo.
- `battle_use_move(slot)`: ejecuta un movimiento validando PP.
- `battle_throw_ball(ball_id=None)`: lanza Poké Balls en combates salvajes navegando al bolsillo **3** (*Poké Balls*); elige automáticamente la mejor bola estándar evitando gastar la `Master Ball` salvo petición explícita.
- `battle_use_item(item_id, party_slot=0)`: usa medicinas/objetos desde la mochila en combate (con selección de `party_slot` si hay varios Pokémon).
- `battle_switch(party_slot)` y `battle_run()`.

### Agente Jerárquico Gemini + Guías del Modo Completo
- Usa el SDK oficial `google-genai` (Interactions API).
- **Ejecutor táctico** (`gemini-3.5-flash-lite`): actúa turno a turno (incluyendo criterio para debilitar y capturar salvajes cuando `party_count < 6` y elegir `"No"` si pregunta por mote).
- **Planificador estratégico** (`gemini-4-hydrogen` / `gemini-4-neon`): se activa automáticamente con los triggers `initial`, `user_hint`, `new_clue_dialogue`, `map_changed`, `badge_gained`, `trainer_battle`, `stuck` y `stale_goal`.
- Memoria persistente (`agent_state.json`): `current_goal`, `subgoals`, `notes`, `dialogue_log`, `talked_events`, `visited_warps` y `world_graph`.
- Buscador local (`knowledge/guide_index.py`): consulta automáticamente `GUIA MODO COMPLETO.pdf` y `PREGUNTAS.pdf`.

---

## 4. Instalación inicial o tras actualizar el plugin Ruby

1. **Configurar API key**: copia `.env.example` a `.env` y define `GEMINI_API_KEY`.
2. **Instalar / actualizar el plugin** en Pokémon Añil v4.14:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1
   ```
3. **Recompilar `Data\PluginScripts.rxdata` (solo tras instalar o editar archivos `.rb`)**:
   - Abre **una sola vez** `Game.exe debug` hasta llegar a la pantalla de título y ciérralo.
   - A partir de ahí, abre siempre **`Game.exe` normal** (sin `debug`, para mantener activos los *Level Caps*).
4. **Extraer las guías del Modo Completo** (solo si aún no existen en `knowledge/extracted/`):
   ```powershell
   $env:PYTHONPATH = "src"
   python -m anil_bot.knowledge.guide_index
   ```

---

## 5. Resolución rápida de problemas y tests

- **El agente piensa y llama herramientas, pero el personaje no se mueve:**
  - Revisa *"Últimas acciones"* en el Dashboard. Si aparece `"dry_run": true`, relanza el agente **sin `--dry-run`**.
- **No aparecen `bag_menu`, `mart` o `item_popup`, o falta una skill nueva:**
  - Consulta `http://127.0.0.1:8000/state` y verifica que `bridge_version` sea `"0.5.0"`. Si es anterior, ejecuta `install_plugin.ps1`, abre una vez `Game.exe debug` hasta el título, vuelve a `Game.exe` normal y reinicia `anil_bot.server`.
- **Error de conexión al puerto `4567`:**
  - Asegúrate de tener `Game.exe` abierto con la partida cargada (no en la pantalla de título) y un solo proceso `anil_bot.server` activo.

### Ejecutar tests unitarios
```powershell
$env:PYTHONPATH = "src"
python -m pytest -v
```
