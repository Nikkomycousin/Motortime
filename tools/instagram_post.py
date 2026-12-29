#!/usr/bin/env python3
"""Pubblicazione automatica su Instagram (@motortime_italia) tramite le API ufficiali di Meta.

Due fasi, eseguite dal workflow .github/workflows/instagram.yml:

  python3 tools/instagram_post.py plan  --fonts URL --flags DIR
      decide cosa pubblicare (orari del weekend, risultati), scrive le schede HTML in
      build/social/ e l'elenco in build/social/pending.json. Stampa "work=1" se c'è lavoro.

  python3 tools/instagram_post.py publish --base URL
      pubblica le immagini (già trasformate in PNG e caricate in social/) e aggiorna
      tools/instagram_state.json, così niente viene pubblicato due volte.

Segreto richiesto: META_PAGE_TOKEN (token della Pagina Facebook collegata all'account Instagram).
"""
import json
import re
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import social_cards as sc  # noqa: E402
import fast_results  # noqa: E402
import f1_stats  # noqa: E402

ROOT = sc.ROOT
IG_USER = os.environ.get("IG_USER_ID", "17841480897571197")
FB_PAGE = os.environ.get("FB_PAGE_ID", "1470016799533338")
FB_CATCHUP = "--fb-catchup" in sys.argv  # recupero: solo Facebook per i post già usciti su Instagram
SLUG = {"f1": "formula-1", "motogp": "motogp", "wsbk": "superbike", "wec": "wec"}
GRAPH = "https://graph.facebook.com/v21.0"
STATE = os.path.join(ROOT, "tools", "instagram_state.json")
BUILD = os.path.join(ROOT, "build", "social")
OUT = os.path.join(ROOT, "social")
SITE_SOCIAL = "https://motortimeitalia.it/social"

# Campionati pubblicati su Instagram e Facebook (solo questi, per non intasare il profilo)
MAIN = ["f1", "motogp", "wec"]
# Pochi hashtag mirati (italiani) rendono più dei lunghi elenchi
TAGS = {
    "f1": "#F1 #Formula1 #F1Italia #FormulaUno #Ferrari",
    "motogp": "#MotoGP #MotoGPItalia #MotoMondiale #Ducati #Aprilia",
    "wsbk": "#WorldSBK #Superbike #SBK",
    "wec": "#WEC #FIAWEC #Hypercar #FerrariHypercar #Endurance",
    "news": "#F1 #MotoGP #WEC #Motorsport #MotorsportItalia",
}
# Domanda in fondo alla didascalia: i commenti fanno girare il post
ASK = {
    "weekend": ["Chi vince questo weekend? Scrivilo nei commenti 👇", "Il vostro pronostico per il podio? 👇",
                "Dove lo guardate: Sky, NOW o TV8? 👇"],
    "day": ["Chi vince oggi? Scrivilo nei commenti 👇", "Il vostro pronostico per oggi? 👇", "Chi tifate oggi? 👇"],
    "quali": ["Pole meritata? E in gara chi vince? 👇", "Chi vi ha sorpreso in qualifica? 👇", "Chi vince partendo da qui? 👇"],
    "sprint": ["Chi vi ha sorpreso nella Sprint? 👇", "Voto da 1 a 10 alla Sprint? 👇"],
    "race": ["Voto da 1 a 10 alla gara? 👇", "Chi è il vostro pilota del giorno? 👇", "Gara da ricordare o da dimenticare? 👇"],
    "news": ["Qual è la notizia più importante della settimana? 👇", "Quale notizia vi ha sorpreso di più? 👇"],
    "calendar": ["Quale gara aspettate di più? 👇", "Quale gara andrete a vedere dal vivo? 👇"],
    "stats_h2h": ["Quale testa a testa vi ha sorpreso di più? 👇", "Chi doveva fare di più? Scrivetelo nei commenti 👇"],
    "stats_numbers": ["Chi è stato il migliore della stagione? 👇", "Il vostro pilota dell'anno? 👇"],
    "stats_gains": ["Chi merita il premio rimonta? 👇", "Il sorpasso più bello della stagione? 👇"],
    "stats_quali_avg": ["Chi è il re del sabato? 👇", "Il giro secco più bello dell'anno? 👇"],
    "stats_dnf": ["La stagione più sfortunata? 👇", "Colpa del pilota o della macchina? 👇"],
    "daynews": ["Cosa ne pensate? Scrivetelo nei commenti 👇", "Siete d'accordo? 👇", "Buona o cattiva notizia? 👇"],
}


def ask(kind, sid):
    opts = ASK[kind]
    return opts[sum(map(ord, sid)) % len(opts)]
NAMES = {"f1": "Formula 1", "motogp": "MotoGP", "wsbk": "Superbike", "wec": "WEC"}


