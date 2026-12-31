import json
import os
import re
import socket
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

CALLSIGN = "PP2PB"
LISTEN_SECONDS = 45    # Tempo coletando spots nos clusters a cada execução
WINDOW_SECONDS = 3600  # Janela de 60 minutos
OUT_FILE = "dados.json"

CONTINENTS = ("SA", "EU", "NA", "AS", "AF", "OC")
MODES = ("ALL", "CW", "FT", "SSB")

SOURCES = [
    ("rbn_cw", "telnet.reversebeacon.net", 7000, "CW"),
    ("rbn_ft", "telnet.reversebeacon.net", 7001, "FT"),
    ("dxc_ve7cc", "dxc.ve7cc.net", 23, "AUTO"),
    ("dxc_nc7j", "dxc.nc7j.com", 7373, "AUTO"),
    ("dxc_ai9t", "dxc.ai9t.com", 7300, "AUTO"),
    ("dxc_iz7auh", "dx.iz7auh.net", 8000, "AUTO"),
]

SA_PREFIXES = ("PY", "PP", "PQ", "PR", "PS", "PT", "PU", "PV", "PW", "PX",
               "LU", "LW", "L2", "L3", "L4", "L5", "L6", "L7", "L8", "L9",
               "CE", "CA", "CB", "CC", "CD", "CX", "CV", "CW", "ZP", "CP",
               "OA", "OC", "HC", "HD", "HK", "HJ", "YV", "YW", "YX", "YY",
               "PZ", "FY", "8R", "VP8")

EU_PREFIXES = ("G", "M", "2E", "F", "DL", "DA", "DB", "DC", "DD", "DE", "DF", "DG", "DH", "DI", "DJ", "DK", "DM", "DO",
               "I", "IK", "IZ", "IW", "EA", "EB", "EC", "ED", "EE", "EF", "EG", "EH",
               "CT", "ON", "PA", "PB", "PC", "PD", "PE", "PF", "PG", "PH", "PI",
               "OE", "HB", "OK", "OL", "OM", "SP", "SQ", "HF", "SN", "SO", "SR",
               "HA", "HG", "YO", "LZ", "SV", "YU", "S5", "9A", "OH", "SM", "SA", "LA", "OZ", "EI", "GM", "GW", "GI",
               "RA", "RD", "RK", "RL", "RM", "RN", "RO", "RQ", "RR", "RS", "RT", "RU", "RV", "RW", "RX", "RY", "RZ", "UA", "UB", "UC", "UD", "UE", "UF", "UG", "UH", "UI", "UR", "US", "UT", "UU", "UV", "UW", "UX", "UY", "UZ", "LY", "YL", "ES")

NA_PREFIXES = ("W", "K", "N", "AA", "AB", "AC", "AD", "AE", "AF", "AG", "AI", "AJ", "AK", "AL",
               "VE", "VA", "VY", "VO", "XE", "XA", "XB", "XC", "XF", "HP", "TI", "TG", "YS", "YN", "HR", "CO", "CM", "CL", "KP4", "HI", "6Y", "8P")

AS_PREFIXES = ("JA", "JE", "JF", "JG", "JH", "JI", "JJ", "JK", "JL", "JM", "JN", "JO", "JP", "JQ", "JR", "JS", "7J", "7K", "7L", "7M", "7N", "8J", "8K", "8L", "8M", "8N",
               "HL", "DS", "D7", "D8", "D9", "6K", "6L", "6M", "6N", "BA", "BD", "BG", "BH", "BI", "BJ", "BK", "BL", "BM", "BN", "BO", "BP", "BQ", "BR", "BS", "BT", "BU", "BV", "BW", "BX", "BY", "BZ",
               "HS", "E2", "VU", "AT", "VT", "4X", "4Z", "OD", "TA", "YM", "HZ", "7Z", "A4", "A6", "A7", "A9", "AP", "UN", "UP", "JT", "3W", "XV", "9V", "9M", "DU", "YB", "YC", "YD", "R0", "R8", "R9", "UA0", "UA8", "UA9")

AF_PREFIXES = ("ZS", "ZR", "ZT", "ZU", "CN", "7X", "3V", "TS", "SU", "5N", "6W", "9G", "EL", "D2", "9J", "Z2", "A2", "7P", "3DA", "V5", "C9", "5H", "5Z", "ET", "ST", "CT3", "EA8", "D4", "5R", "3B8", "S7", "FR")

