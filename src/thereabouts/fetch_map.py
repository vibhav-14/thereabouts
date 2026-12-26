"""Downloads the streets and named places of an area from OpenStreetMap.

    uv run python -m thereabouts.fetch_map lajpat-nagar

Run it only for a new area, or to refresh a copy in data/. The app and the tests read those copies.
"""

import json
import re
import sys

import httpx

from .areas import AREAS, Area

RADIUS_M = 1500
SERVERS = ("https://overpass-api.de/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter")

ROADS = ("primary", "secondary", "tertiary", "residential", "unclassified", "living_street",
         "service", "trunk")
KINDS = ("amenity", "shop", "tourism", "leisure", "office", "healthcare", "building", "railway",
         "historic")
NAMES = ("name", "name:en", "name:hi", "name:kn", "alt_name")
# People use these as landmarks even when the map has no name for them.
UNNAMED = ("place_of_worship", "fuel", "pharmacy", "hospital", "clinic", "school", "bank", "atm",
           "police", "post_office", "park", "playground", "marketplace", "subway_entrance",
           "bus_stop", "traffic_signals", "water_tower", "level_crossing", "mini_roundabout")
# A street with one of these is also a landmark: "flyover ke baad", "circle se left".
STREET_LANDMARKS = ("bridge", "junction")
# A market is often drawn as an area of shops with no other tag. Commercial areas are mostly offices.
MARKETS = (("retail", "."), ("commercial", "[Mm]arket$"))
# Everything else is dropped, including the phone numbers and emails some places carry.
KEEP = (*NAMES, *KINDS, "landuse", "highway", "man_made", "religion", "brand")


def query(area: Area) -> str:
    near = f"around:{RADIUS_M},{area.centre[0]},{area.centre[1]}"
    return f"""[out:json][timeout:60];
(way({near})[highway~'^({"|".join(ROADS)})(_link)?$'];
 nwr({near})[name][~'^({"|".join(KINDS)})$'~'.'];
 {"".join(f"nwr({near})[landuse={use}][name~'{name}'];" for use, name in MARKETS)}
 nwr({near})[~'^({"|".join((*KINDS, "highway", "man_made"))})$'~'^({"|".join(UNNAMED)})$'];);
out body center;>;out skel qt;"""


def _is_place(tags: dict) -> bool:
    if "name" in tags and any(k in tags for k in KINDS):
        return True
    if any(tags.get("landuse") == use and re.search(name, tags.get("name", "")) for use, name in MARKETS):
        return True
    return any(tags.get(k) in UNNAMED for k in (*KINDS, "highway", "man_made"))


def trim(raw: dict, area: Area) -> dict:
    points = {e["id"]: [e["lat"], e["lon"]] for e in raw["elements"] if e["type"] == "node"}
    roads, places = [], []
    for element in raw["elements"]:
        tags = element.get("tags", {})
        if element["type"] == "way" and tags.get("highway", "").removesuffix("_link") in ROADS:
            roads.append({"id": element["id"], "kind": tags["highway"], "name": tags.get("name"),
                          "oneway": tags.get("oneway"), "nodes": element["nodes"],
                          **({"alt_name": tags["alt_name"]} if "alt_name" in tags else {})})
            # Without the name, which belongs to the whole street
            if about := {k: tags[k] for k in STREET_LANDMARKS if k in tags}:
                places.append({"id": f"way/{element['id']}", "lat": element["center"]["lat"],
                               "lon": element["center"]["lon"], "tags": about})
        elif _is_place(tags):
            at = element.get("center", element)
            if "lat" in at:
                places.append({"id": f"{element['type']}/{element['id']}",
                               "lat": at["lat"], "lon": at["lon"],
                               "tags": {k: tags[k] for k in KEEP if k in tags}})
    used = {n for road in roads for n in road["nodes"]}
    return {
        "source": "OpenStreetMap contributors, https://www.openstreetmap.org/copyright",
        "licence": "Open Database License (ODbL) 1.0",
        "downloaded": raw["osm3s"]["timestamp_osm_base"],
        "centre": area.centre,
        "radius_m": RADIUS_M,
        "nodes": {str(n): points[n] for n in sorted(used)},
        "roads": sorted(roads, key=lambda r: r["id"]),
        "places": sorted(places, key=lambda p: p["id"]),
    }


def download(area: Area) -> dict:
    problem = ""
    for server in SERVERS:
        try:
            response = httpx.post(server, data={"data": query(area)}, timeout=80,
                                  headers={"User-Agent": "osm-map-download/0.1"})
            response.raise_for_status()
            raw = response.json()
            if raw.get("elements") and "remark" not in raw:     # a remark means it was cut short
                return raw
            problem = raw.get("remark", "empty reply")
        except (httpx.HTTPError, ValueError) as error:
            problem = f"{type(error).__name__}: {error}"
        print(f"{server} failed ({problem})", file=sys.stderr)
    raise SystemExit("No map server answered. Try again in a few minutes.")


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in AREAS:
        raise SystemExit(f"Say which area: {', '.join(AREAS)}")
    area = AREAS[sys.argv[1]]
    data = trim(download(area), area)
    area.file.parent.mkdir(exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # One record per line keeps later changes readable in Git.
    area.file.write_text(text.replace("},{", "},\n{") + "\n", encoding="utf-8", newline="\n")
    print(f"Saved {len(data['roads'])} street sections and {len(data['places'])} places "
          f"to {area.file}")


if __name__ == "__main__":
    main()