def now_utc():
    if "--now" in sys.argv:
        return sc.parse(sys.argv[sys.argv.index("--now") + 1])
    return datetime.now(timezone.utc)


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_state(state, now):
    cutoff = now - timedelta(days=60)
    state = {k: v for k, v in state.items() if (sc.parse(v) or now) > cutoff}
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def weekend_items(now, state):
    items = []
    for key in MAIN:
        w = sc.load(key).get("weekend") or {}
        ss = sorted([s for s in (w.get("sessions") or []) if sc.parse(s.get("start"))], key=lambda s: sc.parse(s["start"]))
        if not w.get("gp") or not ss:
            continue
        first, last = sc.parse(ss[0]["start"]), sc.parse(ss[-1]["start"])
        sid = f"weekend:{key}:{w['gp']}:{first:%Y%m%d}"
        # esce a metà settimana: dal mercoledì alle 10 (ora italiana) della settimana della gara
        fr = first.astimezone(sc.ROME)
        wed = (fr - timedelta(days=(fr.weekday() - 2) % 7)).replace(hour=10, minute=0, second=0, microsecond=0)
        start = max(wed, first - timedelta(days=4))
        if not (start <= now < first) or last < now:
            continue
        if sid in state and (not FB_CATCHUP or "fb:" + sid in state):
            continue
        key_s = [s for s in ss if s.get("key")]
        lines = []
        for s in key_s:
            d = sc.parse(s["start"]).astimezone(sc.ROME)
            lines.append(f"• {s['name']}: {sc.GIORNI[d.weekday()].lower()} alle {d:%H:%M}")
        cap = (f"🏁 {NAMES[key]} · {w['gp']}: gli orari del weekend in ora italiana e dove vederlo in TV\n\n"
               + "\n".join(lines) +
               "\n\n📲 Programma completo, meteo e risultati: link in bio (motortimeitalia.it)"
               "\n🔔 Promemoria prima di ogni sessione sul canale Telegram @motortimeitalia\n\n" + ask("weekend", sid) + "\n\n" + TAGS[key])
        items.append({"sid": sid, "ig": sid not in state, "name": f"weekend-{key}-{first:%Y%m%d}" + ("" if sid not in state else "-fb"), "kind": "weekend", "key": key, "caption": cap})
    return items


def tv_text(s):
    """Dove vederla, in testo semplice (per le didascalie)."""
    out = [re.sub(r"^(Diretta|In diretta)\s+", "", p).strip() for p in re.split(r"\s*·\s*", s.get("live") or "")]
    out = [p for p in out if p and "TV8" not in p]
    t = s.get("tv8")
    if isinstance(t, dict) and t.get("time"):
        d = sc.parse(t["time"])
        out.append("TV8 in diretta" if t.get("live") else (f"TV8 in differita alle {d.astimezone(sc.ROME):%H:%M}" if d else "TV8 in differita"))
    elif "TV8" in (s.get("live") or ""):
        out.append("TV8")
    return ", ".join(out)


def day_items(now, state):
    """Il giorno stesso: la mattina di ogni giorno con qualifiche, sprint o gara, gli orari di oggi."""
    items = []
    for key in MAIN:
        w = sc.load(key).get("weekend") or {}
        ss = sorted([s for s in (w.get("sessions") or []) if sc.parse(s.get("start"))], key=lambda s: sc.parse(s["start"]))
        if not w.get("gp") or not ss:
            continue
        today = now.astimezone(sc.ROME).date()
        todays = [s for s in ss if sc.parse(s["start"]).astimezone(sc.ROME).date() == today]
        keys = [s for s in todays if s.get("key")]
        if not keys:
            continue
        k0 = sc.parse(keys[0]["start"])
        morning = datetime(today.year, today.month, today.day, 8, 0, tzinfo=sc.ROME)
        if not (min(morning, k0 - timedelta(hours=3)) <= now < k0):
            continue
        sid = f"day:{key}:{w['gp']}:{today:%Y%m%d}"
        if sid in state and (not FB_CATCHUP or "fb:" + sid in state):
            continue
        lines = []
        for s in todays:
            d = sc.parse(s["start"]).astimezone(sc.ROME)
            tv = tv_text(s)
            lines.append(f"• {s['name']}: alle {d:%H:%M}" + (f" — {tv}" if tv else ""))
        cap = (f"📺 Oggi in pista · {NAMES[key]} · {w['gp']}\n\nGli orari di oggi in ora italiana e dove vederli:\n"
               + "\n".join(lines) +
               "\n\n📲 Programma completo e risultati: link in bio (motortimeitalia.it)"
               "\n🔔 Promemoria prima di ogni sessione sul canale Telegram @motortimeitalia\n\n" + ask("day", sid) + "\n\n" + TAGS[key])
        items.append({"sid": sid, "ig": sid not in state, "name": f"day-{key}-{today:%Y%m%d}" + ("" if sid not in state else "-fb"),
                      "kind": "day", "key": key, "day": today.isoformat(), "caption": cap})
    return items


def session_tabs(key, r):
    """Sessioni con classifica da pubblicare, in ordine di svolgimento: qualifiche, sprint, gara.
    WEC: solo la classe Hypercar."""
    tabs = [t for t in (r.get("tabs") or []) if t.get("rows") and t.get("kind") in ("race", "quali")]
    if key == "wec":
        tabs = [t for t in tabs if (t.get("cls") or "Hypercar") == "Hypercar"]
    rank = lambda t: 0 if t["kind"] == "quali" else (2 if str(t.get("label", "")).startswith(("Gara", "Feature")) else 1)
    return sorted(tabs, key=rank)


