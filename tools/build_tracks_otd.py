#!/usr/bin/env python3
"""Aggiunge a data/tracks.json i circuiti che mancano nell'archivio F1 (MotoGP, WEC),
presi da OpenTrackData (© OpenTrackData, derivato da © OpenStreetMap contributors, ODbL).

    python3 tools/build_tracks_otd.py CARTELLA_OPENTRACKDATA
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_tracks import ROOT, project, simplify  # noqa: E402

# slug OpenTrackData -> (id, nome, paese, parole chiave nel nome del circuito)
WANT = {
    "buriram": ("th-buriram", "Chang International Circuit", "th", ["buriram", "chang international"]),
    "jerez": ("es-jerez", "Circuito de Jerez", "es", ["jerez"]),
    "le-mans": ("fr-sarthe", "Circuit de la Sarthe", "fr", ["sarthe", "24 heures", "24 ore di le mans"]),
    "assen": ("nl-assen", "TT Circuit Assen", "nl", ["assen"]),
    "sachsenring": ("de-sachsenring", "Sachsenring", "de", ["sachsenring"]),
    "misano": ("it-misano", "Misano World Circuit", "it", ["misano"]),
    "aragon": ("es-aragon", "MotorLand Aragón", "es", ["motorland", "aragón", "aragon"]),
    "mandalika": ("id-mandalika", "Pertamina Mandalika Circuit", "id", ["mandalika"]),
    "valencia": ("es-valencia", "Circuit Ricardo Tormo", "es", ["valencia", "ricardo tormo", "cheste"]),
    "motegi": ("jp-motegi", "Mobility Resort Motegi", "jp", ["motegi"]),
    "fuji": ("jp-fuji", "Fuji Speedway", "jp", ["fuji"]),
    "phillip-island": ("au-phillip", "Phillip Island", "au", ["phillip island"]),
    "sebring": ("us-sebring", "Sebring International Raceway", "us", ["sebring"]),
    "laguna-seca": ("us-laguna", "WeatherTech Raceway Laguna Seca", "us", ["laguna seca"]),
    "mosport": ("ca-mosport", "Canadian Tire Motorsport Park", "ca", ["canadian tire", "mosport"]),
    "road-america": ("us-roadamerica", "Road America", "us", ["road america"]),
    "road-atlanta": ("us-roadatlanta", "Michelin Raceway Road Atlanta", "us", ["road atlanta"]),
    "donington": ("gb-donington", "Donington Park", "gb", ["donington"]),
    "termas-rio-hondo": ("ar-termas", "Termas de Río Hondo", "ar", ["termas", "río hondo", "rio hondo"]),
}


def chain_greedy(lines):
    """Riserva: unisce i tratti uno dopo l'altro, dal più lungo, se non si trova un anello."""
    lines = sorted(lines, key=len, reverse=True)
    path, rest = list(lines[0]), lines[1:]
    d = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])
    while rest:
        best = None
        for i, l in enumerate(rest):
            for rev in (False, True):
                seg = l[::-1] if rev else l
                for at_end in (True, False):
                    gap = d(path[-1], seg[0]) if at_end else d(path[0], seg[-1])
                    if best is None or gap < best[0]:
                        best = (gap, i, seg, at_end)
        gap, i, seg, at_end = best
        if gap > 0.0006:
            break
        path = path + seg[1:] if at_end else seg[:-1] + path
        rest.pop(i)
    return path


