"""Self-contained Live Radar Web Dashboard HTML for Pokémon Añil AI Bot."""

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <title>Pokémon Añil AI — Live Radar</title>
  <style>
    :root {
      color-scheme: light dark;

      --bg-light: #f4f6f9;
      --bg-dark: #0e1116;
      --surface-light: #ffffff;
      --surface-dark: #161b22;
      --surface-alt-light: #eef2f6;
      --surface-alt-dark: #1d2430;
      --border-light: #d0d7de;
      --border-dark: #2d3646;
      --text-light: #1f2328;
      --text-dark: #e6edf3;
      --muted-light: #59636e;
      --muted-dark: #8b949e;
      --accent-light: #0969da;
      --accent-dark: #38bdf8;
      --ok-light: #1a7f37;
      --ok-dark: #3fb950;
      --warn-light: #9a6700;
      --warn-dark: #d29922;
      --err-light: #cf222e;
      --err-dark: #f85149;

      --bg: var(--bg-light);
      --surface: var(--surface-light);
      --surface-alt: var(--surface-alt-light);
      --border: var(--border-light);
      --text: var(--text-light);
      --muted: var(--muted-light);
      --accent: var(--accent-light);
      --ok: var(--ok-light);
      --warn: var(--warn-light);
      --err: var(--err-light);
      --scrollbar-track: #e6ebf1;
      --scrollbar-thumb: #8c959f;
    }

    @media (prefers-color-scheme: dark) {
      :root {
        --bg: var(--bg-dark);
        --surface: var(--surface-dark);
        --surface-alt: var(--surface-alt-dark);
        --border: var(--border-dark);
        --text: var(--text-dark);
        --muted: var(--muted-dark);
        --accent: var(--accent-dark);
        --ok: var(--ok-dark);
        --warn: var(--warn-dark);
        --err: var(--err-dark);
        --scrollbar-track: #161b22;
        --scrollbar-thumb: #485263;
      }
    }

    @supports (color: light-dark(white, black)) {
      :root {
        --bg: light-dark(var(--bg-light), var(--bg-dark));
        --surface: light-dark(var(--surface-light), var(--surface-dark));
        --surface-alt: light-dark(var(--surface-alt-light), var(--surface-alt-dark));
        --border: light-dark(var(--border-light), var(--border-dark));
        --text: light-dark(var(--text-light), var(--text-dark));
        --muted: light-dark(var(--muted-light), var(--muted-dark));
        --accent: light-dark(var(--accent-light), var(--accent-dark));
        --ok: light-dark(var(--ok-light), var(--ok-dark));
        --warn: light-dark(var(--warn-light), var(--warn-dark));
        --err: light-dark(var(--err-light), var(--err-dark));
        --scrollbar-track: light-dark(#e6ebf1, #161b22);
        --scrollbar-thumb: light-dark(#8c959f, #485263);
      }
    }

    :root {
      scrollbar-color: var(--scrollbar-thumb) var(--scrollbar-track);
      accent-color: var(--accent);
    }

    @supports not (scrollbar-color: auto) {
      .scroller { scrollbar-width: auto; }
      .scroller::-webkit-scrollbar { width: 10px; height: 10px; }
      .scroller::-webkit-scrollbar-thumb { background: var(--scrollbar-thumb); border-radius: 6px; }
      .scroller::-webkit-scrollbar-track { background: var(--scrollbar-track); }
    }

    * { box-sizing: border-box; }

    body {
      margin: 0;
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.4;
    }

    header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 12px 18px;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
    }

    .title-row {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }

    h1 {
      margin: 0;
      font-size: 1.05rem;
      font-weight: 700;
      letter-spacing: 0.01em;
    }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 2px 9px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      border: 1px solid var(--border);
      background: var(--surface-alt);
    }

    .badge.ok { color: var(--ok); border-color: var(--ok); }
    .badge.err { color: var(--err); border-color: var(--err); }
    .badge.warn { color: var(--warn); border-color: var(--warn); }

    .controls {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
      font-size: 0.85rem;
    }

    button, select {
      font: inherit;
      padding: 5px 10px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface-alt);
      color: var(--text);
      cursor: pointer;
    }

    a.docs-link {
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
      font-size: 0.85rem;
    }
    a.docs-link:hover { text-decoration: underline; }

    .banner {
      margin: 12px 18px 0;
      padding: 10px 14px;
      border-radius: 8px;
      border: 1px solid var(--err);
      background: var(--surface);
      color: var(--err);
      font-size: 0.88rem;
      display: none;
    }

    .layout {
      display: grid;
      grid-template-columns: minmax(340px, 1.15fr) minmax(320px, 0.85fr);
      gap: 14px;
      padding: 14px 18px 24px;
      max-width: 1500px;
      margin: 0 auto;
    }

    @media (max-width: 960px) {
      .layout { grid-template-columns: 1fr; }
    }

    .col {
      display: flex;
      flex-direction: column;
      gap: 14px;
    }

    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px 14px;
    }

    .card h2 {
      margin: 0 0 8px;
      font-size: 0.88rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
      align-items: center;
    }

    .ascii-box {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.92rem;
      line-height: 1.25;
      padding: 10px 12px;
      border-radius: 8px;
      background: #0b0e14;
      color: #d0d7de;
      overflow-x: auto;
      white-space: pre;
      color-scheme: dark;
    }

    .tile-player { color: #22d3ee; font-weight: 800; }
    .tile-warp { color: #fbbf24; font-weight: 700; }
    .tile-event { color: #4ade80; font-weight: 700; }
    .tile-grass { color: #34d399; }
    .tile-water { color: #60a5fa; }
    .tile-ledge { color: #fb923c; font-weight: 700; }
    .tile-walk { color: #6e7681; }
    .tile-wall { color: #30363d; }
    .tile-hdr { color: #8b949e; }

    .legend {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 8px;
      font-size: 0.78rem;
      color: var(--muted);
    }

    .frontiers {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 8px;
    }

    .chip {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.78rem;
      padding: 2px 8px;
      border-radius: 6px;
      background: var(--surface-alt);
      border: 1px solid var(--border);
    }

    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.82rem;
    }

    th, td {
      text-align: left;
      padding: 5px 6px;
      border-bottom: 1px solid var(--border);
    }

    th { color: var(--muted); font-weight: 600; }

    .table-wrap {
      max-height: 230px;
      overflow-y: auto;
    }

    .goal-text {
      font-weight: 600;
      font-size: 0.94rem;
      margin-bottom: 6px;
    }

    ul.clean {
      margin: 4px 0 8px;
      padding-left: 18px;
      font-size: 0.84rem;
    }

    .note-box {
      font-size: 0.82rem;
      padding: 8px 10px;
      border-radius: 6px;
      background: var(--surface-alt);
      border-left: 3px solid var(--accent);
      margin-bottom: 8px;
    }

    .party-item {
      padding: 7px 0;
      border-bottom: 1px solid var(--border);
      font-size: 0.86rem;
    }
    .party-item:last-child { border-bottom: none; }

    .hp-bar {
      height: 7px;
      border-radius: 999px;
      background: var(--surface-alt);
      overflow: hidden;
      margin-top: 4px;
    }
    .hp-fill {
      height: 100%;
      background: var(--ok);
      transition: width 0.2s ease;
    }
    .hp-fill.mid { background: var(--warn); }
    .hp-fill.low { background: var(--err); }

    .muted { color: var(--muted); font-size: 0.82rem; }

    .hint-form {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-top: 10px;
      padding-top: 10px;
      border-top: 1px solid var(--border);
    }

    .hint-row {
      display: flex;
      gap: 6px;
      align-items: center;
      flex-wrap: wrap;
    }

    input[type="text"] {
      flex: 1;
      min-width: 180px;
      font: inherit;
      font-size: 0.84rem;
      padding: 6px 9px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface-alt);
      color: var(--text);
    }

    .dlg-log {
      max-height: 220px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }

    .dlg-entry {
      padding: 6px 8px;
      border-radius: 6px;
      background: var(--surface-alt);
      font-size: 0.82rem;
    }

    .dlg-meta {
      font-size: 0.74rem;
      color: var(--muted);
      margin-bottom: 2px;
    }
  </style>
</head>
<body>
  <header>
    <div class="title-row">
      <h1>Pokémon Añil AI — Live Radar</h1>
      <span id="connBadge" class="badge">Conectando...</span>
      <span id="locBadge" class="badge">Mapa: -</span>
      <span id="modeBadge" class="badge">Modo: -</span>
      <span id="statsBadge" class="badge">Medallas: 0 | Cap: - | $0</span>
    </div>
    <div class="controls">
      <label>Radio:
        <select id="radiusSelect">
          <option value="10">10</option>
          <option value="14" selected>14</option>
          <option value="18">18</option>
          <option value="22">22</option>
        </select>
      </label>
      <button id="toggleBtn" type="button">Pausar</button>
      <a class="docs-link" href="/docs" target="_blank" rel="noopener">Swagger /docs</a>
    </div>
  </header>

  <div id="errorBanner" class="banner"></div>

  <main class="layout">
    <section class="col">
      <div class="card">
        <h2>
          <span>Mapa ASCII en vivo</span>
          <span id="frameLabel" class="muted">Frame: -</span>
        </h2>
        <div id="asciiBox" class="ascii-box scroller">Esperando datos del mapa...</div>
        <div class="legend">
          <span><strong class="tile-player">@</strong> Jugador</span>
          <span><strong class="tile-warp">W</strong> Warp/Salida</span>
          <span><strong class="tile-event">E</strong> Evento/NPC</span>
          <span><strong class="tile-grass">G</strong> Hierba</span>
          <span><strong class="tile-water">~</strong> Agua</span>
          <span><strong class="tile-ledge">L</strong> Desnivel</span>
          <span><strong class="tile-walk">.</strong> Libre</span>
          <span><strong class="tile-wall">#</strong> Muro</span>
        </div>
        <div id="frontiersBox" class="frontiers"></div>
      </div>

      <div class="card">
        <h2>Eventos cercanos</h2>
        <div class="table-wrap scroller">
          <table>
            <thead>
              <tr><th>ID</th><th>Nombre</th><th>Coords</th><th>Tipo</th><th>Alcance</th></tr>
            </thead>
            <tbody id="eventsBody"></tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2>Mapa Conocido / Rutas</h2>
        <div id="worldGraphBox" class="dlg-log scroller muted">Sin conexiones registradas aún.</div>
      </div>
    </section>

    <section class="col">
      <div id="questionCard" class="card" style="display:none; border-color: var(--warn);">
        <h2>
          <span style="color: var(--warn);">El agente te pregunta</span>
          <span id="questionTurn" class="muted">-</span>
        </h2>
        <div id="questionText" class="goal-text" style="margin-bottom:6px;"></div>
        <div id="questionReason" class="muted" style="margin-bottom:8px;"></div>
        <form id="answerForm" class="hint-form">
          <div class="hint-row">
            <input id="answerInput" type="text" maxlength="400" placeholder="Escribe tu respuesta para desbloquear al agente...">
            <button type="submit">Responder</button>
          </div>
          <div id="answerStatus" class="muted"></div>
        </form>
      </div>

      <div class="card">
        <h2>
          <span>Cerebro del Agente</span>
          <span id="turnLabel" class="muted">Turno: 0</span>
        </h2>
        <div id="directiveBox" class="note-box" style="display:none; border-left-color: var(--ok);"></div>
        <div id="goalText" class="goal-text">Sin datos de agent_state.json</div>
        <ul id="subgoalsList" class="clean"></ul>
        <div id="noteBox" class="note-box" style="display:none"></div>
        <div class="muted" style="margin-bottom:4px;">Últimas acciones:</div>
        <div id="actionsList" class="muted"></div>
        <form id="hintForm" class="hint-form">
          <div class="hint-row">
            <input id="hintInput" type="text" maxlength="400" placeholder="Enviar pista al agente (ej. Sal por el norte hacia Ruta 2)">
            <button type="submit">Enviar pista</button>
          </div>
          <div class="hint-row muted">
            <label><input id="hintReset" type="checkbox" checked> Reiniciar objetivo actual</label>
            <span id="hintStatus"></span>
          </div>
        </form>
      </div>

      <div id="battleCard" class="card" style="display:none">
        <h2>
          <span>Combate activo</span>
          <span id="battlePhase" class="muted">-</span>
        </h2>
        <div id="battleSummary"></div>
      </div>

      <div id="martCard" class="card" style="display:none">
        <h2>
          <span>Tienda Pokémon</span>
          <span id="martPhase" class="muted">-</span>
        </h2>
        <div id="martSummary" class="muted"></div>
      </div>

      <div class="card">
        <h2>Equipo Pokémon</h2>
        <div id="partyBox" class="muted">Sin Pokémon en el equipo</div>
      </div>

      <div class="card">
        <h2>Diálogo / Elecciones</h2>
        <div id="dialogueBox" class="muted">Sin diálogo activo</div>
      </div>

      <div class="card">
        <h2>Misiones / Pistas activas</h2>
        <ul id="questJournalList" class="clean muted">
          <li>Sin misiones registradas aún.</li>
        </ul>
      </div>

      <div class="card">
        <h2>Diario de razonamiento</h2>
        <div id="thoughtLogBox" class="dlg-log scroller muted">Sin notas de razonamiento aún.</div>
      </div>

      <div class="card">
        <h2>Historial de Pistas / Diálogos</h2>
        <div id="dialogueLogBox" class="dlg-log scroller muted">Sin diálogos guardados aún.</div>
      </div>
    </section>
  </main>

  <script>
    const radiusSelect = document.getElementById("radiusSelect");
    const toggleBtn = document.getElementById("toggleBtn");
    const connBadge = document.getElementById("connBadge");
    const locBadge = document.getElementById("locBadge");
    const modeBadge = document.getElementById("modeBadge");
    const statsBadge = document.getElementById("statsBadge");
    const frameLabel = document.getElementById("frameLabel");
    const errorBanner = document.getElementById("errorBanner");
    const asciiBox = document.getElementById("asciiBox");
    const frontiersBox = document.getElementById("frontiersBox");
    const eventsBody = document.getElementById("eventsBody");
    const turnLabel = document.getElementById("turnLabel");
    const goalText = document.getElementById("goalText");
    const subgoalsList = document.getElementById("subgoalsList");
    const noteBox = document.getElementById("noteBox");
    const actionsList = document.getElementById("actionsList");
    const battleCard = document.getElementById("battleCard");
    const battlePhase = document.getElementById("battlePhase");
    const battleSummary = document.getElementById("battleSummary");
    const martCard = document.getElementById("martCard");
    const martPhase = document.getElementById("martPhase");
    const martSummary = document.getElementById("martSummary");
    const partyBox = document.getElementById("partyBox");
    const dialogueBox = document.getElementById("dialogueBox");
    const dialogueLogBox = document.getElementById("dialogueLogBox");
    const worldGraphBox = document.getElementById("worldGraphBox");
    const directiveBox = document.getElementById("directiveBox");
    const questJournalList = document.getElementById("questJournalList");
    const thoughtLogBox = document.getElementById("thoughtLogBox");
    const questionCard = document.getElementById("questionCard");
    const questionTurn = document.getElementById("questionTurn");
    const questionText = document.getElementById("questionText");
    const questionReason = document.getElementById("questionReason");
    const answerForm = document.getElementById("answerForm");
    const answerInput = document.getElementById("answerInput");
    const answerStatus = document.getElementById("answerStatus");
    const hintForm = document.getElementById("hintForm");
    let activeQuestionId = null;

    answerForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = answerInput.value.trim();
      if (!text) return;
      answerStatus.textContent = "Enviando respuesta...";
      try {
        const resp = await fetch("/agent/answer", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ answer: text, question_id: activeQuestionId }),
        });
        const res = await resp.json();
        if (resp.ok && res.ok) {
          answerStatus.textContent = "Respuesta enviada.";
          answerInput.value = "";
          activeQuestionId = null;
          poll();
        } else {
          answerStatus.textContent = res.detail || "Error al enviar respuesta.";
        }
      } catch (err) {
        answerStatus.textContent = String(err);
      }
    });
    const hintInput = document.getElementById("hintInput");
    const hintReset = document.getElementById("hintReset");
    const hintStatus = document.getElementById("hintStatus");

    let paused = false;
    let inFlight = false;

    hintForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = hintInput.value.trim();
      if (!text) return;
      hintStatus.textContent = "Enviando...";
      try {
        const resp = await fetch("/agent/hint", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ hint: text, reset_goal: hintReset.checked }),
        });
        const res = await resp.json();
        if (resp.ok && res.ok) {
          hintStatus.textContent = "Pista guardada para el próximo turno.";
          hintInput.value = "";
          poll();
        } else {
          hintStatus.textContent = res.detail || "Error al guardar pista.";
        }
      } catch (err) {
        hintStatus.textContent = String(err);
      }
    });

    const TILE_CLASS = {
      "@": "tile-player",
      "W": "tile-warp",
      "E": "tile-event",
      "G": "tile-grass",
      "~": "tile-water",
      "L": "tile-ledge",
      ".": "tile-walk",
      "#": "tile-wall",
    };

    toggleBtn.addEventListener("click", () => {
      paused = !paused;
      toggleBtn.textContent = paused ? "Reanudar" : "Pausar";
    });

    function renderAscii(text) {
      asciiBox.textContent = "";
      if (!text) {
        asciiBox.textContent = "Sin mapa activo (título o escena sin mapa).";
        return;
      }
      const frag = document.createDocumentFragment();
      const lines = text.split("\n");
      lines.forEach((line, idx) => {
        if (idx < 2) {
          const sp = document.createElement("span");
          sp.className = "tile-hdr";
          sp.textContent = line + "\n";
          frag.appendChild(sp);
          return;
        }
        const prefix = line.slice(0, 4);
        const body = line.slice(4);
        const hdr = document.createElement("span");
        hdr.className = "tile-hdr";
        hdr.textContent = prefix;
        frag.appendChild(hdr);

        for (const ch of body) {
          const sp = document.createElement("span");
          sp.className = TILE_CLASS[ch] || "tile-hdr";
          sp.textContent = ch;
          frag.appendChild(sp);
        }
        frag.appendChild(document.createTextNode("\n"));
      });
      asciiBox.appendChild(frag);
    }

    function renderAgent(agent) {
      if (!agent) return;
      turnLabel.textContent = `Turno: ${agent.turn_count || 0} | Atasco: ${agent.stuck_counter || 0}`;
      if (agent.active_directive) {
        directiveBox.style.display = "block";
        directiveBox.textContent = `Directiva activa (${agent.directive_turns_left || 0} turnos): ${agent.active_directive}`;
      } else {
        directiveBox.style.display = "none";
      }
      goalText.textContent = agent.current_goal || "Sin objetivo";

      questJournalList.textContent = "";
      const quests = agent.quest_journal || [];
      if (quests.length === 0) {
        const li = document.createElement("li");
        li.textContent = "Sin misiones registradas aún.";
        questJournalList.appendChild(li);
      } else {
        quests.forEach((q) => {
          const li = document.createElement("li");
          li.textContent = q;
          questJournalList.appendChild(li);
        });
      }

      thoughtLogBox.textContent = "";
      const thoughts = (agent.thought_log || []).slice(-10).reverse();
      if (thoughts.length === 0) {
        thoughtLogBox.textContent = "Sin notas de razonamiento aún.";
      } else {
        thoughts.forEach((t) => {
          const box = document.createElement("div");
          box.className = "dlg-entry";
          const meta = document.createElement("div");
          meta.className = "dlg-meta";
          meta.textContent = `Turno ${t.turn ?? "-"} · ${t.source || "agent"}`;
          const txt = document.createElement("div");
          txt.textContent = t.summary || "";
          box.appendChild(meta);
          box.appendChild(txt);
          thoughtLogBox.appendChild(box);
        });
      }

      subgoalsList.textContent = "";
      (agent.subgoals || []).forEach((sg) => {
        const li = document.createElement("li");
        li.textContent = sg;
        subgoalsList.appendChild(li);
      });

      const notes = agent.notes || [];
      if (notes.length > 0) {
        noteBox.style.display = "block";
        noteBox.textContent = notes[notes.length - 1];
      } else {
        noteBox.style.display = "none";
      }

      actionsList.textContent = "";
      const actions = (agent.recent_actions || []).slice(-6).reverse();
      if (actions.length === 0) {
        actionsList.textContent = "Sin acciones registradas aún.";
      } else {
        actions.forEach((a) => {
          const div = document.createElement("div");
          div.textContent = `#${a.turn}: ${a.tool}(${JSON.stringify(a.args || {})}) -> ${a.result || ""}`;
          actionsList.appendChild(div);
        });
      }

      dialogueLogBox.textContent = "";
      const dlgEntries = (agent.dialogue_log || []).slice(-10).reverse();
      if (dlgEntries.length === 0) {
        dialogueLogBox.textContent = "Sin diálogos guardados aún.";
      } else {
        dlgEntries.forEach((entry) => {
          const box = document.createElement("div");
          box.className = "dlg-entry";
          const meta = document.createElement("div");
          meta.className = "dlg-meta";
          meta.textContent = `Turno ${entry.turn ?? "-"} · ${entry.map_name || "Mapa"} (#${entry.map_id ?? "?"})`;
          const txt = document.createElement("div");
          txt.textContent = (entry.texts || []).join(" ");
          box.appendChild(meta);
          box.appendChild(txt);
          dialogueLogBox.appendChild(box);
        });
      }

      worldGraphBox.textContent = "";
      const wg = agent.world_graph || {};
      const wgEntries = Object.values(wg);
      if (wgEntries.length === 0) {
        worldGraphBox.textContent = "Sin conexiones registradas aún.";
      } else {
        wgEntries.forEach((node) => {
          const box = document.createElement("div");
          box.className = "dlg-entry";
          const meta = document.createElement("div");
          meta.className = "dlg-meta";
          meta.textContent = `${node.name || "Mapa"} (#${node.map_id})`;
          box.appendChild(meta);

          const warps = Object.values(node.warps || {}).filter(
            (w) => w.to_map != null || w.blocked_reason
          );
          if (warps.length === 0 && (!node.landmarks || node.landmarks.length === 0)) {
            const empty = document.createElement("div");
            empty.className = "muted";
            empty.textContent = "Sin salidas registradas todavía.";
            box.appendChild(empty);
          }
          warps.forEach((w) => {
            const line = document.createElement("div");
            const pos = w.x != null && w.y != null ? `@(${w.x},${w.y})` : "";
            const evLbl = w.event_id != null ? `ev#${w.event_id}` : "borde";
            const dest = w.to_map != null ? `${w.to_name || "?"} (#${w.to_map})` : "desconocido";
            line.textContent = `${evLbl} ${pos} -> ${dest}`;
            if (w.blocked_reason) {
              const blk = document.createElement("span");
              blk.style.color = "var(--err)";
              blk.textContent = ` [BLOQUEADO: ${w.blocked_reason}]`;
              line.appendChild(blk);
            }
            box.appendChild(line);
          });
          (node.landmarks || []).forEach((lm) => {
            const line = document.createElement("div");
            line.className = "muted";
            line.textContent = `★ ${lm.label} @(${lm.x},${lm.y})`;
            box.appendChild(line);
          });
          worldGraphBox.appendChild(box);
        });
      }
    }

    function renderInbox(inbox) {
      const pq = inbox && inbox.pending_question;
      if (pq && pq.question) {
        questionCard.style.display = "block";
        questionTurn.textContent = `Turno ${pq.turn ?? "-"}`;
        questionText.textContent = pq.question;
        questionReason.textContent = pq.reason ? `Motivo: ${pq.reason}` : "";
        activeQuestionId = pq.id || null;
      } else {
        questionCard.style.display = "none";
        activeQuestionId = null;
      }
    }

    function renderSnapshot(data) {
      renderAgent(data.agent);
      renderInbox(data.inbox);

      if (!data.ok) {
        connBadge.className = "badge err";
        connBadge.textContent = "Desconectado";
        errorBanner.style.display = "block";
        errorBanner.textContent = data.error || "No se pudo consultar el juego.";
        return;
      }

      connBadge.className = "badge ok";
      connBadge.textContent = "Conectado";
      errorBanner.style.display = "none";

      const st = data.state || {};
      const pl = st.player;
      frameLabel.textContent = `Frame: ${st.frame ?? "-"}`;
      modeBadge.textContent = `Modo: ${st.mode || "-"}`;

      if (pl) {
        locBadge.textContent = `${pl.map_name || "Mapa"} (#${pl.map_id}) (${pl.x}, ${pl.y}) ${pl.dir_name}`;
        statsBadge.textContent = `Medallas: ${pl.badges} | Cap: ${pl.level_cap ?? "-"} | $${pl.money}`;
      } else {
        locBadge.textContent = `Escena: ${st.scene || "-"}`;
      }

      renderAscii(data.ascii_map);

      frontiersBox.textContent = "";
      const f = data.frontiers || {};
      [["N", f.north], ["S", f.south], ["E", f.east], ["O", f.west]].forEach(([lbl, pt]) => {
        if (!pt) return;
        const chip = document.createElement("span");
        chip.className = "chip";
        chip.textContent = `${lbl}: (${pt[0]}, ${pt[1]})`;
        frontiersBox.appendChild(chip);
      });

      eventsBody.textContent = "";
      (data.events || []).forEach((ev) => {
        const tr = document.createElement("tr");
        const tipo = ev.warp ? `warp -> #${ev.to_map ?? "?"}` : ev.trigger;
        const cells = [
          String(ev.id),
          ev.name || "-",
          `(${ev.x}, ${ev.y})`,
          tipo,
          ev.reachable ? "Sí" : "No",
        ];
        cells.forEach((txt) => {
          const td = document.createElement("td");
          td.textContent = txt;
          tr.appendChild(td);
        });
        eventsBody.appendChild(tr);
      });

      const party = st.party || [];
      partyBox.textContent = "";
      if (party.length === 0) {
        partyBox.textContent = "Sin Pokémon en el equipo.";
      } else {
        party.forEach((p) => {
          const wrap = document.createElement("div");
          wrap.className = "party-item";
          const pct = p.total_hp > 0 ? Math.round((p.hp / p.total_hp) * 100) : 0;
          const row = document.createElement("div");
          const statusTag = p.status && p.status !== "NONE" ? ` [${p.status}]` : "";
          row.textContent = `${p.name} (${p.species}) Nv.${p.level} — ${p.hp}/${p.total_hp} PS (${pct}%)${statusTag}`;
          const bar = document.createElement("div");
          bar.className = "hp-bar";
          const fill = document.createElement("div");
          fill.className = "hp-fill" + (pct <= 25 ? " low" : pct <= 50 ? " mid" : "");
          fill.style.width = `${Math.max(0, Math.min(100, pct))}%`;
          bar.appendChild(fill);
          wrap.appendChild(row);
          wrap.appendChild(bar);
          partyBox.appendChild(wrap);
        });
      }

      if (st.battle) {
        battleCard.style.display = "block";
        battlePhase.textContent = `${st.battle.phase} (Turno ${st.battle.turn_count})`;
        battleSummary.textContent = "";
        const me = (st.battle.player_active || [])[0];
        const opp = (st.battle.opponent_active || [])[0];
        if (opp) {
          const dOpp = document.createElement("div");
          dOpp.textContent = `Rival: ${opp.name} Nv.${opp.level} [${(opp.types || []).join("/")}] — ${opp.hp_pct}% PS`;
          battleSummary.appendChild(dOpp);
        }
        if (me) {
          const dMe = document.createElement("div");
          dMe.style.marginTop = "4px";
          dMe.textContent = `Tuyo: ${me.name} Nv.${me.level} [${(me.types || []).join("/")}] — ${me.hp}/${me.total_hp} PS`;
          battleSummary.appendChild(dMe);
          const ul = document.createElement("ul");
          ul.className = "clean";
          (me.moves || []).forEach((m) => {
            const li = document.createElement("li");
            const eff = m.effectiveness != null ? `${m.effectiveness}x` : "-";
            const stab = m.stab ? " STAB" : "";
            li.textContent = `[${m.slot}] ${m.name} (${m.type}, ${m.power} pow, ${eff}${stab}) PP ${m.pp}/${m.total_pp}`;
            ul.appendChild(li);
          });
          battleSummary.appendChild(ul);
        }
      } else {
        battleCard.style.display = "none";
      }

      if (st.mart) {
        martCard.style.display = "block";
        martPhase.textContent = `${st.mart.phase} ($${st.mart.money ?? 0})`;
        martSummary.textContent = "";
        if (st.mart.text) {
          const d = document.createElement("div");
          d.textContent = st.mart.text;
          martSummary.appendChild(d);
        }
        if (Array.isArray(st.mart.stock) && st.mart.stock.length > 0) {
          const ul = document.createElement("ul");
          ul.className = "clean";
          st.mart.stock.forEach((it) => {
            const li = document.createElement("li");
            const mark = it.index === st.mart.cursor_index ? "> " : "  ";
            li.textContent = `${mark}[${it.index}] ${it.name} — $${it.price}`;
            ul.appendChild(li);
          });
          martSummary.appendChild(ul);
        }
      } else {
        martCard.style.display = "none";
      }

      const dlg = st.dialogue || {};
      dialogueBox.textContent = "";
      if (dlg.text) {
        const p = document.createElement("div");
        p.textContent = dlg.text;
        dialogueBox.appendChild(p);
      }
      if (dlg.choices && Array.isArray(dlg.choices.commands)) {
        const ul = document.createElement("ul");
        ul.className = "clean";
        dlg.choices.commands.forEach((cmd, idx) => {
          const li = document.createElement("li");
          li.textContent = `[${idx}] ${cmd}`;
          ul.appendChild(li);
        });
        dialogueBox.appendChild(ul);
      }
      if (!dlg.text && !dlg.choices) {
        dialogueBox.textContent = "Sin diálogo activo.";
      }
    }

    async function poll() {
      if (paused || inFlight) return;
      inFlight = true;
      try {
        const r = Number(radiusSelect.value || 14);
        const resp = await fetch(`/dashboard/snapshot?radius=${encodeURIComponent(r)}`);
        const data = await resp.json();
        renderSnapshot(data);
      } catch (err) {
        connBadge.className = "badge err";
        connBadge.textContent = "Error HTTP";
        errorBanner.style.display = "block";
        errorBanner.textContent = String(err);
      } finally {
        inFlight = false;
      }
    }

    poll();
    setInterval(poll, 600);
  </script>
</body>
</html>
"""
