#!/usr/bin/env python3
"""Statistiche della stagione di Formula 1 per i post social (solo F1).

Fonte: API Jolpica (erede di Ergast) con risultati, qualifiche e sprint di tutte le gare.
season_stats(season) restituisce un dizionario con:
  h2h_quali  testa a testa in qualifica tra compagni di squadra
  h2h_race   testa a testa in gara tra compagni (conta chi arriva davanti)
  numbers    vittorie, pole, podi e punti per pilota
  gains      posizioni guadagnate in gara (dalla griglia all'arrivo)
  quali_avg  posizione media in qualifica
  dnf        ritiri per pilota
Ogni errore di rete restituisce None: in quel caso il post non esce.
"""
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fast_results  # noqa: E402  (nomi come sul sito)

API = "https://api.jolpi.ca/ergast/f1"
UA = {"User-Agent": "Motortime/1.0 (+https://motortimeitalia.it)"}

TEAM_COLORS = {"mercedes": "#27f4d2", "ferrari": "#e8002d", "red bull": "#3671c6", "mclaren": "#ff8000",
               "racing bulls": "#6692ff", "alpine": "#ff87bc", "haas": "#b6babd", "audi": "#bb0a30",
               "williams": "#64c4ff", "aston martin": "#229971", "cadillac": "#c9a227"}


def team_color(t):
    t = str(t or "").lower()
    return next((v for k, v in TEAM_COLORS.items() if k in t), "#777")


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def races(season, kind):
    """Tutte le gare della stagione per un tipo (results, qualifying, sprint), unendo le pagine."""
    key = {"results": "Results", "qualifying": "QualifyingResults", "sprint": "SprintResults"}[kind]
    out, offset = {}, 0
    while True:
        data = get(f"{API}/{season}/{kind}.json?limit=100&offset={offset}")["MRData"]
        for r in data["RaceTable"]["Races"]:
            rr = out.setdefault(int(r["round"]), {"round": int(r["round"]), "name": r.get("raceName"), "rows": []})
            rr["rows"] += r.get(key) or []
        offset += int(data.get("limit") or 100)
        if offset >= int(data.get("total") or 0):
            break
        time.sleep(0.4)  # gentile con l'API
    return [out[k] for k in sorted(out)]


