# Pokémon Añil AI Bot (`anil-ai-bot`)

Arquitectura tipo **Mineflayer + Servidor Local / MCP** para jugar **Pokémon Añil v4.14** (Pokémon Essentials v21.1 sobre `mkxp-z`) sin OCR ni captura de píxeles.

## Arquitectura

1. **Plugin Bridge Ruby (`plugin/AnilAIBridge/`)**:
   - Corre dentro de `Game.exe` como un plugin estándar de Pokémon Essentials v21.1.
   - Levanta un socket TCP local no bloqueante (`127.0.0.1:4567`, protocolo JSON-Lines).
   - Expone el estado estructurado del juego (`overworld`, `dialogue`, `choice`, `battle`, `menu`), equipo, eventos cercanos y rejilla real de transitabilidad (`passable?`).
   - Inyecta botones virtuales en `Input` sin necesidad de foco de ventana ni macros de teclado.

2. **Servidor Local Python + Skills (`src/anil_bot/`)**:
   - `BridgeClient`: cliente TCP síncrono con reconexión automática.
   - `pathfinding.py`: **A\*** sobre bitmasks direccionales reales del mapa (respeta muros, NPCs y saltos/desniveles unidireccionales).
   - `BasicSkills`: `get_state`, `press_button`, `turn`, `step`, `walk_to`, `interact_event`, `advance_dialogue`, `select_choice`.
   - `server.py`: API HTTP local (`FastAPI` + `uvicorn` en `http://127.0.0.1:8000`).
   - `mcp_server.py`: servidor MCP (`stdio`) opcional para conectar con agentes/clientes MCP.
   - `knowledge/guide_index.py`: extractor y buscador local sobre `GUIA MODO COMPLETO.pdf` y `PREGUNTAS.pdf`.

---

## Instalación rápida

### 1. Instalar el plugin en Pokémon Añil v4.14

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1
```

Esto respalda `Data\PluginScripts.rxdata` en `Data\PluginScripts.rxdata.bak` y copia `plugin\AnilAIBridge` a `Pokemon Anil v4.14\Plugins\AnilAIBridge`.

> **IMPORTANTE sobre la primera compilación**:
> `PluginManager` solo recompila `Data\PluginScripts.rxdata` cuando el juego se abre en modo debug.
> 1. Abre **una sola vez** el juego con `Game.exe debug` hasta llegar a la pantalla de título y ciérralo.
> 2. A partir de ese momento, abre siempre **`Game.exe` normal** (no `debug`, para mantener activos los *Level Caps* del juego).

### 2. Instalar el paquete Python y extraer las guías (Modo Completo)

```powershell
python -m pip install -e ".[guides,dev]"
python -m anil_bot.knowledge.guide_index
```

### 3. Arrancar el servidor local

Con `Game.exe` abierto:

```powershell
python -m anil_bot.server
```

Endpoints principales en `http://127.0.0.1:8000`:
- `GET /health` — estado del puente TCP con `Game.exe`
- `GET /state` — estado JSON completo (jugador, mapa, equipo, diálogo, eventos)
- `GET /map-grid?radius=15` — rejilla local de colisiones y eventos
- `POST /skills/press` — pulsar un botón (`USE`, `BACK`, `UP`, `DOWN`, `LEFT`, `RIGHT`, etc.)
- `POST /skills/turn` — girar sin caminar
- `POST /skills/step` — dar un paso en una dirección
- `POST /skills/walk-to` — caminar con A\* hasta `(x, y)`
- `POST /skills/interact-event` — acercarse a un evento/NPC/puerta y pulsar `USE`
- `POST /skills/advance-dialogue` — avanzar diálogos recogiendo el texto completo
- `POST /skills/select-choice` — elegir una opción de menú/pregunta por índice
- `GET /guide/search?q=bosque+verde` — buscar en la guía del Modo Completo y Preguntas

### 4. Ejecutar tests

```powershell
python -m pytest -v
```
