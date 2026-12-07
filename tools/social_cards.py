#!/usr/bin/env python3
"""Genera le schede grafiche per i social (Instagram) dai file in data/.

    python3 tools/social_cards.py OUTDIR [--fonts DIR]

Scrive in OUTDIR una pagina HTML per ogni scheda (1080x1350 post, 1080x1920 storia);
uno script separato le fotografa in PNG. Tipi di scheda:
  weekend-<campionato>   orari del weekend in ora italiana con i canali TV
  results-<campionato>   podio dell'ultima gara + prime posizioni della classifica
                         (results_card con tab: una scheda per qualifiche, sprint o gara)
"""
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROME = ZoneInfo("Europe/Rome")
GIORNI = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre"]
SERIES = {
    "f1": ("Formula 1", "F1", "#e8002d"), "f2": ("Formula 2", "F2", "#2f74ff"), "f3": ("Formula 3", "F3", "#8e5cf0"),
    "motogp": ("MotoGP", "MotoGP", "#e5541a"), "moto2": ("Moto2", "Moto2", "#c9a227"), "moto3": ("Moto3", "Moto3", "#d6336c"),
    "wsbk": ("Superbike", "WorldSBK", "#c8102e"), "wssp": ("Supersport", "WorldSSP", "#0a84c6"),
    "wssp300": ("World Sportbike", "WorldSPB", "#4c9a2a"), "wec": ("WEC", "WEC", "#13a374"),
    "elms": ("ELMS", "ELMS", "#3b5bdb"), "imsa": ("IMSA", "IMSA", "#b5179e"), "alms": ("Asian Le Mans", "ALMS", "#0e7c9b"),
}
e = lambda s: html.escape(str(s if s is not None else ""), quote=True)


def parse(ts):
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


COUNTRY = [  # parola nel nome del circuito o del GP -> codice paese (bandiera)
    (r"qatar|lusail|losail", "qa"), (r"valencia|cheste|ricardo tormo|jerez|arag|motorland|catalunya|barcel|montmel|madrid", "es"),
    (r"portim|algarve|portogallo|estoril", "pt"), (r"abu dhabi|yas marina", "ae"), (r"bahrain|sakhir", "bh"), (r"jeddah|arabia", "sa"),
    (r"las vegas|americas|austin|cota|miami|daytona|sebring|road atlanta|petit le mans|indianapolis|watkins|laguna|long beach|road america|elkhart|detroit|virginia|lime rock", "us"),
    (r"monza|imola|mugello|misano|cremona|vallelunga", "it"), (r"phillip island|albert park|melbourne|australia", "au"),
    (r"silverstone|donington|gran bretagna", "gb"), (r"\bspa\b|francorchamps|belgio", "be"), (r"zandvoort|assen|olanda", "nl"),
    (r"le mans|sarthe|paul ricard|castellet|magny|francia", "fr"), (r"sachsenring|hockenheim|n.rburgring|germania", "de"),
    (r"brno|\bmost\b|repubblica ceca", "cz"), (r"balaton|hungaroring|ungheria", "hu"), (r"red bull ring|spielberg|austria", "at"),
    (r"monaco|monte.?carlo", "mc"), (r"montr.al|mosport|canadian tire|canada", "ca"), (r"messico|mexico|hermanos", "mx"),
    (r"interlagos|s.o paulo|goi.nia|brasile", "br"), (r"baku|azerbaigian", "az"), (r"singapore|marina bay", "sg"),
    (r"suzuka|motegi|fuji|giappone", "jp"), (r"shanghai|cina", "cn"), (r"sepang|malesia", "my"), (r"mandalika|indonesia", "id"),
    (r"buriram|chang|thailandia", "th"), (r"termas|rio hondo|argentina", "ar"),
]


def flag(text, flags_dir):
    t = (text or "").lower()
    for rx, cc in COUNTRY:
        if re.search(rx, t):
            path = os.path.join(flags_dir or "", cc + ".svg")
            if flags_dir and os.path.exists(path):
                import base64
                b = base64.b64encode(open(path, "rb").read()).decode()
                return f'<img class="flag" src="data:image/svg+xml;base64,{b}" alt="">'
            return ""
    return ""


def coords(w):
    if isinstance(w.get("lat"), (int, float)) and isinstance(w.get("lon"), (int, float)):
        return w["lat"], w["lon"]
    src = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    t = f"{w.get('circuit', '')} {w.get('gp', '')}".lower()
    for rx, la, lo in re.findall(r"\[/(.*?)/,(-?[\d.]+),(-?[\d.]+)\]", src):
        try:
            if re.search(rx, t):
                return float(la), float(lo)
        except re.error:
            continue
    return None


_WX = {}
FLAGS = None


def weather(w, iso):
    """Previsione oraria Open-Meteo per l'inizio della sessione: (codice, temperatura, prob. pioggia) o None."""
    if os.environ.get("MT_WX_DEMO"):  # solo per le anteprime grafiche: valori di esempio
        demo = [(1, 18, 5), (2, 19, 10), (61, 15, 70), (0, 20, 0)]
        return demo[sum(map(ord, str(iso))) % len(demo)]
    c = coords(w)
    d = parse(iso)
    if not c or not d or d - datetime.now(timezone.utc) > timedelta(days=15):
        return None
    key = f"{c[0]:.2f},{c[1]:.2f}"
    if key not in _WX:
        try:
            import urllib.request
            url = (f"https://api.open-meteo.com/v1/forecast?latitude={c[0]}&longitude={c[1]}"
                   "&hourly=temperature_2m,precipitation_probability,weather_code&timezone=UTC&forecast_days=16")
            _WX[key] = json.loads(urllib.request.urlopen(url, timeout=15).read())["hourly"]
        except Exception:
            _WX[key] = None
    h = _WX[key]
    if not h:
        return None
    stamp = d.replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:00")
    if stamp not in h["time"]:
        return None
    i = h["time"].index(stamp)
    return h["weather_code"][i], round(h["temperature_2m"][i]), h["precipitation_probability"][i]


def wx_icon(code):
    sun = '<circle cx="12" cy="12" r="4.5" fill="#f5c542"/><g stroke="#f5c542" stroke-width="2" stroke-linecap="round"><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/></g>'
    cloud = '<path d="M7 18h10a4 4 0 0 0 .4-8 5.5 5.5 0 0 0-10.6 1.5A3.3 3.3 0 0 0 7 18z" fill="#c9ccd3"/>'
    rain = cloud + '<g stroke="#4ea1ff" stroke-width="2" stroke-linecap="round"><path d="M9 20.5l-1 2M13 20.5l-1 2M17 20.5l-1 2"/></g>'
    if code == 0:
        g = sun
    elif code <= 2:
        g = '<g transform="translate(-3 -3) scale(.8)">' + sun + "</g>" + cloud
    elif code <= 48:
        g = cloud
    else:
        g = rain
    return f'<svg class="wxi" viewBox="0 0 24 24">{g}</svg>'


