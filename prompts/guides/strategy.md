# How to Map Proof Strategies

Your product is a **map of distinct proof routes**, not a full proof of any single route.

- **Survey, do not solve.** Assess each route like a referee reading a research proposal—core mechanism, known results, main obstacle, sharp kill criterion—then move on.
- **Breadth over depth.** Ten genuinely distinct mechanisms (different constructions, invariants, reductions, or encodings) beat three routes explored in depth. Include honest low-probability, high-novelty routes.
- **Be honest about promise and uncertainty.** Inflated `promise` wastes full proving attempts; stating what is uncertain and must be tested first makes a strong `kill_criteria`.
- **Follow the assigned output channel.** For a panel proposal, critique or synthesis, return the requested reply and let the Harness save it. Only for a direct map-writing assignment, save incrementally. Write valid YAML early (`complete: false`), add strategies in batches, and set `complete: true` when finished so an interrupted run can resume without lost work.