OC_PREFIXES = ("VK", "ZL", "ZM", "P2", "3D2", "FK", "FO", "KH", "NH", "WH", "AH", "YJ", "H4", "5W", "A3", "E5", "E6", "V6", "V7", "V8")

SPOT_RE = re.compile(r"DX de\s+([A-Z0-9/\-#]+):\s+([0-9.]+)\s+([A-Z0-9/]+)\s+(.*)")
VALID_BANDS = {"160", "80", "40", "30", "20", "17", "15", "12", "10", "6"}

def call_to_continent(call):
    if not call:
        return None
    call = str(call).upper().strip()
    parts = call.split("/")
    base = max(parts, key=len) if len(parts) > 1 and len(parts[0]) <= 3 else parts[0]
    for cont, prefixes in (("SA", SA_PREFIXES), ("AF", AF_PREFIXES), ("OC", OC_PREFIXES),
                           ("EU", EU_PREFIXES), ("NA", NA_PREFIXES), ("AS", AS_PREFIXES)):
        for p in sorted(prefixes, key=len, reverse=True):
            if base.startswith(p):
                return cont
    return None

def freq_to_band(freq_khz):
    f = float(freq_khz)
    if 1800 <= f <= 2000: return "160"
    if 3500 <= f <= 4000: return "80"
    if 7000 <= f <= 7300: return "40"
    if 10100 <= f <= 10150: return "30"
    if 14000 <= f <= 14350: return "20"
    if 18068 <= f <= 18168: return "17"
    if 21000 <= f <= 21450: return "15"
    if 24890 <= f <= 24990: return "12"
    if 28000 <= f <= 29700: return "10"
    if 50000 <= f <= 54000: return "6"
    return None

def normalize_band(raw_band):
    b = str(raw_band or "").lower().replace("m", "").strip()
    return b if b in VALID_BANDS else None

def classify_mode(freq_khz, rest_text, default_mode):
    t = str(rest_text or "").upper()
    if any(k in t for k in ("FT8", "FT4", "JS8", "WSPR", "RTTY", "PSK")):
        return "FT"
    if any(k in t for k in ("SSB", "USB", "LSB", "PH", "59", "5/9", "57", "58", "CQ DX")):
        return "SSB"
    if "CW" in t or "WPM" in t or "DB" in t:
        return "CW"
    if default_mode in ("CW", "FT"):
        return default_mode
    f = float(freq_khz)
    if (1840 <= f <= 1844) or (3573 <= f <= 3578) or (7074 <= f <= 7079) or (10136 <= f <= 10142) or (14074 <= f <= 14084) or (18100 <= f <= 18108) or (21074 <= f <= 21144) or (24915 <= f <= 24922) or (28074 <= f <= 28184) or (50313 <= f <= 50325):
        return "FT"
    if (1845 <= f <= 2000) or (3600 <= f <= 4000) or (7050 <= f <= 7300) or (14105 <= f <= 14350) or (18110 <= f <= 18168) or (21150 <= f <= 21450) or (24930 <= f <= 24990) or (28300 <= f <= 29700) or (50100 <= f <= 50300):
        return "SSB"
    return "CW"