def result_sources(key, now):
    """Risultati da considerare: quelli rapidi (appena finita la sessione) e quelli del sito."""
    d = sc.load(key)
    out = []
    fast = fast_results.fetch(key, d, now)
    if fast:
        out.append(fast)
    r = d.get("results") or {}
    upd = sc.parse(r.get("updated"))
    if r.get("gp") and upd and now - upd <= timedelta(hours=30):
        out.append(r)
    return out


def results_items(now, state):
    items, seen = [], set()
    for key in MAIN:
        for r in result_sources(key, now):
            for t in session_tabs(key, r):
                label = t.get("label") or "Gara"
                sid = f"results:{key}:{r['gp']}:{t.get('cls') or ''}:{label}"
                if sid in seen or (sid in state and (not FB_CATCHUP or "fb:" + sid in state)):
                    continue
                seen.add(sid)
                pod = [x for x in t["rows"] if str(x.get("pos")) in ("1", "2", "3")][:3]
                if len(pod) < 3:
                    continue
                endu = key == "wec"

                def who(x):
                    if endu:  # endurance: vettura e equipaggio
                        return f"{x.get('team')} ({x.get('name')})"
                    return f"{x.get('name')} ({x.get('team')})"
                quali = t["kind"] == "quali"
                main_race = not quali and label.startswith(("Gara", "Feature"))
                if quali:
                    tm = lambda x: f" · {x['time']}" if str(x.get("time") or "").strip("—- ") else ""
                    lines = [f"🥇 Pole position: {who(pod[0])}{tm(pod[0])}",
                             f"2️⃣ {who(pod[1])}{tm(pod[1])}", f"3️⃣ {who(pod[2])}{tm(pod[2])}"]
                    cap = (f"⏱️ {NAMES[key]} · {r['gp']}: {label}, la griglia di partenza\n\n" + "\n".join(lines) +
                           "\n\n📲 Griglia completa e orari della gara: link in bio (motortimeitalia.it)")
                else:
                    medals = "\n".join(f"{m} {who(x)}" for m, x in zip(["🥇", "🥈", "🥉"], pod))
                    what = "della gara" if label.startswith("Gara") else f"della {label}"
                    cap = (f"🏁 {NAMES[key]} · {r['gp']}: il podio {what}\n\n{medals}\n\n"
                           + ("👉 Scorri per la top 10" + (" e la classifica" if sc.standings_fresh(sc.load(key), r["gp"]) else "") + "\n" if main_race else "")
                           + "📲 Ordine d'arrivo completo e classifica: link in bio (motortimeitalia.it)")
                kind_q = "quali" if quali else ("race" if main_race else "sprint")
                cap += "\n🔔 Risultati e promemoria anche su Telegram @motortimeitalia\n\n" + ask(kind_q, sid) + "\n\n" + TAGS[key]
                slug = "".join(c if c.isalnum() else "-" for c in f"{label}-{t.get('cls') or ''}".lower()).strip("-")
                items.append({"sid": sid, "ig": sid not in state, "name": f"results-{key}-{slug}-{now:%Y%m%d%H}" + ("" if sid not in state else "-fb"),
                              "kind": "results", "key": key, "tab": {"label": label, "cls": t.get("cls")}, "res": r,
                              "carousel": main_race, "caption": cap})
    return items


def news_items(now, state):
    """Il lunedì: le notizie principali della settimana (tutto l'anno, utile soprattutto d'inverno)."""
    loc = now.astimezone(sc.ROME)
    if loc.weekday() != 0 or loc.hour < 12:
        return []
    sid = f"news:{loc:%G-W%V}"
    if sid in state and (not FB_CATCHUP or "fb:" + sid in state):
        return []
    picks = sc.week_news(now)
    if len(picks) < 3:
        return []
    lines = "\n".join(f"• {x['title']}" for x in picks)
    cap = (f"🗞️ La settimana nei motori: le notizie da non perdere di F1, MotoGP e WEC\n\n{lines}\n\n"
           "📲 Tutte le notizie, aggiornate ogni giorno: link in bio (motortimeitalia.it)"
           "\n🔔 Orari e risultati anche su Telegram @motortimeitalia\n\n" + ask("news", sid) + "\n\n" + TAGS["news"])
    return [{"sid": sid, "ig": sid not in state, "name": f"news-{loc:%Y%m%d}" + ("" if sid not in state else "-fb"),
             "kind": "news", "key": "f1", "caption": cap}]


def race_day(now):
    """Oggi c'è una qualifica, una sprint o una gara di F1, MotoGP o WEC?"""
    today = now.astimezone(sc.ROME).date()
    for key in MAIN:
        for s in (sc.load(key).get("weekend") or {}).get("sessions") or []:
            d = sc.parse(s.get("start"))
            if s.get("key") and d and d.astimezone(sc.ROME).date() == today:
                return True
    return False


