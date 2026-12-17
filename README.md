# Fantasy-System
Fantasy football

## D.N.A. development

The initial evidence-first recommendation explanation engine is in `dna/intelligence.py`.
See [the comprehensive football intelligence specification](docs/DNA_COMPREHENSIVE_FOOTBALL_INTELLIGENCE.md)
for required evidence, waiver-wire review, safety rules, and acceptance criteria. See also
[the injury, usage, game-script, and divisional intelligence specification](docs/INJURY_USAGE_GAME_SCRIPT_DIVISIONAL_INTELLIGENCE.md), and
[the Player-to-Team Cascade Engine specification](docs/PLAYER_TO_TEAM_CASCADE_ENGINE.md), and
[the Live Football Event Intelligence specification](docs/LIVE_FOOTBALL_EVENT_INTELLIGENCE.md).

Run the unit tests with:

```bash
python -m unittest discover -s tests -v
```

This is an initial decision-reporting foundation, not a live data integration. NFL,
weather, fantasy-provider, standings, and waiver feeds must be connected and tested
before the system can claim current or autonomous monitoring.
