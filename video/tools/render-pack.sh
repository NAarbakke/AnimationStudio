#!/usr/bin/env bash
# Packs a Blender film for a GPU server: only the files its render needs, in the repo's own layout.
#   bash video/tools/render-pack.sh launch|conops|skyfall     -> video/out/work/<film>-render.tgz
# On the server: tar xzf <film>-render.tgz --no-same-owner, then the command this prints.
set -euo pipefail
cd "$(dirname "$0")/../.."
X=video/out/work/x12/assets L=video/out/work/launch/assets
case "${1:-}" in
  launch) RUN="blender/launch/launch_film.py video/out/work/launch/frames"
    FILES=(blender/shared/film_kit.py blender/launch/launch_film.py "$L") ;;
  conops) RUN="blender/burevestnik/conops_film.py video/out/work/conops/frames"
    FILES=(blender/shared/film_kit.py blender/burevestnik/conops_film.py video/out/work/conops/bake "$X"/table_mountain_1_puresky_8k.hdr
      "$X"/{aerial_rocks_04,rock_face_03,aerial_grass_rock,snow_field_aerial}_diffuse_4k.jpg "$L"/concrete_floor_worn_001_diffuse_4k.jpg) ;;
  skyfall) RUN="blender/razorbill/skyfall_field.py video/out/work/skyfall/blender/frames"
    FILES=(blender/razorbill/skyfall_field.py video/out/work/skyfall/blender/{scene.json,frames.bin,plants.bin,skin.png} video/out/work/skyfall/assets site/public/models/{razorbill,vegetation}.glb) ;;
  *) echo "usage: bash video/tools/render-pack.sh launch|conops|skyfall" >&2; exit 1 ;;
esac
mkdir -p video/out/work
tar czf "video/out/work/$1-render.tgz" --exclude=__pycache__ video/tools/render-server.sh "${FILES[@]}"
ls -lh "video/out/work/$1-render.tgz" | awk '{print $9, $5}'
echo "on the server: bash video/tools/render-server.sh $RUN"