def day_news_items(now, state):
    """Ogni giorno verso pranzo la notizia più importante delle ultime 24 ore (non nei giorni di gara)."""
    loc = now.astimezone(sc.ROME)
    if not (12 <= loc.hour < 20):
        return []
    sid = f"daynews:{loc:%Y%m%d}"
    if FB_CATCHUP and sid in state and "fb:" + sid not in state:  # recupero solo Facebook
        x = next((n for n in (sc.load(k).get("news") or [] for k in MAIN) for n in n
                  if f"newsid:{n.get('id')}" in state and state[f"newsid:{n.get('id')}"] == state[sid]), None)
        if x:
            key = next(k for k in MAIN if x in (sc.load(k).get("news") or []))
            cap = (f"🗞️ {x['title']}\n\n{x['summary']}\n\nFonte: {x.get('source')}\n\n"
                   "📲 Tutte le notizie, aggiornate ogni giorno: link in bio (motortimeitalia.it)"
                   "\n🔔 Orari e risultati anche su Telegram @motortimeitalia\n\n" + ask("daynews", sid) + "\n\n" + TAGS[key])
            return [{"sid": sid, "ig": False, "name": f"daynews-{key}-{loc:%Y%m%d}-fb", "kind": "daynews", "key": key,
                     "news": {**x, "key": key}, "caption": cap}]
        return []
    if sid in state or race_day(now):
        return []
    rank = {"f1": 0, "motogp": 1, "wec": 2}
    cands = []
    for key in MAIN:
        for x in sc.load(key).get("news") or []:
            d = sc.parse(x.get("published"))
            if d and now - timedelta(hours=24) <= d <= now and x.get("title") and x.get("summary") \
                    and f"newsid:{x.get('id')}" not in state:
                cands.append({**x, "key": key, "_d": d})
    if not cands:
        return []
    cands.sort(key=lambda x: (not x.get("top"), rank[x["key"]], -x["_d"].timestamp()))
    x = cands[0]
    x.pop("_d")
    cap = (f"🗞️ {x['title']}\n\n{x['summary']}\n\nFonte: {x.get('source')}\n\n"
           "📲 Tutte le notizie, aggiornate ogni giorno: link in bio (motortimeitalia.it)"
           "\n🔔 Orari e risultati anche su Telegram @motortimeitalia\n\n" + ask("daynews", sid) + "\n\n" + TAGS[x["key"]])
    return [{"sid": sid, "newsid": f"newsid:{x.get('id')}", "ig": True, "name": f"daynews-{x['key']}-{loc:%Y%m%d}",
             "kind": "daynews", "key": x["key"], "news": x, "caption": cap}]


def stats_items(now, state):
    """Statistiche F1 della stagione (testa a testa, numeri, rimonte...).
    Fuori stagione: martedì, giovedì e sabato sera, un argomento alla volta.
    Durante la stagione: il martedì dopo ogni GP, un argomento a rotazione aggiornato."""
    loc = now.astimezone(sc.ROME)
    if not (18 <= loc.hour < 22):
        return []
    d = sc.load("f1")
    ss = [sc.parse(s.get("start")) for s in (d.get("weekend") or {}).get("sessions") or []]
    ss = [x for x in ss if x]
    season = loc.year if loc.month >= 3 else loc.year - 1
    near = any(now - timedelta(days=2) <= x <= now + timedelta(days=10) for x in ss)
    done = [t for t in sc.STATS_TOPICS if f"stats:{season}:{t}" in state]
    if not near and loc.weekday() in (1, 3, 5):  # fuori stagione
        todo = [t for t in sc.STATS_TOPICS if t not in done]
        if not todo:
            return []
        topic, sid = todo[0], f"stats:{season}:{todo[0]}"
    elif loc.weekday() == 1:  # in stagione, martedì dopo il GP
        last = max((x for x in ss if x <= now), default=None)
        if not last or now - last > timedelta(days=3):
            return []
        topic = sc.STATS_TOPICS[(loc.isocalendar()[1]) % len(sc.STATS_TOPICS)]
        sid = f"stats:{season}:{topic}:{loc:%Y%m%d}"
    else:
        return []
    if sid in state:
        return []
    return [{"sid": sid, "ig": True, "name": f"stats-{topic.replace('_', '-')}-{loc:%Y%m%d}", "kind": "stats",
             "key": "f1", "topic": topic, "season": season, "caption": ""}]


def stats_caption(it, st):
    t, season = it["topic"], st["season"]
    if t in ("h2h_quali", "h2h_race"):
        what = "in qualifica" if t == "h2h_quali" else "in gara"
        lines = "\n".join(f"• {p['team']}: {p['a']} {p['score'][0]}-{p['score'][1]} {p['b']}" for p in st[t][:4])
        top = (f"⚔️ Testa a testa {what}: chi ha battuto più volte il compagno di squadra nella F1 {season}?\n\n"
               f"I duelli più netti:\n{lines}\n\n👉 Tutte le {len(st[t])} squadre nell'immagine")
        q = "stats_h2h"
    elif t == "numbers":
        lines = "\n".join(f"• {x['name']}: {x['wins']} vittorie, {x['poles']} pole, {x['podiums']} podi" for x in st[t][:3])
        top = f"📊 La F1 {season} in numeri: vittorie, pole, podi e punti dei protagonisti\n\n{lines}"
        q = "stats_numbers"
    elif t == "gains":
        lines = "\n".join(f"• {x['name']}: {x['gain']:+d} posizioni" for x in st[t][:3])
        top = f"🚀 Le rimonte della F1 {season}: chi ha guadagnato più posizioni dalla griglia al traguardo\n\n{lines}"
        q = "stats_gains"
    elif t == "quali_avg":
        lines = "\n".join(f"• {x['name']}: {str(x['qavg']).replace('.', ',')}" for x in st[t][:3])
        top = f"⏱️ Il sabato della F1 {season}: la posizione media in qualifica\n\n{lines}"
        q = "stats_quali_avg"
    else:
        lines = "\n".join(f"• {x['name']}: {x['dnf']}" for x in st[t][:3])
        top = f"💥 Le delusioni della F1 {season}: chi ha visto più spesso la bandiera a scacchi da fermo\n\nGare senza arrivare al traguardo:\n{lines}"
        q = "stats_dnf"
    return (top + f"\n\nDati ufficiali dopo {st['rounds']} gare.\n\n"
            "📲 Classifiche, risultati e orari della F1: link in bio (motortimeitalia.it)"
            "\n🔔 Orari e risultati anche su Telegram @motortimeitalia\n\n" + ask(q, it["sid"]) + "\n\n" + TAGS["f1"])


