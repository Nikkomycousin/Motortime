#!/usr/bin/env python3
"""Converte i tracciati GeoJSON (archivio bacinger/f1-circuits, licenza MIT) in disegni SVG leggeri
per il sito: scrive data/tracks.json e copia le bandiere necessarie in assets/flags/.

    python3 tools/build_tracks.py CARTELLA_F1_CIRCUITS CARTELLA_BANDIERE_4x3

Ogni tracciato: {"id", "name", "cc" (paese), "keys" (parole per riconoscerlo dal nome del
circuito o del GP), "vb" (viewBox), "d" (percorso SVG)}.
"""
import json
import math
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# parole chiave aggiuntive (in italiano e nomi comuni) per riconoscere il circuito
EXTRA = {
    "ae-2009": ["yas marina", "abu dhabi"], "az-2016": ["baku", "azerbaigian"], "au-1953": ["albert park", "melbourne", "australia"],
    "at-1969": ["red bull ring", "spielberg", "austria"], "bh-2002": ["sakhir", "bahrain"], "be-1925": ["spa", "francorchamps", "belgio"],
    "br-1940": ["interlagos", "san paolo", "são paulo", "sao paulo", "brasile"], "ca-1978": ["gilles", "montreal", "montréal", "canada"],
    "cn-2004": ["shanghai", "cina"], "es-1991": ["catalunya", "barcellona", "barcelona", "montmel"], "es-2026": ["madring", "madrid"],
    "gb-1948": ["silverstone", "gran bretagna"], "hu-1986": ["hungaroring", "ungheria", "budapest"], "it-1922": ["monza"],
    "it-1953": ["imola", "enzo e dino"], "it-1914": ["mugello"], "jp-1962": ["suzuka", "giappone"], "mc-1929": ["monaco", "monte carlo", "montecarlo", "monte-carlo"],
    "mx-1962": ["hermanos", "messico", "mexico"], "my-1999": ["sepang", "malesia"], "nl-1948": ["zandvoort", "olanda"],
    "pt-2008": ["portim", "algarve", "portogallo"], "pt-1972": ["estoril"], "qa-2004": ["lusail", "losail", "qatar"],
    "sa-2021": ["jeddah", "arabia"], "sg-2008": ["marina bay", "singapore"], "us-2012": ["americas", "austin", "cota"],
    "us-2022": ["miami"], "us-2023": ["las vegas"], "us-1909": ["indianapolis"], "us-1956": ["watkins"], "fr-1969": ["paul ricard", "castellet"],
    "fr-1960": ["magny"], "de-1927": ["nürburgring", "nurburgring"], "de-1932": ["hockenheim"], "tr-2005": ["istanbul", "turchia"],
    "za-1961": ["kyalami"], "ar-1952": ["gálvez", "galvez", "buenos aires"], "br-1977": ["jacarepagu"], "ru-2014": ["sochi"],
}


def project(coords):
    lat0 = sum(c[1] for c in coords) / len(coords)
    k = math.cos(math.radians(lat0))
    return [((lon * k), -lat) for lon, lat in coords]


def simplify(pts, tol):
    """Ramer-Douglas-Peucker: toglie i punti superflui mantenendo la forma."""
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    n = math.hypot(dx, dy) or 1e-12
    best, idx = 0, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / n
        if d > best:
            best, idx = d, i
    if best > tol:
        return simplify(pts[: idx + 1], tol)[:-1] + simplify(pts[idx:], tol)
    return [pts[0], pts[-1]]


def build(src, flags_src):
    locs = {x["id"]: x for x in json.load(open(os.path.join(src, "f1-locations.json"), encoding="utf-8"))}
    out = []
    for fn in sorted(os.listdir(os.path.join(src, "circuits"))):
        cid = fn.replace(".geojson", "")
        g = json.load(open(os.path.join(src, "circuits", fn), encoding="utf-8"))
        geom = g["features"][0]["geometry"]
        coords = geom["coordinates"] if geom["type"] == "LineString" else max(geom["coordinates"], key=len)
        pts = project(coords)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        s = 1000 / max(w, h)
        pts = [((x - min(xs)) * s, (y - min(ys)) * s) for x, y in pts]
        far = max(range(len(pts)), key=lambda i: math.hypot(pts[i][0] - pts[0][0], pts[i][1] - pts[0][1]))
        pts = simplify(pts[: far + 1], 1.6)[:-1] + simplify(pts[far:], 1.6)  # anello chiuso: due metà
        vw, vh = round(w * s), round(h * s)
        d = "M" + " L".join(f"{x:.0f} {y:.0f}" for x, y in pts) + " Z"
        loc = locs.get(cid, {})
        keys = sorted(set([loc.get("name", "").lower(), loc.get("location", "").lower()] + EXTRA.get(cid, [])) - {""})
        out.append({"id": cid, "name": loc.get("name", cid), "cc": cid.split("-")[0], "keys": keys,
                    "vb": f"-30 -30 {vw + 60} {vh + 60}", "d": d,
                    "ll": [loc.get("lat"), loc.get("lon")] if loc else None})
    json.dump(out, open(os.path.join(ROOT, "data", "tracks.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    # bandiere: quelle dei tracciati più i paesi delle altre gare in calendario
    need = {t["cc"] for t in out} | {"th", "es", "jp", "gb", "fr", "it", "de", "nl", "cz", "hu", "at", "id", "ar", "us", "au", "my", "pt", "qa", "br", "in", "kz", "ae", "bh", "sa", "be", "ca", "mx", "sg", "az", "cn", "mc"}
    dst = os.path.join(ROOT, "assets", "flags")
    os.makedirs(dst, exist_ok=True)
    for cc in sorted(need):
        f = os.path.join(flags_src, cc + ".svg")
        if os.path.exists(f):
            shutil.copy(f, os.path.join(dst, cc + ".svg"))
    print(f"{len(out)} tracciati, {len(os.listdir(dst))} bandiere, {os.path.getsize(os.path.join(ROOT, 'data', 'tracks.json')) // 1024} KB")


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
