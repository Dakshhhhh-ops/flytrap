"""Buenos Aires SUACI / BA Colaborativa (147) requests for dumped rubble, bulky items and waste left outside bins."""
import csv, io, math, os, urllib.request
from datetime import date, timedelta

SOURCE_NAME = "Sistema Unico de Atencion Ciudadana / BA Colaborativa (GCBA)"
SOURCE_URL = "https://data.buenosaires.gob.ar/dataset/sistema-unico-atencion-ciudadana"
LICENCE = "CC-BY-2.5-AR"
LICENCE_URL = "https://data.buenosaires.gob.ar/dataset/sistema-unico-atencion-ciudadana"
CATEGORY_FILTER = ["HIGIENE / Retiro de escombros/restos de obra",
                   "HIGIENE / Retiro de muebles y electrodomesticos en desuso",
                   "HIGIENE / Recoleccion de residuos fuera del contenedor",
                   "HIGIENE / Remocion de volquete abandonado o mal dispuesto",
                   "HIGIENE / Residuos acumulados o diseminados fuera de Punto Verde",
                   "(+ the '(Sin MiBA)' variants of each)"]
NOTES = ("Citizen requests, not inspector findings. 'Retiro de escombros' and 'Retiro de muebles' are requests to remove "
         "rubble/bulky items from the street; part of them may be residents asking for pickup of their own items. "
         "No closing date is published. Coordinates are Gauss-Kruger Buenos Aires (x,y) converted here to WGS84; "
         "rows without house number have intersection-snapped coordinates. Location is the reported address/point.")

YEARS = [2025, 2026]
URL = "https://cdn.buenosaires.gob.ar/datosabiertos/datasets/atencion-ciudadana/sistema-unico-atencion-ciudadana/sistema-unico-de-atencion-ciudadana-{}.csv"
KEEP = ("retiro de escombros/restos de obra", "retiro de muebles y electrodomésticos en desuso",
        "recolección de residuos fuera del contenedor", "remoción de volquete abandonado o mal dispuesto",
        "residuos acumulados o diseminados fuera de punto verde")
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "ar_buenosaires.csv")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]
MAX_ROWS = 200_000

# GKBA: +proj=tmerc +lat_0=-34.6297166 +lon_0=-58.4627 +k=1 +x_0=100000 +y_0=100000 +ellps=intl
A, F = 6378388.0, 1 / 297.0
E2 = F * (2 - F)
LAT0, LON0, X0, Y0 = math.radians(-34.6297166), math.radians(-58.4627), 100000.0, 100000.0

def _m(phi):
    e4, e6 = E2 * E2, E2 ** 3
    return A * ((1 - E2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi - (3 * E2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * math.sin(2 * phi)
                + (15 * e4 / 256 + 45 * e6 / 1024) * math.sin(4 * phi) - (35 * e6 / 3072) * math.sin(6 * phi))

def gkba_to_ll(x, y):
    """Inverse transverse Mercator (Snyder 8-18..)."""
    e1 = (1 - math.sqrt(1 - E2)) / (1 + math.sqrt(1 - E2))
    m = _m(LAT0) + (y - Y0)
    mu = m / (A * (1 - E2 / 4 - 3 * E2 ** 2 / 64 - 5 * E2 ** 3 / 256))
    p1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    ep2 = E2 / (1 - E2)
    c1, t1 = ep2 * math.cos(p1) ** 2, math.tan(p1) ** 2
    n1 = A / math.sqrt(1 - E2 * math.sin(p1) ** 2)
    r1 = A * (1 - E2) / (1 - E2 * math.sin(p1) ** 2) ** 1.5
    d = (x - X0) / n1
    lat = p1 - (n1 * math.tan(p1) / r1) * (d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
                                          + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2) * d ** 6 / 720)
    lon = LON0 + (d - (1 + 2 * t1 + c1) * d ** 3 / 6 + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2) * d ** 5 / 120) / math.cos(p1)
    # constant datum shift to WGS84, fitted on 809 rows of the 2023 file that publish both systems (sd < 1e-6 deg)
    return math.degrees(lat) + 0.00044765, math.degrees(lon) - 0.00060004

# self-check against a 2023 row that publishes both GKBA and WGS84 (99122.963, 107784.145) -> (-34.559101, -58.472856)
_la, _lo = gkba_to_ll(99122.9632211, 107784.144745)
assert abs(_la + 34.55910052896833) < 1e-5 and abs(_lo + 58.47285596689095) < 1e-5, (_la, _lo)

def num(s):
    try:
        return float(s.replace(",", "."))
    except (ValueError, AttributeError):
        return None

def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    cutoff = (date.today() - timedelta(days=730)).isoformat()
    rows, seen = [], set()
    for y in YEARS:
        req = urllib.request.Request(URL.format(y), headers={"User-Agent": "python-urllib"})
        with urllib.request.urlopen(req, timeout=300) as r:
            for rec in csv.DictReader(io.TextIOWrapper(r, encoding="utf-8", errors="replace")):
                prest = (rec.get("prestacion") or "").strip()
                base = prest.replace(" (Sin MiBA)", "").lower()
                if rec.get("categoria", "").strip().upper() != "HIGIENE" or base not in KEEP:
                    continue
                sid = rec["nro_solicitud"].strip()
                d = rec["fecha_ingreso"].strip()
                if sid in seen or d < cutoff:
                    continue
                seen.add(sid)
                x, yy = num(rec.get("x") or rec.get("long")), num(rec.get("y") or rec.get("lat"))
                lat = lon = ""
                if x and yy and 80000 < x < 120000 and 80000 < yy < 120000:
                    la, lo = gkba_to_ll(x, yy)
                    lat, lon = f"{la:.6f}", f"{lo:.6f}"
                alt = (rec.get("altura") or "").replace(".0", "").strip()
                calle = (rec.get("calle") or "").strip()
                addr = f"{calle} {alt}".strip() if calle else ""
                if calle and not alt and rec.get("esquina_proxima"):
                    addr = f"{calle} y {rec['esquina_proxima'].strip()}"
                if addr:
                    addr += f", {(rec.get('barrio') or '').strip().title()}, Buenos Aires"
                t = (rec.get("hora_ingreso") or "").strip()
                rows.append(dict(country="AR", city="Buenos Aires", source_id=sid, opened=d, closed="", lat=lat, lon=lon,
                                 address=addr, category=prest, status=(rec.get("estado_general") or "").strip()))
    rows.sort(key=lambda r: r["opened"], reverse=True)
    rows = rows[:MAX_ROWS]
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    print(len(rows), "rows ->", OUT)

if __name__ == "__main__":
    main()
