"""
intraday.py — logika SahamAI (screener intraday 15 menit, kondisi BELUM PUNYA)
Indikator: EMA harian + EMA9/21 intraday, RSI, VWAP, Relative Volume, ATR.

Versi 2 (tahap 1 penajaman):
- Konfirmasi 2 candle berturut-turut sebelum BELI
- Tidak mengejar: harga terlalu jauh di atas VWAP atau RSI 15m > 70 -> TUNGGU KOREKSI
- Kekuatan relatif: saham harus lebih kuat dari IHSG hari ini
- Ruang naik: resisten 20 hari minimal 2x risiko dari harga sekarang
- Kondisi pasar: IHSG di bawah EMA20 -> syarat skor lebih ketat & lot dipotong separuh
- Hindari 30 menit pertama sesi pagi
- BELI wajib harga di atas VWAP hari ini
- Lot dihitung dari kas yang benar-benar boleh dipakai
- Penanda saham tambang (risiko kebijakan)
"""
import math
from datetime import time

import numpy as np
import pandas as pd

from sinyal import fraksi as tick

WIB = "Asia/Jakarta"

# Saham tambang / kontraktor tambang: diberi penanda risiko kebijakan sektor
TAMBANG = {
    "AADI", "ADMR", "ADRO", "AMMN", "ANTM", "ARCI", "ARII", "BRMS", "BSSR", "BUMI",
    "BYAN", "CUAN", "DEWA", "DKFT", "DOID", "FIRE", "GEMS", "GTBO", "HRUM", "INCO",
    "INDY", "ITMG", "KKGI", "MBAP", "MBMA", "MDKA", "MYOH", "NCKL", "NICL", "PSAB",
    "PTBA", "PTRO", "SMMT", "TINS", "TOBA", "UNTR", "ZINC", "ABMM", "CITA", "IFSH",
}

# Batas filter (bisa diubah)
MAKS_JARAK_VWAP_ATR = 1.5     # harga > VWAP + 1.5x ATR = terlalu jauh, tunggu koreksi
MAKS_RSI_ENTRY = 70           # RSI 15m di atas ini = jangan kejar
MIN_RR = 2.0                  # ruang ke resisten minimal 2x risiko
JAM_MULAI = time(9, 30)       # hindari 30 menit pertama
# Hasil backtest 60 hari (4 Des 2026): beli di harga pasar rugi; antre pullback di VWAP/EMA9
# + hanya saat IHSG di atas EMA20 + TP 1% tetap = satu-satunya kombinasi yang untung.
PULLBACK = True
TP_PERSEN = 0.01


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(s, n=14):
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(100)


def atr(df, n=14):
    pc = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(),
                    (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1/n, adjust=False).mean()


def bulat(p, arah="bawah"):
    t = tick(p)
    f = math.floor if arah == "bawah" else math.ceil
    return int(f(p / t) * t)


def ambil(kode, interval="15m"):
    import yfinance as yf
    tk = yf.Ticker(kode + ".JK")
    d = tk.history(period="6mo", interval="1d", auto_adjust=False)
    i = tk.history(period="10d", interval=interval, auto_adjust=False)
    return d, i


def _hitung(d, i, interval="15m"):
    """Hitung indikator & skor pada candle terakhir dari data intraday i."""
    hari = i.index.date
    hari_ini = hari[-1]
    td = i[hari == hari_ini]

    c_d = d["Close"]
    ema20_d, ema50_d = ema(c_d, 20).iloc[-1], ema(c_d, 50).iloc[-1]
    rsi_d = rsi(c_d).iloc[-1]
    sebelum = d[d.index.date < hari_ini]["Close"]
    prev_close = sebelum.iloc[-1] if len(sebelum) else c_d.iloc[-1]

    c = i["Close"]
    harga = c.iloc[-1]
    e9, e21 = ema(c, 9).iloc[-1], ema(c, 21).iloc[-1]
    rsi_i = rsi(c).iloc[-1]
    atr_i = atr(i).iloc[-1]
    tp = (td["High"] + td["Low"] + td["Close"]) / 3
    vwap = (tp * td["Volume"]).cumsum().iloc[-1] / td["Volume"].cumsum().iloc[-1]

    # Relative volume vs rata-rata jam yang sama hari-hari sebelumnya
    jam = td.index[-1].time()
    vol_ini = td["Volume"].sum()
    hist = [i[hari == h].pipe(lambda x: x[x.index.time <= jam])["Volume"].sum()
            for h in sorted(set(hari))[:-1]]
    avg_hist = np.mean(hist) if hist else 0
    rvol = vol_ini / avg_hist if avg_hist > 0 else np.nan

    skor, alasan = 0, []

    def cek(kond, poin, teks):
        nonlocal skor
        if kond:
            skor += poin
            alasan.append(teks)

    cek(c_d.iloc[-1] > ema20_d, 1, "di atas EMA20 harian")
    cek(ema20_d > ema50_d, 1, "EMA20>EMA50 harian")
    cek(harga > vwap, 1, "di atas VWAP")
    cek(e9 > e21, 1, f"EMA9>EMA21 {interval}")
    cek(50 <= rsi_i <= 70, 1, "RSI intraday sehat")
    cek(rvol >= 1.2, 1, f"volume {rvol:.1f}x normal")
    cek(rvol >= 2.0, 1, "volume sangat kuat")
    cek(rsi_i > 75 or rsi_d > 80, -2, "OVERBOUGHT")
    cek(harga < vwap and e9 < e21, -1, "tekanan jual intraday")

    return dict(skor=skor, alasan=alasan, harga=harga, e9=e9, e21=e21,
                rsi_i=rsi_i, rsi_d=rsi_d, atr_i=atr_i, vwap=vwap, rvol=rvol,
                prev_close=prev_close, td=td, waktu=td.index[-1])


