"""Build the address list behind the suggestions, from OpenStreetMap.

    python build_addresses.py portugal-latest.osm.pbf

Get the file from https://download.geofabrik.de/europe/portugal.html. Needs
`pip install osmium shapely`, and only runs by hand, once or twice a year: streets
change slowly. Writes backend/addresses.db.gz, which is published with the site.
Data: © OpenStreetMap contributors, ODbL.
"""
import argparse
import gzip
import math
import re
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict, namedtuple
from pathlib import Path
from statistics import median

OUT = Path(__file__).resolve().parent.parent / "backend" / "addresses.db.gz"
NEAR_KM = 0.5  # pieces of a street with the same name closer than this are one street

PLACES = dict(city=100, town=80, village=55, suburb=50, quarter=40, neighbourhood=35,
              hamlet=30, locality=12)
ROADS = dict(trunk=8, primary=8, secondary=6, tertiary=4, pedestrian=4, residential=2,
             living_street=2, unclassified=2, service=0, track=0, footway=0, steps=0, path=0)
POINTS = {("aeroway", "aerodrome"): 45, ("amenity", "hospital"): 45, ("railway", "station"): 45,
          ("shop", "mall"): 45, ("amenity", "university"): 40, ("leisure", "stadium"): 40,
          ("natural", "beach"): 35, ("tourism", "museum"): 35, ("amenity", "college"): 25,
          ("amenity", "marketplace"): 25, ("historic", "castle"): 35, ("tourism", "theme_park"): 35,
          ("amenity", "bus_station"): 40, ("amenity", "ferry_terminal"): 35}

# `score` orders the answers: what people most likely mean comes first.
Entry = namedtuple("Entry", "score title parish municipality district code lat lon")


def write(entries, path):
    """The SQLite file the site searches. Rows go in from the most to the least likely."""
    conn = sqlite3.connect(str(path))
    conn.executescript("""
        CREATE TABLE areas (area INTEGER PRIMARY KEY, parish TEXT, municipality TEXT, district TEXT);
        CREATE TABLE places (id INTEGER PRIMARY KEY, title TEXT NOT NULL, area INTEGER NOT NULL,
                             code TEXT, lat REAL NOT NULL, lon REAL NOT NULL);
        CREATE VIRTUAL TABLE words USING fts5(title, area, code, content='', detail=column,
            columnsize=0, tokenize='unicode61 remove_diacritics 2');""")
    areas = {}
    for i, e in enumerate(sorted(entries, key=lambda e: (-e.score, e.title, e.lat)), 1):
        where = (e.parish, e.municipality, e.district)
        area = areas.setdefault(where, len(areas) + 1)
        conn.execute("INSERT INTO places VALUES (?, ?, ?, ?, ?, ?)",
                     (i, e.title, area, e.code, round(e.lat, 5), round(e.lon, 5)))
        conn.execute("INSERT INTO words (rowid, title, area, code) VALUES (?, ?, ?, ?)",
                     (i, e.title, " ".join(filter(None, where)), e.code))
    conn.executemany("INSERT INTO areas VALUES (?, ?, ?, ?)", [(n, *a) for a, n in areas.items()])
    conn.execute("INSERT INTO words (words) VALUES ('optimize')")
    conn.commit()
    conn.execute("VACUUM")
    conn.close()


def km(a, b):
    return math.hypot((a[0] - b[0]) * 111.2, (a[1] - b[1]) * 111.2 * math.cos(math.radians(a[0])))


