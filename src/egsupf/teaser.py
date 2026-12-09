import json
import re
import unicodedata
from pathlib import Path

TR1 = {"α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i", "θ": "th", "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o", "π": "p", "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y", "φ": "f", "χ": "ch", "ψ": "ps", "ω": "o", "ϊ": "i", "ϋ": "y"}

REG_EN = {
    "Περιφέρεια Ανατολικής Μακεδονίας και Θράκης": "Region of Eastern Macedonia and Thrace",
    "Περιφέρεια Κεντρικής Μακεδονίας": "Region of Central Macedonia",
    "Περιφέρεια Δυτικής Μακεδονίας": "Region of Western Macedonia",
    "Περιφέρεια Ηπείρου": "Region of Epirus",
    "Περιφέρεια Θεσσαλίας": "Region of Thessaly",
    "Περιφέρεια Ιονίων Νήσων": "Region of the Ionian Islands",
    "Περιφέρεια Δυτικής Ελλάδας": "Region of Western Greece",
    "Περιφέρεια Στερεάς Ελλάδας": "Region of Central Greece",
    "Περιφέρεια Αττικής": "Region of Attica",
    "Περιφέρεια Πελοποννήσου": "Region of the Peloponnese",
    "Περιφέρεια Βορείου Αιγαίου": "Region of the North Aegean",
    "Περιφέρεια Νοτίου Αιγαίου": "Region of the South Aegean",
    "Περιφέρεια Κρήτης": "Region of Crete",
}

FORBIDDEN = ("topComm", "units", "unitsR", "pNear", "vac", "vacC", "sum", "cells", "communities", "plan", "disaster", "whatif", "model", "pi", "hc", "hosp", "primary", "care", "checks", "burnt", "flood", "pMin", "pCount", "cMin", "cCount")


def elot(w: str) -> str:
    up = len(w) > 1 and w == w.upper()
    s = unicodedata.normalize("NFC", unicodedata.normalize("NFD", w).replace("́", "")).lower()
    o, i = "", 0
    while i < len(s):
        c = s[i]
        n = s[i + 1] if i + 1 < len(s) else ""
        n2 = s[i + 2] if i + 2 < len(s) else ""
        if c == "γ" and n and n in "γκξχ":
            o += {"γ": "ng", "κ": "gk", "ξ": "nx", "χ": "nch"}[n]
            i += 2
            continue
        if c == "ο" and n == "υ":
            o += "ou"
            i += 2
            continue
        if c in "αεη" and n == "υ":
            o += TR1[c] + ("v" if n2 and n2 in "αεηιοωυβγδζλμνρ" else "f")
            i += 2
            continue
        if c == "μ" and n == "π":
            o += "b" if i == 0 else "mp"
            i += 2
            continue
        o += TR1.get(c, c)
        i += 1
    if up:
        return o.upper()
    return o[:1].upper() + o[1:] if w[:1] != w[:1].lower() else o


def translit(s: str) -> str:
    return re.sub(r"[Ͱ-Ͽἀ-῿]+", lambda m: elot(m.group(0)), s)


def name_en(name: str) -> str:
    base = re.sub(r"^(Δήμος|ΔΗΜΟΣ)\s+", "", name)
    return "Municipality of " + translit(base)