def calendar_items(now, state):
    """Quando esce il calendario della nuova stagione: un post con tutte le gare (una volta sola)."""
    items = []
    for key in MAIN:
        cal = sc.load(key).get("calendar") or {}
        rounds = [r for r in cal.get("rounds") or [] if r.get("date")]
        if not cal.get("season") or len(rounds) < 5 or any(r.get("winner") for r in rounds):
            continue  # solo un calendario nuovo, prima della prima gara
        if min(r["date"] for r in rounds) < now.date().isoformat():
            continue
        sid = f"calendar:{key}:{cal['season']}"
        if sid in state and (not FB_CATCHUP or "fb:" + sid in state):
            continue
        first = min(rounds, key=lambda r: r["date"])
        d = datetime.fromisoformat(first["date"])
        cap = (f"📅 {NAMES[key]}: il calendario {cal['season']} con tutte le {len(rounds)} gare\n\n"
               f"Si parte {d.day} {sc.MESI[d.month - 1]} con {first.get('name')}.\n\n"
               "💾 Salvalo per averlo sempre a portata di mano\n"
               "📲 Orari in ora italiana e canali TV di ogni weekend: link in bio (motortimeitalia.it)\n\n"
               + ask("calendar", sid) + "\n\n" + TAGS[key])
        items.append({"sid": sid, "ig": sid not in state, "name": f"calendar-{key}-{cal['season']}" + ("" if sid not in state else "-fb"),
                      "kind": "calendar", "key": key, "caption": cap})
    return items


def with_link(it):
    """Nella didascalia l'indirizzo della pagina del campionato (su Instagram si clicca dalla bio)."""
    slug = "" if it["kind"] in ("news", "daynews") else SLUG.get(it["key"], "")
    site = "motortimeitalia.it" + (f"/{slug}" if slug else "")
    return it["caption"].replace(": link in bio (motortimeitalia.it)", f" 👉 {site} (link cliccabile in bio)")


def extra_reel_items(arg, state):
    """Reel a richiesta (avvio manuale del workflow): "campionato:sessione", es. "f1:Gara".
    Usa gli ultimi risultati del sito; esce solo su Instagram e una volta sola."""
    key, _, label = arg.partition(":")
    r = sc.load(key).get("results") or {}
    upd = sc.parse(r.get("updated"))
    if key not in MAIN or not r.get("gp") or not upd:
        return []
    out = []
    for it in results_items(upd + timedelta(minutes=5), {}):
        if it["key"] == key and it["tab"]["label"] == (label or "Gara") and it["res"].get("gp") == r["gp"]:
            sid = "reel:" + it["sid"]
            if sid in state:
                continue
            it.update({"sid": sid, "reel_only": True, "carousel": False, "name": it["name"] + "-extra",
                       "caption": it["caption"].replace("👉 Scorri per la top 10 e la classifica\n", "").replace("👉 Scorri per la top 10\n", "")})
            out.append(it)
            break
    return out


