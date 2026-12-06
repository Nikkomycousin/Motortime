#!/usr/bin/env python3
"""Risultati rapidi per i social: classifiche ufficiali appena finite le sessioni.

Il sito si aggiorna qualche volta al giorno; per i post di griglia e podio non si aspetta:
  Formula 1  -> API Jolpica (erede di Ergast): qualifiche, sprint, gara
  MotoGP     -> API ufficiale dei risultati MotoGP: Q2, sprint, gara

fetch(key, data, now) restituisce {"gp", "updated", "tabs": [...]} nello stesso formato di
data/<campionato>.json -> results, oppure None. Le etichette (Qualifiche, Sprint, Gara) e il
nome del GP coincidono con quelli del sito, così un post non esce due volte.
Ogni errore di rete viene ignorato: in quel caso restano i dati del sito.
"""
import json
import re
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "Motortime/1.0 (+https://motortimeitalia.it)"}
JOLPICA = "https://api.jolpi.ca/ergast/f1"
MGP = "https://api.motogp.pulselive.com/motogp/v1/results"
MGP_CLASS = "e8c110ad-64aa-4e8e-8a86-f2f152f6a942"  # categoria MotoGP

F1_TEAMS = {"red bull": "Red Bull", "rb f1": "Racing Bulls", "racing bulls": "Racing Bulls", "alpine": "Alpine",
            "haas": "Haas", "sauber": "Audi", "audi": "Audi", "aston martin": "Aston Martin", "cadillac": "Cadillac",
            "williams": "Williams", "mclaren": "McLaren", "ferrari": "Ferrari", "mercedes": "Mercedes"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read())


