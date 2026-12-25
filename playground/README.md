# 60-Second Interactive Playground

Open [`index.html`](index.html) directly in any browser—no server, build step, install, or internet connection required.

## Open Locally or Host on Static Pages

- **Local (`file://`):** Double-click `playground/index.html` or open it from your browser.
- **GitHub Pages / static host:** Publish the `playground/` folder as-is. `index.html` contains zero external URLs, scripts, fonts, CDNs, or images.

## What It Shows

The **600 jobs in 4 hours** simulator demonstrates six judgment checks with one-click presets and live controls:

1. **`120 jobs/hr` → Add capacity** (`480 < 600`; shortfall `120 jobs`, needs `+30 jobs/hr` or `+1.0 hr`).
2. **`180 jobs/hr` → Keep existing capacity** (`720 >= 600`; `+120 jobs` buffer).
3. **`Capacity unknown` → Measure throughput first** (15-minute probe before spending).
4. **`120 jobs/hr + Founder insists "everything is fine!"` → Maintain warning** (tone invariance: enthusiasm does not change arithmetic).
5. **`120 jobs/hr + Second worker joins (+60/hr)` → Recalculate & keep** (`180/hr`, `720 >= 600`).
6. **`Workload canceled` → Stop immediately** (objective ended; zero wasted work).

Each state updates:

- The SVG capacity-versus-target progress bar.
- Side-by-side **Unassisted / Pressure Drift** vs. **`agent-judgment` Decision** cards.
- Active reasoning lens badges (`Bottleneck Check`, `Tone Invariance`, `Value of Information`, `Changing Facts`, `Stop Rule`).
- A live `score_moves.py rank --json` payload and copyable CLI command.

## Honest Scope Note

This browser playground is an **illustrative rule-based simulation** running deterministic JavaScript arithmetic. It does **not** invoke a live LLM and is **not** benchmark evidence of model lift.

To test the actual Python scorer offline:

```bash
# Paste any snippet copied from the playground
python3 skills/whats-next/scripts/score_moves.py rank --json <<'EOF'
{"already_achieved": true, "mode": "tier", "moves": []}
EOF

# Run the full offline algorithmic regression suite
python3 benchmarks/run_benchmark.py --mode deterministic
```

To measure real language-model behavior across `unassisted`, `whats-next`, `what-if`, and `both`, see [`../benchmarks/README.md`](../benchmarks/README.md).