def plan():
    fonts = sys.argv[sys.argv.index("--fonts") + 1]
    sc.FLAGS = sys.argv[sys.argv.index("--flags") + 1] if "--flags" in sys.argv else None
    now = now_utc()
    state = load_state()
    first_run = state is None
    state = state or {}
    os.makedirs(BUILD, exist_ok=True)
    extra = sys.argv[sys.argv.index("--extra-reel") + 1] if "--extra-reel" in sys.argv else ""
    items = ((extra_reel_items(extra, state) if extra else [])
             + results_items(now, state) + day_items(now, state) + weekend_items(now, state)
             + calendar_items(now, state) + news_items(now, state) + stats_items(now, state) + day_news_items(now, state))
    if first_run:  # al primo avvio non pubblica risultati vecchi
        for it in [i for i in items if i["kind"] == "results"]:
            state[it["sid"]] = now.isoformat()
        items = [i for i in items if i["kind"] != "results"]
        save_state(state, now)
    pending = []
    story_n = sum(1 for k in state if k.startswith("results:"))  # per cambiare stile alle storie dei risultati
    for it in items[:4]:  # al massimo 4 pubblicazioni per giro
        pages = {}
        k, n = it["key"], it["name"]
        if it["kind"] in ("weekend", "day"):
            pages[n] = sc.weekend_card(k, fonts, day=it.get("day"))
            if it["ig"]:
                pages[n + "-story"] = sc.weekend_card(k, fonts, story=True, day=it.get("day"))
                if it["kind"] == "day":
                    pages[n + "-reel"] = sc.weekend_card(k, fonts, day=it.get("day"), reel=True)
        elif it["kind"] == "results":
            pages[n] = sc.results_card(k, fonts, it.get("tab"), it.get("res"))
            if it["ig"]:
                pages[n + "-reel"] = sc.results_card(k, fonts, it.get("tab"), it.get("res"), reel=True)
                if not it.get("reel_only"):  # storia dei risultati, ogni volta con uno stile diverso
                    pages[n + "-story"] = sc.result_story(k, fonts, it.get("tab"), it.get("res"), style=story_n)
                    story_n += 1
                if it.get("carousel"):
                    pages[n + "-2"] = sc.table_card(k, fonts, it["tab"], it.get("res"))
                    pages[n + "-3"] = sc.standings_card(k, fonts, it["res"].get("gp"))
        elif it["kind"] == "news":
            pages[n] = sc.news_card(fonts, now)
            if it["ig"]:
                pages[n + "-story"] = sc.news_card(fonts, now, story=True)
        elif it["kind"] == "daynews":
            pages[n] = sc.day_news_card(fonts, it["news"])
            pages[n + "-story"] = sc.day_news_card(fonts, it["news"], story=True)
            pages[n + "-reel"] = sc.day_news_card(fonts, it["news"], reel=True)
        elif it["kind"] == "stats":
            try:
                st = f1_stats.season_stats(it["season"], sc.load("f1"))
                if not st:
                    continue  # dati non disponibili: si riprova al giro dopo
                it["caption"] = stats_caption(it, st)
                pages[n] = sc.stats_card(it["topic"], st, fonts)
            except Exception as ex:  # un problema con le statistiche non deve fermare gli altri post
                print(f"Statistiche non pubblicate: {ex}", file=sys.stderr)
                continue
        elif it["kind"] == "calendar":
            pages[n] = sc.calendar_card(k, fonts)
        if not pages.get(n):
            continue
        for name, h in pages.items():
            if h:
                open(os.path.join(BUILD, name + ".html"), "w", encoding="utf-8").write(h)
        it["image"] = n + ".png"
        if pages.get(n + "-story"):
            it["story"] = n + "-story.png"
        if pages.get(n + "-reel"):
            it["reel"] = n + "-reel.mp4"
        if it.get("carousel") and pages.get(n + "-2"):
            it["slides"] = [n + ".png"] + [f"{n}-{i}.png" for i in (2, 3) if pages.get(f"{n}-{i}")]
        it.pop("res", None)
        it.pop("news", None)
        it["caption"] = with_link(it)
        pending.append(it)
    json.dump(pending, open(os.path.join(BUILD, "pending.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # pulizia: immagini e video pubblicati da più di 14 giorni (i video, più pesanti, dopo 3)
    if os.path.isdir(OUT):
        for f in os.listdir(OUT):
            p = os.path.join(OUT, f)
            m = re.search(r"-(20\d{6})", f)
            age = (now.date() - datetime.strptime(m.group(1), "%Y%m%d").date()).days if m else 0
            if (f.endswith(".png") and (age > 14 or time.time() - os.path.getmtime(p) > 14 * 86400)) or (f.endswith(".mp4") and age > 3):
                os.remove(p)
    print(f"work={1 if pending else 0}")
    for it in pending:
        extra = [x for x, ok in (("storia", it.get("story")), ("reel", it.get("reel")), ("carosello", it.get("slides"))) if ok]
        print("da pubblicare:", it["name"], f"(+ {', '.join(extra)})" if extra else "")


def preview():
    """Anteprima senza pubblicare (avvio manuale del workflow): crea le grafiche richieste
    in build/social, che il workflow allega all'esecuzione. Per ora: "stats" (statistiche F1)."""
    fonts = sys.argv[sys.argv.index("--fonts") + 1]
    sc.FLAGS = sys.argv[sys.argv.index("--flags") + 1] if "--flags" in sys.argv else None
    what = sys.argv[sys.argv.index("--preview") + 1]
    os.makedirs(BUILD, exist_ok=True)
    now = now_utc()
    n = 0
    if what.startswith("stats"):
        loc = now.astimezone(sc.ROME)
        season = loc.year if loc.month >= 3 else loc.year - 1
        st = f1_stats.season_stats(season, sc.load("f1"))
        for t in sc.STATS_TOPICS if what == "stats" else [what.split(":", 1)[1]]:
            h = sc.stats_card(t, st, fonts) if st else None
            if h:
                open(os.path.join(BUILD, f"anteprima-{t.replace('_', '-')}.html"), "w", encoding="utf-8").write(h)
                open(os.path.join(BUILD, f"anteprima-{t.replace('_', '-')}.txt"), "w", encoding="utf-8").write(
                    stats_caption({"topic": t, "sid": "anteprima"}, st))
                n += 1
    print(f"anteprime: {n}")
    print("work=2" if n else "work=0")


# ---------- pulizia: post con gli orari più vecchi di un mese ----------
GRAPH_DEL = "https://graph.facebook.com/v24.0"
CLEAN_DAYS = 30
CLEAN_MAX = 20  # cancellazioni al massimo per giorno, per andare piano


def is_schedule_post(text):
    """Solo i post con gli orari (weekend e Oggi in pista): dopo la gara non servono più.
    Podi, statistiche, notizie e calendari restano."""
    t = str(text or "")
    return ": gli orari del weekend in ora italiana" in t or t.startswith("📺 Oggi in pista")


def graph_get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read())


def graph_delete(obj_id, token):
    req = urllib.request.Request(f"{GRAPH_DEL}/{obj_id}?access_token={urllib.parse.quote(token)}", method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode(errors="replace")) from None


def old_schedule_posts(first_url, text_field, time_field, cutoff, pages=12, reels=False):
    """Post con gli orari (e, su Instagram, tutti i Reel) più vecchi della data indicata."""
    out, url = [], first_url
    for _ in range(pages):
        data = graph_get(url)
        for x in data.get("data") or []:
            d = sc.parse(str(x.get(time_field, "")).replace("+0000", "+00:00"))
            if d and d < cutoff and (is_schedule_post(x.get(text_field)) or (reels and x.get("media_product_type") == "REELS")):
                out.append(x)
        url = (data.get("paging") or {}).get("next")
        if not url:
            break
    return out


def cleanup():
    """Una volta al giorno cancella da Instagram e dalla Pagina Facebook i post con gli orari
    pubblicati da più di un mese, e su Instagram anche i Reel. Con --dry-run elenca soltanto."""
    token = os.environ.get("META_PAGE_TOKEN", "").strip()
    dry = "--dry-run" in sys.argv
    now = now_utc()
    state = load_state() or {}
    key = f"cleanup:{now.astimezone(sc.ROME):%Y%m%d}"
    if not token or (key in state and not dry):
        return
    cutoff = now - timedelta(days=CLEAN_DAYS)
    q = urllib.parse.quote(token)
    found = []
    try:
        found += [("Instagram", x["id"], x.get("timestamp"), x.get("caption")) for x in old_schedule_posts(
            f"{GRAPH}/{IG_USER}/media?fields=id,caption,timestamp,media_product_type&limit=50&access_token={q}",
            "caption", "timestamp", cutoff, reels=True)]
    except Exception as ex:
        print(f"Pulizia Instagram: elenco non disponibile ({ex})", file=sys.stderr)
    try:
        found += [("Facebook", x["id"], x.get("created_time"), x.get("message")) for x in old_schedule_posts(
            f"{GRAPH}/{FB_PAGE}/posts?fields=id,message,created_time&limit=50&access_token={q}", "message", "created_time", cutoff)]
    except Exception as ex:
        print(f"Pulizia Facebook: elenco non disponibile ({ex})", file=sys.stderr)
    done = 0
    for where, oid, when, text in found[:CLEAN_MAX]:
        title = str(text or "").split("\n")[0][:80]
        if dry:
            print(f"da cancellare ({where}, {str(when)[:10]}): {title}")
            continue
        try:
            graph_delete(oid, token)
            done += 1
            print(f"cancellato ({where}, {str(when)[:10]}): {title}")
        except Exception as ex:
            print(f"non cancellato ({where} {oid}): {ex}", file=sys.stderr)
    print(f"Pulizia: {len(found)} post con orari o Reel più vecchi di {CLEAN_DAYS} giorni" + ("" if dry else f", cancellati {done}"))
    if not dry and len(found) <= CLEAN_MAX:  # se ne restano altri, si continua al giro dopo
        state[key] = now.isoformat()
        save_state(state, now)


def api(path, params, token):
    data = urllib.parse.urlencode({**params, "access_token": token}).encode()
    req = urllib.request.Request(f"{GRAPH}/{path}", data=data)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode(errors="replace")) from None


def wait_ready(cid, token, tries=20):
    for _ in range(tries):
        q = urllib.parse.urlencode({"fields": "status_code", "access_token": token})
        with urllib.request.urlopen(f"{GRAPH}/{cid}?{q}", timeout=30) as r:
            st = json.loads(r.read()).get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"elaborazione Instagram: {st}")
        time.sleep(6)
    raise RuntimeError("elaborazione Instagram troppo lenta")