def clusters(pieces):
    """Splits the pieces of same-named streets into separate streets.

    A piece is (points, length). Same names repeat in one municipality, far apart.
    """
    groups = []
    for piece in pieces:
        ends = piece[0][0], piece[0][len(piece[0]) // 2], piece[0][-1]
        touching = [g for g in groups if any(km(a, b) < NEAR_KM for a in ends for b in g[1])]
        merged = [piece], list(ends)
        for g in touching:
            merged[0].extend(g[0])
            merged[1].extend(g[1])
        groups = [g for g in groups if g not in touching] + [merged]
    return [g[0] for g in groups]


def middle(pieces):
    """A point on the street, near its centre."""
    points = [p for piece in pieces for p in piece[0]]
    centre = median(p[0] for p in points), median(p[1] for p in points)
    return min(points, key=lambda p: km(p, centre))


def short_parish(name):
    """'União das freguesias de Sintra (Santa Maria e ...)' -> 'Sintra'."""
    name = re.sub(r"^Uni[ãa]o d[aeo]s? [Ff]reguesias? d[aeo]s? ", "", name or "")
    return re.sub(r" \(.*", "", name) or None


class Boundaries:
    """Which parish, municipality and district a point is in."""

    def __init__(self, shapes):
        from shapely import STRtree
        self.shapes = shapes
        self.tree = STRtree([s[2] for s in shapes])

    def find(self, lat, lon):
        from shapely import Point
        found = {}
        for i in self.tree.query(Point(lon, lat), predicate="within"):
            level, name, _ = self.shapes[i]
            found[level] = name
        return short_parish(found.get(8)), found.get(7), found.get(6)


def read(path):
    """-> boundaries, named points [(score, name, lat, lon)], street pieces, postcodes."""
    import osmium
    import shapely
    from shapely import wkb
    shapes, points, streets, codes = [], [], [], []
    factory = osmium.geom.WKBFactory()
    for area in osmium.FileProcessor(path).with_areas(
            osmium.filter.TagFilter(("boundary", "administrative"))).with_filter(
            osmium.filter.TagFilter(("boundary", "administrative"))):
        level = area.tags.get("admin_level") if area.is_area() else None
        if level in ("6", "7", "8") and area.tags.get("name"):
            shape = wkb.loads(factory.create_multipolygon(area), hex=True)
            shapely.prepare(shape)
            shapes.append((int(level), area.tags["name"], shape))
    print(f"{len(shapes)} boundaries", flush=True)

    keys = ("place", "highway", "addr:postcode", "aeroway", "amenity", "railway", "shop",
            "leisure", "natural", "tourism", "historic")
    for o in osmium.FileProcessor(path, osmium.osm.NODE | osmium.osm.WAY).with_locations() \
            .with_filter(osmium.filter.KeyFilter(*keys)):
        if o.is_node():
            line = [(o.location.lat, o.location.lon)]
        else:
            line = [(n.lat, n.lon) for n in o.nodes if n.location.valid()]
            if not line:
                continue
        tags, name = o.tags, (o.tags.get("name") or "").strip()
        spot = median(p[0] for p in line), median(p[1] for p in line)
        code = re.fullmatch(r"\d{4}-\d{3}", (tags.get("addr:postcode") or "").strip())
        if code:
            codes.append((code.group(), (tags.get("addr:street") or "").strip(), *spot))
        if not name:
            continue
        if o.is_way() and tags.get("highway") in ROADS:
            streets.append((name, line, sum(km(a, b) for a, b in zip(line, line[1:])),
                            ROADS[tags["highway"]]))
        elif o.is_node() and tags.get("place") in PLACES:
            people = re.sub(r"\D", "", tags.get("population") or "")
            points.append((PLACES[tags["place"]] + math.log10(int(people or 0) + 1), name, *spot))
        else:
            score = max((s for (k, v), s in POINTS.items() if tags.get(k) == v), default=None)
            if score and not (tags.get("railway") and tags.get("station") == "subway"):
                points.append((score + (5 if tags.get("iata") else 0), name, *spot))
    print(f"{len(points)} places, {len(streets)} street pieces, {len(codes)} postcodes", flush=True)
    return Boundaries(shapes), points, streets, codes


def build(boundaries, points, streets, codes):
    entries, big = [], defaultdict(float)  # how far above a small town each seat is
    for score, name, lat, lon in points:
        parish, municipality, district = boundaries.find(lat, lon)
        if not municipality or not district:
            continue  # islands and Spain
        if name == municipality and score > 50:
            if score >= PLACES["town"]:  # what is left after the tens is log10(people)
                big[municipality] = max(big[municipality], score % 10 - 4)
            score, parish = max(score, 90), None
        entries.append(Entry(score, name, parish if parish != name else None, municipality,
                             district, None, lat, lon))

    by_name = defaultdict(list)
    for name, line, length, road in streets:
        parish, municipality, district = boundaries.find(*line[len(line) // 2])
        if municipality and district:
            by_name[name, municipality, district].append((line, length, road, parish))
    size = Counter(key[1] for key in by_name)
    known = defaultdict(list)
    for code, street, lat, lon in codes:
        known[street.lower()].append((code, (lat, lon)))
    for (name, municipality, district), pieces in by_name.items():
        for group in clusters(pieces):
            spot = middle(group)
            near = Counter(c for c, at in known.get(name.lower(), ()) if km(at, spot) < 1)
            entries.append(Entry(
                10 + max(p[2] for p in group) + 2 * math.log10(1 + 10 * sum(p[1] for p in group))
                + 4 * math.log10(size[municipality]) + 4 * big[municipality], name,
                Counter(p[3] for p in group).most_common(1)[0][0], municipality, district,
                near.most_common(1)[0][0] if near else None, *spot))

    at = defaultdict(list)
    for code, street, lat, lon in codes:
        at[code].append((lat, lon))
        at[code[:4]].append((lat, lon))
    for code, spots in at.items():
        lat, lon = median(s[0] for s in spots), median(s[1] for s in spots)
        parish, municipality, district = boundaries.find(lat, lon)
        if municipality and district:
            entries.append(Entry(60 if len(code) == 4 else 20, code, parish, municipality,
                                 district, None, lat, lon))
    return tidy(entries)


def tidy(entries):
    """Drops the same thing mapped twice, e.g. a hospital as a point and as a building."""
    kept, seen = [], defaultdict(list)
    for e in sorted(entries, key=lambda e: -e.score):
        same = seen[e.title.lower(), e.municipality]
        if not any(km(p, (e.lat, e.lon)) < 1 for p in same):
            same.append((e.lat, e.lon))
            kept.append(e)
    return kept


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("pbf")
    p.add_argument("--out", default=OUT, type=Path)
    args = p.parse_args(argv)
    entries = build(*read(args.pbf))
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "addresses.db"
        write(entries, db)
        content = db.read_bytes()
    args.out.write_bytes(gzip.compress(content, 9, mtime=0))
    print(f"{len(entries)} addresses, {len(content) / 1e6:.1f} MB, "
          f"{args.out.stat().st_size / 1e6:.1f} MB compressed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
