from __future__ import annotations

import os
from pathlib import Path

from anil_bot.models import BattleState


def _default_pbs_types_path() -> Path:
    env_path = os.environ.get("ANIL_PBS_TYPES")
    if env_path:
        return Path(env_path)
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root.parent / "Pokemon Anil v4.14" / "PBS" / "types.txt"


_FALLBACK_DEFENSE_CHART: dict[str, dict[str, set[str]]] = {
    "NORMAL": {"weak": {"FIGHTING"}, "res": set(), "imm": {"GHOST"}},
    "FIGHTING": {"weak": {"FLYING", "PSYCHIC", "FAIRY"}, "res": {"ROCK", "BUG", "DARK"}, "imm": set()},
    "FLYING": {"weak": {"ROCK", "ELECTRIC", "ICE"}, "res": {"FIGHTING", "BUG", "GRASS"}, "imm": {"GROUND"}},
    "POISON": {"weak": {"GROUND", "PSYCHIC"}, "res": {"FIGHTING", "POISON", "BUG", "GRASS", "FAIRY"}, "imm": set()},
    "GROUND": {"weak": {"WATER", "GRASS", "ICE"}, "res": {"POISON", "ROCK"}, "imm": {"ELECTRIC"}},
    "ROCK": {"weak": {"FIGHTING", "GROUND", "STEEL", "WATER", "GRASS"}, "res": {"NORMAL", "FLYING", "POISON", "FIRE"}, "imm": set()},
    "BUG": {"weak": {"FLYING", "ROCK", "FIRE"}, "res": {"FIGHTING", "GROUND", "GRASS"}, "imm": set()},
    "GHOST": {"weak": {"GHOST", "DARK"}, "res": {"POISON", "BUG"}, "imm": {"NORMAL", "FIGHTING"}},
    "STEEL": {
        "weak": {"FIGHTING", "GROUND", "FIRE"},
        "res": {"NORMAL", "FLYING", "ROCK", "BUG", "STEEL", "GRASS", "PSYCHIC", "ICE", "DRAGON", "FAIRY"},
        "imm": {"POISON"},
    },
    "FIRE": {"weak": {"GROUND", "ROCK", "WATER"}, "res": {"BUG", "STEEL", "FIRE", "GRASS", "ICE", "FAIRY"}, "imm": set()},
    "WATER": {"weak": {"GRASS", "ELECTRIC"}, "res": {"STEEL", "FIRE", "WATER", "ICE"}, "imm": set()},
    "GRASS": {"weak": {"FLYING", "POISON", "BUG", "FIRE", "ICE"}, "res": {"GROUND", "WATER", "GRASS", "ELECTRIC"}, "imm": set()},
    "ELECTRIC": {"weak": {"GROUND"}, "res": {"FLYING", "STEEL", "ELECTRIC"}, "imm": set()},
    "PSYCHIC": {"weak": {"BUG", "GHOST", "DARK"}, "res": {"FIGHTING", "PSYCHIC"}, "imm": set()},
    "ICE": {"weak": {"FIGHTING", "ROCK", "STEEL", "FIRE"}, "res": {"ICE"}, "imm": set()},
    "DRAGON": {"weak": {"ICE", "DRAGON", "FAIRY"}, "res": {"FIRE", "WATER", "GRASS", "ELECTRIC"}, "imm": set()},
    "DARK": {"weak": {"FIGHTING", "BUG", "FAIRY"}, "res": {"GHOST", "DARK"}, "imm": {"PSYCHIC"}},
    "FAIRY": {"weak": {"POISON", "STEEL"}, "res": {"FIGHTING", "BUG", "DARK"}, "imm": {"DRAGON"}},
}


class TypeChart:
    """Pokémon type effectiveness calculator loaded from Essentials PBS/types.txt."""

    def __init__(self, types_path: Path | None = None) -> None:
        self._defense: dict[str, dict[str, set[str]]] = {}
        path = types_path or _default_pbs_types_path()
        if path.exists():
            self._load_pbs(path)
        else:
            self._defense = {
                t: {k: set(v) for k, v in rels.items()}
                for t, rels in _FALLBACK_DEFENSE_CHART.items()
            }

    def _load_pbs(self, path: Path) -> None:
        current: str | None = None
        for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                current = line[1:-1].strip().upper()
                self._defense.setdefault(current, {"weak": set(), "res": set(), "imm": set()})
                continue
            if current is None or "=" not in line:
                continue
            key, val = [part.strip() for part in line.split("=", 1)]
            entries = {item.strip().upper() for item in val.split(",") if item.strip()}
            if key == "Weaknesses":
                self._defense[current]["weak"].update(entries)
            elif key == "Resistances":
                self._defense[current]["res"].update(entries)
            elif key == "Immunities":
                self._defense[current]["imm"].update(entries)

    @property
    def types(self) -> list[str]:
        return sorted(self._defense.keys())

    def effectiveness(self, move_type: str, defender_types: list[str]) -> float:
        atk = move_type.strip().upper()
        mult = 1.0
        for raw_def in defender_types:
            dt = raw_def.strip().upper()
            rels = self._defense.get(dt)
            if not rels:
                continue
            if atk in rels["imm"]:
                return 0.0
            if atk in rels["weak"]:
                mult *= 2.0
            elif atk in rels["res"]:
                mult *= 0.5
        return mult

    def enrich_battle(self, battle: BattleState) -> BattleState:
        """Annotate active player moves with STAB and effectiveness against the first opponent."""
        if not battle.opponent_active:
            return battle
        target_types = battle.opponent_active[0].types
        enriched = battle.model_copy(deep=True)
        for battler in enriched.player_active:
            user_types = {t.upper() for t in battler.types}
            for mv in battler.moves:
                mv_type = mv.type.upper()
                mv.stab = mv_type in user_types
                if mv.category == "status":
                    mv.effectiveness = 1.0
                else:
                    mv.effectiveness = self.effectiveness(mv_type, target_types)
        return enriched