def reduce(full: dict, bounds: dict | None) -> tuple[dict, dict | None]:
    keep, index = [], {}
    for i, d in enumerate(full.get("dimoi", [])):
        if d.get("region") not in REG_EN or not re.match(r"^(Δήμος|ΔΗΜΟΣ)\s", str(d.get("name", ""))):
            continue
        share = (d.get("share") or {}).get("45min")
        count = (d.get("count") or {}).get("45min")
        mn = d.get("min")
        index[i] = len(keep)
        keep.append([
            d["name"], name_en(d["name"]), d["region"], REG_EN[d["region"]],
            int(round(d.get("vul") or 0)), int(round(count or 0)), None if share is None else round(100 * share, 1),
            None if mn is None or d.get("isl") else int(round(mn)), 1 if d.get("priority") else 0, 1 if d.get("isl") else 0,
            int(round(d.get("noHosp") or 0)),
        ])
    under, share = full.get("under", {}), full.get("underShare", {})
    out = {
        "m": keep,
        "n45": int(round(under.get("45min", 0))),
        "s45": round(100 * share.get("45min", 0), 1),
        "n60": int(round(under.get("60min", 0))),
        "sea": int(round(full.get("noHosp") or 0)),
        "prio": sum(r[8] for r in keep),
        "isl": sum(r[9] for r in keep),
        "nh": full.get("hospitals"),
        "at": str(full.get("generated", ""))[:10],
        "v": full.get("version", ""),
    }
    shape = None
    if bounds:
        feats = []
        for f in bounds.get("features", []):
            p = f.get("properties", {})
            if p.get("k") == 0 and p.get("d") in index:
                feats.append({"type": "Feature", "properties": {"i": index[p["d"]]}, "geometry": rounded(f["geometry"])})
        shape = {"type": "FeatureCollection", "features": feats}
    return out, shape


def rounded(g):
    def r(c):
        if isinstance(c, (int, float)):
            return round(c, 4)
        return [r(x) for x in c]
    return {"type": g["type"], "coordinates": r(g["coordinates"])}


