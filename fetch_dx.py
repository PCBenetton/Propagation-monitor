import json
import os
import re
import socket
import time
import urllib.request
from datetime import datetime, timezone

CALLSIGN = "PP2PB"
RBN_HOST = "telnet.reversebeacon.net"
RBN_PORT = 7000       # 7000 = CW/RTTY/PSK | mude para 7001 se quiser FT8/FT4
LISTEN_SECONDS = 45   # Tempo escutando a RBN a cada execução
WINDOW_SECONDS = 3600 # Janela de 60 minutos
OUT_FILE = "dados.json"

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

SPOT_RE = re.compile(r"^DX de\s+([A-Z0-9/\-#]+):\s+([0-9.]+)\s+([A-Z0-9/]+)\s+([A-Z0-9\-]+)")

def call_to_continent(call):
    call = call.upper().strip()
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

def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "DX-Monitor-PP2PB"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))

def get_solar():
    solar = {"sfi": None, "k": None, "a": None, "ssn": None}
    try:
        k_data = fetch_json("https://services.swpc.noaa.gov/json/planetary_k_index_1m.json")
        if k_data:
            solar["k"] = round(float(k_data[-1].get("kp_index", 0)), 1)
    except Exception:
        pass
    try:
        f_data = fetch_json("https://services.swpc.noaa.gov/json/f107_cm_flux.json")
        if f_data:
            solar["sfi"] = round(float(f_data[-1].get("flux", 0)))
    except Exception:
        pass
    try:
        ssn_data = fetch_json("https://services.swpc.noaa.gov/json/solar-cycle/observed-solar-cycle-indices.json")
        if ssn_data:
            solar["ssn"] = round(float(ssn_data[-1].get("ssn", 0)))
    except Exception:
        pass
    return solar

def collect_rbn_spots():
    new_spots = []
    now = time.time()
    try:
        s = socket.create_connection((RBN_HOST, RBN_PORT), timeout=15)
        s.settimeout(5)
        time.sleep(1)
        s.sendall((CALLSIGN + "\r\n").encode("ascii"))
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
                    m = SPOT_RE.match(line.strip())
                    if not m:
                        continue
                    spotter, freq, dx_call, mode = m.groups()
                    spotter = spotter.replace("-#", "").replace("-", "")
                    band = freq_to_band(freq)
                    if not band:
                        continue
                    c_s = call_to_continent(spotter)
                    c_d = call_to_continent(dx_call)
                    if c_s == "SA" or c_d == "SA":
                        other = c_d if c_s == "SA" else c_s
                        if other:
                            new_spots.append({"ts": int(now), "band": band, "cont": other})
            except socket.timeout:
                continue
        s.close()
    except Exception as e:
        print(f"Aviso RBN: {e}")
    return new_spots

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
    spots = [sp for sp in existing_spots if sp.get("ts", 0) >= cutoff]
    spots.extend(collect_rbn_spots())

    matrix = {}
    for sp in spots:
        key = f"{sp['band']}_{sp['cont']}"
        matrix[key] = matrix.get(key, 0) + 1

    solar = get_solar()
    for k, v in old_solar.items():
        if solar.get(k) is None and v is not None:
            solar[k] = v

    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "solar": solar,
        "total_spots": len(spots),
        "matrix": matrix,
        "spots": spots[-3000:],
    }

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    print(f"OK: {len(spots)} spots | SFI={solar.get('sfi')} K={solar.get('k')}")

if __name__ == "__main__":
    main()