def analisis(kode, d, i, modal=10_000_000, risiko_pct=1.0, interval="15m",
             maks_delay=30, ihsg=None, dana=None):
    """
    modal : total modal (untuk batas rugi per transaksi)
    dana  : kas yang boleh dipakai untuk beli (sudah dikurangi cadangan). None = modal
    ihsg  : dict dari info_ihsg() -> {"chg": %, "bawah_ema20": bool}
    """
    if d is None or i is None or len(d) < 50 or len(i) < 30:
        return {"Kode": kode, "Status": "DATA KURANG"}
    i = i[i["Volume"] > 0].copy()
    if len(i) < 30:
        return {"Kode": kode, "Status": "DATA KURANG"}

    m = _hitung(d, i, interval)
    m_prev = _hitung(d, i.iloc[:-1], interval) if len(i) > 31 else None

    harga, vwap, e9, atr_i = m["harga"], m["vwap"], m["e9"], m["atr_i"]
    td = m["td"]
    chg = (harga / m["prev_close"] - 1) * 100
    pasar_lemah = bool(ihsg and ihsg.get("bawah_ema20"))
    batas_beli = 6 if pasar_lemah else 5
    alasan = list(m["alasan"])
    catatan = []

    # ---------- Level harga ----------
    entry_atas = bulat(harga, "bawah")
    entry_bawah = min(bulat(max(vwap, e9), "bawah"), entry_atas)
    stop = bulat(min((entry_atas + entry_bawah) / 2 - 1.5 * atr_i,
                     td["Low"].tail(4).min() - tick(harga)), "bawah")

    terlalu_jauh = (harga - vwap) > MAKS_JARAK_VWAP_ATR * atr_i
    if terlalu_jauh or m["rsi_i"] > MAKS_RSI_ENTRY:
        # Sarankan antre di area pullback (VWAP s/d EMA9), bukan di harga sekarang
        entry_atas = min(bulat(max(vwap, e9), "bawah"), entry_atas)
        entry_bawah = min(bulat(vwap, "bawah"), entry_atas)
        stop = bulat(min(entry_bawah - 1.5 * atr_i,
                         td["Low"].tail(4).min() - tick(harga)), "bawah")
    entry = (entry_atas + entry_bawah) / 2
    r = max(entry - stop, tick(harga))
    tp1 = bulat(entry + 1.5 * r, "atas")
    tp2 = bulat(entry + 2.5 * r, "atas")

    # Ruang naik sampai resisten 20 hari
    resisten = float(d["High"].tail(20).max())
    ruang_rr = (resisten - entry) / r if resisten > entry else None   # None = breakout

    # Kekuatan relatif terhadap IHSG
    rs = chg - ihsg["chg"] if ihsg and ihsg.get("chg") is not None else None

    # ---------- Status ----------
    if m["skor"] >= batas_beli:
        # Saring satu per satu; alasan pertama yang gagal menentukan status
        if m["waktu"].time() < JAM_MULAI:
            status, info = "TUNGGU", "tunggu 09:30"
        elif harga <= vwap:
            status, info = "PANTAU", f"di bawah VWAP {vwap:,.0f}"
        elif terlalu_jauh or m["rsi_i"] > MAKS_RSI_ENTRY:
            status, info = "TUNGGU", f"jangan kejar, antre {entry_bawah}-{entry_atas}"
        elif rs is not None and rs < 0:
            status, info = "PANTAU", f"kalah dari IHSG ({rs:+.2f}%)"
        elif ruang_rr is not None and ruang_rr < MIN_RR:
            status, info = "PANTAU", (f"resisten {resisten:,.0f} terlalu dekat "
                                      f"(R:R 1:{ruang_rr:.1f})")
        elif m_prev is None or m_prev["skor"] < batas_beli:
            status, info = "TUNGGU", "baru 1 candle, tunggu konfirmasi"
        else:
            status, info = "BELI", "terkonfirmasi 2 candle"
        catatan.append(info)
    elif m["skor"] >= 3:
        status = "PANTAU"
    else:
        status = "HINDARI"
    terakhir = i.index[-1].tz_convert(WIB)
    telat = (pd.Timestamp.now(tz=WIB) - terakhir).total_seconds() / 60
    if PULLBACK and pasar_lemah and status in ("BELI", "TUNGGU"):
        status = "PANTAU"
        catatan.insert(0, "IHSG di bawah EMA20, jangan scalping")
    elif pasar_lemah and m["skor"] >= 5 and m["skor"] < batas_beli:
        catatan.append("IHSG lemah, butuh skor 6")

    # ---------- Entry antre pullback (hasil backtest) ----------
    if PULLBACK:
        entry_atas = entry_bawah                 # antre di VWAP/EMA9, bukan harga pasar
        r = max(entry_bawah - stop, tick(harga))
        tp1 = bulat(entry_bawah * (1 + TP_PERSEN), "atas")
        tp2 = max(bulat(entry_bawah + r, "atas"), tp1 + tick(tp1))
    if kode in TAMBANG:
        catatan.append("⚠️ tambang")

    # ---------- Lot ----------
    lot_risiko = int(modal * risiko_pct / 100 / (r * 100))
    dana = modal if dana is None else max(0, dana)
    lot_dana = int(dana / (entry_atas * 100))
    lot = max(0, min(lot_risiko, lot_dana))
    if pasar_lemah:
        lot //= 2

    return {
        "Kode": kode, "Status": status, "Skor": m["skor"],
        "Harga": int(harga), "Chg%": round(chg, 2),
        "vs IHSG": None if rs is None else round(rs, 2),
        "VWAP": int(vwap), "RSI_i": round(m["rsi_i"], 1), "RSI_d": round(m["rsi_d"], 1),
        "RVOL": None if np.isnan(m["rvol"]) else round(m["rvol"], 2),
        "Entry": (f"antre {entry_bawah}" if PULLBACK else f"{entry_bawah}-{entry_atas}"),
        "Stop": stop,
        "TP1": tp1, "TP2": tp2, "Lot": lot,
        "Catatan": ", ".join(catatan),
        "Data": terakhir.strftime("%d-%m %H:%M") + (" BASI" if telat > maks_delay else ""),
        "Alasan": ", ".join(alasan),
        "_entry": entry_atas,
    }