def load(key):
    try:
        return json.load(open(os.path.join(ROOT, "data", key + ".json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def logo():
    src = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    m = re.search(r'<svg class="mtlogo".*?</svg>', src, re.S)
    return m.group(0) if m else "MOTORTIME"


def css(fonts):
    return f"""
@font-face{{font-family:Archivo;src:url({fonts}/archivo-latin-wdth-normal.woff2) format("woff2");font-weight:100 900;font-stretch:62% 125%}}
@font-face{{font-family:JBM;src:url({fonts}/jetbrains-mono-latin-500-normal.woff2) format("woff2");font-weight:500}}
@font-face{{font-family:JBM;src:url({fonts}/jetbrains-mono-latin-700-normal.woff2) format("woff2");font-weight:700}}
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{width:1080px;height:var(--h);background:#0b0c0e}}
body{{font-family:Archivo,sans-serif;color:#f1efea;position:relative;overflow:hidden}}
.card{{position:absolute;inset:0;display:flex;flex-direction:column;padding:0 72px 64px}}
.kerb{{position:absolute;left:0;right:0;top:0;height:18px;background:repeating-linear-gradient(90deg,var(--c) 0 44px,#f1efea 44px 88px)}}
.glow{{position:absolute;right:-260px;top:-260px;width:820px;height:820px;border-radius:50%;background:radial-gradient(circle,color-mix(in srgb,var(--c) 30%,transparent),transparent 65%)}}
.top{{display:flex;justify-content:space-between;align-items:center;margin-top:70px;position:relative}}
.mtlogo{{height:46px;width:auto;color:#f1efea}}
.tag{{background:var(--c);color:#fff;font-weight:800;font-stretch:112%;font-size:30px;letter-spacing:.06em;text-transform:uppercase;padding:10px 20px;border-radius:6px}}
.kicker{{margin-top:52px;font-size:30px;font-weight:600;letter-spacing:.14em;text-transform:uppercase;color:#a3a6ad;position:relative}}
.kicker b{{color:var(--c);font-weight:800}}
h1{{font-size:88px;line-height:.92;font-weight:900;font-stretch:118%;text-transform:uppercase;letter-spacing:-.01em;margin-top:14px;position:relative}}
.sub{{font-size:32px;color:#a3a6ad;margin-top:16px;position:relative}}
.days{{margin-top:44px;display:flex;flex-direction:column;gap:30px;flex:1;position:relative}}
.day h3{{font-size:28px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:#a3a6ad;padding-bottom:10px;border-bottom:2px solid rgba(255,255,255,.1);margin-bottom:6px}}
.row{{display:flex;align-items:center;gap:28px;padding:12px 0}}
.t{{font-family:JBM;font-weight:700;font-size:46px;width:158px;letter-spacing:-.02em}}
.n{{font-size:38px;font-weight:600;flex:1;line-height:1.1}}
.row.key .n{{font-weight:800}}
.row.key .t{{color:var(--c)}}
.row:not(.key){{opacity:.72}}
.row:not(.key) .t{{font-size:40px}}
.row:not(.key) .n{{font-size:33px}}
.ch{{display:flex;gap:10px;flex-direction:column;align-items:flex-end;max-width:440px}}
.chip{{font-size:23px;font-weight:700;padding:7px 14px;border-radius:999px;background:#1b1e24;color:#d8d6d0;white-space:nowrap}}
.chip.free{{background:#7c6cf0;color:#fff}}
.note{{font-size:27px;color:#a3a6ad;line-height:1.35;margin-top:18px;position:relative}}
.foot{{display:flex;justify-content:space-between;align-items:flex-end;margin-top:28px;padding-top:26px;border-top:2px solid rgba(255,255,255,.1);position:relative}}
.foot .site{{font-size:34px;font-weight:800;font-stretch:110%}}
.foot .tz{{font-size:26px;color:#a3a6ad;text-align:right;line-height:1.35}}
/* risultati */
.podium{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:22px;margin-top:40px;align-items:end;position:relative}}
.p{{background:#14161b;border-radius:14px;padding:28px 24px;display:flex;flex-direction:column;gap:10px;border-top:8px solid #3a3d44}}
.p.p1{{border-top-color:var(--c);padding-top:36px;background:#181b21}}
.p .pos{{font-family:JBM;font-weight:700;font-size:64px;line-height:1}}
.p.p1 .pos{{font-size:80px;color:var(--c)}}
.p .nm{{font-size:36px;font-weight:800;line-height:1.05;font-stretch:96%}}
.p.p1 .nm{{font-size:42px}}
.p .tm{{font-size:25px;color:#a3a6ad;line-height:1.2}}
.sec{{margin-top:36px;font-size:28px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:#a3a6ad;position:relative}}
.list{{margin-top:12px;display:flex;flex-direction:column;position:relative}}
.li{{display:flex;align-items:center;gap:24px;padding:10px 0;border-bottom:2px solid rgba(255,255,255,.07);font-size:34px}}
.li .ps{{font-family:JBM;font-weight:700;width:60px;color:#a3a6ad}}
.li .nm{{flex:1;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}}
.li .nm small{{font-weight:500;color:#a3a6ad;font-size:26px;margin-left:12px}}
.li .pt{{font-family:JBM;font-weight:700}}
.li.champ .nm::after{{content:"CAMPIONE";font-size:20px;letter-spacing:.1em;background:var(--c);color:#fff;padding:4px 10px;border-radius:4px;margin-left:14px;vertical-align:5px}}
.mini{{display:flex;gap:16px;margin-top:22px;flex-wrap:wrap;position:relative}}
.mini div{{background:#14161b;border-radius:10px;padding:14px 18px;font-size:26px;color:#d8d6d0}}
.mini b{{color:#f1efea}}
.flag{{height:44px;width:auto;border-radius:6px;vertical-align:-8px;margin-right:16px;box-shadow:0 0 0 2px rgba(255,255,255,.12)}}
.wx{{display:flex;align-items:center;gap:8px;font-size:25px;font-weight:600;color:#c9ccd3;margin-top:6px}}.wx .wxi{{width:34px;height:34px}}.wx small{{color:#7f9fd6;font-size:23px;font-weight:600}}
.n{{display:flex;flex-direction:column}}
.big .days{{gap:46px;margin-top:60px}}.big .row{{padding:22px 0}}.big .t{{font-size:68px;width:220px}}.big .n{{font-size:54px}}.big .chip{{font-size:27px}}.big .day h3{{font-size:32px}}
.story h1{{font-size:112px}}.story .kicker{{margin-top:90px}}.story .days{{gap:52px;margin-top:70px}}.story .row{{padding:20px 0}}.story .t{{font-size:58px;width:190px}}.story .n{{font-size:46px}}.story .row:not(.key) .t{{font-size:50px}}.story .row:not(.key) .n{{font-size:40px}}.story .chip{{font-size:27px}}.story .day h3{{font-size:32px}}
"""


def chips(s):
    out = []
    live = s.get("live") or ""
    for part in re.split(r"\s*·\s*", live):
        p = re.sub(r"^(Diretta|In diretta)\s+", "", part).strip()
        if not p:
            continue
        if "TV8" in p:
            continue
        out.append(p)
    out = [f'<span class="chip">{e(" · ".join(out))}</span>'] if out else []
    t = s.get("tv8")
    if isinstance(t, dict) and t.get("time"):
        d = parse(t["time"])
        out.append(f'<span class="chip free">TV8 {"diretta" if t.get("live") else ("differita " + d.astimezone(ROME).strftime("%H:%M") if d else "differita")}</span>')
    elif "TV8" in live:
        out.append('<span class="chip free">TV8</span>')
    return "".join(out)


REEL_CSS = """
@keyframes mtFade{from{opacity:0}to{opacity:1}}
@keyframes mtSlide{from{opacity:0;transform:translateX(-70px)}to{opacity:1;transform:none}}
@keyframes mtRise{from{opacity:0;transform:translateY(120px)}to{opacity:1;transform:none}}
@keyframes mtPop{0%{opacity:0;transform:translateY(140px) scale(.9)}70%{opacity:1;transform:translateY(-10px) scale(1.04)}100%{opacity:1;transform:none}}
@keyframes mtKerb{from{background-position:0 0}to{background-position:-880px 0}}
.reel .kerb{animation:mtKerb 9s linear both}
.reel .top{animation:mtFade .5s both}
.reel .kicker{animation:mtSlide .6s .25s both}
.reel h1{animation:mtSlide .7s .4s both}
.reel .sub{animation:mtFade .6s .7s both}
.reel .p.p3{animation:mtRise .6s 1.1s both}.reel .p.p2{animation:mtRise .6s 1.45s both}.reel .p.p1{animation:mtPop .8s 1.85s both}
.reel .anim{animation:mtSlide .5s calc(1.1s + var(--d) * .14s) both}
.reel .podium ~ .anim, .reel .podium ~ * .anim{animation-delay:calc(2.9s + var(--d) * .1s)}
.reel .mini,.reel .sec{animation:mtFade .6s 2.7s both}
.reel .foot{animation:mtFade .6s 3.6s both}
.reel .days{justify-content:center;gap:64px;margin-top:40px}
.reel .row{padding:26px 0}.reel .t{font-size:84px;width:260px}.reel .n{font-size:62px}.reel .row:not(.key) .t{font-size:66px}.reel .row:not(.key) .n{font-size:50px}
.reel .chip{font-size:31px}.reel .day h3{font-size:36px}
.reel .podium{margin-top:90px;gap:26px}.reel .p{padding:34px 26px}.reel .p .nm{font-size:46px}.reel .p.p1 .nm{font-size:54px}.reel .p .tm{font-size:30px}
.reel .p .pos{font-size:80px}.reel .p.p1 .pos{font-size:104px}
.reel .sec{margin-top:70px;font-size:32px}.reel .li{font-size:42px;padding:18px 0}.reel .li .nm small{font-size:30px}.reel .mini div{font-size:32px}
.cta{position:absolute;left:72px;right:72px;bottom:190px;background:var(--c);color:#fff;border-radius:22px;padding:30px 36px;font-size:40px;font-weight:800;line-height:1.2;animation:mtPop .8s 4.6s both;box-shadow:0 20px 60px rgba(0,0,0,.5)}
.cta small{display:block;font-size:30px;font-weight:600;opacity:.9;margin-top:6px}
"""


def animate(html_body):
    """Per i Reel: numera righe e titoli dei giorni, che entrano uno dopo l'altro."""
    n = [0]

    def sub(m):
        n[0] += 1
        return f'{m.group(1)} anim" style="--d:{n[0]}"'
    return re.sub(r'(class="(?:row|li|day-h)(?: [^"]*)?)"', sub, html_body)


CTA = '<div class="cta">Segui @motortime_italia<small>Orari in ora italiana e risultati di F1, MotoGP e WEC</small></div>'


def page(key, h, body, fonts, reel=False, tag=None):
    name, tag0, color = SERIES[key]
    tag = tag or tag0
    if reel:
        body = animate(body.replace("<h3>", '<h3 class="day-h">'))
    return f"""<!doctype html><html lang="it"><head><meta charset="utf-8"><style>{css(fonts)}{REEL_CSS if reel else ""}</style></head>
<body class="{"story" if h > 1500 else ""}{" reel" if reel else ""}" style="--c:{color};--h:{h}px"><div class="kerb"></div><div class="glow"></div><div class="card">
<div class="top">{logo()}<span class="tag">{e(tag)}</span></div>{body}</div>{CTA if reel else ""}</body></html>"""


def wx_html(w, s):
    if not s.get("key"):
        return ""
    x = weather(w, s.get("start"))
    if not x:
        return ""
    code, t, p = x
    return f'<span class="wx">{wx_icon(code)}{t}°C' + (f' <small>· pioggia {p}%</small>' if p else "") + "</span>"


def weekend_card(key, fonts, story=False, day=None, reel=False):
    """Orari del weekend. Con day (data italiana AAAA-MM-GG): solo le sessioni di quel giorno ("Oggi in pista")."""
    d = load(key)
    w = d.get("weekend") or {}
    ss = sorted([s for s in (w.get("sessions") or []) if parse(s.get("start"))], key=lambda s: parse(s["start"]))
    if day:
        ss = [s for s in ss if parse(s["start"]).astimezone(ROME).date().isoformat() == str(day)]
    if not w.get("gp") or not ss:
        return None
    if not story:  # nel post solo le sessioni principali se sono troppe
        if len(ss) > 5:
            ss = [s for s in ss if s.get("key")] or ss[:5]
    days, cur = [], None
    for s in ss:
        dt = parse(s["start"]).astimezone(ROME)
        if dt.date() != cur:
            cur = dt.date()
            days.append([("Oggi, " if day else "") + f"{GIORNI[dt.weekday()].lower() if day else GIORNI[dt.weekday()]} {dt.day} {MESI[dt.month - 1]}", []])
        days[-1][1].append((dt, s))
    blocks = "".join(
        f'<div class="day"><h3>{e(lbl)}</h3>' + "".join(
            f'<div class="row{" key" if s.get("key") else ""}"><span class="t">{dt:%H:%M}</span>'
            f'<span class="n">{e(s["name"])}{wx_html(w, s)}</span><span class="ch">{chips(s)}</span></div>' for dt, s in rows) + "</div>"
        for lbl, rows in days)
    gp = re.sub(r"^Round \d+\s*·\s*", "", w["gp"])
    big = (not story) and len(ss) <= 4
    body = (('<div class="big" style="display:contents">' if big else "") + f'<div class="kicker"><b>{"Oggi in pista" if day else "Orari TV"}</b> · {e(SERIES[key][0])}</div><h1>{e(gp)}</h1>'
            f'<div class="sub">{flag(w.get("circuit", "") + " " + w["gp"], FLAGS)}{e(w.get("circuit"))}</div><div class="days">{blocks}</div>'
            f'<div class="foot"><span class="site">motortimeitalia.it</span><span class="tz">Orari in ora italiana<br>Promemoria su Telegram: @motortimeitalia</span></div>' + ("</div>" if big else ""))
    return page(key, 1920 if story or reel else 1350, body, fonts, reel=reel)


def gp_core(gp):
    return re.sub(r"^(GP|Gran Premio)\s+(di|del|della|dell'|degli|d')\s*", "", str(gp or ""), flags=re.I).strip().lower()


def standings_fresh(d, gp):
    """La classifica è già aggiornata con questo GP? (se no, meglio non mostrarla)"""
    after = str((d.get("standings") or {}).get("after") or "").lower()
    core = gp_core(gp)
    return bool(core) and core in after


def results_card(key, fonts, tab=None, r=None, reel=False):
    """Scheda risultati. Senza tab: gara principale. Con tab ({label, cls}): quella sessione (qualifiche, sprint o gara).
    r: risultati da usare al posto di quelli del sito (risultati rapidi). reel: versione verticale animata."""
    d = load(key)
    r = r or d.get("results") or {}
    if tab:
        sel = [t for t in (r.get("tabs") or []) if t.get("rows") and t.get("label") == tab.get("label")
               and (t.get("cls") or None) == (tab.get("cls") or None)]
        if not r.get("gp") or not sel:
            return None
        main = sel[0]
        tabs = [t for t in (r.get("tabs") or []) if t.get("kind") == "race" and t.get("rows")
                and (t.get("cls") or None) == (main.get("cls") or None)]
    else:
        tabs = [t for t in (r.get("tabs") or []) if t.get("kind") == "race" and t.get("rows")]
        if not r.get("gp") or not tabs:
            return None
        main = next((t for t in tabs if t.get("label", "").startswith(("Gara", "Feature"))), tabs[0])
    quali = main.get("kind") == "quali"
    pod = [x for x in main["rows"] if str(x.get("pos")) in ("1", "2", "3")][:3]
    if len(pod) < 3:
        return None
    order = [pod[1], pod[0], pod[2]]
    cls = ["p2", "p1", "p3"]
    endu = key in ("wec", "elms", "imsa", "alms")

    def who(x):  # endurance: in grande la vettura, sotto l'equipaggio
        if endu:
            car = re.sub(r"\s*\(.*\)\s*$", "", x.get("team") or "")
            sub = x.get("name")
        else:
            car, sub = x.get("name"), x.get("team")
        if quali and str(x.get("time") or "").strip("—- "):
            sub = f"{sub} · {x['time']}" if sub else x["time"]
        return (car or x.get("name")) if endu else car, sub
    podium = "".join(f'<div class="p {c}"><span class="pos">{x["pos"]}</span><span class="nm">{e(who(x)[0])}</span>'
                     f'<span class="tm">{e(who(x)[1])}</span></div>' for x, c in zip(order, cls))
    extra = ""
    is_main = str(main.get("label", "")).startswith(("Gara", "Feature"))
    others = [] if (quali or not is_main) else [t for t in tabs if t is not main][:1 if endu else 2]  # sulla gara: vincitori delle sprint
    if others:
        extra = '<div class="mini">' + "".join(
            f'<div>{e((t.get("cls") + " · ") if t.get("cls") else "")}{e(t["label"])}: <b>{e(next((x["name"] for x in t["rows"] if str(x.get("pos")) == "1"), "—"))}</b></div>'
            for t in others) + "</div>"
    st = d.get("standings") or {}
    drivers = st.get("drivers") or ((st.get("classes") or [{}])[0].get("drivers") or [])
    stand = ""
    if drivers and standings_fresh(d, r.get("gp")):
        cl = (st.get("classes") or [{}])[0].get("cls")
        stand = f'<div class="sec">Classifica piloti{" " + e(cl) if cl else ""}</div><div class="list">' + "".join(
            f'<div class="li{" champ" if x.get("champion") and i == 0 else ""}"><span class="ps">{e(x.get("pos"))}</span>'
            f'<span class="nm">{e(x.get("name"))}<small>{e(x.get("team"))}</small></span><span class="pt">{e(x.get("points"))}</span></div>'
            for i, x in enumerate(drivers[:3 if endu else 5])) + "</div>"
    else:  # classifica non ancora aggiornata con questo GP: al suo posto le posizioni dalla 4 alla 8
        rest = [x for x in main["rows"] if str(x.get("pos")).isdigit() and 4 <= int(x["pos"]) <= (6 if endu else 8)]
        if rest:
            stand = f'<div class="sec">{"Griglia" if quali else "Ordine d" + chr(39) + "arrivo"}</div><div class="list">' + "".join(
                f'<div class="li"><span class="ps">{e(x.get("pos"))}</span><span class="nm">{e(who(x)[0])}<small>{e(x.get("team") if not endu else "")}</small></span>'
                f'<span class="pt">{e(x.get("time") if quali else x.get("gap", ""))}</span></div>' for x in rest) + "</div>"
    label = main.get("label", "Gara") + (f' · {main["cls"]}' if main.get("cls") else "")
    fl = flag(r["gp"] + " " + " ".join(x.get("circuit", "") for x in (d.get("calendar") or {}).get("rounds", []) if x.get("name") == r["gp"]), FLAGS)
    head = "Griglia di partenza" if quali else "Risultati"
    tail = "Griglia completa" if quali else "Ordine d\'arrivo completo"
    body = (f'<div class="kicker">{fl}<b>{head}</b> · {e(label)}</div><h1>{e(r["gp"])}</h1>'
            f'<div class="podium">{podium}</div>{extra}{stand}<div style="flex:1"></div>'
            f'<div class="foot"><span class="site">motortimeitalia.it</span><span class="tz">{tail}<br>sul sito e su Telegram @motortimeitalia</span></div>')
    return page(key, 1920 if reel else 1350, body, fonts, reel=reel)


def table_card(key, fonts, tab, r=None):
    """Seconda pagina del carosello: ordine d'arrivo dal 1° al 10° con distacchi."""
    d = load(key)
    r = r or d.get("results") or {}
    main = next((t for t in (r.get("tabs") or []) if t.get("rows") and t.get("label") == tab.get("label")
                 and (t.get("cls") or None) == (tab.get("cls") or None)), None)
    if not main:
        return None
    endu = key in ("wec", "elms", "imsa", "alms")
    rows = [x for x in main["rows"] if str(x.get("pos")).isdigit()][:10]
    body = (f'<div class="kicker"><b>Top 10</b> · {e(main.get("label", "Gara"))}</div><h1>{e(r.get("gp"))}</h1>'
            f'<div class="list" style="margin-top:36px">' + "".join(
                f'<div class="li"><span class="ps"{" style=color:var(--c)" if x["pos"] == "1" else ""}>{e(x["pos"])}</span>'
                f'<span class="nm">{e(car_name(x.get("team")) if endu else x.get("name"))}'
                f'<small>{e(x.get("name") if endu else x.get("team"))}</small></span><span class="pt">{e(x.get("gap") or x.get("time") or "")}</span></div>'
                for x in rows) + '</div><div style="flex:1"></div>'
            f'<div class="foot"><span class="site">motortimeitalia.it</span><span class="tz">Ordine d\'arrivo completo<br>sul sito</span></div>')
    return page(key, 1350, body, fonts)


def standings_card(key, fonts, gp):
    """Terza pagina del carosello: classifica piloti aggiornata (solo se il sito l'ha già aggiornata)."""
    d = load(key)
    if not standings_fresh(d, gp):
        return None
    st = d.get("standings") or {}
    drivers = st.get("drivers") or ((st.get("classes") or [{}])[0].get("drivers") or [])
    if not drivers:
        return None
    body = (f'<div class="kicker"><b>Classifica piloti</b> · {e(st.get("after") or "")}</div><h1>Mondiale {e(SERIES[key][1])}</h1>'
            f'<div class="list" style="margin-top:36px">' + "".join(
                f'<div class="li{" champ" if x.get("champion") and i == 0 else ""}"><span class="ps">{e(x.get("pos"))}</span>'
                f'<span class="nm">{e(x.get("name"))}<small>{e(x.get("team"))}</small></span><span class="pt">{e(x.get("points"))}</span></div>'
                for i, x in enumerate(drivers[:10])) + '</div><div style="flex:1"></div>'
            f'<div class="foot"><span class="site">motortimeitalia.it</span><span class="tz">Classifica completa<br>sul sito</span></div>')
    return page(key, 1350, body, fonts)


def short_gp(name):
    return re.sub(r"^(GP|Gran Premio)\s+(della|delle|degli|dell.|del|di|d.)\s*", "", name or "")


def car_name(team):
    return re.sub(r"\s*\(.*\)\s*$", "", team or "")


def week_news(now, n=5):
    """Le notizie principali degli ultimi 7 giorni di F1, MotoGP e WEC (prima quelle in evidenza)."""
    out = []
    for key in ("f1", "motogp", "wec"):
        for x in load(key).get("news") or []:
            d = parse(x.get("published"))
            if d and now - timedelta(days=7) <= d <= now and x.get("title"):
                out.append({**x, "key": key, "_d": d})
    out.sort(key=lambda x: (not x.get("top"), -x["_d"].timestamp()))
    picks, per = [], {}
    for x in out:  # al massimo 2 per campionato, per varietà
        if per.get(x["key"], 0) < 2 or len(out) < n * 2:
            picks.append(x)
            per[x["key"]] = per.get(x["key"], 0) + 1
        if len(picks) == n:
            break
    return picks


def news_card(fonts, now, story=False):
    picks = week_news(now, 5 if story else 4)
    if len(picks) < 3:
        return None
    start = (now - timedelta(days=7)).astimezone(ROME)
    end = now.astimezone(ROME)
    items = "".join(
        f'<div class="nw"><span class="nt" style="background:{SERIES[x["key"]][2]}">{e(SERIES[x["key"]][1])}</span>'
        f'<span class="nh">{e(x["title"])}</span></div>' for x in picks)
    body = (f'<style>.nws{{margin-top:44px;display:flex;flex-direction:column;gap:{34 if story else 22}px;position:relative}}'
            f'.nw{{background:#14161b;border-radius:16px;padding:{30 if story else 22}px 26px;display:flex;flex-direction:column;gap:12px;align-items:flex-start}}'
            f'.nt{{color:#fff;font-weight:800;font-size:22px;letter-spacing:.06em;text-transform:uppercase;padding:5px 12px;border-radius:5px}}'
            f'.nh{{font-size:{40 if story else 34}px;font-weight:700;line-height:1.18}}</style>'
            f'<div class="kicker"><b>La settimana</b> · {start.day} {MESI[start.month - 1]} – {end.day} {MESI[end.month - 1]}</div>'
            f'<h1>Notizie da non perdere</h1><div class="nws">{items}</div><div style="flex:1"></div>'
            f'<div class="foot"><span class="site">motortimeitalia.it</span><span class="tz">Tutte le notizie<br>aggiornate ogni giorno</span></div>')
    return page("f1", 1920 if story else 1350, body, fonts, tag="News")


def day_news_card(fonts, x, story=False, reel=False):
    """Notizia del giorno: titolo grande, riassunto e fonte."""
    key = x["key"]
    tall = story or reel
    body = (f'<style>.hl{{font-size:{80 if tall else 68}px;line-height:1.06;font-weight:900;font-stretch:104%;margin-top:{60 if tall else 40}px;position:relative}}'
            f'.sm{{font-size:{42 if tall else 36}px;line-height:1.42;color:#d8d6d0;margin-top:{40 if tall else 28}px;position:relative}}'
            f'.src{{font-size:{28 if tall else 25}px;color:#a3a6ad;margin-top:26px;position:relative}}'
            f'.reel .hl{{animation:mtSlide .7s .4s both}}.reel .sm{{animation:mtFade .8s 1.4s both}}.reel .src{{animation:mtFade .6s 2.2s both}}</style>'
            f'<div class="kicker"><b>Notizia del giorno</b> · {e(SERIES[key][0])}</div>'
            f'<div style="flex:1;display:flex;flex-direction:column;justify-content:center;padding-bottom:{220 if reel else 40}px">'
            f'<div class="hl">{e(x["title"])}</div><div class="sm">{e(x.get("summary"))}</div>'
            f'<div class="src">Fonte: {e(x.get("source"))}</div></div>'
            f'<div class="foot"><span class="site">motortimeitalia.it</span><span class="tz">Tutte le notizie<br>aggiornate ogni giorno</span></div>')
    return page(key, 1920 if tall else 1350, body, fonts, reel=reel)


STORY_STYLES = 4

_STORY_CSS = {
    0: """
body{background:#050506;color:#f4f2ee}
.zw{padding:110px 70px 0}.zh{display:flex;justify-content:space-between;align-items:center}
.zt{font-size:30px;color:var(--c);margin-top:70px}.zg{font-size:96px;font-weight:900;font-stretch:118%;line-height:.95;margin:14px 0 50px;text-transform:uppercase}
.zr{display:flex;align-items:center;gap:22px;height:104px;border-bottom:2px solid #1c1e23;font-size:40px}
.zr .p{width:76px;height:76px;border-radius:10px;background:#1a1c21;display:flex;align-items:center;justify-content:center;font-family:JBM;font-weight:700}
.zr.w{background:var(--c);border-radius:16px;border:0;padding:0 18px;margin:0 -18px 6px}.zr.w .p{background:rgba(0,0,0,.25)}
.zr .n{flex:1;min-width:0;font-weight:800;text-transform:uppercase;letter-spacing:.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.zr .n small{display:block;font-size:24px;font-weight:600;text-transform:none;opacity:.65;letter-spacing:0}
.zr .v{font-family:JBM;font-weight:700;font-size:32px;opacity:.9}
.zf{position:absolute;bottom:90px;left:70px;right:70px;text-align:center;font-family:JBM;font-size:28px;color:#8d9097}
""",
    1: """
body{background:radial-gradient(120% 80% at 80% 10%,color-mix(in srgb,var(--c) 80%,#fff 20%),var(--c) 45%,color-mix(in srgb,var(--c) 45%,#000) 100%);color:#fff}
.zw{padding:110px 70px 0;position:relative;height:100%;box-sizing:border-box}
.zbig{position:absolute;right:-30px;top:330px;font-family:JBM;font-weight:700;font-size:700px;line-height:.8;color:transparent;-webkit-text-stroke:5px rgba(255,255,255,.3)}
.zt{font-size:34px;margin-top:110px;position:relative}.zg{font-size:44px;font-weight:700;opacity:.9;margin-top:6px;position:relative}
.zn{position:relative;margin-top:290px;font-size:190px;font-weight:900;font-stretch:125%;font-style:italic;line-height:.85;text-transform:uppercase;letter-spacing:-.02em;word-break:break-word}
.zs{position:relative;font-size:44px;font-weight:600;margin-top:24px}.zv{position:relative;font-family:JBM;font-weight:700;font-size:40px;margin-top:10px;opacity:.9}
.zo{position:absolute;left:70px;right:70px;bottom:190px;display:flex;flex-direction:column;gap:14px}
.zo div{background:rgba(0,0,0,.28);border-radius:16px;padding:22px 28px;font-size:38px;font-weight:700;display:flex;gap:22px}
.zo b{font-family:JBM}.zo span{opacity:.75;font-weight:600;margin-left:auto;font-size:30px;align-self:center}
.zf{position:absolute;bottom:100px;left:70px;font-family:JBM;font-size:28px;opacity:.85}
.mtlogo{--logo-w:#fff}.zw .mtlogo [stroke="#e8002d"]{stroke:#fff}.zw .mtlogo [fill="#e8002d"]{fill:#fff}
""",
    2: """
body{background:#f3f1ec;color:#0d0e10}
.zk2{height:26px;background:repeating-linear-gradient(90deg,var(--c) 0 60px,#fff 60px 120px)}
.zw{padding:90px 70px 0}.mtlogo{--logo-w:#cfcac1;color:#0d0e10}
.zt{font-size:30px;color:var(--c);margin-top:90px}.zg{font-size:104px;font-weight:900;font-stretch:112%;line-height:.92;margin:16px 0 70px;letter-spacing:-.02em}
.zc{display:flex;align-items:center;gap:34px;background:#fff;border-radius:26px;padding:40px 42px;margin-bottom:26px;box-shadow:0 18px 50px rgba(0,0,0,.08)}
.zc .p{font-family:JBM;font-weight:700;font-size:110px;line-height:1;width:110px;text-align:center}
.zc .n{font-size:54px;font-weight:900;line-height:1.02;min-width:0}.zc .n small{display:block;font-size:30px;font-weight:600;color:#6b6e75;margin-top:8px}
.zc .v{margin-left:auto;font-family:JBM;font-weight:700;font-size:30px;color:#3b3e44;white-space:nowrap}
.zc.first{padding:56px 42px;border:5px solid var(--c)}.zc.first .n{font-size:66px}
.zf{position:absolute;bottom:0;left:0;right:0;background:#0d0e10;color:#f3f1ec;padding:44px 70px;font-family:JBM;font-size:30px}
""",
    3: """
body{background:#0b0c0e;color:#fff}
.zd{position:absolute;left:-10%;right:-10%;top:1000px;height:1400px;background:var(--c);transform:rotate(-9deg);transform-origin:left top}
.zw{position:relative;padding:110px 70px 0}
.zt{font-size:32px;color:var(--c);margin-top:120px}.zg{font-size:52px;font-weight:800;margin-top:8px;color:#cfd0d4}
.zn{font-size:150px;font-weight:900;font-stretch:122%;line-height:.88;margin-top:70px;text-transform:uppercase;font-style:italic;word-break:break-word}
.zs{font-size:40px;font-weight:600;color:#cfd0d4;margin-top:22px}.zv{font-family:JBM;font-weight:700;font-size:44px;margin-top:16px}
.zo{position:absolute;left:70px;right:70px;top:1330px;display:flex;flex-direction:column;gap:34px}
.zo div{display:flex;align-items:baseline;gap:30px;font-size:58px;font-weight:900;text-transform:uppercase;font-style:italic}
.zo b{font-family:JBM;font-style:normal;font-size:76px;opacity:.55}.zo small{display:block;font-size:30px;font-weight:600;text-transform:none;font-style:normal;opacity:.85}
.zf{position:absolute;bottom:90px;left:70px;font-family:JBM;font-size:28px;color:#fff;opacity:.9}
""",
}


def result_story(key, fonts, tab, r=None, style=0):
    """Storia dei risultati (qualifiche, sprint, gara) con uno stile che cambia ogni volta:
    0 torre dei tempi, 1 manifesto, 2 chiaro, 3 diagonale."""
    d = load(key)
    r = r or d.get("results") or {}
    t = next((x for x in (r.get("tabs") or []) if x.get("rows") and x.get("label") == tab.get("label")
              and (x.get("cls") or None) == (tab.get("cls") or None)), None)
    if not t or not r.get("gp"):
        return None
    rows = [x for x in t["rows"] if str(x.get("pos")).isdigit()]
    if len(rows) < 3:
        return None
    name, tag, color = SERIES[key]
    endu = key in ("wec", "elms", "imsa", "alms")
    quali = t.get("kind") == "quali"
    label = t.get("label") or "Gara"
    gp = short_gp(r["gp"])

    def nm(x):
        return car_name(x.get("team")) if endu else (x.get("name") or "")

    def sub(x):
        return x.get("name") if endu else (x.get("team") or "")

    def val(x):
        v = x.get("time") if quali else x.get("gap")
        return "" if str(v or "").strip("—- ") == "" else str(v)

    def last(n):
        return n if endu else n.split(" ")[-1]

    def full(x):
        return e(sub(x)) if endu else e(nm(x)) + " · " + e(sub(x))

    def fit(txt, mx, k=.8):  # dimensione del nome grande, perché stia su una riga senza spezzarsi
        longest = max((len(p) for p in str(txt).split()), default=1)
        return min(mx, int(930 / (k * max(longest, 1))))
    head = "Pole position" if quali else ("Vince" if label.startswith(("Gara", "Feature")) else f"Vince la {label}")
    style = style % STORY_STYLES
    w = rows[0]
    foot = '<div class="zf">motortimeitalia.it · link in bio</div>'
    if style == 0:  # torre dei tempi: le prime dieci posizioni
        body = (f'<div class="zw"><div class="zh" style="color:#f4f2ee">{logo()}<span class="zk" style="font-size:26px;color:#8d9097">{e(name)}</span></div>'
                f'<div class="zt zk">{e(label)} · {"griglia" if quali else "classifica"}</div><div class="zg">{e(gp)}</div>'
                + "".join(f'<div class="zr{" w" if i == 0 else ""}"><span class="p">{e(x["pos"])}</span><span class="n">{e(nm(x))}<small>{e(sub(x))}</small></span>'
                          f'<span class="v">{e(val(x)) if (i or quali) else ""}</span></div>' for i, x in enumerate(rows[:10]))
                + f'</div>{foot}')
    elif style == 1:  # manifesto: il nome del vincitore in grande sul colore del campionato
        body = (f'<div class="zw"><div style="color:#fff">{logo()}</div><div class="zbig">{"P1" if quali else "1"}</div>'
                f'<div class="zt zk">{e(name)} · {e(head)}</div><div class="zg">{e(gp)}</div>'
                f'<div class="zn" style="font-size:{fit(last(nm(w)), 190)}px">{e(last(nm(w)))}</div><div class="zs">{full(w)}</div>'
                + (f'<div class="zv">{e(val(w))}</div>' if quali and val(w) else "")
                + '<div class="zo">' + "".join(f'<div><b>{e(x["pos"])}</b>{e(nm(x))}<span>{e(val(x))}</span></div>' for x in rows[1:3])
                + f'</div>{foot}</div>')
    elif style == 2:  # chiaro: podio su sfondo chiaro con il cordolo
        medal = ["#c9970c", "#8d949c", "#b0692d"]
        body = (f'<div class="zk2"></div><div class="zw"><div>{logo()}</div>'
                f'<div class="zt zk">{e(name)} · {e(label)}</div><div class="zg">{"La griglia" if quali else "Il podio"}<br>{e(gp)}</div>'
                + "".join(f'<div class="zc{" first" if i == 0 else ""}"><span class="p" style="color:{medal[i]}">{e(x["pos"])}</span>'
                          f'<span class="n">{e(nm(x))}<small>{e(sub(x))}</small></span><span class="v">{e(val(x)) if (quali or i) else ""}</span></div>'
                          for i, x in enumerate(rows[:3]))
                + f'</div>{foot}')
    else:  # diagonale: vincitore in alto, secondo e terzo sulla fascia colorata
        body = (f'<div class="zd"></div><div class="zw"><div style="color:#fff">{logo()}</div>'
                f'<div class="zt zk">{e(head)} · {e(label)}</div><div class="zg">{e(name)} · {e(gp)}</div>'
                f'<div class="zn" style="font-size:{fit(last(nm(w)), 150, .78)}px">{e(last(nm(w)))}</div><div class="zs">{full(w)}</div>'
                + (f'<div class="zv">{e(val(w))}</div>' if val(w) else "")
                + '</div><div class="zo">' + "".join(
                    f'<div><b>{e(x["pos"])}</b><span>{e(last(nm(x)))}<small>{e(sub(x))}{" · " + e(val(x)) if val(x) else ""}</small></span></div>'
                    for x in rows[1:3]) + f'</div>{foot}')
    return (f'<!doctype html><html lang="it"><head><meta charset="utf-8"><style>{css(fonts)}'
            f'html,body{{margin:0;width:1080px;height:1920px;overflow:hidden}}body{{--c:{color};font-family:Archivo,sans-serif}}'
            '.mtlogo{height:40px;width:auto;display:block}.zk{font-family:JBM;font-weight:700;letter-spacing:.08em;text-transform:uppercase}'
            f'{_STORY_CSS[style]}</style></head><body>{body}</body></html>')


STATS_TOPICS = ["h2h_quali", "numbers", "h2h_race", "gains", "quali_avg", "dnf"]
STATS_TITLE = {
    "h2h_quali": ("Testa a testa", "Chi batte il compagno in qualifica"),
    "h2h_race": ("Testa a testa", "Chi arriva davanti al compagno in gara"),
    "numbers": ("La stagione in numeri", "Vittorie, pole, podi e punti"),
    "gains": ("Le rimonte", "Posizioni guadagnate dalla griglia all'arrivo"),
    "quali_avg": ("Il sabato", "Posizione media in qualifica"),
    "dnf": ("Le delusioni", "Gare senza arrivare al traguardo"),
}

STATS_CSS = """
h1{font-size:54px!important;line-height:1.02!important;font-stretch:100%!important;margin-top:10px!important}
.sh{margin-top:22px;display:flex;flex-direction:column;gap:7px;position:relative}
.hr{display:grid;grid-template-columns:1fr 150px 1fr;align-items:center;gap:4px 14px;background:#14161b;border-radius:12px;padding:7px 18px 10px;position:relative;overflow:hidden}
.hr:before{content:"";position:absolute;left:0;top:0;bottom:0;width:8px;background:var(--t)}
.hr .na,.hr .nb{font-size:26px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hr .nb{text-align:right;color:#a3a6ad;font-weight:700}
.hr .sc{font-family:JBM;font-weight:700;font-size:33px;text-align:center}
.hr .sc i{font-style:normal;color:#6b6e75;font-weight:500;margin:0 6px}
.hr .br{grid-column:1/4;height:7px;border-radius:4px;background:#2a2d33;overflow:hidden;display:flex}
.hr .br b{display:block;height:100%;background:var(--t)}
.st{margin-top:40px;position:relative;width:100%;border-collapse:collapse;font-size:32px}
.st th{font-family:JBM;font-weight:700;font-size:22px;color:#8d9097;text-align:right;padding:0 0 14px;letter-spacing:.06em}
.st th:first-child,.st td:first-child{text-align:left}
.st td{padding:15px 0;border-top:2px solid #1c1e23;text-align:right;font-family:JBM;font-weight:700}
.st td:first-child{font-family:Archivo,sans-serif;font-weight:800;display:flex;align-items:center;gap:16px}
.st td:first-child i{width:8px;height:40px;border-radius:4px;background:var(--t);flex:none}
.st td:first-child small{display:block;font-size:22px;color:#8d9097;font-weight:600}
.st td.hl{color:var(--c)}
.bars{margin-top:40px;display:flex;flex-direction:column;gap:16px;position:relative}
.bw{display:grid;grid-template-columns:52px 1fr;gap:16px;align-items:center}
.bw .ps{font-family:JBM;font-weight:700;color:#8d9097;font-size:30px}
.bw .bx{position:relative;height:74px;border-radius:12px;background:#14161b;overflow:hidden}
.bw .bf{position:absolute;left:0;top:0;bottom:0;background:var(--t);opacity:.85}
.bw .bt{position:absolute;inset:0;display:flex;align-items:center;justify-content:space-between;padding:0 22px;font-size:30px;font-weight:800;text-shadow:0 1px 6px rgba(0,0,0,.55)}
.bw .bt span{font-family:JBM}
"""


def stats_card(topic, st, fonts):
    """Post di statistiche F1 della stagione."""
    if not st or not st.get(topic):
        return None
    title, sub = STATS_TITLE[topic]
    head = f'<div class="kicker"><b>{e(title)}</b> · F1 {e(st["season"])} · {e(st["rounds"])} gare</div><h1>{e(sub)}</h1>'
    data = st[topic]
    if topic in ("h2h_quali", "h2h_race"):
        rows = "".join(
            f'<div class="hr" style="--t:{p["color"]}"><span class="na">{e(p["a"])}</span>'
            f'<span class="sc">{p["score"][0]}<i>–</i>{p["score"][1]}</span><span class="nb">{e(p["b"])}</span>'
            f'<span class="br"><b style="width:{100 * p["score"][0] / max(1, sum(p["score"])):.0f}%"></b></span></div>'
            for p in data[:11])
        body = head + f'<div class="sh">{rows}</div>'
    elif topic == "numbers":
        rows = "".join(
            f'<tr style="--t:{x["color"]}"><td><i></i><span>{e(x["name"])}<small>{e(x["team"])}</small></span></td>'
            f'<td class="hl">{x["wins"]}</td><td>{x["poles"]}</td><td>{x["podiums"]}</td><td>{e(x["points"])}</td></tr>'
            for x in data[:8])
        body = head + f'<table class="st"><tr><th>PILOTA</th><th>VITTORIE</th><th>POLE</th><th>PODI</th><th>PUNTI</th></tr>{rows}</table>'
    else:
        if topic == "gains":
            val, mx, fmt = (lambda x: x["gain"]), max(1, max(abs(x["gain"]) for x in data)), (lambda v: f"{v:+d}")
        elif topic == "quali_avg":
            worst = max(x["qavg"] for x in data)
            val, mx, fmt = (lambda x: worst + 1 - x["qavg"]), worst, None
        else:
            val, mx, fmt = (lambda x: x["dnf"]), max(1, max(x["dnf"] for x in data)), (lambda v: str(v))
        rows = "".join(
            f'<div class="bw" style="--t:{x["color"]}"><span class="ps">{i}</span><div class="bx">'
            f'<div class="bf" style="width:{max(12, 100 * max(0, val(x)) / mx):.0f}%"></div>'
            f'<div class="bt">{e(x["name"])}<span>{e(fmt(val(x)) if fmt else str(x["qavg"]).replace(".", ","))}</span></div></div></div>'
            for i, x in enumerate(data[:8], 1))
        body = head + f'<div class="bars">{rows}</div>'
    body = (f'<style>{STATS_CSS}</style>' + body + '<div style="flex:1"></div>'
            f'<div class="foot"><span class="site">motortimeitalia.it</span><span class="tz">Dati: risultati ufficiali<br>stagione {e(st["season"])}</span></div>')
    return page("f1", 1350, body, fonts, tag="Statistiche")


def calendar_card(key, fonts):
    cal = load(key).get("calendar") or {}
    rounds = sorted([r for r in cal.get("rounds") or [] if r.get("date")], key=lambda r: r["date"])
    if len(rounds) < 5:
        return None
    big = len(rounds) <= 12

    def line(r):
        d = datetime.fromisoformat(r["date"])
        return (f'<div class="cr"><span class="cn">{e(r.get("round"))}</span><span class="cd">{d.day} {MESI[d.month - 1][:3]}</span>'
                f'<span class="cg">{e(short_gp(r.get("name")))}</span></div>')
    half = (len(rounds) + 1) // 2
    cols = [rounds] if big else [rounds[:half], rounds[half:]]
    fs = 34 if big else 27
    body = (f'<style>.cal{{margin-top:40px;display:grid;grid-template-columns:{"1fr" if big else "1fr 1fr"};gap:0 36px;position:relative}}'
            f'.cr{{display:flex;gap:16px;align-items:baseline;padding:{12 if big else 9}px 0;border-bottom:2px solid rgba(255,255,255,.07);font-size:{fs}px}}'
            f'.cn{{font-family:JBM;font-weight:700;color:var(--c);width:{44 if big else 38}px}}'
            f'.cd{{font-family:JBM;font-weight:500;color:#a3a6ad;width:{120 if big else 100}px;font-size:{fs - 4}px}}'
            f'.cg{{font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;flex:1}}</style>'
            f'<div class="kicker"><b>Calendario</b> · {len(rounds)} gare</div><h1>{e(SERIES[key][1])} {e(cal.get("season"))}</h1>'
            f'<div class="cal">' + "".join(f'<div>{"".join(line(r) for r in c)}</div>' for c in cols) + '</div><div style="flex:1"></div>'
            f'<div class="foot"><span class="site">motortimeitalia.it</span><span class="tz">Orari in ora italiana e TV<br>di ogni weekend sul sito</span></div>')
    return page(key, 1350, body, fonts)


def main():
    out = sys.argv[1]
    global FLAGS
    fonts = sys.argv[sys.argv.index("--fonts") + 1] if "--fonts" in sys.argv else "fonts"
    FLAGS = sys.argv[sys.argv.index("--flags") + 1] if "--flags" in sys.argv else os.path.join(ROOT, "tools", "flags")
    os.makedirs(out, exist_ok=True)
    made = []
    for key in SERIES:
        for name, fn in ((f"weekend-{key}", lambda k: weekend_card(k, fonts)),
                         (f"story-{key}", lambda k: weekend_card(k, fonts, story=True)),
                         (f"results-{key}", lambda k: results_card(k, fonts))):
            h = fn(key)
            if h:
                open(os.path.join(out, name + ".html"), "w", encoding="utf-8").write(h)
                made.append(name)
    print("\n".join(made))


if __name__ == "__main__":
    main()
