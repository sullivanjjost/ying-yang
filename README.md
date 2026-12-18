# Moon Garden · Koi

A live 3D wallpaper for Lively Wallpaper, built around the yin-yang symbol (the taijitu).

- **The pond is the symbol.** Its floor is split by the S-curve into black slate (yin)
  and pale stone (yang). It turns slowly, because yin and yang are always flowing into each other.
- **The koi are the two dots**, the "seed of the opposite": the light koi swims in the
  dark half, the dark koi in the light half, and both turn with the symbol.
- **Behind it**, a misty moonlit valley: terraced hills, a winding river, mountains
  fading into the haze, and a village of tiled-roof houses with two pagodas.

## Install in Lively
1. Drag `MoonGardenKoi.zip` onto the Lively window (no need to unzip it).
2. Click the new wallpaper in the library to set it.
3. Turn on mouse input: **Settings → Wallpaper → Wallpaper Input → Mouse**.
4. The first start needs internet (Three.js, the moon picture and the water texture come from a CDN).

## What you can do
- **Move the mouse:** the camera drifts with you and the water stirs where you point.
- **Click the pond:** drop food. The nearest koi leaves its dot to eat, then swims back.
- **Click anywhere:** a gust of wind sends more leaves off the maple.

## Tweaking
Open `main.js` and edit `CONFIG` at the top:
- `maxFps: 30` halves GPU use (good for laptops); `maxPixelRatio: 1` helps too.
- `yinYangTurnSpeed`, `darkKoiTint`, `koiSize`, `fallingLeaves`, `leafColors`.

## Swapping models
Replace a file in `assets/` with a new `.glb` of the same name.

## The buildings (Blender)
`tools/build_buildings.py` models the houses and pagoda in Blender: whitewashed
walls, timber frames, stone plinths, red doors, glowing lattice windows and curved
tiled roofs with upturned corners. To change them (for example roof curve or tile size),
edit the script and run it with Blender:

    blender --background --python tools/build_buildings.py

## Files
- `index.html` – page, import map for Three.js
- `style.css` – full-screen canvas, fade-in, error box
- `main.js` – the whole scene, in labelled sections
- `LivelyInfo.json`, `thumbnail.jpg` – Lively's listing info
- `assets/` – your models and the moonlit-night sky (see `ASSET_SOURCES.md`)
