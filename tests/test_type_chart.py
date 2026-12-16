from __future__ import annotations

from pathlib import Path

from anil_bot.knowledge.type_chart import TypeChart
from anil_bot.models import BattleMoveSummary, BattleState, BattlerSummary


def test_pbs_types_loaded_and_effectiveness() -> None:
    pbs_path = Path(r"E:\PokemonAñil IA\Pokemon Anil v4.14\PBS\types.txt")
    chart = TypeChart(types_path=pbs_path)
    assert len(chart.types) >= 18
    assert chart.effectiveness("FIRE", ["GRASS"]) == 2.0
    assert chart.effectiveness("GROUND", ["FLYING"]) == 0.0
    assert chart.effectiveness("WATER", ["ROCK", "GROUND"]) == 4.0
    assert chart.effectiveness("NORMAL", ["GHOST"]) == 0.0
    assert chart.effectiveness("GRASS", ["WATER", "GROUND"]) == 4.0


def test_enrich_battle_computes_stab_and_effectiveness() -> None:
    chart = TypeChart()
    battle = BattleState(
        in_battle=True,
        phase="fight_menu",
        wild=True,
        player_active=[
            BattlerSummary(
                index=0,
                name="Charmander",
                species="CHARMANDER",
                level=10,
                hp=30,
                total_hp=30,
                types=["FIRE"],
                moves=[
                    BattleMoveSummary(slot=0, id="SCRATCH", name="Arañazo", type="NORMAL", category="physical", power=40, pp=35, total_pp=35),
                    BattleMoveSummary(slot=1, id="EMBER", name="Ascuas", type="FIRE", category="special", power=40, pp=25, total_pp=25),
                    BattleMoveSummary(slot=2, id="GROWL", name="Gruñido", type="NORMAL", category="status", power=0, pp=40, total_pp=40),
                ],
            )
        ],
        opponent_active=[
            BattlerSummary(
                index=1,
                name="Bulbasaur",
                species="BULBASAUR",
                level=10,
                hp=32,
                total_hp=32,
                types=["GRASS", "POISON"],
            )
        ],
    )
    enriched = chart.enrich_battle(battle)
    moves = enriched.player_active[0].moves
    assert moves[0].stab is False
    assert moves[0].effectiveness == 1.0
    assert moves[1].stab is True
    assert moves[1].effectiveness == 2.0
    assert moves[2].effectiveness == 1.0
