#!/bin/bash
# Saves the street map around Indiranagar in public/map, so that the page does not wait for another service.
# Run it only to refresh the copy. It needs the pmtiles tool: https://docs.protomaps.com/pmtiles/cli
#   web/save-map.sh 20261225     (a day listed on https://maps.protomaps.com/builds)
set -euo pipefail
day=${1:?Give the day of the Protomaps build, like 20261225}
area=77.6040,12.9422,77.6776,13.0146     # keep the same as AREA in src/tiles.ts
out="$(cd "$(dirname "$0")" && pwd)/public/map"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

file=${2:-$work/area.pmtiles}
[ -f "$file" ] || pmtiles extract "https://build.protomaps.com/$day.pmtiles" "$file" --bbox=$area --maxzoom=15 --download-threads=4

# Which pieces cover the area at each zoom. The page never zooms out further than 11.
python3 - $area > "$work/pieces" <<'EOF'
import math, sys
west, south, east, north = map(float, sys.argv[1].split(","))
for z in range(11, 16):
    n = 2 ** z
    column = lambda x: int((x + 180) / 360 * n)
    row = lambda y: int((1 - math.asinh(math.tan(math.radians(y))) / math.pi) / 2 * n)
    for x in range(column(west), column(east) + 1):
        for y in range(row(north), row(south) + 1):
            print(z, x, y)
EOF
rm -rf "$out/pieces"
while read -r z x y; do
  mkdir -p "$out/pieces/$z/$x"
  pmtiles tile "$file" "$z" "$x" "$y" </dev/null | gunzip > "$out/pieces/$z/$x/$y.mvt"
done < "$work/pieces"

for font in Regular Medium Italic; do
  mkdir -p "$out/fonts/Noto Sans $font"
  for range in 0-255 256-511 8192-8447; do
    curl -sfL "https://protomaps.github.io/basemaps-assets/fonts/Noto%20Sans%20$font/$range.pbf" -o "$out/fonts/Noto Sans $font/$range.pbf"
  done
done
curl -sfL https://protomaps.github.io/basemaps-assets/fonts/OFL.txt -o "$out/fonts/OFL.txt"
du -sh "$out"