def auto_order(baris):
    """Teks Auto Order siap salin untuk satu hasil analisis()."""
    lot = int(baris.get("Lot") or 0)
    if lot <= 0:
        return f"{baris['Kode']}: dana/risiko tidak cukup untuk 1 lot"
    h = {k: int(baris[k]) for k in ("_entry", "Stop", "TP1", "TP2")}
    if PULLBACK:
        return (f"{baris['Kode']}  ANTRE BELI {lot} lot @{h['_entry']} (berlaku 1 jam, "
                f"tidak match → batalkan)\n"
                f"   SL  {h['Stop']}  ({lot} lot)\n"
                f"   TP  {h['TP1']}  ({lot} lot, +1%)\n"
                f"   Belum kena sampai 15:45 → jual, jangan menginap")
    lot1 = math.ceil(lot / 2) if lot > 1 else lot
    lot2 = lot - lot1
    teks = (f"{baris['Kode']}  BELI {lot} lot @{h['_entry']}\n"
            f"   SL  {h['Stop']}  ({lot} lot)\n"
            f"   TP1 {h['TP1']}  ({lot1} lot)")
    if lot2:
        teks += f"\n   TP2 {h['TP2']}  ({lot2} lot)"
    teks += "\n   Setelah TP1 terisi: naikkan SL sisa lot ke harga beli"
    return teks


def info_ihsg():
    """Data IHSG: perubahan hari ini (%) dan posisi terhadap EMA20 harian."""
    import yfinance as yf
    d = yf.Ticker("^JKSE").history(period="3mo", interval="1d")
    tutup = d["Close"].iloc[-1]
    chg = (tutup / d["Close"].iloc[-2] - 1) * 100
    bawah = bool(tutup < ema(d["Close"], 20).iloc[-1])
    return {"harga": tutup, "chg": chg, "bawah_ema20": bawah}


def kondisi_ihsg(info=None):
    """Kembalikan (teks, peringatan) kondisi IHSG."""
    info = info or info_ihsg()
    tren = "di bawah" if info["bawah_ema20"] else "di atas"
    teks = f"IHSG {info['harga']:,.0f} ({info['chg']:+.2f}%), {tren} EMA20 harian"
    if info["bawah_ema20"]:
        teks += " — syarat BELI diperketat (skor ≥6) & lot dipotong separuh"
    return teks, info["chg"] < -1