def fetch_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "DX-Monitor-PP2PB"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def get_solar():
    solar = {"sfi": None, "k": None, "a": None, "ssn": None, "src": "HamQSL"}
    # 1. Fonte principal: HamQSL (N0NBH solarxml.php)
    try:
        req = urllib.request.Request(
            "https://www.hamqsl.com/solarxml.php",
            headers={"User-Agent": "DX-Monitor-PP2PB"},
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            xml_bytes = r.read()
        root = ET.fromstring(xml_bytes)
        sd = root.find("solardata")
        if sd is not None:
            def read_num(tag, as_int=True):
                el = sd.find(tag)
                if el is None or not el.text:
                    return None
                val = el.text.strip()
                try:
                    num = float(val)
                    return int(round(num)) if as_int else round(num, 1)
                except ValueError:
                    return None

            solar["sfi"] = read_num("solarflux", as_int=True)
            solar["a"] = read_num("aindex", as_int=True)
            solar["k"] = read_num("kindex", as_int=False)
            solar["ssn"] = read_num("sunspots", as_int=True)
    except Exception as e:
        print(f"Aviso HamQSL: {e}")

    # 2. Fallback NOAA (preenche apenas o que faltar)
    used_noaa = False
    if solar["k"] is None:
        try:
            k_data = fetch_json("https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json")
            if k_data and len(k_data) > 1:
                solar["k"] = round(float(k_data[-1][1]), 1)
                used_noaa = True
        except Exception:
            pass
    if solar["sfi"] is None:
        try:
            f_data = fetch_json("https://services.swpc.noaa.gov/json/f107_cm_flux.json")
            if f_data:
                flux = float(f_data[-1].get("flux", 0))
                if flux > 0:
                    solar["sfi"] = round(flux)
                    used_noaa = True
        except Exception:
            pass
    if solar["ssn"] is None:
        try:
            ssn_data = fetch_json("https://services.swpc.noaa.gov/json/solar-cycle/observed-solar-cycle-indices.json")
            if ssn_data:
                solar["ssn"] = round(float(ssn_data[-1].get("ssn", 0)))
                used_noaa = True
        except Exception:
            pass
    if solar["a"] is None:
        try:
            req = urllib.request.Request(
                "https://services.swpc.noaa.gov/text/daily-geomagnetic-indices.txt",
                headers={"User-Agent": "DX-Monitor-PP2PB"},
            )
            with urllib.request.urlopen(req, timeout=15) as r:
                lines = [ln.strip() for ln in r.read().decode("utf-8", errors="ignore").splitlines() if ln.strip()]
            for ln in reversed(lines):
                parts = ln.split()
                if len(parts) >= 4 and parts[0].isdigit() and len(parts[0]) == 4:
                    a_val = parts[3]
                    if a_val.isdigit():
                        solar["a"] = int(a_val)
                        used_noaa = True
                        break
        except Exception:
            pass

    if used_noaa and all(solar[k] is None for k in ("sfi", "k", "a", "ssn")):
        solar["src"] = "NOAA"
    elif used_noaa:
        solar["src"] = "HamQSL+NOAA"
    return solar

def fetch_pskreporter_spots():
    collected = []
    now = int(time.time())
    urls = [
        "https://api.spots.radio/v1/spots?limit=500",
        "https://spots.radio/api/v1/spots?limit=500",
    ]
    raw = None
    for url in urls:
        try:
            raw = fetch_json(url, timeout=12)
            if raw:
                break
        except Exception:
            continue
    if not raw:
        return collected

    items = raw if isinstance(raw, list) else (raw.get("spots") or raw.get("data") or raw.get("items") or [])
    for it in items:
        if not isinstance(it, dict):
            continue
        sc = it.get("sc") or it.get("sender") or it.get("tx") or it.get("call")
        rc = it.get("rc") or it.get("receiver") or it.get("rx") or it.get("spotter")
        if not sc or not rc:
            continue
        c1 = call_to_continent(sc)
        c2 = call_to_continent(rc)
        if not c1 or not c2:
            continue

        band = normalize_band(it.get("b") or it.get("band"))
        if not band and it.get("f"):
            try:
                freq_val = float(it["f"])
                if freq_val > 1000000:
                    freq_val /= 1000.0
                band = freq_to_band(freq_val)
            except Exception:
                pass
        if not band:
            continue

        md = str(it.get("md") or it.get("mode") or "FT8").upper()
        if "CW" in md:
            mode = "CW"
        elif "SSB" in md or "USB" in md or "LSB" in md:
            mode = "SSB"
        else:
            mode = "FT"

        ts = int(it.get("t") or it.get("ts") or now)
        uid = f"{sc}_{rc}_{band}_{mode}"
        collected.append({"ts": ts, "band": band, "c1": c1, "c2": c2, "mode": mode, "uid": uid})
    return collected

def worker(name, host, port, default_mode, out_list, lock):
    now = int(time.time())
    try:
        s = socket.create_connection((host, port), timeout=15)
        s.settimeout(4)
        time.sleep(1)
        s.sendall((CALLSIGN + "\r\n").encode("ascii"))
        if default_mode == "AUTO":
            time.sleep(1)
            s.sendall(b"set/dx\r\n")
            time.sleep(0.5)
            s.sendall(b"sh/dx 50\r\n")
        buf = ""
        end = time.time() + LISTEN_SECONDS
        while time.time() < end:
            try:
                data = s.recv(4096)
                if not data:
                    break
                buf += data.decode("ascii", errors="ignore")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    m = SPOT_RE.search(line.strip())
                    if not m:
                        continue
                    spotter, freq, dx_call, rest = m.groups()
                    spotter = spotter.replace("-#", "").replace("-", "")
                    band = freq_to_band(freq)
                    if not band:
                        continue
                    c1 = call_to_continent(spotter)
                    c2 = call_to_continent(dx_call)
                    if c1 and c2:
                        mode = classify_mode(freq, rest, default_mode)
                        uid = f"{spotter}_{dx_call}_{int(float(freq))}_{mode}"
                        with lock:
                            out_list.append({"ts": now, "band": band, "c1": c1, "c2": c2, "mode": mode, "uid": uid})
            except socket.timeout:
                continue
        s.close()
    except Exception as e:
        print(f"Aviso {name}: {e}")

def main():
    existing_spots = []
    old_solar = {}
    if os.path.exists(OUT_FILE):
        try:
            with open(OUT_FILE, "r", encoding="utf-8") as f:
                old = json.load(f)
                existing_spots = old.get("spots", [])
                old_solar = old.get("solar", {})
        except Exception:
            pass

    cutoff = int(time.time()) - WINDOW_SECONDS
    spots = [
        sp for sp in existing_spots
        if sp.get("ts", 0) >= cutoff and sp.get("mode") and sp.get("c1") and sp.get("c2")
    ]

    new_spots = []
    lock = threading.Lock()
    threads = [threading.Thread(target=worker, args=(n, h, p, dm, new_spots, lock)) for n, h, p, dm in SOURCES]
    for t in threads:
        t.start()

    pskr_spots = fetch_pskreporter_spots()
    for t in threads:
        t.join()

    seen = {sp.get("uid") for sp in spots if sp.get("uid")}
    for sp in new_spots + pskr_spots:
        uid = sp.get("uid")
        if uid and uid in seen:
            continue
        if uid:
            seen.add(uid)
        spots.append(sp)

    spots = spots[-15000:]

    matrices_by_ref = {ref: {m: {} for m in MODES} for ref in CONTINENTS}
    counts_by_ref = {ref: {m: 0 for m in MODES} for ref in CONTINENTS}

    for sp in spots:
        c1, c2, band, mode = sp["c1"], sp["c2"], sp["band"], sp["mode"]
        if mode not in ("CW", "FT", "SSB"):
            continue
        if c1 == c2:
            if c1 in matrices_by_ref:
                k = f"{band}_{c1}"
                for m in ("ALL", mode):
                    matrices_by_ref[c1][m][k] = matrices_by_ref[c1][m].get(k, 0) + 1
                    counts_by_ref[c1][m] += 1
        else:
            if c1 in matrices_by_ref and c2 in matrices_by_ref:
                k1 = f"{band}_{c2}"
                k2 = f"{band}_{c1}"
                for m in ("ALL", mode):
                    matrices_by_ref[c1][m][k1] = matrices_by_ref[c1][m].get(k1, 0) + 1
                    counts_by_ref[c1][m] += 1
                    matrices_by_ref[c2][m][k2] = matrices_by_ref[c2][m].get(k2, 0) + 1
                    counts_by_ref[c2][m] += 1

    solar = get_solar()
    for k in ("sfi", "k", "a", "ssn"):
        if solar.get(k) is None and old_solar.get(k) is not None:
            solar[k] = old_solar[k]

    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "solar": solar,
        "default_ref": "SA",
        "total_spots": counts_by_ref["SA"]["ALL"],
        "counts_by_mode": counts_by_ref["SA"],
        "counts_by_ref": counts_by_ref,
        "matrices_by_ref": matrices_by_ref,
        "matrix": matrices_by_ref["SA"]["ALL"],
        "matrices": matrices_by_ref["SA"],
        "spots": spots,
    }

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    print(f"OK: SA={counts_by_ref['SA']['ALL']} (CW={counts_by_ref['SA']['CW']} FT={counts_by_ref['SA']['FT']} SSB={counts_by_ref['SA']['SSB']}) | Solar={solar.get('src')} SFI={solar.get('sfi')} K={solar.get('k')} A={solar.get('a')} SSN={solar.get('ssn')}")

if __name__ == "__main__":
    main()