def render(data: dict) -> str:
    return PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def write(results: Path, out: Path) -> Path:
    from egsupf import names
    from egsupf.site import build_data

    full = names.apply(build_data(Path(results)), names.load())
    bounds = full.pop("_bounds", None)
    data, shape = reduce(full, bounds)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(data), encoding="utf-8")
    target = out.parent / "boundaries.json"
    if shape:
        target.write_text(json.dumps(shape, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    elif target.exists():
        target.unlink()
    for extra in ("whatif.bin.gz",):
        p = out.parent / extra
        if p.exists():
            p.unlink()
    return out


PAGE = r"""<!DOCTYPE html>
<html lang="el">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EGSUPF: Ποιοι ζουν μακριά από νοσοκομείο στην Ελλάδα</title>
<meta name="description" content="Για κάθε Δήμο της Ελλάδας, πόσοι ηλικιωμένοι και παιδιά ζουν πάνω από 45 λεπτά από νοσοκομείο.">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.1/dist/maplibre-gl.css" integrity="sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK" crossorigin="anonymous">
<script src="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.1/dist/maplibre-gl.js" integrity="sha384-nXMl9YiLoSG5KBPTFgvxVuIqQQcqIvo0bFrvoEaGJC6r7IibIzF1S36Zbf/sKBtL" crossorigin="anonymous"></script>
<style>
:root{--bg:#f4f3f0;--card:#fff;--ink:#191919;--ink2:#52514e;--rule:#e4e3df;--acc:#2f6f86;--accd:#1f4f60;--sea:#8c7bb8;--q0:#e9eef0;--q1:#c3dbe4;--q2:#8fbccd;--q3:#5a99b1;--q4:#2f6f86;--q5:#173f4e}
@media (prefers-color-scheme:dark){:root{--bg:#121211;--card:#1b1b1a;--ink:#efefef;--ink2:#c3c2b7;--rule:#33332f;--acc:#6db0c5;--accd:#9fd0e0;--sea:#a897d6;--q0:#24302f;--q1:#2c4a55;--q2:#356577;--q3:#4686a0;--q4:#6db0c5;--q5:#b7e1ee}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
a{color:var(--acc)}
.wrap{max-width:1200px;margin:0 auto;padding:0 20px}
header{border-bottom:1px solid var(--rule);background:var(--card)}
header .wrap{display:flex;align-items:center;justify-content:space-between;gap:12px;padding-top:14px;padding-bottom:14px}
.brand{font-weight:700;letter-spacing:.04em}
.lang{display:flex;gap:4px}
.lang button{font:inherit;font-size:13px;font-weight:600;border:1px solid var(--rule);background:transparent;color:var(--ink2);border-radius:999px;padding:4px 10px;cursor:pointer}
.lang button[aria-pressed="true"]{background:var(--ink);color:var(--bg);border-color:var(--ink)}
h1{font-size:clamp(28px,4vw,42px);line-height:1.15;margin:36px 0 10px;font-weight:650}
.lead{font-size:18px;color:var(--ink2);max-width:62ch;margin:0 0 24px}
.stats{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:14px;margin:0 0 18px}
.stats div{border-top:3px solid var(--acc);padding-top:8px}
.stats b{display:block;font-size:clamp(22px,2.6vw,30px);line-height:1.2}
.stats span{font-size:13px;color:var(--ink2)}
.eu{font-size:14px;color:var(--ink2);max-width:80ch;margin:0 0 28px}
.grid{display:grid;grid-template-columns:minmax(0,7fr) minmax(0,5fr);gap:22px;align-items:start;margin-bottom:36px}
.mapbox{background:var(--card);border:1px solid var(--rule);border-radius:10px;overflow:hidden}
#map{height:560px}
.legend{display:flex;flex-wrap:wrap;gap:6px 14px;padding:10px 14px;font-size:12px;color:var(--ink2);border-top:1px solid var(--rule)}
.legend i{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:5px;vertical-align:-1px}
.side{background:var(--card);border:1px solid var(--rule);border-radius:10px;padding:18px}
label{font-weight:600;font-size:14px;display:block;margin-bottom:6px}
#q{width:100%;font:inherit;padding:10px 12px;border:1px solid var(--rule);border-radius:8px;background:var(--bg);color:var(--ink)}
#hits{list-style:none;margin:4px 0 0;padding:0;max-height:220px;overflow:auto}
#hits button{width:100%;text-align:left;font:inherit;font-size:14px;background:none;border:0;border-bottom:1px solid var(--rule);padding:7px 4px;color:var(--ink);cursor:pointer}
#hits button:hover,#hits button:focus{background:var(--bg)}
#hits small{color:var(--ink2)}
#card h2{font-size:22px;margin:16px 0 2px}
.reg{color:var(--ink2);font-size:14px;margin:0 0 10px}
.badges{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px}
.badge{font-size:12px;font-weight:600;border:1px solid var(--acc);color:var(--accd);border-radius:999px;padding:2px 9px}
.three{display:grid;gap:10px;margin:0 0 14px}
.three div{border-top:2px solid var(--acc);padding-top:6px}
.three b{font-size:24px;display:block;line-height:1.2}
.three span{font-size:13px;color:var(--ink2)}
.paid{border-top:1px solid var(--rule);padding-top:12px}
.paid h3{font-size:16px;margin:0 0 6px}
.paid p{font-size:14px;color:var(--ink2);margin:0 0 6px}
.paid ul{margin:0 0 12px;padding-left:18px;font-size:14px}
.paid li{margin:0 0 4px}
.btn{display:inline-block;background:#2f6f86;color:#fff;text-decoration:none;font-weight:600;border-radius:8px;padding:10px 16px}
.tip{position:absolute;pointer-events:none;background:var(--card);color:var(--ink);border:1px solid var(--rule);border-radius:6px;padding:6px 9px;font-size:13px;box-shadow:0 4px 14px rgba(0,0,0,.12);display:none;z-index:5}
footer{border-top:1px solid var(--rule);background:var(--card);font-size:13px;color:var(--ink2)}
footer .wrap{padding-top:22px;padding-bottom:28px}
footer p{margin:0 0 8px;max-width:95ch}
@media (max-width:900px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.grid{grid-template-columns:minmax(0,1fr)}#map{height:420px}}
</style>
</head>
<body>
<header><div class="wrap"><span class="brand">EGSUPF</span><div class="lang" role="group" aria-label="Γλώσσα"><button type="button" data-l="el" aria-pressed="true">ΕΛ</button><button type="button" data-l="en" aria-pressed="false" lang="en">EN</button></div></div></header>
<main class="wrap">
<h1 data-t="h1"></h1>
<p class="lead" data-t="lead"></p>
<div class="stats" id="stats"></div>
<p class="eu" data-t="eu"></p>
<div class="grid">
<div class="mapbox"><div id="map" role="img" data-ta="mapA"></div><div class="legend" id="legend"></div></div>
<aside class="side">
<label for="q" data-t="find"></label>
<input id="q" type="search" autocomplete="off">
<ul id="hits"></ul>
<div id="card" aria-live="polite"></div>
</aside>
</div>
</main>
<footer><div class="wrap">
<p data-t="method"></p>
<p data-t="src"></p>
<p id="cite"></p>
<p data-t="lic"></p>
</div></footer>
<div class="tip" id="tip"></div>
<script>
const D=__DATA__;
const T={el:{
h1:"Ποιοι ζουν μακριά από νοσοκομείο στην Ελλάδα",
lead:"Για κάθε Δήμο της Ελλάδας: πόσοι ηλικιωμένοι (65 ετών και άνω) και παιδιά (κάτω των 15) ζουν πάνω από 45 λεπτά με αυτοκίνητο από το πλησιέστερο δημόσιο γενικό νοσοκομείο.",
s:["ηλικιωμένοι και παιδιά πάνω από 45 λεπτά από νοσοκομείο","πάνω από 60 λεπτά","κάτοικοι χρειάζονται πλοίο για νοσοκομείο","Δήμοι προτεραιότητας με οδική σύνδεση με νοσοκομείο","νησιωτικοί Δήμοι χωρίς οδική σύνδεση με νοσοκομείο"],
eu:"Η πρόταση Κανονισμού COM(2026) 730 για την κλιματική ανθεκτικότητα περιλαμβάνει τη δημόσια υγεία και τα κρίσιμα συστήματα μεταφορών στους τομείς πολιτικής που καλύπτει κάθε εκτίμηση κλιματικών κινδύνων (Παράρτημα III), και ζητά να περιγράφεται πώς έχουν ληφθεί υπόψη τα άτομα σε ευάλωτη κατάσταση (Παράρτημα II).",
mapA:"Χάρτης των Δήμων της Ελλάδας, χρωματισμένος με το ποσοστό των ηλικιωμένων και των παιδιών που ζουν πάνω από 45 λεπτά από νοσοκομείο",
find:"Βρείτε τον Δήμο σας",ph:"π.χ. Αγράφων, Σκιάθου, Καλαμπάκας",
leg:["0%","έως 10%","10 έως 25%","25 έως 50%","50 έως 75%","πάνω από 75%","Χρειάζεται πλοίο"],
v:"ηλικιωμένοι (65 ετών και άνω) και παιδιά (κάτω των 15)",b:"από αυτούς ζουν πάνω από 45 λεπτά από νοσοκομείο",m:"μέσος χρόνος ως το νοσοκομείο",mu:" λεπτά",sea:"κάτοικοι χρειάζονται πλοίο για νοσοκομείο",
pr:"Δήμος προτεραιότητας",prt:"Ανάμεσα στους Δήμους με οδική σύνδεση και τη χειρότερη πρόσβαση σε νοσοκομείο",il:"Νησιωτικός Δήμος χωρίς οδική σύνδεση με νοσοκομείο",
ph3:"Η μελέτη για τον Δήμο σας",pp:"Τα παρακάτω παραδίδονται με τη μελέτη «Πρόσβαση σε Υγεία» του THRIVE:",
it:["Φάκελος τεκμηρίωσης για το Δημοτικό ή το Περιφερειακό Συμβούλιο (PDF)","Σχέδιο επιστολής προς την Υγειονομική Περιφέρεια και το Υπουργείο Υγείας","Το ιατρείο ή το σημείο που, αν ενισχυθεί, φέρνει τους περισσότερους κατοίκους σε απόσταση έως 45 λεπτών από φροντίδα","Οι κενές θέσεις ιατρών στα ιατρεία που εξυπηρετούν τον Δήμο, από τη Διαύγεια","Μέτρα που μπορεί να πάρει ο ίδιος ο Δήμος, με βάση τον Κώδικα Τοπικής Αυτοδιοίκησης","Πίνακας ανά κοινότητα (Excel) και τι αλλάζει όταν μια πλημμύρα ή πυρκαγιά κλείνει τους δρόμους","Αντιστοίχιση με τους κοινούς κανόνες του Πλαισίου της ΕΕ για την Κλιματική Ανθεκτικότητα"],
btn:"Ζητήστε τη μελέτη: thriveresilience.eu",url:"https://www.thriveresilience.eu/#ygeia",
method:"Μέθοδος: για κάθε κατοικημένο τετραγωνικό χιλιόμετρο του πλέγματος απογραφής 2021 της Eurostat, ο χρόνος με αυτοκίνητο στο οδικό δίκτυο ως το πλησιέστερο από τα δημόσια γενικά νοσοκομεία, χωρίς πλοίο. Ο μέσος χρόνος αφορά τους ηλικιωμένους και τα παιδιά του Δήμου.",
src:"Πηγές: Eurostat, πλέγμα απογραφής 2021 με βάση την απογραφή της ΕΛΣΤΑΤ· ΕΛΣΤΑΤ, όρια των Δήμων Καλλικράτη· Eurostat GISCO, υπηρεσίες υγείας (νοσοκομεία που δήλωσε η Ελλάδα)· οδικό δίκτυο © OpenStreetMap contributors, ODbL 1.0.",
cite:(v,at)=>`Σαργιώτης, Δ. (2026). EGSUPF: Equity-Aware Graph Spatio-Demographic Urban Planning Framework, έκδοση ${v}. <a href="https://doi.org/10.5281/zenodo.24948507">doi.org/10.5281/zenodo.24948507</a>. Ενημέρωση δεδομένων: ${at}. Επιστημονικός Υπεύθυνος: <a href="http://users.ntua.gr/dims">Δρ. Δημήτριος Σαργιώτης</a>, Σχολή Πολιτικών Μηχανικών ΕΜΠ.`,
lic:"© 2026 Δημήτρης Σαργιώτης. Με την επιφύλαξη παντός δικαιώματος.",none:"Δεν βρέθηκε Δήμος με αυτό το όνομα.",loc:"el-GR",title:"EGSUPF: Ποιοι ζουν μακριά από νοσοκομείο στην Ελλάδα"
},en:{
h1:"Who lives far from a hospital in Greece",
lead:"For every Municipality of Greece: how many older people (65 and over) and children (under 15) live more than 45 minutes by car from the nearest public general hospital.",
s:["older people and children more than 45 minutes from a hospital","more than 60 minutes","residents need a ship to reach a hospital","priority municipalities with a road to a hospital","island municipalities without a road to a hospital"],
eu:"The proposed Regulation COM(2026) 730 on climate resilience includes public health and critical transport systems among the policy areas that every climate risk assessment covers (Annex III), and asks for a description of how people in vulnerable situations have been taken into account (Annex II).",
mapA:"Map of the municipalities of Greece, coloured by the share of older people and children who live more than 45 minutes from a hospital",
find:"Find your municipality",ph:"e.g. Agrafon, Skiathou, Kalampakas",
leg:["0%","up to 10%","10 to 25%","25 to 50%","50 to 75%","over 75%","Ship needed"],
v:"older people (65 and over) and children (under 15)",b:"of them live more than 45 minutes from a hospital",m:"average travel time to the hospital",mu:" minutes",sea:"residents need a ship to reach a hospital",
pr:"Priority municipality",prt:"Among the municipalities with a road to a hospital and the worst access",il:"Island municipality without a road to a hospital",
ph3:"The study for your municipality",pp:"The following are delivered with the THRIVE study Access to Health:",
it:["Evidence dossier for the municipal or regional council (PDF)","Draft letter to the Health Region and the Ministry of Health","The surgery or place that, if strengthened, would bring most residents within 45 minutes of care","Vacant doctor posts in the surgeries that serve the municipality, from Diavgeia","Measures the municipality can take itself, under the Local Government Code","Table by community (Excel) and what changes when a flood or a wildfire closes the roads","Mapping to the common rules of the EU Framework for Climate Resilience"],
btn:"Request the study: thriveresilience.eu",url:"https://www.thriveresilience.eu/en/#ygeia",
method:"Method: for every inhabited square kilometre of the Eurostat 2021 census grid, the travel time by car on the road network to the nearest public general hospital, never by ferry. The average time refers to the older people and children of the municipality.",
src:"Sources: Eurostat, 2021 census grid based on the ELSTAT census; ELSTAT, boundaries of the Kallikratis municipalities; Eurostat GISCO, healthcare services (hospitals reported by Greece); road network © OpenStreetMap contributors, ODbL 1.0.",
cite:(v,at)=>`Sargiotis, D. (2026). EGSUPF: Equity-Aware Graph Spatio-Demographic Urban Planning Framework, version ${v}. <a href="https://doi.org/10.5281/zenodo.24948507">doi.org/10.5281/zenodo.24948507</a>. Data updated: ${at}. Scientific Lead: <a href="http://users.ntua.gr/dims">Dr Dimitrios Sargiotis</a>, School of Civil Engineering, NTUA.`,
lic:"© 2026 Dimitrios Sargiotis. All rights reserved.",none:"No municipality found with this name.",loc:"en-GB",title:"EGSUPF: Who lives far from a hospital in Greece"
}};
let L=(new URLSearchParams(location.search).get("lang")==="en"||location.hash==="#en")?"en":"el",SEL=-1,MAP=null;
const t=k=>T[L][k];
const n=(x,d)=>x==null?"":x.toLocaleString(t("loc"),{minimumFractionDigits:d||0,maximumFractionDigits:d||0});
const nm=r=>L==="el"?r[0]:r[1],rg=r=>L==="el"?r[2]:r[3];
const fold=s=>s.normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase().replace(/ς/g,"σ").replace(/^(δημοσ|municipality of)\s+/,"");
function bin(r){if(r[9])return 6;const s=r[6]||0;return s<=0?0:s<=10?1:s<=25?2:s<=50?3:s<=75?4:5}
const COL=()=>{const c=getComputedStyle(document.documentElement);return["--q0","--q1","--q2","--q3","--q4","--q5","--sea"].map(v=>c.getPropertyValue(v).trim())};
function texts(){document.documentElement.lang=L;document.title=t("title");document.querySelectorAll("[data-t]").forEach(e=>e.innerHTML=t(e.dataset.t));document.querySelectorAll("[data-ta]").forEach(e=>e.setAttribute("aria-label",t(e.dataset.ta)));
document.querySelectorAll(".lang button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.l===L?"true":"false"));
const v=[n(D.n45)+"<small> ("+n(D.s45,1)+"%)</small>",n(D.n60),n(D.sea),n(D.prio),n(D.isl)];
document.getElementById("stats").innerHTML=v.map((x,i)=>`<div><b>${x}</b><span>${t("s")[i]}</span></div>`).join("");
const c=COL();document.getElementById("legend").innerHTML=t("leg").map((x,i)=>`<span><i style="background:${c[i]}"></i>${x}</span>`).join("");
document.getElementById("cite").innerHTML=t("cite")(D.v,D.at);document.getElementById("q").placeholder=t("ph");card();hits()}
function card(){const el=document.getElementById("card");if(SEL<0){el.innerHTML="";return}const r=D.m[SEL];let b="";if(r[8])b+=`<span class="badge" title="${t("prt")}">${t("pr")}</span>`;if(r[9])b+=`<span class="badge">${t("il")}</span>`;
const third=r[9]?`<div><b>${n(r[10])}</b><span>${t("sea")}</span></div>`:`<div><b>${r[7]==null?"":n(r[7])+t("mu")}</b><span>${t("m")}</span></div>`;
el.innerHTML=`<h2>${nm(r)}</h2><p class="reg">${rg(r)}</p>${b?`<p class="badges">${b}</p>`:""}<div class="three"><div><b>${n(r[4])}</b><span>${t("v")}</span></div><div><b>${n(r[5])}</b><span>${t("b")} (${n(r[6],1)}%)</span></div>${third}</div><div class="paid"><h3>${t("ph3")}</h3><p>${t("pp")}</p><ul>${t("it").map(x=>`<li>${x}</li>`).join("")}</ul><p><a class="btn" href="${t("url")}">${t("btn")}</a></p></div>`;
if(MAP&&MAP.getLayer("sel"))MAP.setFilter("sel",["==",["get","i"],SEL])}
function hits(){const q=fold(document.getElementById("q").value.trim());const ul=document.getElementById("hits");if(!q){ul.innerHTML="";return}
const f=D.m.map((r,i)=>[r,i]).filter(([r])=>fold(r[0]).includes(q)||fold(r[1]).includes(q)).slice(0,12);
ul.innerHTML=f.length?f.map(([r,i])=>`<li><button type="button" data-i="${i}">${nm(r)} <small>${rg(r)}</small></button></li>`).join(""):`<li><small>${t("none")}</small></li>`}
function pick(i){SEL=i;document.getElementById("hits").innerHTML="";document.getElementById("q").value="";card();try{history.replaceState(null,"","#"+(L==="en"?"en-":"")+i)}catch(e){}}
document.getElementById("q").addEventListener("input",hits);
document.getElementById("hits").addEventListener("click",e=>{const b=e.target.closest("button");if(b)pick(+b.dataset.i)});
document.querySelectorAll(".lang button").forEach(b=>b.addEventListener("click",()=>{L=b.dataset.l;texts();paint()}));
function paint(){if(!MAP||!MAP.getLayer("fill"))return;const c=COL();MAP.setPaintProperty("fill","fill-color",["match",["get","b"],0,c[0],1,c[1],2,c[2],3,c[3],4,c[4],5,c[5],c[6]])}
function initMap(){if(!window.maplibregl)return;const c=COL();
MAP=new maplibregl.Map({container:"map",style:{version:8,sources:{},layers:[{id:"bg",type:"background",paint:{"background-color":getComputedStyle(document.body).backgroundColor}}]},bounds:[[19.3,34.7],[29.7,41.8]],fitBoundsOptions:{padding:16},attributionControl:false,cooperativeGestures:true});
MAP.addControl(new maplibregl.NavigationControl({showCompass:false}),"top-right");
MAP.on("load",()=>{fetch("boundaries.json").then(r=>r.json()).then(g=>{g.features.forEach(f=>{f.properties.b=bin(D.m[f.properties.i])});
MAP.addSource("m",{type:"geojson",data:g});
MAP.addLayer({id:"fill",type:"fill",source:"m",paint:{"fill-color":"#ccc","fill-opacity":.95}});
MAP.addLayer({id:"line",type:"line",source:"m",paint:{"line-color":getComputedStyle(document.body).backgroundColor,"line-width":.6}});
MAP.addLayer({id:"sel",type:"line",source:"m",filter:["==",["get","i"],SEL],paint:{"line-color":getComputedStyle(document.body).color,"line-width":2.5}});paint();
const tip=document.getElementById("tip");
MAP.on("mousemove","fill",e=>{MAP.getCanvas().style.cursor="pointer";const r=D.m[e.features[0].properties.i];tip.innerHTML=`<b>${nm(r)}</b><br>${n(r[6],1)}%`;tip.style.display="block";tip.style.left=(e.originalEvent.pageX+12)+"px";tip.style.top=(e.originalEvent.pageY+12)+"px"});
MAP.on("mouseleave","fill",()=>{MAP.getCanvas().style.cursor="";tip.style.display="none"});
MAP.on("click","fill",e=>pick(e.features[0].properties.i))})})}
const h=location.hash.match(/^#(en-)?(\d+)$/);if(h){if(h[1])L="en";SEL=Math.min(+h[2],D.m.length-1)}else{SEL=D.m.findIndex(r=>r[0]==="Δήμος Αγράφων")}
texts();initMap();
</script>
</body>
</html>
"""
