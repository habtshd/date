# 3D games (`/game3d`)

Two games, 1000 levels each, inside the Agar Mini App. They load only when the player
opens the 3D card, so the 2D game stays light.

- **ቤት መሥራት (house)** — 100 houses × 10 steps. Read the plan, raise the walls, furnish
  rooms from memory, place the kitchen from written clues, wire the lights, spot what
  changed, and hand the finished house over.
- **የቡና ሥነ ሥርዓት (coffee)** — 100 ceremonies × 10 steps. Lay out the mat, pick, roast,
  pass the aroma, pound, boil the jebena, and serve abol, tona and bereka to the guests.

## Files

| File | What it holds |
| --- | --- |
| `levels.mjs` | All level generation — pure logic, no three.js and no DOM, so Node can test it |
| `engine.mjs` | Renderer, sky, camera rig (orbit / walk), touch input, tweens, particles |
| `props.mjs` | Canvas textures, ceremony tools (jebena, mesob, mukecha…), the people, item meshes |
| `wares.mjs` | Jebena, sini, rekebot, mukecha, brazier, pan and coffee beans |
| `surfaces.mjs` | Painted colour, relief and shine: pottery, wood, iron, soil, plaster, cloth, floors, stone, roofing |
| `furniture.mjs` | Every house furniture piece, modelled in code |
| `meadow.mjs` | Swaying grass, ketema, adey abeba flowers, trees, enset and bushes |
| `house.mjs` | Floors, walls with real doors and windows, roof, garden, the ways to look at a house |
| `house-game.mjs`, `coffee-game.mjs` | The ten kinds of level for each game |
| `hud.mjs`, `game.css` | Everything drawn on top of the picture |
| `guides.mjs` | Amharic how-to-play text for every step (the pop-up and the ❓ button) |
| `app.mjs` | Level map, running a level, progress, coins |
| `sfx.mjs` | Sound, made in the browser |

Generated, committed, not edited by hand:

- `vendor/three.min.mjs` — only the parts of three.js the games use (~150 KB gzipped)
- `assets/people.bin` — the people, modelled in Blender (~1.4 MB). Rebuild with `blender -b -P scripts/build-people.py` (needs the MPFB add-on from extensions.blender.org)
- `assets/models.bin` — Kenney's CC0 models, welded and quantized into one file (~105 KB gzipped)

## Rebuilding the generated files

Only needed to upgrade three.js or add a model:

```sh
cd backend
npm i --no-save three@0.188.0 esbuild
node scripts/build-game-assets.mjs <folder of .glb files> [more folders]
```

## Models

Furniture, buildings and nature are **Kenney** kits (<https://kenney.nl>), CC0 1.0 —
free for commercial use, credit welcome but not required. The GLB copies came from
<https://github.com/JerryTheFly/pillowfort-store>. The coffee tools and the people are
built in code in `props.mjs`, because no free pack has a jebena or a habesha kemis.

## Tests

`node test-standalone/game-levels.test.mjs` builds all 2000 levels and checks that each
one is valid and solvable: nothing overlaps or leaves the room, every clue puzzle has
exactly one answer, every wiring puzzle can be finished but is not already finished,
and progress never loses a star.
