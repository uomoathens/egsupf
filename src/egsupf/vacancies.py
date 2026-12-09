import datetime as dt
import hashlib
import json
import difflib
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

API = "https://diavgeia.gov.gr/luminapi/opendata/search.json"
DOC = "https://diavgeia.gov.gr/doc/"
ORGS = {
    "1": ("99221492", "1η ΥΠΕ Αττικής"),
    "2": ("99221499", "2η ΥΠΕ Πειραιώς και Αιγαίου"),
    "3": ("50048", "3η ΥΠΕ Μακεδονίας"),
    "4": ("50185", "4η ΥΠΕ Μακεδονίας και Θράκης"),
    "5": ("99221503", "5η ΥΠΕ Θεσσαλίας και Στερεάς Ελλάδας"),
    "6": ("99221481", "6η ΥΠΕ Πελοποννήσου, Ιονίων Νήσων, Ηπείρου και Δυτικής Ελλάδας"),
    "7": ("99221505", "7η ΥΠΕ Κρήτης"),
}
TERMS = ("προσωπικών ιατρών", "κενών θέσεων", "κενών και κενούμενων", "υπηρεσίας υπαίθρου", "υπόχρεων", "Περιφερειακά Ιατρεία", "αποτελεσμάτων", "τοποθέτησης")
CALL = re.compile(r"(ΠΡΟΣΚΛΗΣ|ΠΡΟΚΗΡΥΞ)")
RESULT = re.compile(r"(ΟΡΙΣΤΙΚΩΝ ΑΠΟΤΕΛΕΣΜ|ΟΡΙΣΤΙΚΑ ΑΠΟΤΕΛΕΣΜ|ΑΠΟΦΑΣΗ ΤΟΠΟΘΕΤΗΣ|ΤΟΠΟΘΕΤΗΣΗΣ ΥΠΟΧΡΕΩΝ|ΤΟΠΟΘΕΤΗΣΗΣ ΠΡΟΣΩΠΙΚΩΝ|ΤΟΠΟΘΕΤΗΣΗ ΠΡΟΣΩΠΙΚΩΝ|ΤΟΠΟΘΕΤΗΣΗ ΥΠΟΧΡΕΩΝ)")
NEED = re.compile(r"(ΠΡΟΣΩΠΙΚ\w* ΙΑΤΡ|ΥΠΟΧΡΕ\w*|ΥΠΑΙΘΡΟΥ|ΑΓΡΟΤΙΚ\w* ΙΑΤΡ)")
DROP = re.compile(r"(ΠΑΡΑΤΑΣΗ|ΑΠΟΖΗΜΙΩΣ|ΜΕΤΑΚΙΝΗΣ|ΟΡΚΩΜΟΣ|ΑΝΑΚΛΗΣΗ|ΑΔΕΙΑ|ΕΦΗΜΕΡ|ΠΡΟΜΗΘΕΙ|ΕΡΓΑΣΙΩΝ|ΕΙΔΙΚΕΥΟΜΕΝ|ΝΟΣΗΛΕΥΤ|ΙΔΙΩΤΕΣ ΙΑΤΡ|ΙΔΙΩΤΗ ΙΑΤΡ|ΠΑΡΑΙΤΗΣ|ΔΙΑΚΟΜΙΔ)")
COLUMNS = ["ype", "ype_name", "ada", "issue_date", "kind", "subject", "decision_type", "document", "file", "pages", "bytes", "sha256", "retrieved_at"]


def _get(url: str, tries: int = 4) -> bytes:
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "egsupf (https://github.com/uomoathens/egsupf)", "Accept": "application/json, application/pdf, */*"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def search(org: str, term: str, since: str) -> list[dict]:
    out, page = [], 0
    while True:
        q = urllib.parse.urlencode({"org": org, "subject": term, "from_issue_date": since, "size": 500, "page": page})
        res = json.loads(_get(f"{API}?{q}").decode("utf-8"))
        batch = res.get("decisions") or []
        out.extend(batch)
        if len(batch) < 500 or page >= 20:
            return out
        page += 1


def norm(s) -> str:
    s = unicodedata.normalize("NFD", "" if s is None else str(s))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s.upper().replace("΄", "'").replace("’", "'").replace("`", "'")).strip()


def kind_of(subject: str) -> str:
    s = norm(subject)
    if DROP.search(s) or not NEED.search(s):
        return ""
    if RESULT.search(s):
        return "result"
    if CALL.search(s) and "ΚΕΝ" in s and "ΑΠΟΤΕΛΕΣΜ" not in s:
        return "call"
    return ""


def wanted(subject: str) -> bool:
    return kind_of(subject) != ""


def text_of(pdf: Path) -> tuple[str, int]:
    import pdfplumber

    pages = []
    with pdfplumber.open(pdf) as doc:
        for i, p in enumerate(doc.pages, 1):
            pages.append(f"===== page {i} =====\n" + (p.extract_text(layout=True) or ""))
        n = len(doc.pages)
    return "\n".join(pages), n


def tables_of(pdf: Path) -> list[list]:
    import pdfplumber

    rows = []
    with pdfplumber.open(pdf) as doc:
        for i, p in enumerate(doc.pages, 1):
            for t in p.extract_tables() or []:
                for r in t:
                    rows.append([i] + [("" if c is None else re.sub(r"\s+", " ", str(c)).strip()) for c in r])
    return rows


