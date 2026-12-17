# Pokémon Añil AI Bot (`anil-ai-bot`)

Arquitectura tipo **Mineflayer + Servidor Local / MCP + Agente Jerárquico Gemini** para jugar **Pokémon Añil v4.14** (Pokémon Essentials v21.1 + Deluxe Battle Kit sobre `mkxp-z`) sin OCR ni captura de píxeles.

## Arquitectura

1. **Plugin Bridge Ruby (`plugin/AnilAIBridge/` v0.2.0)**:
   - Corre dentro de `Game.exe` como un plugin estándar de Pokémon Essentials v21.1.
   - Levanta un socket TCP local no bloqueante (`127.0.0.1:4567`, protocolo JSON-Lines).
   - Expone el estado estructurado del juego (`overworld`, `dialogue`, `choice`, `battle`, `menu`), equipo, resumen de mochila, eventos cercanos, rejilla real de transitabilidad (`passable?`) y hooks de combate (`Battle::Scene`: fase de menú, cursor, Pokémon activos, tipos, stats, movimientos y PP).
   - Inyecta botones virtuales en `Input` sin necesidad de foco de ventana ni macros de teclado.

2. **Servidor Local Python + Skills (`src/anil_bot/`)**:
   - `BridgeClient`: cliente TCP síncrono con reconexión automática.
   - `pathfinding.py`: **A\*** sobre bitmasks direccionales reales del mapa.
   - `BasicSkills`: `get_state`, `press_button`, `turn`, `step`, `walk_to`, `interact_event`, `advance_dialogue`, `select_choice`.
   - `BattleSkills` + `TypeChart` (`PBS/types.txt`): `battle_status`, `wait_for_battle_menu`, `battle_use_move`, `battle_switch`, `battle_run`, enriqueciendo los movimientos con STAB y efectividad real (`0x`, `0.5x`, `1x`, `2x`, `4x`).
   - `server.py`: API HTTP local (`FastAPI` + `uvicorn` en `http://127.0.0.1:8000`).
   - `mcp_server.py`: servidor MCP (`stdio`) opcional.
   - `knowledge/guide_index.py`: extractor y buscador local sobre `GUIA MODO COMPLETO.pdf` y `PREGUNTAS.pdf`.

3. **Agente Autónomo Jerárquico (`src/anil_bot/agent/`)**:
   - Usa el SDK oficial `google-genai` (Interactions API).
   - **Ejecutor táctico** (`gemini-3.5-flash-lite` por defecto): decide paso a paso invocando skills.
   - **Planificador estratégico** (`gemini-4-hydrogen` por defecto, o `gemini-4-neon`): se activa al iniciar, al cambiar de mapa, al ganar medalla, en combates contra entrenadores o si detecta atascos, consultando automáticamente la guía del **Modo Completo**.

---

## Instalación y actualización del plugin

### 1. Instalar / actualizar el plugin en Pokémon Añil v4.14

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1
```

> **IMPORTANTE tras instalar o actualizar el plugin (`v0.2.0`)**:
> `PluginManager` solo recompila `Data\PluginScripts.rxdata` cuando el juego se abre en modo debug.
> 1. Abre **una sola vez** el juego con `Game.exe debug` hasta llegar a la pantalla de título y ciérralo.
> 2. A partir de ese momento, abre siempre **`Game.exe` normal** (sin `debug`, para mantener activos los *Level Caps* del juego).

### 2. Extraer las guías del Modo Completo (si aún no se han extraído)

```powershell
$env:PYTHONPATH = "src"
python -m anil_bot.knowledge.guide_index
```

### 3. Arrancar el servidor local + Dashboard en tiempo real

Con `Game.exe` abierto, arranca el servidor hub:

```powershell
cd "E:\PokemonAñil IA\anil-ai-bot"
$env:PYTHONPATH = "src"
python -m anil_bot.server
```

- **Dashboard Live Radar (ventana separada)**: abre [http://127.0.0.1:8000/](http://127.0.0.1:8000/) en tu navegador para ver en tiempo real el mapa ASCII coloreado, fronteras alcanzables, equipo, combate y objetivos del agente sin tocar la terminal del bot.
- **Visor opcional en otra terminal PowerShell**:
  ```powershell
  cd "E:\PokemonAñil IA\anil-ai-bot"
  $env:PYTHONPATH = "src"
  python -m anil_bot.viewer
  ```
- **Swagger UI**: `http://127.0.0.1:8000/docs`

> Con el servidor `anil_bot.server` encendido, el agente (`python -m anil_bot.agent.loop`) se conecta automáticamente a través del hub (`--server-url auto`), evitando conflictos de socket con `Game.exe`.

### 4. Lanzar el agente autónomo con Gemini

1. Copia `.env.example` a `.env` y pon tu `GEMINI_API_KEY`.
2. Con `Game.exe` abierto, prueba primero en modo simulación (`--dry-run`, no pulsa botones reales):

```powershell
cd "E:\PokemonAñil IA\anil-ai-bot"
$env:PYTHONPATH = "src"
python -m anil_bot.agent.loop --dry-run --max-turns 3
```

3. Cuando veas que las decisiones son coherentes, ejecútalo en vivo:

```powershell
python -m anil_bot.agent.loop --max-turns 30
```

Opciones útiles:
- `--tactical-model gemini-3.5-flash-lite`
- `--planner-model gemini-4-hydrogen` (o `gemini-4-neon`)
- `--state-file agent_state.json`
- `--turn-delay 0.4`

### 5. Ejecutar tests

```powershell
$env:PYTHONPATH = "src"
python -m pytest -v
```
