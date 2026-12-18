# Moon Garden · Koi

A live 3D wallpaper for Lively Wallpaper, built around the yin-yang symbol (the taijitu).

- **The pond is the symbol.** Its floor is split by the S-curve into black (yin) and white
  (yang), and it turns, because yin and yang are always flowing into each other.
- **The koi are the two dots**, the "seed of the opposite": a white porcelain koi swims in
  the black half and a black one in the white half, chasing each other's tail round the circle.
- **Black, white and grey**, like an ink painting. Only the cherry tree keeps its colour.
  The moon is black with a white glow, and the birds are white: each the opposite of what
  you expect.
- **Behind it**, a misty valley: terraced hills with pines, and a village of fourteen
  buildings, no two alike, joined by stone paths, with smoke rising from the chimneys.
- **Real surfaces.** Plaster, timber, stone, ground, gravel and bark use photo scans of real
  materials (Poly Haven, CC0), and the rocks round the pond are scanned mossy rocks.

## Install in Lively
Easiest, and it updates itself: in Lively click **+** and paste
**https://sullivanjjost.github.io/ying-yang/**

Or offline: drag `MoonGardenKoi.zip` onto the Lively window (no need to unzip it).

Then turn on mouse input: **Settings → Wallpaper → Wallpaper Input → Mouse**.
Everything it needs is in the folder (Three.js included), so it works offline.

## What you can do
- **Move the mouse:** the camera drifts with you and the water stirs where you point.
- **Click the pond:** drop food. The nearest koi leaves the circle to eat, then swims back.
- **Click anywhere:** a gust of wind shakes petals off the cherry tree.

## Tweaking
Open `main.js` and edit `CONFIG` at the top:
- `maxFps: 30` halves GPU use (good for laptops); `maxPixelRatio: 1` helps too.
- `yinYangTurnSpeed`, `koiSize`, `koiColors`, `birds`, `fallingPetals`, `blossomColors`.

## Made in Blender
- `tools/build_koi.py` sculpts the koi: a full body, long pleated "butterfly" fins with
  ragged edges, a long two-lobed tail and curling whiskers. The scales and the swimming
  are added in the wallpaper.
- `tools/build_village.py` builds the fourteen buildings: a merchant house, a thatched
  farmhouse, two Huizhou houses with stepped white firewalls, a longhouse, an octagonal
  pagoda, a drum tower, a hexagonal pavilion, a courtyard compound, a stilt house, a
  temple hall, a row of terraced houses, a square tower and a granary. Roof tiles, tile
  ends, lattice, posts and beams are real geometry, and grime and eave shadows are baked in.

To change one, edit the script and run it with Blender:

    blender --background --python tools/build_koi.py
    blender --background --python tools/build_village.py

## Files
- `index.html` – page, import map for Three.js
- `style.css` – full-screen canvas, fade-in, error box
- `main.js` – the whole scene, in labelled sections
- `LivelyInfo.json`, `thumbnail.jpg` – Lively's listing info
- `assets/` – models and textures (see `ASSET_SOURCES.md`)
- `lib/` – Three.js 0.170.0 (MIT), bundled so nothing loads from the internet