def fold(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", s).strip()


def parse(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def site_names(data):
    """Nomi e squadre come li scrive il sito (dalla classifica piloti)."""
    return [(x.get("name"), x.get("team")) for x in ((data.get("standings") or {}).get("drivers") or []) if x.get("name")]


def tidy(name, team, names):
    """Riporta nome e squadra alla forma del sito: nome completo, oppure iniziale + cognome
    (mai solo il cognome, per non confondere fratelli e omonimi)."""
    f = fold(name).split()
    if not f:
        return name, team
    for nm, tm in names:
        g = fold(nm).split()
        if g == f or (g and g[-1] == f[-1] and g[0][:1] == f[0][:1] and (g[0] in f or f[0] in g)) \
                or (len(f) > 2 and g == f[1:]) or (len(g) > 2 and f == g[1:]):
            return nm, tm
    return name, team


def current_weekend(data, now):
    w = data.get("weekend") or {}
    ss = [parse(s.get("start")) for s in w.get("sessions") or []]
    ss = [s for s in ss if s]
    if not w.get("gp") or not ss:
        return None
    if not (min(ss) - timedelta(hours=2) <= now <= max(ss) + timedelta(hours=30)):
        return None
    return re.sub(r"^Round \d+\s*·\s*", "", w["gp"]).strip()


# ---------------- Formula 1 ----------------
def f1(data, now):
    gp = current_weekend(data, now)
    if not gp:
        return None
    # il GP si cerca da Jolpica in base alla data della gara (non dal calendario del sito,
    # che a fine stagione passa già all'anno dopo)
    ss = sorted(d for d in (parse(s.get("start")) for s in (data.get("weekend") or {}).get("sessions") or []) if d)
    near = {(ss[-1] + timedelta(days=k)).date().isoformat() for k in (-1, 0)}  # data locale (gare in notturna)
    try:
        races = get(f"{JOLPICA}/{ss[-1].year}.json?limit=40")["MRData"]["RaceTable"]["Races"]
    except Exception:
        return None
    rnd = next((x for x in races if x.get("date") in near), None)
    if not rnd:
        return None
    rnd = {"round": rnd["round"], "date": rnd["date"]}
    cal = {"season": ss[-1].year}
    names = site_names(data)
    base = f"{JOLPICA}/{cal['season']}/{rnd['round']}"
    tabs = []
    for path, label, kind, key in (("qualifying", "Qualifiche", "quali", "QualifyingResults"),
                                   ("sprint", "Sprint", "race", "SprintResults"),
                                   ("results", "Gara", "race", "Results")):
        try:
            races = get(f"{base}/{path}.json")["MRData"]["RaceTable"]["Races"]
        except Exception:
            continue
        if not races or races[0].get("date") != rnd.get("date"):  # controllo: è proprio questo GP
            continue
        rows = []
        for x in races[0].get(key) or []:
            d = x.get("Driver") or {}
            team = (x.get("Constructor") or {}).get("name", "")
            team = next((v for k, v in F1_TEAMS.items() if k in team.lower()), team)
            nm, tm = tidy(f"{d.get('givenName', '')} {d.get('familyName', '')}".strip(), team, names)
            row = {"pos": str(x.get("position")), "name": nm, "team": tm}
            if kind == "quali":
                row["time"] = x.get("Q3") or x.get("Q2") or x.get("Q1") or ""
            else:
                row["gap"] = (x.get("Time") or {}).get("time") or x.get("status") or ""
            rows.append(row)
        if len(rows) >= 3:
            tabs.append({"label": label, "kind": kind, "rows": rows})
    return {"gp": gp, "updated": now.isoformat(), "tabs": tabs, "fast": True} if tabs else None


# ---------------- MotoGP ----------------
def motogp(data, now):
    gp = current_weekend(data, now)
    if not gp:
        return None
    try:
        season = next(s for s in get(f"{MGP}/seasons") if s.get("year") == now.year)
        events = get(f"{MGP}/events?seasonUuid={season['id']}&isFinished=false") + \
            get(f"{MGP}/events?seasonUuid={season['id']}&isFinished=true")
    except Exception:
        return None
    today = now.date().isoformat()
    ev = next((e for e in events if not e.get("test")
               and str(e.get("date_start", "")) <= today <= str((parse(str(e.get("date_end")) + "T00:00:00Z") or now).date() + timedelta(days=1))), None)
    if not ev:
        return None
    try:
        sessions = get(f"{MGP}/sessions?eventUuid={ev['id']}&categoryUuid={MGP_CLASS}")
    except Exception:
        return None
    names = site_names(data)
    tabs = []
    for typ, num, label, kind in (("Q", 2, "Qualifiche", "quali"), ("SPR", None, "Sprint", "race"), ("RAC", None, "Gara", "race")):
        s = next((x for x in sessions if x.get("type") == typ and (num is None or x.get("number") == num)), None)
        if not s or s.get("status") != "FINISHED":
            continue
        try:
            cl = get(f"{MGP}/session/{s['id']}/classification?test=false").get("classification") or []
        except Exception:
            continue
        rows = []
        for x in cl:
            if not x.get("position"):
                continue
            nm, tm = tidy((x.get("rider") or {}).get("full_name", ""), (x.get("team") or {}).get("name", ""), names)
            row = {"pos": str(x["position"]), "name": nm, "team": tm}
            if kind == "quali":
                row["time"] = re.sub(r"^0(\d:)", r"\1", (x.get("best_lap") or {}).get("time") or "")
            else:
                g = (x.get("gap") or {}).get("first")
                row["gap"] = x.get("time") if str(x["position"]) == "1" else (f"+{g}" if g else "")
            rows.append(row)
        rows.sort(key=lambda r: int(r["pos"]))
        if len(rows) >= 3:
            tabs.append({"label": label, "kind": kind, "rows": rows})
    return {"gp": gp, "updated": now.isoformat(), "tabs": tabs, "fast": True} if tabs else None


def fetch(key, data, now):
    try:
        return {"f1": f1, "motogp": motogp}.get(key, lambda d, n: None)(data, now)
    except Exception:
        return None


if __name__ == "__main__":  # prova: python3 tools/fast_results.py f1
    import os
    import sys
    k = sys.argv[1] if len(sys.argv) > 1 else "f1"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = json.load(open(os.path.join(root, "data", k + ".json"), encoding="utf-8"))
    n = parse(sys.argv[2]) if len(sys.argv) > 2 else datetime.now(timezone.utc)
    print(json.dumps(fetch(k, d, n), ensure_ascii=False, indent=1)[:3000])
