"""Madrid 'Avisa' citizen notices: furniture abandoned on the public road -> raw/es_madrid.csv"""
SOURCE_NAME = "Ayuntamiento de Madrid - Avisos ciudadanos (Madrid Avisa), received + resolved files 2025-2026"
SOURCE_URL = "https://datos.madrid.es/portal/site/egob/menuitem.c05c1f754a33a9fbe4b2e4b284f1a5a0/?vgnextoid=a9d9b0d3c8f8e510VgnVCM1000001d4a900aRCRD"
LICENCE = "CC BY 4.0"
LICENCE_URL = "https://datos.madrid.es/dataset/212411-0-madrid-avisa (license field: https://creativecommons.org/licenses/by/4.0/legalcode.es)"
CATEGORY_FILTER = "CATEGORIA_NIVEL2 = 'Muebles abandonados en via publica' (excludes 'Muebles particulares' = booked private furniture pick-ups)"
NOTES = "Files carry no record id: source_id = sha1 of received date+time+category+coordinates+street (deterministic). Closed date joined from the 'resolved' file on that same key. COORDENADA_REAL_X/Y (ETRS89 UTM 30N) converted to WGS84 in code; address = street type + name + number."
import csv, hashlib, io, json, math, os, time, urllib.request
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "es_madrid.csv")
API = "https://datos.madrid.es/api/3/action/package_show?id=212411-0-madrid-avisa"
CAT = "Muebles abandonados en vía pública"
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]
UA = {"User-Agent": "python-urllib"}

def utm30_to_wgs84(e, n):
    a, f = 6378137.0, 1 / 298.257222101; k0 = 0.9996; e2 = f * (2 - f); ep2 = e2 / (1 - e2)
    x, y = e - 500000.0, n
    m = y / k0; mu = m / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p = mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu) \
        + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu)
    c1 = ep2 * math.cos(p) ** 2; t1 = math.tan(p) ** 2; n1 = a / math.sqrt(1 - e2 * math.sin(p) ** 2)
    r1 = a * (1 - e2) / (1 - e2 * math.sin(p) ** 2) ** 1.5; d = x / (n1 * k0)
    lat = p - (n1 * math.tan(p) / r1) * (d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
                                          + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2) * d ** 6 / 720)
    lon = (d - (1 + 2 * t1 + c1) * d ** 3 / 6 + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2) * d ** 5 / 120) / math.cos(p)
    return round(math.degrees(lat), 6), round(-3 + math.degrees(lon), 6)

assert abs(utm30_to_wgs84(440291, 4474254)[0] - 40.4168) < 0.002  # Puerta del Sol check

def rows(url):
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=900).read()
    time.sleep(1)
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")

def key(r):
    return "|".join(r[k] for k in ("FECHA_DE_RECEPCION", "HORA_DE_RECEPCION", "CATEGORIA_NIVEL2", "COORDENADA_REAL_X", "COORDENADA_REAL_Y", "NOMBRE_DE_VIAL", "NUMERO"))

def dmy(d, t):
    dd, mm, yy = d.split("/"); return "%s-%s-%sT%s" % (yy, mm, dd, t)

def main():
    res = json.load(urllib.request.urlopen(urllib.request.Request(API, headers=UA), timeout=120))["result"]["resources"]
    received, resolved = [], []
    for r in res:  # classify current-format CSVs by header + first year
        if r["format"] != "CSV": continue
        head = urllib.request.urlopen(urllib.request.Request(r["url"], headers=dict(UA, Range="bytes=0-1500")), timeout=60).read().decode("utf-8", "replace").splitlines()
        time.sleep(1)
        if "CATEGORIA_NIVEL2" not in head[0] or len(head) < 2: continue
        year = [p for p in head[1].replace('"', '').split(";") if p.count("/") == 2][0][-4:]
        if year in ("2025", "2026"):
            (resolved if "FECHA_RESOLUCION" in head[0] else received).append(r["url"])
    closed = {}
    for u in resolved:
        for r in rows(u):
            if r["CATEGORIA_NIVEL2"] == CAT and r.get("FECHA_RESOLUCION"):
                closed[key(r)] = dmy(r["FECHA_RESOLUCION"], r["HORA_RESOLUCION"])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    seen = set()
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS)
        for u in received:
            for r in rows(u):
                if r["CATEGORIA_NIVEL2"] != CAT or len(seen) >= 200000: continue
                k = key(r); sid = hashlib.sha1(k.encode()).hexdigest()[:16]
                if sid in seen: continue
                seen.add(sid)
                lat = lon = ""
                try:
                    x, y = float(r["COORDENADA_REAL_X"]), float(r["COORDENADA_REAL_Y"])
                    if 400000 < x < 480000 and 4440000 < y < 4520000: lat, lon = utm30_to_wgs84(x, y)
                except ValueError: pass
                addr = " ".join(p for p in (r["TIPO_VIAL"], r["NOMBRE_DE_VIAL"], r["NUMERO"]) if p and p != "0").strip()
                w.writerow(["ES", "Madrid", sid, dmy(r["FECHA_DE_RECEPCION"], r["HORA_DE_RECEPCION"]), closed.get(k, ""),
                            lat, lon, addr, CAT, "resolved" if k in closed else ""])
    print("rows", len(seen), "received files", len(received), "resolved files", len(resolved))

if __name__ == "__main__":
    main()
