from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Any

import httpx

ANSI_RESET = "\x1b[0m"
ANSI_CLEAR = "\x1b[2J\x1b[H"
TILE_COLORS = {
    "@": "\x1b[96;1m",   # bright cyan
    "W": "\x1b[93;1m",   # yellow
    "E": "\x1b[92;1m",   # green
    "G": "\x1b[32m",     # emerald
    "~": "\x1b[94m",     # blue
    "L": "\x1b[33m",     # orange/amber
    ".": "\x1b[90m",     # dim gray
    "#": "\x1b[38;5;238m",
}


def colorize_ascii(ascii_map: str) -> str:
    if not ascii_map:
        return "(sin mapa activo)"
    out_lines: list[str] = []
    for idx, line in enumerate(ascii_map.splitlines()):
        if idx < 2:
            out_lines.append(f"\x1b[90m{line}{ANSI_RESET}")
            continue
        prefix = line[:4]
        body = line[4:]
        colored = [f"{TILE_COLORS.get(ch, '')}{ch}{ANSI_RESET}" for ch in body]
        out_lines.append(f"\x1b[90m{prefix}{ANSI_RESET}{''.join(colored)}")
    return "\n".join(out_lines)


def format_snapshot(data: dict[str, Any]) -> str:
    lines: list[str] = []
    if not data.get("ok"):
        lines.append(f"[DESCONECTADO] {data.get('error', 'Sin respuesta del servidor')}")
    else:
        st = data.get("state") or {}
        pl = st.get("player")
        if pl:
            lines.append(
                f"=== {pl.get('map_name')} (#{pl.get('map_id')}) "
                f"({pl.get('x')},{pl.get('y')}) {pl.get('dir_name')} | "
                f"Modo: {st.get('mode')} | Medallas: {pl.get('badges')} | Cap: {pl.get('level_cap')} ==="
            )
        else:
            lines.append(f"=== Escena: {st.get('scene')} | Modo: {st.get('mode')} ===")

        lines.append(colorize_ascii(data.get("ascii_map") or ""))
        frontiers = data.get("frontiers") or {}
        if frontiers:
            f_txt = "  ".join(f"{k[0].upper()}:{tuple(v)}" for k, v in frontiers.items())
            lines.append(f"Fronteras: {f_txt}")

        party = st.get("party") or []
        if party:
            p_txt = " | ".join(
                f"{p['name']} Nv.{p['level']} {p['hp']}/{p['total_hp']} ({p['status']})"
                for p in party
            )
            lines.append(f"Equipo: {p_txt}")

        dlg = st.get("dialogue") or {}
        if dlg.get("text"):
            lines.append(f"Diálogo: {dlg['text']}")

    agent = data.get("agent") or {}
    if agent:
        lines.append(
            f"Agente [Turno {agent.get('turn_count', 0)} | Atasco {agent.get('stuck_counter', 0)}]: "
            f"{agent.get('current_goal', '')}"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Live separate-terminal ASCII map viewer for Pokémon Añil AI.")
    parser.add_argument("--url", default=os.environ.get("ANIL_SERVER_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--radius", type=int, default=14)
    args = parser.parse_args()

    if sys.platform == "win32":
        os.system("")  # Enable ANSI VT sequences on Windows PowerShell / cmd

    base = args.url.rstrip("/")
    with httpx.Client(base_url=base, timeout=3.0) as client:
        try:
            while True:
                try:
                    resp = client.get("/dashboard/snapshot", params={"radius": args.radius})
                    payload = resp.json()
                except Exception as exc:
                    payload = {"ok": False, "error": f"No conecta con {base}: {exc}"}
                sys.stdout.write(ANSI_CLEAR + format_snapshot(payload) + "\n")
                sys.stdout.flush()
                time.sleep(max(0.15, args.interval))
        except KeyboardInterrupt:
            print("\nVisor detenido.")


if __name__ == "__main__":
    main()
