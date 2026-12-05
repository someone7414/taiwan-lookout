#!/usr/bin/env python3
"""Collector for Lookout. Runs every ~10 min in GitHub Actions.

Writes into the data directory (the orphan `data` branch):
  live.json      latest aircraft + ships snapshot
  history.json   rolling 24h of snapshots for replay
  fids/DATE.json operating flights per Taiwan-local date (from MOTC TDX FIDS)
  ref.json       airline / airport names (refreshed weekly)
  state.json     bookkeeping
Every source is optional: if one fails, the previous data is kept.
"""
import json, os, sys, time, math, asyncio, datetime as dt, urllib.request, gzip

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
UA = "Mozilla/5.0 (compatible; lookout-collector; +https://github.com/someone7414/taiwan-lookout)"
TDX = "https://tdx.transportdata.tw/api/basic"
TW = dt.timezone(dt.timedelta(hours=8))
CENTER = (23.6, 120.9)
BBOX = (20.4, 116.4, 27.0, 124.6)  # lat_min, lon_min, lat_max, lon_max
HIST_HOURS = 24
FIDS_EVERY = 25 * 60
FIDS_KEEP_DAYS = 70


def get_json(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return json.loads(raw)


def load(name, default):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(name, obj):
    path = os.path.join(DATA, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def inside(lat, lon):
    return BBOX[0] <= lat <= BBOX[2] and BBOX[1] <= lon <= BBOX[3]


# ---------------------------------------------------------------- aircraft
def planes_adsblol():
    out = {}
    j = get_json(f"https://api.adsb.lol/v2/point/{CENTER[0]}/{CENTER[1]}/250")
    for a in j.get("ac", []):
        lat, lon = a.get("lat"), a.get("lon")
        if lat is None or lon is None or not inside(lat, lon):
            continue
        if a.get("seen_pos", 0) > 120:
            continue
        alt = a.get("alt_baro")
        alt = -1 if alt == "ground" else (int(alt) if isinstance(alt, (int, float)) else None)
        out[a["hex"].lower().strip("~")] = [
            a["hex"].lower().strip("~"), (a.get("flight") or "").strip(), round(lat, 4), round(lon, 4),
            alt, round(a["gs"]) if a.get("gs") is not None else None,
            round(a["track"]) if a.get("track") is not None else (round(a["true_heading"]) if a.get("true_heading") is not None else None),
            a.get("t") or "", a.get("r") or "", a.get("baro_rate") if isinstance(a.get("baro_rate"), (int, float)) else None,
        ]
    return out


def planes_opensky():
    out = {}
    la0, lo0, la1, lo1 = BBOX
    j = get_json(f"https://opensky-network.org/api/states/all?lamin={la0}&lomin={lo0}&lamax={la1}&lomax={lo1}")
    now = j.get("time") or time.time()
    for s in j.get("states") or []:
        hx, cs, lat, lon = s[0], (s[1] or "").strip(), s[6], s[5]
        if lat is None or lon is None or (s[3] and now - s[3] > 120):
            continue
        alt = -1 if s[8] else (round(s[7] * 3.28084) if s[7] is not None else None)
        vr = round(s[11] * 196.85) if s[11] is not None else None
        out[hx.lower()] = [hx.lower(), cs, round(lat, 4), round(lon, 4), alt,
                           round(s[9] * 1.94384) if s[9] is not None else None,
                           round(s[10]) if s[10] is not None else None, "", "", vr]
    return out


# ---------------------------------------------------------------- ships (aisstream.io, needs AISSTREAM_KEY)
async def _ais(key, seconds):
    import websockets
    pos, static = {}, {}
    sub = {"APIKey": key, "BoundingBoxes": [[[BBOX[0], BBOX[1]], [BBOX[2], BBOX[3]]]],
           "FilterMessageTypes": ["PositionReport", "StandardClassBPositionReport", "ShipStaticData"]}
    end = time.time() + seconds
    async with websockets.connect("wss://stream.aisstream.io/v0/stream", open_timeout=20) as ws:
        await ws.send(json.dumps(sub))
        while time.time() < end:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=max(1, end - time.time()))
            except asyncio.TimeoutError:
                break
            m = json.loads(msg)
            meta = m.get("MetaData", {})
            mmsi = str(meta.get("MMSI") or "")
            if not mmsi:
                continue
            t = m.get("MessageType")
            body = m.get("Message", {}).get(t, {})
            if t == "ShipStaticData":
                static[mmsi] = [(body.get("Name") or "").strip(), body.get("Type") or 0, (body.get("Destination") or "").strip()]
            else:
                lat, lon = body.get("Latitude"), body.get("Longitude")
                if lat is None or lon is None or abs(lat) > 90:
                    continue
                hdg = body.get("TrueHeading")
                pos[mmsi] = [round(lat, 4), round(lon, 4), body.get("Sog"), body.get("Cog"),
                             None if hdg in (None, 511) else hdg, (meta.get("ShipName") or "").strip()]
    return pos, static


def ships(prev, now):
    key = os.environ.get("AISSTREAM_KEY", "").strip()
    if not key:
        return None, 0
    pos, static = asyncio.run(_ais(key, int(os.environ.get("AIS_SECONDS", "50"))))
    old = {s[0]: s for s in prev}
    out = {}
    # keep ships seen in the last 40 minutes
    for mmsi, s in old.items():
        if now - (s[9] or 0) < 40 * 60:
            out[mmsi] = s
    for mmsi, p in pos.items():
        base = old.get(mmsi) or [mmsi, "", 0, 0, None, None, None, 0, "", 0]
        name = p[5] or base[1]
        st = static.get(mmsi)
        out[mmsi] = [mmsi, (st[0] if st and st[0] else name), p[0], p[1], p[2], p[3], p[4],
                     st[1] if st else base[7], st[2] if st else base[8], now]
    for mmsi, st in static.items():
        if mmsi in out:
            out[mmsi][1] = st[0] or out[mmsi][1]
            out[mmsi][7], out[mmsi][8] = st[1], st[2]
    return list(out.values()), len(pos)


# ---------------------------------------------------------------- FIDS
def fids_rows(j):
    """Return operating flights (codeshares folded in) from a TDX FIDS payload."""
    rows = []
    for ap in j:
        a = ap.get("AirportID")
        for d, lst in (("D", ap.get("FIDSDeparture") or []), ("A", ap.get("FIDSArrival") or [])):
            groups = {}
            for f in lst:
                if d == "D":
                    other, s, e, x, rem = f.get("ArrivalAirportID"), f.get("ScheduleDepartureTime"), f.get("EstimatedDepartureTime"), f.get("ActualDepartureTime"), f.get("DepartureRemark")
                else:
                    other, s, e, x, rem = f.get("DepartureAirportID"), f.get("ScheduleArrivalTime"), f.get("EstimatedArrivalTime"), f.get("ActualArrivalTime"), f.get("ArrivalRemark")
                if not s:
                    continue
                k = (other, s, (f.get("Terminal") or "").strip(), (f.get("Gate") or "").strip())
                groups.setdefault(k, []).append((f, other, s, e, x, rem))
            for k, fl in groups.items():
                fl.sort(key=lambda t: (0 if t[0].get("AcType") else 1, len(t[0].get("FlightNumber") or "")))
                f, other, s, e, x, rem = fl[0]
                cs = [g[0].get("AirlineID", "") + g[0].get("FlightNumber", "") for g in fl[1:]]
                rows.append([a, d, f.get("AirlineID", ""), f.get("FlightNumber", ""), other or "", s, e or "", x or "",
                             (rem or "").strip(), f.get("AcType") or "", 1 if f.get("IsCargo") else 0, cs,
                             (f.get("Terminal") or "").strip(), (f.get("Gate") or "").strip(), f.get("FlightDate") or s[:10]])
    return rows


def update_fids(state, now):
    if now - state.get("fids_t", 0) < FIDS_EVERY and not os.environ.get("FORCE_FIDS"):
        return 0
    j = get_json(TDX + "/v2/Air/FIDS/Airport?%24format=JSON", timeout=60)
    rows = fids_rows(j)
    by_date = {}
    for r in rows:
        by_date.setdefault(r[14], []).append(r)
    for date, rs in by_date.items():
        cur = load(f"fids/{date}.json", {"date": date, "f": {}})
        for r in rs:
            key = f"{r[0]}|{r[1]}|{r[2]}{r[3]}"
            cur["f"][key] = r[:14]
        cur["t"] = int(now)
        save(f"fids/{date}.json", cur)
    # prune
    cutoff = (dt.datetime.now(TW) - dt.timedelta(days=FIDS_KEEP_DAYS)).strftime("%Y-%m-%d")
    for fn in os.listdir(os.path.join(DATA, "fids")):
        if fn.endswith(".json") and fn[:-5] < cutoff:
            os.remove(os.path.join(DATA, "fids", fn))
    state["fids_t"] = int(now)
    return len(rows)


def update_ref(state, now):
    if now - state.get("ref_t", 0) < 7 * 86400 and os.path.exists(os.path.join(DATA, "ref.json")):
        return
    al = get_json(TDX + "/v2/Air/Airline?%24format=JSON")
    ap = get_json(TDX + "/v2/Air/Airport?%24format=JSON")
    ref = {"airlines": {}, "airports": {}}
    for a in al:
        code = a.get("AirlineIATA") or a.get("AirlineID")
        if not code:
            continue
        n = a.get("AirlineName") or {}
        ref["airlines"][code] = [n.get("Zh_tw", ""), n.get("En", ""), a.get("AirlineICAO") or ""]
    for a in ap:
        code = a.get("AirportIATA") or a.get("AirportID")
        if not code:
            continue
        n, c, p = a.get("AirportName") or {}, a.get("AirportCityName") or {}, a.get("AirportPosition") or {}
        ref["airports"][code] = [n.get("Zh_tw", ""), n.get("En", ""), c.get("Zh_tw", ""), c.get("En", ""),
                                 a.get("AirportNationality") or "", p.get("PositionLat"), p.get("PositionLon")]
    save("ref.json", ref)
    state["ref_t"] = int(now)


# ---------------------------------------------------------------- main
def main():
    os.makedirs(DATA, exist_ok=True)
    now = int(time.time())
    state = load("state.json", {})
    live_prev = load("live.json", {"planes": [], "ships": []})
    log = {}

    planes, src = {}, {}
    for name, fn in (("opensky", planes_opensky), ("adsb", planes_adsblol)):
        try:
            got = fn()
            src[name] = len(got)
            for k, v in got.items():
                if k in planes:  # fill blanks from the other feed
                    v = [v[i] if v[i] not in (None, "") else planes[k][i] for i in range(len(v))]
                planes[k] = v
        except Exception as e:
            log[name] = str(e)[:200]
    plist = sorted(planes.values(), key=lambda p: p[0])
    if not plist and live_prev.get("planes"):
        plist = live_prev["planes"]  # keep last good snapshot
        log["planes"] = "kept previous"

    try:
        sh, n = ships(live_prev.get("ships") or [], now)
        if sh is None:
            sh = []
        src["ais"] = n
    except Exception as e:
        log["ais"] = str(e)[:200]
        sh = [s for s in live_prev.get("ships") or [] if now - (s[9] or 0) < 40 * 60]

    live = {"t": now, "planes": plist, "ships": sh, "src": src}
    save("live.json", live)

    hist = load("history.json", {"frames": []})
    frames = [f for f in hist.get("frames", []) if now - f["t"] < HIST_HOURS * 3600 and f["t"] < now - 60]
    frames.append({"t": now,
                   "p": [[p[0], p[1], round(p[2], 3), round(p[3], 3), p[4], p[6], p[5]] for p in plist],
                   "s": [[s[0], round(s[2], 3), round(s[3], 3), s[5]] for s in sh]})
    save("history.json", {"frames": frames})

    try:
        log["fids_rows"] = update_fids(state, now)
    except Exception as e:
        log["fids"] = str(e)[:200]
    try:
        update_ref(state, now)
    except Exception as e:
        log["ref"] = str(e)[:200]

    state["last"] = now
    state["log"] = log
    save("state.json", state)
    print(json.dumps({"planes": len(plist), "ships": len(sh), "src": src, "frames": len(frames), **log}))


if __name__ == "__main__":
    main()