def run(out: Path, since: str | None = None) -> Path:
    out = Path(out)
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    since = since or (dt.date.today() - dt.timedelta(days=270)).isoformat()
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    index_path = out / "decisions.xlsx"
    old = pd.read_excel(index_path, dtype=str) if index_path.exists() else pd.DataFrame(columns=COLUMNS)
    known = set(old["ada"]) if len(old) else set()
    rows = []
    for ype, (org, label) in ORGS.items():
        seen = {}
        for term in TERMS:
            try:
                for d in search(org, term, since):
                    if d.get("ada") and wanted(d.get("subject", "")):
                        seen[d["ada"]] = d
            except Exception as e:
                print(f"vacancies: {label}, «{term}»: {e}")
        print(f"vacancies: {label}: {len(seen)} decisions")
        for ada, d in sorted(seen.items(), key=lambda kv: -int(kv[1].get("issueDate") or 0)):
            folder = raw / ype
            folder.mkdir(parents=True, exist_ok=True)
            pdf = folder / f"{ada}.pdf"
            row = {
                "ype": ype, "ype_name": label, "ada": ada,
                "issue_date": dt.datetime.fromtimestamp(int(d.get("issueDate", 0)) / 1000, dt.timezone.utc).date().isoformat(),
                "kind": kind_of(d.get("subject", "")),
                "subject": re.sub(r"\s+", " ", d.get("subject", "")).strip(),
                "decision_type": d.get("decisionTypeId", ""),
                "document": DOC + urllib.parse.quote(ada),
                "file": "", "pages": "", "bytes": "", "sha256": "", "retrieved_at": "",
            }
            if ada in known and pdf.exists():
                prev = old[old["ada"] == ada].iloc[0].to_dict()
                row.update({k: prev.get(k, "") for k in ("file", "pages", "bytes", "sha256", "retrieved_at")})
                rows.append(row)
                continue
            try:
                blob = _get(row["document"])
                if not blob.startswith(b"%PDF"):
                    raise RuntimeError("the document is not a PDF")
                pdf.write_bytes(blob)
                txt, n = text_of(pdf)
                (folder / f"{ada}.txt").write_text(txt, encoding="utf-8")
                tab = tables_of(pdf)
                if tab:
                    width = max(len(r) for r in tab)
                    pd.DataFrame([r + [""] * (width - len(r)) for r in tab], columns=["page"] + [f"c{i}" for i in range(1, width)]).to_excel(folder / f"{ada}.xlsx", index=False)
                row.update({"file": str(pdf.relative_to(out)), "pages": n, "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest(), "retrieved_at": now})
            except Exception as e:
                print(f"vacancies: {ada}: {e}")
            rows.append(row)
            time.sleep(1)
    table = pd.DataFrame(rows, columns=COLUMNS).sort_values(["ype", "issue_date"], ascending=[True, False])
    with pd.ExcelWriter(index_path, engine="openpyxl") as xw:
        table.to_excel(xw, sheet_name="decisions", index=False)
        pd.DataFrame({"field": ["source", "query", "since", "retrieved_at"], "value": [
            "Διαύγεια, open data search of the decisions of the seven Health Regions (ΥΠΕ)",
            "subjects containing: " + "; ".join(TERMS),
            since, now,
        ]}).to_excel(xw, sheet_name="source", index=False)
    print(f"vacancies: {len(table)} decisions listed in {index_path}")
    return index_path


CODE = re.compile(r"^\d{1,3}\.(?:[Α-ΩA-Z]{1,4}\.){0,3}\d{1,3}$|^\d{3,6}$")
UNIT = re.compile(r"^#*\s*((?:Κ\.?\s?Θ\.?\s?-\s?)?Γ\.?\s?Ν\.?\s?-?\s?Κ\.?\s?Υ\b\.?|Π\.?\s?Π\.?\s?Ι\b\.?|Ε\.?\s?Π\.?\s?Ι\b\.?|Π\.?\s?Ι\b\.?|Κ\.?\s?Υ\b\.?|ΠΟΛΥΔΥΝΑΜΟ|ΕΙΔΙΚΟ ΠΕΡΙΦΕΡΕΙΑΚΟ|ΠΕΡΙΦΕΡΕΙΑΚΟ ΙΑΤΡΕΙΟ|ΚΕΝΤΡΟ ΥΓΕΙΑΣ)")
DATE = re.compile(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})")
KINDS = {"ΓΝΚΥ": "Γ.Ν.-Κ.Υ.", "ΚΘΓΝΚΥ": "Γ.Ν.-Κ.Υ.", "ΠΠΙ": "Π.Π.Ι.", "ΕΠΙ": "Ε.Π.Ι.", "ΠΙ": "Π.Ι.", "ΚΥ": "Κ.Υ.", "ΠΟΛΥΔΥΝΑΜΟ": "Π.Π.Ι.", "ΕΙΔΙΚΟΠΕΡΙΦΕΡΕΙΑΚΟ": "Ε.Π.Ι.", "ΠΕΡΙΦΕΡΕΙΑΚΟΙΑΤΡΕΙΟ": "Π.Ι.", "ΚΕΝΤΡΟΥΓΕΙΑΣ": "Κ.Υ."}
SPLIT = re.compile(r"(?<=[^\s-])\s*-?\s*(?=(?:Κ\.?\s?Υ\b\.?|ΚΕΝΤΡΟ ΥΓΕΙΑΣ)\s*\S)")


SPECIAL = re.compile(r"(Ε\.\s?Π\.\s?Ι|\bΕΠΙ\b|ΑΕΡΟΛΙΜΕΝ|ΑΕΡΟΔΡΟΜ|ΦΥΛΑΚ|ΚΑΤΑΣΤΗΜΑ ΚΡΑΤΗΣ|ΛΙΜΕΝ\w* ΣΤΑΘΜ)")


def unit_kind(name: str) -> str:
    m = UNIT.match(norm(name))
    if not m:
        return "Ε.Π.Ι." if SPECIAL.search(norm(name)) and re.search(r"Ε\.\s?Π\.\s?Ι", norm(name)) else ""
    if SPECIAL.search(norm(name)):
        return "Ε.Π.Ι."
    return KINDS.get(re.sub(r"[#.\s-]", "", m.group(1)), "")


def _date(text: str) -> str:
    m = DATE.search(text)
    if not m:
        return ""
    try:
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    except ValueError:
        return ""


def _cells(xlsx: Path) -> list[tuple[int, list[str]]]:
    t = pd.read_excel(xlsx, dtype=str).fillna("")
    out = []
    for r in t.itertuples(index=False):
        page = int(r[0]) if str(r[0]).isdigit() else 0
        out.append((page, [str(c).strip() for c in r[1:] if str(c).strip()]))
    return out


def _finish(rec: dict) -> dict:
    name = re.sub(r"^#+\s*|\s*#+$", "", rec["unit"].strip())
    parts = SPLIT.split(norm(name), maxsplit=1) if rec["kind"] not in ("Κ.Υ.", "Γ.Ν.-Κ.Υ.") else [name]
    if len(parts) == 2 and unit_kind(parts[1]):
        name, rec["centre"] = parts[0].strip(" -"), parts[1].strip(" -#")
    rec["unit"] = re.sub(r"\s+", " ", name).strip(" -")
    rec["ship"] = "ΠΛΟΙ" in norm(rec["unit"]) or bool(rec.get("ship_cell"))
    return rec


def posts_of(xlsx: Path, txt: Path | None = None) -> list[dict]:
    recs: list[dict] = []
    for page, cells in _cells(xlsx):
        nc = [norm(c) for c in cells]
        units = [i for i, c in enumerate(nc) if unit_kind(c)]
        codes = [i for i, c in enumerate(nc) if CODE.match(c)]
        if not units or not codes or codes[0] > units[-1]:
            if recs and not codes and (recs[-1]["unit"].count("(") > recs[-1]["unit"].count(")") or not stem(recs[-1]["unit"])):
                recs[-1]["unit"] += " " + " ".join(c for c in cells if not re.search(r"\d|ΑΓΟΝ|ΦΕΚ|ΑΙΓΑΙΟΥ|ΠΕΡΙΦΕΡ", norm(c)))
            continue
        f = units[-1]
        before = [i for i in codes if i < f]
        centre = ""
        if len(units) > 1:
            centre = cells[units[-2]]
        elif f > 0 and not CODE.match(nc[f - 1]):
            centre = cells[f - 1]
        after = nc[f + 1:]
        count = 1
        if after and re.fullmatch(r"\d{1,2}", after[0]) and 0 < int(after[0]) < 30:
            count = int(after[0])
            after = after[1:]
        rest = " ".join(after)
        recs.append({
            "page": page, "code": nc[before[-1]], "unit": cells[f], "kind": unit_kind(cells[f]), "centre": centre, "posts": count,
            "vacant": bool(re.search(r"\bΚΕΝ[ΟΗ]\b", rest)), "date": _date(rest), "barren": "ΑΓΟΝ" in rest,
            "source": "table", "row": " | ".join(cells), "ship_cell": any(c in ("ΠΛΟΙΟ", "ΠΛΟΙΑ") for c in nc),
        })
    recs = [_finish(r) for r in recs]
    if txt is not None and Path(txt).exists():
        have = {r["code"] for r in recs}
        line = re.compile(r"^\s*(?:\d{1,3}\s+)?(\d{1,3}\.(?:[Α-ΩA-Z]{1,4}\.){0,3}\d{1,3})\s+(.+)$")
        lines = Path(txt).read_text(encoding="utf-8").splitlines()
        token = r"(?:#\s*)?(?:Π\.Π\.Ι\.?|ΠΠΙ|Π\.Ι\.?|ΠΙ|Ε\.Π\.Ι\.?|Κ\.Υ\.?|ΚΥ|(?:ΚΘ-)?Γ\.?Ν\.?-?\s?Κ\.?Υ\.?)\s+[Α-Ω]"
        for k, raw_line in enumerate(lines):
            m = line.match(raw_line)
            if not m or m.group(1) in have:
                continue
            rest = norm(m.group(2))
            hits = list(re.finditer(token, rest))
            if not hits:
                around = " ".join(re.sub(r"\s{2,}", " | ", norm(x)) for x in lines[max(0, k - 2):k + 3] if not line.match(x))
                cand = [c.strip() for c in around.split("|") if re.match(token, c.strip())]
                if cand:
                    rest = cand[-1] + " " + rest
                    hits = list(re.finditer(token, rest))
            if not hits:
                continue
            tail = rest[hits[-1].start():]
            name = re.split(r"\s(?=\d{1,2}\s|\d{1,2}$|\d{1,2}[./]\d|ΚΕΝ[ΟΗ]\b|ΑΓΟΝ|\(?ΦΕΚ|\d{2,3}/)", tail)[0]
            centre = rest[hits[-2].start():hits[-1].start()].strip() if len(hits) > 1 else ""
            after = tail[len(name):]
            have.add(m.group(1))
            recs.append(_finish({
                "page": 0, "code": m.group(1), "unit": name, "kind": unit_kind(name), "centre": centre, "posts": 1,
                "vacant": bool(re.search(r"\bΚΕΝ[ΟΗ]\b", after)), "date": _date(after), "barren": "ΑΓΟΝ" in after,
                "source": "text", "row": raw_line.strip(),
            }))
    return recs


def codes_of(xlsx: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for _, cells in _cells(xlsx):
        nc = [norm(c) for c in cells]
        for c in nc:
            if CODE.match(c):
                out[c] = out.get(c, "") + " " + " ".join(nc)
    return out


def stem(name: str) -> str:
    s = norm(name)
    s = UNIT.sub("", s, count=1)
    s = re.sub(r"^\s*(ΙΑΤΡΕΙΟ|ΠΕΡΙΦΕΡΕΙΑΚΟ ΙΑΤΡΕΙΟ)\s+", "", s)
    s = re.sub(r"\(.*?\)|\(.*$", " ", s)
    s = re.sub(r"\b(ΕΞΥΠ\S*|ΓΙΑ ΕΞΥΠ.*)$", " ", s)
    s = re.sub(r"[#\"«»]", " ", s)
    s = re.sub(r"\s+(?:[ΑΒΓΔΕABCD]'?|[ΑΒΓΔΕABCD]\s*'|ΙΑΤΡΕΙΟ)\s*$", "", s.strip())
    s = re.sub(r"\bΑΓ(?:\.\s*|ΙΟΣ\b|ΙΟΥ\b|ΙΑΣ\b|ΙΑ\b|ΙΩΝ\b|ΙΟΙ\b|ΙΟΝ\b|\b)\s*", "ΑΓ ", s)
    s = re.sub(r"\bΝ\.\s*", "ΝΕΑ ", s)
    s = re.sub(r"\bΝΕ(?:Α|ΑΣ|ΟΣ|ΟΥ|ΩΝ|ΟΙ)\b", "ΝΕΑ", s)
    s = re.sub(r"[^Α-ΩA-Z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


PARTS = {
    "ΚΑΒΑΛΑΣ": ("ΘΑΣΟΥ",), "ΜΑΓΝΗΣΙΑΣ": ("ΣΠΟΡΑΔΩΝ",), "ΚΕΦΑΛΛΗΝΙΑΣ": ("ΙΘΑΚΗΣ",), "ΚΕΦΑΛΛΟΝΙΑΣ": ("ΚΕΦΑΛΛΗΝΙΑΣ", "ΙΘΑΚΗΣ"),
    "ΛΕΣΒΟΥ": ("ΛΗΜΝΟΥ",), "ΣΑΜΟΥ": ("ΙΚΑΡΙΑΣ",), "ΠΕΙΡΑΙΩΣ": ("ΝΗΣΩΝ",), "ΠΕΙΡΑΙΑ": ("ΠΕΙΡΑΙΩΣ", "ΝΗΣΩΝ"),
    "ΚΥΚΛΑΔΩΝ": ("ΣΥΡΟΥ", "ΑΝΔΡΟΥ", "ΘΗΡΑΣ", "ΚΕΑΣ ΚΥΘΝΟΥ", "ΜΗΛΟΥ", "ΜΥΚΟΝΟΥ", "ΝΑΞΟΥ", "ΠΑΡΟΥ", "ΤΗΝΟΥ"),
    "ΔΩΔΕΚΑΝΗΣΟΥ": ("ΡΟΔΟΥ", "ΚΩ", "ΚΑΛΥΜΝΟΥ", "ΚΑΡΠΑΘΟΥ"),
    "ΑΤΤΙΚΗΣ": ("ΑΝΑΤΟΛΙΚΗΣ ΑΤΤΙΚΗΣ", "ΔΥΤΙΚΗΣ ΑΤΤΙΚΗΣ", "ΝΗΣΩΝ", "ΠΕΙΡΑΙΩΣ"),
}


def _plainunit(name) -> str:
    t = norm(name).replace("ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ", " ")
    return " ".join(re.sub(r"[^Α-Ω ]", " ", t).split())


def units_in(row: str, known: set[str]) -> set[str]:
    text = " " + " ".join(re.sub(r"[^Α-Ω ]", " ", norm(row)).split()) + " "
    found = {u for u in known if u and f" {u} " in text}
    for u in list(found):
        found.update(PARTS.get(u, ()))
    return found


def same_area(unit: str, found: set[str]) -> bool:
    if not found:
        return True
    u = _plainunit(unit)
    return any(f in u or u in f for f in found if f)


def fold(text: str) -> str:
    out = []
    for w in text.split():
        w = w.replace("ΟΥ", "U").replace("ΕΑ", "ΙΑ").replace("ΕΙ", "Ι").replace("ΟΙ", "Ι").replace("ΑΙ", "Ε").replace("Η", "Ι").replace("Υ", "Ι").replace("Ω", "Ο").replace("ΓΓ", "ΓΚ")
        w = re.sub(r"([Α-Ω])\1", r"\1", w)
        if len(w) > 5:
            w = re.sub(r"(ΕΟΣ|ΙΣ|ΑΣ|ΟΣ|ΟΝ|ΟΙ|ΕΣ|U|Α|Ι|Ο|Ε)$", "", w)
        out.append(w)
    return " ".join(out)


def _score(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    raw = difflib.SequenceMatcher(None, a, b).ratio()
    r = max(raw, difflib.SequenceMatcher(None, fold(a), fold(b)).ratio() - 0.02) if raw >= 0.8 or fold(a) == fold(b) else raw
    x, y = a.split()[0], b.split()[0]
    if len(x) >= 5 and len(y) >= 5 and (x.startswith(y) or y.startswith(x)) and abs(len(x) - len(y)) <= 2 and a.split()[1:] == b.split()[1:]:
        r = max(r, 0.95)
    short = min(a, b, key=len)
    if len(short) >= 5 and (a.startswith(b + " ") or b.startswith(a + " ") or a.endswith(" " + b) or b.endswith(" " + a)):
        r = max(r, 0.9)
    return r


def _hint(municipality: str, row: str) -> bool:
    core = [w for w in norm(municipality).replace("ΔΗΜΟΣ", " ").replace("-", " ").split() if len(w) >= 5]
    text = norm(row)
    return any(w[:-2] in text for w in core)


def communities(path: Path) -> pd.DataFrame:
    from egsupf import names

    book = names.load()
    x = pd.read_excel(path, header=None, dtype=str).fillna("")
    rows, unit, dimos, dname, comm = [], "", "", "", ""
    for r in x.itertuples(index=False):
        level, code, name = str(r[1]).strip(), str(r[4]).strip(), str(r[5]).strip()
        if level == "4":
            unit = _plainunit(name)
        elif level == "5":
            dimos, dname = code, name
        elif level == "7":
            comm = re.sub(r"^.*?Κοινότητα\s+", "", name).strip()
            if norm(name).startswith("ΨΕΥΔΟ"):
                comm = re.sub(r"^Δήμος\s+", "", book.get(dname, dname)).strip()
            rows.append({"level": "community", "unit": unit, "dimos_code": dimos, "municipality": dname, "community": comm, "place": comm, "stem": stem(comm)})
        elif level == "8":
            place = re.sub(r",\s*(ο|η|το|οι|τα|αι)$", "", name).strip()
            rows.append({"level": "settlement", "unit": unit, "dimos_code": dimos, "municipality": dname, "community": comm, "place": place, "stem": stem(place)})
    return pd.DataFrame(rows)


def _pick(scored: list, threshold: float, row: str, key) -> tuple:
    scored = [(sc + (0.12 if _hint(r.municipality, row) else 0.0), _hint(r.municipality, row), r) for sc, r in scored if sc >= threshold - 0.06]
    scored.sort(key=lambda x: -x[0])
    if not scored or scored[0][0] < threshold:
        return None, [], scored[0][0] if scored else 0.0
    top = scored[0]
    alike = [(b[0], b[2]) for b in scored[1:] if b[0] >= top[0] - 0.03 and str(b[2].dimos_code) != str(top[2].dimos_code) and (b[1] or not top[1])]
    top = (top[0], top[2])
    return top[1], [key(b[1]) for b in alike], top[0]


def match_surgery(post: dict, ref: pd.DataFrame, comms: pd.DataFrame, found: set[str]) -> dict:
    target = stem(post["unit"])
    cand = ref[(ref["ype"].astype(str) == str(post["ype"])) & ref["regional_unit"].map(lambda u: same_area(u, found))]
    top, alike, sc = _pick([(_score(target, r.stem), r) for r in cand.itertuples()], 0.85, post["row"] + " " + post["centre"], lambda r: f"{r.name} ({r.municipality})")
    if top is not None:
        code = str(top.dimos_code)
        return {
            "matched": top.name, "matched_by": "official list of regional surgeries", "score": round(min(sc, 1.0), 3),
            "dimos_code": "" if code in ("", "nan") else code.replace(".0", "").zfill(4), "municipality": top.municipality,
            "community": top.community, "regional_unit": top.regional_unit, "ambiguous": ", ".join(alike),
        }
    if not found:
        return {"matched": "", "score": round(sc, 3)}
    area = comms[comms["unit"].map(lambda u: same_area(u, found))]
    for level, threshold in (("community", 0.9), ("settlement", 0.92)):
        cc = area[area["level"] == level]
        top, alike, sc2 = _pick([(_score(target, r.stem), r) for r in cc.itertuples()], threshold, post["row"] + " " + post["centre"], lambda r: f"{r.place} ({r.municipality})")
        if top is not None:
            return {
                "matched": post["unit"], "matched_by": f"{level} of ELSTAT" + ("" if level == "community" else f": {top.place}"), "score": round(min(sc2, 1.0), 3),
                "dimos_code": top.dimos_code, "municipality": top.municipality, "community": top.community, "regional_unit": top.unit, "ambiguous": ", ".join(alike),
            }
    return {"matched": "", "score": round(sc, 3)}


def place_by_name(post: dict, comms: pd.DataFrame, found: set[str]) -> dict:
    target = " ".join(w for w in stem(post["unit"]).split() if w not in ("ΚΘ", "ΤΡΙΦΥΛΛΕΙΟ"))
    if not target or not found:
        return {}
    area = comms[comms["unit"].map(lambda u: same_area(u, found))]
    cc = area[area["level"] == "community"]
    top, alike, sc = _pick([(_score(target, r.stem), r) for r in cc.itertuples()], 0.9, post["row"], lambda r: f"{r.place} ({r.municipality})")
    if top is not None and not alike:
        return {"matched_by": "community of ELSTAT", "dimos_code": top.dimos_code, "municipality": top.municipality, "community": top.community, "regional_unit": top.unit}
    dims = area.drop_duplicates("dimos_code")
    def near(a: str, b: str) -> float:
        return max(_score(a, b), difflib.SequenceMatcher(None, fold(a), fold(b)).ratio() - 0.02)
    scored = [(near(target, stem(re.sub(r"^ΔΗΜΟΣ\s+", "", norm(r.municipality)))), r) for r in dims.itertuples()]
    scored = sorted([x for x in scored if x[0] >= 0.9], key=lambda x: -x[0])
    if len(scored) == 1 or (scored and scored[0][0] - scored[1][0] > 0.05):
        r = scored[0][1]
        return {"matched_by": "municipality of ELSTAT", "dimos_code": r.dimos_code, "municipality": r.municipality, "community": "", "regional_unit": r.unit}
    return {}


def proper(dimos_code: str, name: str, comms: pd.DataFrame) -> str:
    if not name or name != name.upper():
        return name
    hit = comms[(comms["level"] == "community") & (comms["dimos_code"].astype(str) == str(dimos_code)) & (comms["stem"].map(fold) == fold(stem(name)))]
    return hit["community"].iloc[0] if len(hit) else name


def match_centre(post: dict, centres: pd.DataFrame) -> dict:
    target = stem(post["unit"])
    cand = centres[centres["ype"].astype(str) == str(post["ype"])]
    best = sorted(((_score(target, r.stem), r) for r in cand.itertuples()), key=lambda x: -x[0])
    if not best or best[0][0] < 0.8:
        return {"matched": "", "score": round(best[0][0], 3) if best else 0.0}
    return {"matched": best[0][1].name, "score": round(best[0][0], 3)}


WORDS = {"Π.Ι.": "Περιφερειακό Ιατρείο", "Π.Π.Ι.": "Πολυδύναμο Περιφερειακό Ιατρείο", "Κ.Υ.": "Κέντρο Υγείας", "Γ.Ν.-Κ.Υ.": "Γενικό Νοσοκομείο - Κέντρο Υγείας", "Ε.Π.Ι.": "Ειδικό Περιφερειακό Ιατρείο"}


def label(kind: str, unit: str, community: str, how: str = "", place: str = "") -> str:
    word = WORDS.get(kind, "")
    if kind == "Γ.Ν.-Κ.Υ." and norm(unit).startswith("ΚΘ"):
        word = "Κρατικό Θεραπευτήριο - " + word
    if place and how == "municipality of ELSTAT":
        return f"{word} {place}".strip()
    bare = re.sub(r"\s*\([^)]*\)\s*", " ", unit)
    if community and (how == "community of ELSTAT" or fold(stem(unit)) == fold(stem(community)) or fold(stem(bare)) == fold(stem(community)) or fold(stem(community)).endswith(" " + fold(stem(bare)))):
        return f"{word} {community}".strip()
    name = re.sub(r"^#+\s*|\s*#+$", "", unit)
    name = re.sub(r"\s*-\s*(ΚΥ|Κ\.Υ\.?)\s*$", "", name)
    name = re.sub(r"\s*\([^)]*\)\s*", " ", name)
    name = re.sub(r"\s*\(.*$", "", name)
    name = re.sub(r"\s*\b[ΑΒΓΔΕΖABCD]\s*['΄’`]?\s*$", "", name)
    return re.sub(r"\s+", " ", name).strip(" -")


def vocabulary(comms: pd.DataFrame, extra=()) -> dict:
    out = {}
    for v in list(comms["community"]) + list(comms["place"]) + list(extra):
        for w in re.findall(r"[^\W\d_]+", str(v)):
            if w[0].isupper() and re.search(r"[α-ωάέήίόύώϊϋΐΰ]", w):
                out.setdefault(norm(w), w)
    return out


ENDS = (("ΑΣ", "Α"), ("Α", "ΑΣ"), ("ΑΣ", "ΗΣ"), ("ΑΣ", "ΟΣ"), ("Α", "ΟΣ"), ("ΟΥ", "ΟΣ"))
TONE = str.maketrans("άέήίόύώΐΰΆΈΉΊΌΎΏ", "αεηιουωϊϋΑΕΗΙΟΥΩ")
TONED = dict(zip("αεηιουωΑΕΗΙΟΥΩ", "άέήίόύώΆΈΉΊΌΎΏ"))
NUCLEUS = re.compile(r"[αεο][ιί]|[αε][υύ]|ο[υύ]|υ[ιί]|[αεηιουωάέήίόύώϊϋΐΰ]", re.IGNORECASE)


def _tone(word: str, k: int) -> str:
    spans = [m.span() for m in NUCLEUS.finditer(word)]
    a, b = spans[k]
    seg = word[a:b]
    seg = seg[:-1] + TONED.get(seg[-1], seg[-1])
    return word[:a] + seg + word[b:]


def _swap(found: str, cut: int, end: str) -> str:
    head, tail = found[:-cut], found[-cut:]
    word = head.translate(TONE) + end
    n = len(NUCLEUS.findall(word))
    if tail != tail.translate(TONE):
        return _tone(word, n - 1)
    k = next((i for i, m in enumerate(NUCLEUS.finditer(head)) if m.group() != m.group().translate(TONE)), None)
    if k is None:
        return head + end
    if end == "ου" and n - k >= 3:
        k = n - 2
    return _tone(word, k)


def respell(word: str, vocab) -> str | None:
    key = norm(word)
    for layer in vocab if isinstance(vocab, list) else [vocab]:
        if key in layer:
            return layer[key]
        for a, b in ENDS:
            found = layer.get(key[: -len(a)] + b) if key.endswith(a) and len(key) > len(a) else None
            if found and not (b == "Α" and found.endswith("ια")):
                return _swap(found, len(b), a.lower())
    return None


def local(vocab, comms: pd.DataFrame, dimos_code) -> list:
    layers = vocab if isinstance(vocab, list) else [vocab]
    if not dimos_code:
        return layers
    here = comms[comms["dimos_code"].astype(str) == str(dimos_code)]
    return [vocabulary(here)] + layers if len(here) else layers


def accent(name: str, vocab: dict, strict: bool = False) -> str | None:
    words, out, i = re.sub(r"\bΑΓ\.\s*", "Αγ. ", name).split(), [], 0
    flat = {}
    for layer in reversed(vocab if isinstance(vocab, list) else [vocab]):
        flat.update(layer)
    while i < len(words):
        if i + 1 < len(words) and norm(words[i] + words[i + 1]) in flat and norm(words[i]) not in flat:
            out.append(flat[norm(words[i] + words[i + 1])])
            i += 2
            continue
        parts = []
        for p in re.split(r"(-)", words[i]):
            lead, core, tail = re.match(r"^([^\w]*)(.*?)([^\w]*)$", p).groups()
            got = respell(core, vocab) if re.search(r"[Α-ΩΆ-Ώ]{2}", core) else None
            if got is None and strict and re.search(r"[Α-Ω]{2}", core):
                return None
            parts.append(lead + (got or core) + tail)
        out.append("".join(parts))
        i += 1
    return " ".join(out)


def nicer(lb: str, kind: str, unit: str, dimos_code: str, comms: pd.DataFrame, vocab: dict | None = None) -> str:
    word = WORDS.get(kind, "")
    if not word:
        return lb
    if vocab is not None:
        vocab = local(vocab, comms, dimos_code)
    if lb.startswith(word):
        rest = lb[len(word):].strip()
        if vocab and rest and rest == rest.upper():
            return f"{word} {accent(rest, vocab)}"
        return lb
    base = stem(unit)
    key = fold(base).replace(" ", "")
    if not key:
        return lb
    name = re.sub(r"^#*\s*(?:Π\.?\s?Π\.?\s?Ι\.?|Π\.?\s?Ι\.?|ΚΥ|Κ\.\s?Υ\.?)\s*", "", str(unit).strip())
    name = re.sub(r"\s*\([^)]*\)\s*", " ", name)
    name = re.sub(r"\s*\(.*$|\s*-\s*(?:ΚΥ|Κ\.Υ\.?)\s*$", "", name)
    name = re.sub(r"\s+[ΑΒΓΔΕABCD]\s*['΄’`]?\s*$", "", re.sub(r"\s+", " ", name).strip(" -"))
    if re.search(r"[α-ωάέήίόύώϊϋΐΰ]", name):
        return f"{word} {name}"
    if dimos_code:
        here = comms[comms["dimos_code"].astype(str) == str(dimos_code)]
        for level in ("settlement", "community"):
            for r in here[here["level"] == level].itertuples():
                if fold(r.stem).replace(" ", "") == key:
                    return f"{word} {r.place if level == 'settlement' else r.community}"
        best = max(((_score(base, r.stem), r) for r in here[here["level"] == "community"].itertuples()), key=lambda x: x[0], default=(0.0, None))
        if best[1] is not None and best[0] >= 0.85 and len(base.split()) == len(str(best[1].stem).split()):
            return f"{word} {best[1].community}"
    return f"{word} {accent(name, vocab) if vocab and name else (name or base)}"


def build(out: Path, reference: Path = Path("data/reference"), today: dt.date | None = None) -> Path:
    out = Path(out)
    today = today or dt.date.today()
    index = pd.read_excel(out / "decisions.xlsx", dtype=str).fillna("")
    if "kind" not in index.columns or (index["kind"] == "").all():
        index["kind"] = index["subject"].map(kind_of)
    ref = pd.read_excel(Path(reference) / "regional-surgeries-official.xlsx", sheet_name="surgeries")
    ref = ref[ref["name"].notna()].copy()
    ref["stem"] = ref["name"].map(stem)
    centres = pd.read_excel(Path(reference) / "health-centres-official.xlsx", sheet_name="centres")
    centres["stem"] = centres["name"].map(lambda x: stem(re.sub(r"^Κέντρο Υγείας\s*", "", str(x))))
    comms = communities(Path(reference) / "MON_PLI_DHM_OIKISN_2021.xlsx")
    known = set(comms["unit"]) | {_plainunit(u) for u in ref["regional_unit"].dropna()} | set(PARTS)
    ype_units = {str(y): {_plainunit(u) for u in g["regional_unit"].dropna()} for y, g in ref.groupby(ref["ype"].astype(str).str.split(".").str[0])}
    every, filled_rows, current = [], [], []
    for ype, group in index.groupby("ype"):
        calls = group[group["kind"] == "call"].sort_values("issue_date")
        parsed = {}
        for c in calls.itertuples():
            x = out / "raw" / ype / f"{c.ada}.xlsx"
            if not x.exists():
                continue
            ps = posts_of(x, out / "raw" / ype / f"{c.ada}.txt")
            for p in ps:
                p.update({"ype": ype, "call_ada": c.ada, "call_date": c.issue_date, "call_subject": c.subject})
            parsed[c.ada] = ps
            every.extend(ps)
        if not parsed:
            continue
        last = calls[calls["ada"].isin(parsed)].iloc[-1]
        posts = parsed[last["ada"]]
        keys = {p["code"]: fold(stem(p["unit"])) for p in posts}
        done = {}
        for r in group[(group["kind"] == "result") & (group["issue_date"] >= last["issue_date"])].itertuples():
            x = out / "raw" / ype / f"{r.ada}.xlsx"
            if not x.exists():
                continue
            for code, text in codes_of(x).items():
                words = [w for w in keys.get(code, "").split() if len(w) >= 3]
                if code in keys and (not words or any(w in fold(stem(text)) for w in words)):
                    done.setdefault(code, r.ada)
        for code, ada in sorted(done.items()):
            filled_rows.append({"ype": ype, "code": code, "result_ada": ada, "call_ada": last["ada"]})
        for p in posts:
            if p["ship"] or p["code"] in done:
                continue
            when = p["date"]
            status = "κενή" if (p["vacant"] or not when or when <= today.isoformat()) else "κενούμενη"
            row = {
                "ype": ype, "code": p["code"], "kind": p["kind"], "unit": p["unit"], "centre": p["centre"], "posts": p.get("posts", 1), "status": status,
                "date_in_call": when, "barren": "ναι" if p["barren"] else "", "call_ada": last["ada"], "call_date": last["issue_date"],
                "call": DOC + urllib.parse.quote(last["ada"]), "page": p["page"], "read_from": p["source"], "row": p["row"],
            }
            found = units_in(p["row"], known) or ype_units.get(ype, set())
            if p["kind"] in ("Π.Ι.", "Π.Π.Ι."):
                row.update(match_surgery(p, ref, comms, found))
            elif p["kind"] in ("Κ.Υ.", "Γ.Ν.-Κ.Υ."):
                row.update(match_centre(p, centres))
                if not row.get("matched"):
                    row.update(place_by_name(p, comms, found))
            current.append(row)
    cur = pd.DataFrame(current)
    for col in ("matched", "matched_by", "score", "dimos_code", "municipality", "community", "regional_unit", "ambiguous"):
        if col not in cur.columns:
            cur[col] = ""
    cur = cur.fillna("")
    cur["community"] = [proper(d, c, comms) for d, c in zip(cur["dimos_code"], cur["community"])]
    from egsupf import names

    book = names.load()
    places = [re.sub(r"^Δήμος\s+", "", book.get(str(m), "")).strip() if h == "municipality of ELSTAT" else "" for m, h in zip(cur["municipality"], cur["matched_by"])]
    cur["label"] = [label(k, u, c, h, pl) for k, u, c, h, pl in zip(cur["kind"], cur["unit"], cur["community"], cur["matched_by"], places)]
    vocab = vocabulary(comms, book.values())
    cur["label"] = [nicer(lb, k, u, d, comms, vocab) for lb, k, u, d in zip(cur["label"], cur["kind"], cur["unit"], cur["dimos_code"])]
    surg = cur[cur["kind"].isin(["Π.Ι.", "Π.Π.Ι."]) & (cur["matched"].fillna("") != "")]
    by_unit = surg.groupby(["ype", "label", "municipality", "community", "dimos_code"], dropna=False).apply(lambda g: pd.Series({
        "posts": int(g["posts"].sum()), "vacant_now": int(g.loc[g["status"] == "κενή", "posts"].sum()),
        "becoming_vacant": int(g.loc[g["status"] == "κενούμενη", "posts"].sum()), "call_ada": g["call_ada"].iloc[0], "call_date": g["call_date"].iloc[0],
    }), include_groups=False).reset_index()
    cen = cur[cur["kind"].isin(["Κ.Υ.", "Γ.Ν.-Κ.Υ."]) & (cur["matched"].fillna("") != "")]
    by_centre = cen.groupby(["ype", "matched"]).apply(lambda g: pd.Series({
        "posts": int(g["posts"].sum()), "vacant_now": int(g.loc[g["status"] == "κενή", "posts"].sum()),
        "becoming_vacant": int(g.loc[g["status"] == "κενούμενη", "posts"].sum()), "call_ada": g["call_ada"].iloc[0], "call_date": g["call_date"].iloc[0],
    }), include_groups=False).reset_index()
    unmatched = cur[(cur["kind"] != "Ε.Π.Ι.") & (((cur["matched"].fillna("") == "") & (cur["dimos_code"].fillna("") == "")) | (cur["ambiguous"].fillna("") != ""))]
    path = out / "posts.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        cur.to_excel(xw, sheet_name="current", index=False)
        by_unit.to_excel(xw, sheet_name="surgeries", index=False)
        by_centre.to_excel(xw, sheet_name="health centres", index=False)
        unmatched.to_excel(xw, sheet_name="to check", index=False)
        pd.DataFrame(filled_rows, columns=["ype", "code", "result_ada", "call_ada"]).to_excel(xw, sheet_name="filled", index=False)
        pd.DataFrame(every).to_excel(xw, sheet_name="all calls", index=False)
        pd.DataFrame({"field": ["as_of", "rule"], "value": [today.isoformat(), "posts of the latest call of each Health Region for doctors, less the posts named in later final results or placement decisions; ships left out"]}).to_excel(xw, sheet_name="source", index=False)
    print(f"vacancies: {len(cur)} posts in the latest calls, {len(by_unit)} regional surgeries, {len(by_centre)} health centres, {len(unmatched)} to check")
    return path
