from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from anil_bot.models import EventSummary, GameState

DEFAULT_GOAL = "Avanzar en Pokémon Añil (Modo Completo) hablando con NPCs, leyendo pistas y explorando salidas nuevas."


def _norm_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip().casefold()


def _strict_name_match(query: str, candidate: str) -> int:
    """Return match score (2=exact, 1=word-boundary substring, 0=no match).

    Word-boundary checking prevents 'Ruta 2' from falsely matching 'Ruta 22'.
    """
    q = _norm_text(query)
    c = _norm_text(candidate)
    if not q or not c:
        return 0
    if q == c:
        return 2
    pattern = rf"(?<![a-z0-9]){re.escape(q)}(?![a-z0-9])"
    if re.search(pattern, c):
        return 1
    return 0


class AgentMemory(BaseModel):
    """Persistent short-term & strategic memory for the hierarchical agent."""

    current_goal: str = DEFAULT_GOAL
    subgoals: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    recent_actions: list[dict[str, Any]] = Field(default_factory=list)
    dialogue_log: list[dict[str, Any]] = Field(default_factory=list)
    talked_events: list[str] = Field(default_factory=list)
    visited_warps: dict[str, str] = Field(default_factory=dict)
    world_graph: dict[str, dict[str, Any]] = Field(default_factory=dict)
    last_pos: list[int] | None = None
    user_hint: str | None = None
    active_directive: str | None = None
    directive_turns_left: int = 0
    quest_journal: list[str] = Field(default_factory=list)
    thought_log: list[dict[str, Any]] = Field(default_factory=list)
    turns_on_current_goal: int = 0
    pending_clue_replan: bool = False
    last_signature: str | None = None
    stuck_counter: int = 0
    last_map_id: int | None = None
    last_badges: int | None = None
    last_in_trainer_battle: bool = False
    turn_count: int = 0

    @classmethod
    def load(cls, path: Path) -> AgentMemory:
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            mem = cls.model_validate(data)
            mem._backfill_world_graph_from_visited_warps()
            return mem
        except (OSError, json.JSONDecodeError, ValueError):
            return cls()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(
            json.dumps(self.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, path)

    def add_thought(self, source: str, summary: str) -> None:
        clean = re.sub(r"\s+", " ", (summary or "").strip())
        if not clean:
            return
        self.thought_log.append(
            {
                "turn": self.turn_count,
                "source": source,
                "summary": clean[:300],
            }
        )
        if len(self.thought_log) > 20:
            self.thought_log = self.thought_log[-20:]

    def set_directive(self, text: str, turns: int = 8, reset_goal: bool = False) -> None:
        clean = text.strip()
        if not clean:
            return
        if reset_goal:
            self.reset_goal(clean)
        self.active_directive = clean
        self.directive_turns_left = max(1, turns)
        self.user_hint = clean

    def clear_directive(self) -> None:
        self.active_directive = None
        self.directive_turns_left = 0

    def update_quest_journal(self, entries: list[str]) -> None:
        cleaned = [re.sub(r"\s+", " ", str(e)).strip()[:160] for e in entries if str(e).strip()]
        self.quest_journal = cleaned[:10]

    @staticmethod
    def build_signature(state: GameState) -> str:
        map_id = state.player.map_id if state.player else -1
        x = state.player.x if state.player else -1
        y = state.player.y if state.player else -1
        dlg = (state.dialogue.text or "")[:30]
        phase = state.battle.phase if state.battle else ""
        return f"{state.mode}:{phase}:{map_id}:{x}:{y}:{dlg}"

    def observe_state(self, state: GameState) -> list[str]:
        """Update trackers from observed state and return planner triggers."""
        triggers: list[str] = []
        self.turns_on_current_goal += 1

        if self.turn_count == 0 and not self.subgoals:
            triggers.append("initial")

        if self.user_hint:
            triggers.append("user_hint")

        if self.pending_clue_replan:
            triggers.append("new_clue_dialogue")

        if state.player is not None:
            if (
                self.last_map_id is not None
                and state.player.map_id != self.last_map_id
            ):
                triggers.append("map_changed")
                if self.last_pos is not None and len(self.last_pos) == 2:
                    self._ensure_map_node(state.player.map_id, state.player.map_name)
            self.last_map_id = state.player.map_id
            self.last_pos = [state.player.x, state.player.y]

            if self.last_badges is not None and state.player.badges > self.last_badges:
                triggers.append("badge_gained")
            self.last_badges = state.player.badges

        in_trainer = bool(state.mode == "battle" and state.battle and state.battle.trainer)
        if in_trainer and not self.last_in_trainer_battle:
            triggers.append("trainer_battle")
        self.last_in_trainer_battle = in_trainer

        sig = self.build_signature(state)
        if sig == self.last_signature:
            self.stuck_counter += 1
        else:
            self.stuck_counter = 0
        self.last_signature = sig

        if self.stuck_counter >= 3:
            triggers.append("stuck")

        if self.turns_on_current_goal >= 12:
            triggers.append("stale_goal")

        return triggers

    def record_action(self, tool_name: str, args: dict[str, Any], result_summary: str) -> None:
        self.recent_actions.append(
            {
                "turn": self.turn_count,
                "tool": tool_name,
                "args": args,
                "result": result_summary[:240],
            }
        )
        if len(self.recent_actions) > 12:
            self.recent_actions = self.recent_actions[-12:]

    def add_note(self, note: str) -> None:
        clean = note.strip()
        if not clean:
            return
        self.notes.append(clean[:400])
        if len(self.notes) > 15:
            self.notes = self.notes[-15:]

    def record_dialogue(self, map_id: int, map_name: str, texts: list[str]) -> bool:
        cleaned = [str(t).strip() for t in texts if str(t).strip()]
        if not cleaned:
            return False
        if self.dialogue_log and self.dialogue_log[-1].get("texts") == cleaned:
            return False
        self.dialogue_log.append(
            {
                "turn": self.turn_count,
                "map_id": map_id,
                "map_name": map_name,
                "texts": cleaned,
            }
        )
        if len(self.dialogue_log) > 40:
            self.dialogue_log = self.dialogue_log[-40:]
        joined_len = sum(len(t) for t in cleaned)
        if joined_len >= 25:
            self.pending_clue_replan = True
            return True
        return False

    def mark_talked(self, map_id: int, event_id: int) -> None:
        key = f"{map_id}:{event_id}"
        if key not in self.talked_events:
            self.talked_events.append(key)
            if len(self.talked_events) > 100:
                self.talked_events = self.talked_events[-100:]

    def has_talked(self, map_id: int, event_id: int) -> bool:
        return f"{map_id}:{event_id}" in self.talked_events

    def _ensure_map_node(self, map_id: int, map_name: str = "") -> dict[str, Any]:
        key = str(map_id)
        node = self.world_graph.get(key)
        if node is None:
            node = {
                "map_id": map_id,
                "name": map_name or f"Mapa #{map_id}",
                "warps": {},
                "landmarks": [],
            }
            self.world_graph[key] = node
        elif map_name and (not node.get("name") or str(node["name"]).startswith("Mapa #")):
            node["name"] = map_name
        node.setdefault("warps", {})
        node.setdefault("landmarks", [])
        return node

    def _backfill_world_graph_from_visited_warps(self) -> None:
        if not self.visited_warps:
            return
        for k, dest_label in self.visited_warps.items():
            if ":" not in k:
                continue
            from_str, ev_str = k.split(":", 1)
            try:
                from_map = int(from_str)
                ev_id = int(ev_str)
            except ValueError:
                continue
            m = re.match(r"^(.*?)\s*\(#(-?\d+)\)$", dest_label.strip())
            if m:
                to_name = m.group(1).strip()
                to_map = int(m.group(2))
            else:
                to_name = dest_label.strip()
                to_map = None
            from_node = self._ensure_map_node(from_map)
            w_key = str(ev_id)
            if w_key not in from_node["warps"]:
                from_node["warps"][w_key] = {
                    "event_id": ev_id,
                    "name": "",
                    "x": None,
                    "y": None,
                    "to_map": to_map,
                    "to_name": to_name,
                    "blocked_reason": None,
                }
            if to_map is not None:
                self._ensure_map_node(to_map, to_name)

    def observe_map_events(
        self,
        map_id: int,
        map_name: str,
        events: list[EventSummary],
    ) -> None:
        node = self._ensure_map_node(map_id, map_name)
        warps: dict[str, Any] = node["warps"]
        for ev in events:
            if not ev.is_warp:
                continue
            w_key = str(ev.id)
            existing = warps.get(w_key)
            known_to_map = ev.target_map_id if ev.target_map_id is not None else (
                existing.get("to_map") if existing else None
            )
            known_to_name = existing.get("to_name") if existing else None
            if known_to_name is None and known_to_map is not None:
                dest_node = self.world_graph.get(str(known_to_map))
                if dest_node and dest_node.get("name"):
                    known_to_name = dest_node["name"]
            warps[w_key] = {
                "event_id": ev.id,
                "name": ev.name or (existing.get("name", "") if existing else ""),
                "x": ev.x,
                "y": ev.y,
                "to_map": known_to_map,
                "to_name": known_to_name,
                "blocked_reason": existing.get("blocked_reason") if existing else None,
            }

    def record_warp(
        self,
        from_map_id: int,
        event_id: int,
        to_map_id: int,
        to_map_name: str,
        x: int | None = None,
        y: int | None = None,
        event_name: str = "",
        from_map_name: str = "",
    ) -> None:
        key = f"{from_map_id}:{event_id}"
        self.visited_warps[key] = f"{to_map_name} (#{to_map_id})"
        from_node = self._ensure_map_node(from_map_id, from_map_name)
        self._ensure_map_node(to_map_id, to_map_name)
        w_key = str(event_id)
        existing = from_node["warps"].get(w_key, {})
        from_node["warps"][w_key] = {
            "event_id": event_id,
            "name": event_name or existing.get("name", ""),
            "x": x if x is not None else existing.get("x"),
            "y": y if y is not None else existing.get("y"),
            "to_map": to_map_id,
            "to_name": to_map_name or existing.get("to_name"),
            "blocked_reason": None,
        }

    def record_border_transition(
        self,
        from_map_id: int,
        from_map_name: str,
        from_x: int,
        from_y: int,
        to_map_id: int,
        to_map_name: str,
    ) -> None:
        if from_map_id < 0 or from_map_id == to_map_id:
            return
        from_node = self._ensure_map_node(from_map_id, from_map_name)
        self._ensure_map_node(to_map_id, to_map_name)
        warps: dict[str, Any] = from_node["warps"]

        # Match closest known warp within Manhattan distance <= 2
        best_key: str | None = None
        best_dist = 999
        for w_key, w in warps.items():
            wx, wy = w.get("x"), w.get("y")
            if wx is None or wy is None:
                continue
            d = abs(int(wx) - from_x) + abs(int(wy) - from_y)
            if d <= 2 and d < best_dist:
                best_dist = d
                best_key = w_key

        if best_key is not None:
            w = warps[best_key]
            w["to_map"] = to_map_id
            w["to_name"] = to_map_name
            w["blocked_reason"] = None
            if w.get("event_id") is not None:
                self.visited_warps[f"{from_map_id}:{w['event_id']}"] = f"{to_map_name} (#{to_map_id})"
            return

        # Reuse an existing border entry heading to the same map or create a new synthetic warp
        for w_key, w in warps.items():
            if w.get("event_id") is None and w.get("to_map") == to_map_id:
                w["x"] = from_x
                w["y"] = from_y
                w["to_name"] = to_map_name
                w["blocked_reason"] = None
                return

        synth_key = f"border_{from_x}_{from_y}"
        warps[synth_key] = {
            "event_id": None,
            "name": f"Borde -> {to_map_name}",
            "x": from_x,
            "y": from_y,
            "to_map": to_map_id,
            "to_name": to_map_name,
            "blocked_reason": None,
        }

    def record_warp_blocked(self, map_id: int, event_id: int, reason: str, map_name: str = "") -> None:
        node = self._ensure_map_node(map_id, map_name)
        w_key = str(event_id)
        existing = node["warps"].get(w_key, {
            "event_id": event_id,
            "name": "",
            "x": None,
            "y": None,
            "to_map": None,
            "to_name": None,
        })
        existing["blocked_reason"] = reason.strip()[:120]
        node["warps"][w_key] = existing

    def record_landmark(
        self,
        map_id: int,
        map_name: str,
        label: str,
        x: int,
        y: int,
        kind: str = "note",
    ) -> None:
        clean_label = re.sub(r"\s+", " ", label).strip()[:80]
        if not clean_label:
            return
        node = self._ensure_map_node(map_id, map_name)
        landmarks: list[dict[str, Any]] = node["landmarks"]
        for lm in landmarks:
            if (lm.get("x") == x and lm.get("y") == y) or _norm_text(lm.get("label", "")) == _norm_text(clean_label):
                lm["label"] = clean_label
                lm["x"] = x
                lm["y"] = y
                lm["kind"] = kind
                return
        landmarks.append({"label": clean_label, "x": x, "y": y, "kind": kind})
        if len(landmarks) > 20:
            node["landmarks"] = landmarks[-20:]

    def find_route(self, from_map_id: int, target_query: str) -> dict[str, Any] | None:
        q = target_query.strip()
        if not q:
            return None

        # 1. Check landmarks on the current map first
        cur_node = self.world_graph.get(str(from_map_id))
        if cur_node:
            best_lm: tuple[int, dict[str, Any]] | None = None
            for lm in cur_node.get("landmarks", []):
                score = _strict_name_match(q, lm.get("label", ""))
                if score > 0 and (best_lm is None or score > best_lm[0]):
                    best_lm = (score, lm)
            if best_lm is not None:
                lm = best_lm[1]
                return {
                    "kind": "landmark",
                    "map_id": from_map_id,
                    "map_name": cur_node.get("name", f"Mapa #{from_map_id}"),
                    "label": lm["label"],
                    "x": lm["x"],
                    "y": lm["y"],
                }

        # 2. Resolve target map ID(s) across world_graph
        num_match = re.fullmatch(r"#?(-?\d+)", q)
        target_ids: list[tuple[int, int, str]] = []
        for k, node in self.world_graph.items():
            mid = int(node.get("map_id", int(k)))
            mname = str(node.get("name", f"Mapa #{mid}"))
            if num_match:
                if mid == int(num_match.group(1)):
                    target_ids.append((3, mid, mname))
            else:
                score = _strict_name_match(q, mname)
                if score > 0:
                    target_ids.append((score, mid, mname))

        target_ids.sort(key=lambda t: (-t[0], t[1]))
        if not target_ids:
            # Also check landmarks in OTHER maps so user can route to the map hosting that landmark
            for k, node in self.world_graph.items():
                mid = int(node.get("map_id", int(k)))
                mname = str(node.get("name", f"Mapa #{mid}"))
                for lm in node.get("landmarks", []):
                    score = _strict_name_match(q, lm.get("label", ""))
                    if score > 0:
                        target_ids.append((score, mid, mname))
            if not target_ids:
                return None

        target_set = {mid for _s, mid, _n in target_ids}
        if from_map_id in target_set:
            return {
                "kind": "already_there",
                "map_id": from_map_id,
                "map_name": (cur_node or {}).get("name", f"Mapa #{from_map_id}"),
            }

        # 3. Shortest path (BFS) over non-blocked warps
        queue: deque[tuple[int, list[dict[str, Any]]]] = deque([(from_map_id, [])])
        visited: set[int] = {from_map_id}
        while queue:
            cur_id, path = queue.popleft()
            node = self.world_graph.get(str(cur_id))
            if not node:
                continue
            from_name = str(node.get("name", f"Mapa #{cur_id}"))
            warps_sorted = sorted(
                node.get("warps", {}).values(),
                key=lambda w: (0 if w.get("x") is not None else 1, str(w.get("event_id"))),
            )
            for w in warps_sorted:
                if w.get("blocked_reason"):
                    continue
                to_map = w.get("to_map")
                if to_map is None:
                    continue
                to_map = int(to_map)
                to_name = w.get("to_name") or self.world_graph.get(str(to_map), {}).get("name") or f"Mapa #{to_map}"
                hop = {
                    "from_map": cur_id,
                    "from_name": from_name,
                    "event_id": w.get("event_id"),
                    "name": w.get("name", ""),
                    "x": w.get("x"),
                    "y": w.get("y"),
                    "to_map": to_map,
                    "to_name": to_name,
                }
                new_path = path + [hop]
                if to_map in target_set:
                    return {
                        "kind": "map_route",
                        "target_map_id": to_map,
                        "target_name": to_name,
                        "hops": new_path,
                    }
                if to_map not in visited:
                    visited.add(to_map)
                    queue.append((to_map, new_path))

        return None

    def summarize_world_graph(self, current_map_id: int | None) -> dict[str, Any]:
        cur_node = self.world_graph.get(str(current_map_id)) if current_map_id is not None else None
        cur_warps = []
        cur_landmarks = []
        if cur_node:
            for w in cur_node.get("warps", {}).values():
                cur_warps.append(
                    {
                        "event_id": w.get("event_id"),
                        "x": w.get("x"),
                        "y": w.get("y"),
                        "to_map": w.get("to_map"),
                        "to_name": w.get("to_name"),
                        "blocked": w.get("blocked_reason"),
                    }
                )
            cur_landmarks = list(cur_node.get("landmarks", []))

        connections: dict[str, list[str]] = {}
        for k, node in self.world_graph.items():
            mname = f"{node.get('name', 'Mapa')} (#{k})"
            dests: list[str] = []
            for w in node.get("warps", {}).values():
                if w.get("to_map") is None and not w.get("blocked_reason"):
                    continue
                d_label = (
                    f"{w.get('to_name') or '?'} (#{w.get('to_map')})"
                    if w.get("to_map") is not None
                    else f"ev {w.get('event_id')}"
                )
                if w.get("blocked_reason"):
                    d_label += f" [BLOQUEADO: {w['blocked_reason'][:45]}]"
                if d_label not in dests:
                    dests.append(d_label)
            if dests:
                connections[mname] = dests

        return {
            "current_map_warps": cur_warps[:20],
            "current_map_landmarks": cur_landmarks[:10],
            "known_connections": connections,
        }

    def known_warp_dest(self, map_id: int, event_id: int) -> str | None:
        return self.visited_warps.get(f"{map_id}:{event_id}")

    def reset_goal(self, new_hint: str | None = None) -> None:
        self.current_goal = DEFAULT_GOAL
        self.subgoals = []
        self.notes = []
        self.turns_on_current_goal = 0
        self.stuck_counter = 0
        self.pending_clue_replan = False
        if new_hint is not None:
            clean = new_hint.strip()
            self.user_hint = clean or None


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class AgentInbox:
    """Separate atomic inbox file (agent_inbox.json) for Human <-> Agent hints & questions.

    Keeping this separate from agent_state.json prevents AgentMemory.save() from
    overwriting hints submitted by the user via the dashboard mid-turn.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"pending_hints": [], "pending_question": None, "pending_answer": None}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Inbox root must be dict")
            data.setdefault("pending_hints", [])
            data.setdefault("pending_question", None)
            data.setdefault("pending_answer", None)
            return data
        except (OSError, json.JSONDecodeError, ValueError):
            return {"pending_hints": [], "pending_question": None, "pending_answer": None}

    def enqueue_hint(self, text: str, reset_goal: bool = True) -> dict[str, Any]:
        clean = text.strip()
        data = self._read()
        entry = {
            "id": uuid.uuid4().hex[:8],
            "text": clean,
            "reset_goal": bool(reset_goal),
            "ts": time.time(),
        }
        data["pending_hints"].append(entry)
        _atomic_write_json(self.path, data)
        return entry

    def consume_hints(self) -> list[dict[str, Any]]:
        data = self._read()
        hints = list(data.get("pending_hints") or [])
        if hints:
            data["pending_hints"] = []
            _atomic_write_json(self.path, data)
        return hints

    def post_question(self, question: str, reason: str, turn: int) -> dict[str, Any]:
        data = self._read()
        q = {
            "id": uuid.uuid4().hex[:8],
            "question": question.strip()[:500],
            "reason": reason.strip()[:300],
            "turn": int(turn),
            "ts": time.time(),
        }
        data["pending_question"] = q
        data["pending_answer"] = None
        _atomic_write_json(self.path, data)
        return q

    def submit_answer(self, answer: str, question_id: str | None = None) -> dict[str, Any]:
        data = self._read()
        pq = data.get("pending_question")
        qid = question_id or (pq.get("id") if isinstance(pq, dict) else None)
        ans = {
            "question_id": qid,
            "answer": answer.strip()[:400],
            "ts": time.time(),
        }
        data["pending_answer"] = ans
        data["pending_question"] = None
        _atomic_write_json(self.path, data)
        return ans

    def consume_answer(self, question_id: str) -> str | None:
        data = self._read()
        ans = data.get("pending_answer")
        if not isinstance(ans, dict):
            return None
        if ans.get("question_id") and ans["question_id"] != question_id:
            return None
        text = str(ans.get("answer") or "").strip()
        data["pending_answer"] = None
        _atomic_write_json(self.path, data)
        return text or None

    def get_snapshot(self) -> dict[str, Any]:
        data = self._read()
        return {
            "pending_hints_count": len(data.get("pending_hints") or []),
            "pending_question": data.get("pending_question"),
        }