def chain(lines):
    """Trova il giro della pista: tra tutti gli anelli che si possono percorrere sui tratti
    della pista principale, sceglie il più lungo (il tracciato completo del GP)."""
    import networkx as nx
    key = lambda c: (round(c[0], 6), round(c[1], 6))
    dist = lambda a, b: math.hypot((a[0] - b[0]) * math.cos(math.radians(a[1])), a[1] - b[1])
    G = nx.Graph()
    for l in lines:
        for a, b in zip(l, l[1:]):
            if key(a) != key(b):
                G.add_edge(key(a), key(b), w=dist(a, b))
    junc = {n for n in G if G.degree(n) != 2} or {next(iter(G))}
    # tratti tra due incroci: (da, a, punti, lunghezza)
    J, seen, k = nx.Graph(), set(), 0
    for j in junc:
        for nb in G[j]:
            if (j, nb) in seen:
                continue
            pts, prev, cur = [j], j, nb
            while True:
                seen.add((prev, cur)); seen.add((cur, prev))
                pts.append(cur)
                if cur in junc:
                    break
                prev, cur = cur, next(x for x in G[cur] if x != prev)
            L = sum(dist(a, b) for a, b in zip(pts, pts[1:]))
            mid = ("m", k); k += 1  # nodo intermedio: ammette tratti paralleli
            J.add_edge(pts[0], mid, pts=pts, w=L / 2)
            J.add_edge(mid, pts[-1], pts=None, w=L / 2)
    best, bl = None, -1
    for cyc in nx.simple_cycles(J):
        if len(cyc) < 3:
            continue
        L = sum(J[a][b]["w"] for a, b in zip(cyc, cyc[1:] + cyc[:1]))
        if L > bl:
            best, bl = cyc, L
    if best is None:
        return chain_greedy(lines)
    path = []
    cyc = best + best[:1]
    for i in range(0, len(cyc) - 1):
        a, b = cyc[i], cyc[i + 1]
        if isinstance(b, tuple) and b and b[0] == "m":
            c = cyc[i + 2] if i + 2 < len(cyc) else cyc[1]
            seg = J[a][b]["pts"] or J[b][c]["pts"]
            if seg[0] != a:
                seg = seg[::-1]
            path += seg[:-1]
    return [list(p) for p in path]


# circuiti senza disegno affidabile: solo posizione (per la mappa del calendario) e paese
PLACES = [
    ("us-daytona", "Daytona International Speedway", "us", ["daytona"], [29.19, -81.07]),
    ("us-longbeach", "Long Beach", "us", ["long beach"], [33.76, -118.19]),
    ("us-detroit", "Detroit", "us", ["detroit"], [42.33, -83.04]),
    ("us-vir", "Virginia International Raceway", "us", ["virginia"], [36.57, -79.21]),
    ("cz-most", "Autodrom Most", "cz", ["most"], [50.52, 13.60]),
    ("it-cremona", "Cremona Circuit", "it", ["cremona"], [45.08, 10.13]),
    ("cz-brno", "Automotodrom Brno", "cz", ["brno"], [49.20, 16.44]),
    ("br-goiania", "Autódromo de Goiânia", "br", ["goiânia", "goiania"], [-16.72, -49.19]),
    ("au-adelaide", "Adelaide", "au", ["adelaide"], [-34.93, 138.62]),
    ("fr-bugatti", "Circuit Bugatti", "fr", ["le mans"], [47.95, 0.21]),
    ("ae-dubai", "Dubai Autodrome", "ae", ["dubai"], [25.05, 55.24]),
    ("hu-balaton", "Balaton Park", "hu", ["balaton"], [46.99, 18.06]),
]


def main(src):
    out = [t for t in json.load(open(os.path.join(ROOT, "data", "tracks.json"), encoding="utf-8")) if t.get("src") != "otd"]
    for slug, (tid, name, cc, keys) in WANT.items():
        g = json.load(open(os.path.join(src, "data", "tracks", slug + ".geojson"), encoding="utf-8"))
        prim = g["properties"].get("primary_group", "g0")
        lines = [[c[:2] for c in f["geometry"]["coordinates"]] for f in g["features"]
                 if f["geometry"]["type"] == "LineString" and f["properties"].get("role") == "track"
                 and f["properties"].get("group") == prim]
        coords = chain(lines)
        pts = project(coords)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        s = 1000 / max(w, h)
        pts = [((x - min(xs)) * s, (y - min(ys)) * s) for x, y in pts]
        far = max(range(len(pts)), key=lambda i: math.hypot(pts[i][0] - pts[0][0], pts[i][1] - pts[0][1]))
        pts = simplify(pts[: far + 1], 1.6)[:-1] + simplify(pts[far:], 1.6)
        d = "M" + " L".join(f"{x:.0f} {y:.0f}" for x, y in pts) + " Z"
        out.append({"id": tid, "name": name, "cc": cc, "keys": keys, "src": "otd",
                    "vb": f"-30 -30 {round(w * s) + 60} {round(h * s) + 60}", "d": d,
                    "ll": g["properties"].get("center")})
        print(f"{slug}: {len(lines)} tratti, {len(pts)} punti")
    for tid, name, cc, keys, ll in PLACES:
        out.append({"id": tid, "name": name, "cc": cc, "keys": keys, "src": "otd", "ll": ll})
    json.dump(out, open(os.path.join(ROOT, "data", "tracks.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1])