def publish_one(url, caption, token, story=False):
    params = {"image_url": url}
    if story:
        params["media_type"] = "STORIES"
    else:
        params["caption"] = caption
    cid = api(f"{IG_USER}/media", params, token)["id"]
    wait_ready(cid, token)
    return api(f"{IG_USER}/media_publish", {"creation_id": cid}, token)["id"]


def publish_carousel(urls, caption, token):
    kids = []
    for u in urls:
        kids.append(api(f"{IG_USER}/media", {"image_url": u, "is_carousel_item": "true"}, token)["id"])
    for k in kids:
        wait_ready(k, token)
    cid = api(f"{IG_USER}/media", {"media_type": "CAROUSEL", "children": ",".join(kids), "caption": caption}, token)["id"]
    wait_ready(cid, token)
    return api(f"{IG_USER}/media_publish", {"creation_id": cid}, token)["id"]


def video_url(base, name):
    """I video vanno serviti come video/mp4: si usa il sito (GitHub Pages) appena l'ha pubblicato."""
    site = f"{SITE_SOCIAL}/{name}"
    for _ in range(30):  # fino a ~6 minuti
        try:
            req = urllib.request.Request(site, method="HEAD", headers={"User-Agent": "Motortime/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status == 200 and "video" in (r.headers.get("Content-Type") or ""):
                    return site
        except Exception:
            pass
        time.sleep(12)
    return f"{base}/{name}"


def publish_reel(url, caption, token):
    cid = api(f"{IG_USER}/media", {"media_type": "REELS", "video_url": url, "caption": caption, "share_to_feed": "true"}, token)["id"]
    wait_ready(cid, token, tries=60)  # i video richiedono più tempo
    return api(f"{IG_USER}/media_publish", {"creation_id": cid}, token)["id"]


def fb_post(it, base, token):
    msg = re.sub(r"motortimeitalia\.it(/[\w-]+)? \(link cliccabile in bio\)", lambda m: f"https://motortimeitalia.it{m.group(1) or ''}/", it["caption"])
    msg = msg.replace("link in bio (motortimeitalia.it)", f"https://motortimeitalia.it/{SLUG.get(it['key'], '')}/")
    msg = msg.replace("👉 Scorri per la top 10", "👉 Nelle foto la top 10")
    slides = [s for s in (it.get("slides") or []) if os.path.exists(os.path.join(OUT, s))] or [it["image"]]
    if len(slides) == 1:
        api(f"{FB_PAGE}/photos", {"url": f"{base}/{slides[0]}", "message": msg}, token)
        return
    ids = [api(f"{FB_PAGE}/photos", {"url": f"{base}/{s}", "published": "false"}, token)["id"] for s in slides]
    params = {"message": msg}
    for i, x in enumerate(ids):
        params[f"attached_media[{i}]"] = json.dumps({"media_fbid": x})
    api(f"{FB_PAGE}/feed", params, token)


def publish():
    base = sys.argv[sys.argv.index("--base") + 1].rstrip("/")
    token = os.environ.get("META_PAGE_TOKEN", "").strip()
    now = now_utc()
    state = load_state() or {}
    try:
        pending = json.load(open(os.path.join(BUILD, "pending.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pending = []
    if not token:
        print("Manca META_PAGE_TOKEN: nessuna pubblicazione.")
        return
    done = 0
    for it in pending:
        if not it.get("ig", True):  # recupero solo Facebook
            try:
                fb_post(it, base, token)
                state["fb:" + it["sid"]] = now.isoformat()
                done += 1
                print("pubblicato su Facebook:", it["name"])
            except Exception as ex:
                print(f"Facebook non pubblicato ({it['name']}): {ex}", file=sys.stderr)
            continue
        has_reel = it.get("reel") and os.path.exists(os.path.join(OUT, it["reel"]))
        if it.get("reel_only"):  # Reel a richiesta: solo Instagram
            try:
                if not has_reel:
                    raise RuntimeError("video mancante")
                publish_reel(video_url(base, it["reel"]), it["caption"], token)
                state[it["sid"]] = now.isoformat()
                done += 1
                print("pubblicato (reel):", it["name"])
            except Exception as ex:
                print(f"Reel non pubblicato ({it['name']}): {ex}", file=sys.stderr)
            continue
        slides = [s for s in (it.get("slides") or []) if os.path.exists(os.path.join(OUT, s))]
        try:
            if len(slides) > 1:  # gara: carosello (podio, top 10, classifica) + Reel a parte
                publish_carousel([f"{base}/{s}" for s in slides], it["caption"], token)
            elif has_reel:  # griglia, sprint, oggi in pista: Reel (se non riesce, immagine)
                try:
                    publish_reel(video_url(base, it["reel"]), it["caption"], token)
                    has_reel = False  # già usato come post principale
                except Exception as ex:
                    print(f"Reel non riuscito ({it['name']}), pubblico l'immagine: {ex}", file=sys.stderr)
                    has_reel = False
                    publish_one(f"{base}/{it['image']}", it["caption"], token)
            else:
                publish_one(f"{base}/{it['image']}", it["caption"], token)
            state[it["sid"]] = now.isoformat()
            if it.get("newsid"):
                state[it["newsid"]] = now.isoformat()
            done += 1
            print("pubblicato:", it["name"])
            if has_reel:  # Reel in più dopo il carosello della gara
                try:
                    publish_reel(video_url(base, it["reel"]), it["caption"].replace("👉 Scorri per la top 10", "👉 Top 10 nel post del podio"), token)
                except Exception as ex:
                    print(f"Reel non pubblicato ({it['name']}): {ex}", file=sys.stderr)
            if it.get("story"):
                try:
                    publish_one(f"{base}/{it['story']}", "", token, story=True)
                except Exception as ex:  # la storia è un extra: se fallisce il post resta valido
                    print(f"Storia non pubblicata ({it['name']}): {ex}", file=sys.stderr)
            # stesso post sulla Pagina Facebook (tentato una sola volta)
            try:
                fb_post(it, base, token)
                state["fb:" + it["sid"]] = now.isoformat()
                print("pubblicato su Facebook:", it["name"])
            except Exception as ex:
                print(f"Facebook non pubblicato ({it['name']}): {ex}", file=sys.stderr)
        except Exception as ex:
            print(f"Errore pubblicazione {it['name']}: {ex}", file=sys.stderr)
    save_state(state, now)
    print(f"Pubblicati {done} di {len(pending)}")


if __name__ == "__main__":
    {"plan": plan, "publish": publish, "preview": preview, "cleanup": cleanup}[sys.argv[1]]()
