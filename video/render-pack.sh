#!/usr/bin/env bash
# Packs a Blender film for a GPU server: only the files its render needs, in the repo's own layout.
#   bash video/render-pack.sh launch|conops|skyfall     -> video/out/<film>-render.tgz
# On the server: tar xzf <film>-render.tgz --no-same-owner, then the command this prints.
set -euo pipefail
cd "$(dirname "$0")/.."
X=video/out/x12-work/assets L=video/out/launch-work/assets
case "${1:-}" in
  launch) RUN="blender/launch/launch_film.py video/out/launch-work/frames"
    FILES=(blender/film_kit.py blender/launch/launch_film.py "$L") ;;
  conops) RUN="blender/burevestnik/conops_film.py video/out/conops-work/frames"
    FILES=(blender/film_kit.py blender/burevestnik/conops_film.py video/out/conops-work/bake "$X"/table_mountain_1_puresky_8k.hdr
      "$X"/{aerial_rocks_04,rock_face_03,aerial_grass_rock,snow_field_aerial}_diffuse_4k.jpg "$L"/concrete_floor_worn_001_diffuse_4k.jpg) ;;
  skyfall) RUN="blender/razorbill/skyfall_field.py video/out/skyfall-work/blender/frames"
    FILES=(blender/razorbill/skyfall_field.py video/out/skyfall-work/blender/{scene.json,frames.bin,plants.bin,skin.png} video/out/skyfall-work/assets site/public/models/{razorbill,vegetation}.glb) ;;
  *) echo "usage: bash video/render-pack.sh launch|conops|skyfall" >&2; exit 1 ;;
esac
tar czf "video/out/$1-render.tgz" --exclude=__pycache__ video/render-server.sh "${FILES[@]}"
ls -lh "video/out/$1-render.tgz" | awk '{print $9, $5}'
echo "on the server: bash video/render-server.sh $RUN"
