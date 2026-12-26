**English** &middot; [Русский](ru/animation-storyboard.md) &middot; [中文](zh/animation-storyboard.md)

# Animation Storyboard — Duty Window Cyclops × `frello`

A calm, minimalist literary-editorial animation plan (New Yorker / Fitzcarraldo Editions ink aesthetic + single accent color `#0D5CAB` / `#2E80D6`). **Logo #20 stays untouched.**

## Visual Rules (All Keyframes — 2-Ink Risograph System)
- **Light ground & ink:** archival paper `#F7F6F2`, ink `#111111`.
- **Dark ground & ink:** charcoal `#0D1117`, chalk line `#E6EDF3`.
- **Spot Ink 1 — Fitzcarraldo Blue (`#0D5CAB` / `#2E80D6`):** physics, proof tiles, `17.0×` metrics, `sealed` stamp, logo #20 datum bar.
- **Spot Ink 2 — Cyclops Coral (`#E86A68`):** strictly reserved for the Duty Window cyclops mascot (living agency & warmth; never used for charts, prose, or UI chrome).
- **Mascot:** Duty Window cyclops (round fluffy silhouette, one giant expressive circular eye, curved eyebrow, no mouth, no horns, stubby limbs).
- **Zero:** extra text, 3D shading, neon glow, glossy gradients, borders.

## Scene 1 — "One Tile Instead of a Board" (6–8 sec)
- **Keyframe A (Start):** Cyclops stands calmly beside a towering, wobbling heap of blank paper cards and crumpled sticky notes. Eye looks up, mildly unimpressed.
- **Keyframe B (Mid):** Cyclops gently pulls ONE crisp solid Fitzcarraldo Blue rectangular tile (`#0D5CAB`) from the bottom — the pile stays frozen behind it.
- **Keyframe C (End):** Matches `assets/cyclops-story-light.jpg` / `assets/cyclops-story-dark.jpg` — cyclops walks calmly into open negative space holding the single blue tile.

## Scene 2 — "No Proof, No Seal" (5–6 sec)
- **Keyframe A (Start):** Cyclops holds a small wooden square stamp poised above a blank index card.
- **Keyframe B (Mid):** Gentle downward press; tiny ink contact moment.
- **Keyframe C (End):** Matches `assets/cyclops-colophon-light.jpg` / `assets/cyclops-colophon-dark.jpg` — stamp lifts slightly, revealing ONE crisp solid blue square seal on the card.

## Scene 3 — "Transitive Stale Cascade" (6 sec, future)
- **Keyframe A (Start):** Three neat blue tiles aligned in a horizontal line; cyclops watches calmly from the left.
- **Keyframe B (Mid):** First tile flickers hollow (outline only); a subtle hairline wave travels across the second tile.
- **Keyframe C (End):** Downstream tiles turn hollow ink outlines (stale) while the cyclops picks up the first tile to re-verify.

## Pipeline (Next Step)
1. Generate missing mid-keyframes (`B`) via Nano Banana referencing `A` and `C`.
2. Animate `A -> B -> C` via I2V (`vidgen` / Wan 2.2 on `owl`).
3. Keep raw loops silent, small (`.mp4` / `.webp`), and opt-in for GitHub Release notes or docs.
