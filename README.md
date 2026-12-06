# Fantasy-System
Fantasy football

## D.N.A. development

The initial evidence-first recommendation explanation engine is in `dna/intelligence.py`.
See [the comprehensive football intelligence specification](docs/DNA_COMPREHENSIVE_FOOTBALL_INTELLIGENCE.md)
for required evidence, waiver-wire review, safety rules, and acceptance criteria.

Run the unit tests with:

```bash
python -m unittest discover -s tests -v
```

This is an initial decision-reporting foundation, not a live data integration. NFL,
weather, fantasy-provider, standings, and waiver feeds must be connected and tested
before the system can claim current or autonomous monitoring.
