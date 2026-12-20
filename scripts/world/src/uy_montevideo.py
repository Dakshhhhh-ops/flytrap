"""Montevideo Sistema Unico de Reclamos (SUR): bulky waste, rubble, large dumps and waste on the street."""
import csv, io, os, time, urllib.request, zipfile
from datetime import date, timedelta

SOURCE_NAME = "Reclamos registrados en el Sistema Unico de Reclamos de la Intendencia de Montevideo"
SOURCE_URL = "https://ckan.montevideo.gub.uy/dataset/reclamos-registrados-en-el-sistema-unico-de-reclamos-de-la-intendencia-de-montevideo"
LICENCE = "Licencia de Datos Abiertos de Uruguay (DAG / AGESIC)"
LICENCE_URL = "https://www.gub.uy/agencia-gobierno-electronico-sociedad-informacion-conocimiento/sites/agencia-gobierno-electronico-sociedad-informacion-conocimiento/files/documentos/publicaciones/licencia_de_datos_abiertos_0.pdf"
CATEGORY_FILTER = ["Limpieza / Problema de limpieza / Basural de grandes dimensiones",
                   "Limpieza / Problema de limpieza / Residuos en la via publica",
                   "Limpieza / Problema de limpieza / Residuos fuera del contenedor",
                   "Limpieza / Solicitud de retiro ... / Solicitud de retiro de escombros",
                   "Limpieza / Solicitud de retiro ... / Solicitud de retiro de otros residuos de gran tamano (muebles, electrodomesticos)"]
NOTES = ("Citizen complaints. 'Solicitud de retiro' rows are removal requests for rubble/bulky items (some may be residents' own "
         "pickup requests); 'Basural de grandes dimensiones' is the strictest dumping category. Garden-waste (podas) requests excluded. "
         "closed = FECHA_DESDE_EN_ESTADO when the current state is Finalizado/Cerrado/Anulado-like terminal; it is the date the claim "
         "entered its current state. Coordinates as published (WGS84). No address field is published.")

URL = "https://ckan-data.montevideo.gub.uy/dataset/c34e11ea-c547-46d5-80c6-d0bf283c002f/resource/ccb644b1-79b0-4caa-a353-6cfa816f3f70/download/reclamos.zip"
KEEP = {"Basural de grandes dimensiones", "Residuos en la vía pública", "Residuos fuera del contenedor",
        "Solicitud de retiro de escombros",
        "Solicitud de retiro de otros residuos de gran tamaño (muebles, electrodomésticos)"}
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "uy_montevideo.csv")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]
MAX_ROWS = 200_000
CLOSED_STATES = ("finaliz", "cerrad", "anulad", "resuelt", "desestim")

def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    cutoff = (date.today() - timedelta(days=730)).isoformat()
    tmp = OUT + ".zip.part"
    for attempt in range(4):  # the server sometimes closes the connection early; retry until the zip is complete
        req = urllib.request.Request(URL, headers={"User-Agent": "python-urllib"})
        with urllib.request.urlopen(req, timeout=600) as r, open(tmp, "wb") as f:
            want = int(r.headers.get("Content-Length") or 0)
            while chunk := r.read(1 << 20):
                f.write(chunk)
        if zipfile.is_zipfile(tmp) and (not want or os.path.getsize(tmp) == want):
            break
        time.sleep(5 * (attempt + 1))
    else:
        raise SystemExit("download incomplete after retries")
    rows, seen = [], set()
    with zipfile.ZipFile(tmp) as z:
        name = [n for n in z.namelist() if n.lower().endswith(".csv")][0]
        for rec in csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig", errors="replace")):
            tipo = rec["DESC_TIPOPROBLEMA"].strip()
            if rec["DESC_AREA"].strip() != "Limpieza" or tipo not in KEEP:
                continue
            opened = rec["FECHA_INGRESO_RECLAMO"].strip().replace(" 00:00:00", "")
            sid = rec["NUMERO_RECLAMO"].strip()
            if opened < cutoff or sid in seen:
                continue
            seen.add(sid)
            st = rec["DESC_ESTADO"].strip()
            closed = rec["FECHA_DESDE_EN_ESTADO"].strip().replace(" 00:00:00", "") if st.lower().startswith(CLOSED_STATES) else ""
            lat, lon = rec["LATITUD"].strip(), rec["LONGITUD"].strip()
            try:
                ok = -35.1 < float(lat) < -34.6 and -56.6 < float(lon) < -55.9
            except ValueError:
                ok = False
            rows.append(dict(country="UY", city="Montevideo", source_id=sid, opened=opened, closed=closed,
                             lat=lat if ok else "", lon=lon if ok else "", address="",
                             category=f"{rec['DESC_GRUPO'].strip()} / {tipo}", status=st))
    os.remove(tmp)
    rows.sort(key=lambda r: r["opened"], reverse=True)
    rows = rows[:MAX_ROWS]
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    print(len(rows), "rows ->", OUT)

if __name__ == "__main__":
    main()