def season_stats(season, site_data=None):
    try:
        res = races(season, "results")
        qua = races(season, "qualifying")
        try:
            spr = races(season, "sprint")
        except Exception:
            spr = []
    except Exception as ex:
        print(f"Statistiche F1 non disponibili: {ex}", file=sys.stderr)
        return None
    if len(res) < 3:
        return None
    names = fast_results.site_names(site_data or {})
    who = {}  # driverId -> (nome come sul sito, squadra)

    def drv(x):
        d = x.get("Driver") or {}
        team = (x.get("Constructor") or {}).get("name", "")
        team = next((v for k, v in fast_results.F1_TEAMS.items() if k in team.lower()), team)
        nm, tm = fast_results.tidy(f"{d.get('givenName', '')} {d.get('familyName', '')}".strip(), team, names)
        who[d.get("driverId")] = (nm, team)  # squadra dell'ultima gara
        return d.get("driverId"), team

    def num(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    # --- per pilota ---
    st = {}

    def S(i):
        return st.setdefault(i, {"wins": 0, "poles": 0, "podiums": 0, "points": 0.0, "races": 0, "dnf": 0,
                                 "gain": 0, "qsum": 0, "qn": 0, "best": 99})
    for r in res:
        for x in r["rows"]:
            i, _ = drv(x)
            s = S(i)
            s["races"] += 1
            p = num(x.get("position"))
            s["points"] += float(x.get("points") or 0)
            finished = str(x.get("positionText", "")).isdigit()
            if finished and p:
                s["best"] = min(s["best"], p)
                if p == 1:
                    s["wins"] += 1
                if p <= 3:
                    s["podiums"] += 1
                g = num(x.get("grid")) or 22  # 0 = partenza dalla pit lane
                s["gain"] += g - p
            st_txt = str(x.get("status") or "")
            if not finished or not (st_txt == "Finished" or st_txt.startswith("+") or "Lap" in st_txt):
                s["dnf"] += 1
    for r in spr:
        for x in r["rows"]:
            i, _ = drv(x)
            S(i)["points"] += float(x.get("points") or 0)
    for r in qua:
        for x in r["rows"]:
            i, _ = drv(x)
            p = num(x.get("position"))
            if p:
                s = S(i)
                s["qsum"] += p
                s["qn"] += 1
                if p == 1:
                    s["poles"] += 1

    # --- testa a testa tra compagni ---
    def h2h(rounds, better):
        pairs = {}
        for r in rounds:
            by_team = {}
            for x in r["rows"]:
                i, team = drv(x)
                by_team.setdefault(team, []).append(x)
            for team, xs in by_team.items():
                if len(xs) != 2:
                    continue
                a, b = sorted(xs, key=lambda x: (x.get("Driver") or {}).get("driverId", ""))
                ia, ib = (a["Driver"]["driverId"], b["Driver"]["driverId"])
                w = better(a, b)
                if w is None:
                    continue
                k = (team, ia, ib)
                pr = pairs.setdefault(k, [0, 0])
                pr[0 if w == 0 else 1] += 1
        out = {}
        for (team, ia, ib), (wa, wb) in pairs.items():  # per squadra la coppia che ha corso di più insieme
            if team not in out or wa + wb > sum(out[team]["score"]):
                if wb > wa:
                    ia, ib, wa, wb = ib, ia, wb, wa
                out[team] = {"team": team, "a": who[ia][0], "b": who[ib][0], "score": [wa, wb], "color": team_color(team)}
        return sorted(out.values(), key=lambda p: (-(p["score"][0] - p["score"][1]), p["team"]))

    def q_better(a, b):
        pa, pb = num(a.get("position")), num(b.get("position"))
        if not pa or not pb:
            return None
        return 0 if pa < pb else 1

    def r_better(a, b):
        fa, fb = str(a.get("positionText", "")).isdigit(), str(b.get("positionText", "")).isdigit()
        if not fa and not fb:
            return None  # ritirati entrambi: non conta
        if fa != fb:
            return 0 if fa else 1
        return 0 if num(a["position"]) < num(b["position"]) else 1

    rows = [{"name": who[i][0], "team": who[i][1], "color": team_color(who[i][1]), **s} for i, s in st.items() if i in who]
    for x in rows:
        x["qavg"] = round(x["qsum"] / x["qn"], 1) if x["qn"] else None
        x["points"] = int(x["points"]) if x["points"] == int(x["points"]) else x["points"]
    return {
        "season": season,
        "rounds": len(res),
        "last": res[-1]["name"],
        "h2h_quali": h2h(qua, q_better),
        "h2h_race": h2h(res, r_better),
        "numbers": sorted(rows, key=lambda x: (-x["wins"], -x["poles"], -x["podiums"], -x["points"]))[:10],
        "gains": sorted([x for x in rows if x["races"] >= max(3, len(res) // 2)], key=lambda x: -x["gain"])[:10],
        "quali_avg": sorted([x for x in rows if x["qn"] >= max(3, len(qua) // 2)], key=lambda x: x["qavg"])[:10],
        "dnf": sorted([x for x in rows if x["dnf"]], key=lambda x: (-x["dnf"], x["name"]))[:10],
    }


if __name__ == "__main__":  # prova: python3 tools/f1_stats.py 2026
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    site = json.load(open(os.path.join(root, "data", "f1.json"), encoding="utf-8"))
    print(json.dumps(season_stats(int(sys.argv[1]) if len(sys.argv) > 1 else 2026, site), ensure_ascii=False, indent=1)[:4000])
