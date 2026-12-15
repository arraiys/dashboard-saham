"""
backtest_intraday.py — uji ulang aturan mode Intraday 15m (SahamAI) pada ±60 hari terakhir.

Yahoo hanya menyediakan data 15 menit ±60 hari, jadi hasil ini jauh lebih pendek
daripada backtest Harian (3 tahun): pakai sebagai gambaran kasar, bukan bukti kuat.

Asumsi:
- Sinyal dihitung saat candle 15m ditutup. Karena data Yahoo tertunda ±15 menit,
  pembelian dianggap terjadi di harga PENUTUPAN candle berikutnya (±15–30 menit setelah sinyal).
- Varian "pullback": antre beli di area VWAP/EMA9 (batas bawah Entry di app), berlaku 1 jam.
- Keluar: TP / SL, atau dijual di penutupan candle terakhir hari itu (scalping, tidak menginap).
- Bila dalam satu candle TP dan SL sama-sama tersentuh, dianggap SL lebih dulu.
- Biaya beli 0,15% + jual 0,25%. Satu transaksi per saham per hari.
- Data harian (EMA20/50, RSI harian, resisten 20 hari, IHSG vs EMA20) memakai penutupan
  HARI SEBELUMNYA agar tidak mengintip masa depan.
"""
import numpy as np
import pandas as pd

from intraday import (JAM_MULAI, MAKS_JARAK_VWAP_ATR, MAKS_RSI_ENTRY, MIN_RR, atr, ema,
                      rsi)

FEE_BELI = 0.0015
FEE_JUAL = 0.0025
WIB = "Asia/Jakarta"
ANTRE_CANDLE = 4            # antrean pullback berlaku 4 candle (1 jam)

CARA_MASUK = {
    # (cara masuk, wajib IHSG > EMA20, wajib saham lebih kuat dari IHSG hari ini)
    "Aturan lama (beli setelah data masuk)": ("pasar", False, True),
    "Antre pullback di VWAP/EMA9": ("antre", False, True),
    "Aturan lama + IHSG di atas EMA20": ("pasar", True, True),
    "Pullback VWAP/EMA9 + IHSG di atas EMA20": ("antre", True, True),
    "Pullback + IHSG > EMA20, TANPA syarat lebih kuat dari IHSG (aturan app sekarang)":
        ("antre", True, False),
}

STRATEGI = {
    "TP 1% tetap": ("persen", 0.01),
    "TP 1x risiko": ("r", 1.0),
    "TP1 app (1,5x)": ("r", 1.5),
    "TP2 app (2,5x)": ("r", 2.5),
    "Separuh di TP1, SL ke impas, sisa TP2": ("bertahap", (1.5, 2.5)),
}


def _tick(h):
    return np.select([h < 200, h < 500, h < 2000, h < 5000], [1, 2, 5, 10], 25)


def _bawah(h):
    t = _tick(h)
    return np.floor(h / t) * t


def _atas(h):
    t = _tick(h)
    return np.ceil(h / t) * t


def _wib(idx):
    idx = pd.DatetimeIndex(idx)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    return idx.tz_convert(WIB)


def _harian_kemarin(d):
    """Indikator harian, digeser 1 hari: nilai yang sudah diketahui saat hari ini dibuka."""
    c = d["Close"].astype(float)
    x = pd.DataFrame({
        "c": c, "ema20": ema(c, 20), "ema50": ema(c, 50), "rsi_d": rsi(c),
        "res20": d["High"].astype(float).rolling(20).max(),
        "liar": c.pct_change().abs().rolling(20).max() * 100,
    }).shift(1)
    x.index = pd.DatetimeIndex(_wib(d.index).date)
    return x


def sinyal_intraday(i, d, ihsg_i=None, ihsg_d=None, hindari_liar=True):
    """Hitung skor & status BELI untuk setiap candle 15m (versi vektor dari intraday.analisis)."""
    i = i[i["Volume"] > 0].copy()
    i.index = _wib(i.index)
    if len(i) < 60 or d is None or len(d) < 60:
        return None
    o, h, l, c, v = (i[k].astype(float) for k in ("Open", "High", "Low", "Close", "Volume"))
    tgl = pd.Series(i.index.date, index=i.index)
    jam = pd.Series(i.index.time, index=i.index)

    hk = _harian_kemarin(d).reindex(pd.DatetimeIndex(tgl.values)).set_axis(i.index)
    prev_close = hk["c"]

    e9, e21 = ema(c, 9), ema(c, 21)
    rsi_i = rsi(c)
    atr_i = atr(i[["High", "Low", "Close"]].astype(float))
    tp_ = (h + l + c) / 3
    vwap = (tp_ * v).groupby(tgl).cumsum() / v.groupby(tgl).cumsum()

    # RVOL: volume kumulatif hari ini s/d jam ini vs rata-rata jam yang sama hari-hari sebelumnya
    kum = v.groupby(tgl).cumsum()
    tabel = pd.DataFrame({"tgl": tgl, "jam": jam, "kum": kum}).pivot_table(
        index="tgl", columns="jam", values="kum", aggfunc="last").sort_index(axis=1).ffill(axis=1)
    rata = tabel.shift(1).rolling(9, min_periods=3).mean()
    rvol = pd.Series([rata.at[t, j] if (t in rata.index and j in rata.columns) else np.nan
                      for t, j in zip(tgl, jam)], index=i.index)
    rvol = kum / rvol

    skor = ((hk["c"] > hk["ema20"]).astype(int) + (hk["ema20"] > hk["ema50"]).astype(int)
            + (c > vwap).astype(int) + (e9 > e21).astype(int)
            + ((rsi_i >= 50) & (rsi_i <= 70)).astype(int)
            + (rvol >= 1.2).astype(int) + (rvol >= 2.0).astype(int)
            - 2 * ((rsi_i > 75) | (hk["rsi_d"] > 80)).astype(int)
            - ((c < vwap) & (e9 < e21)).astype(int))

    # Kondisi IHSG
    lemah = pd.Series(False, index=i.index)
    rs = pd.Series(np.nan, index=i.index)
    if ihsg_d is not None and len(ihsg_d) > 30:
        ih = _harian_kemarin(ihsg_d).reindex(pd.DatetimeIndex(tgl.values)).set_axis(i.index)
        lemah = (ih["c"] < ih["ema20"]).fillna(False)
        if ihsg_i is not None and len(ihsg_i):
            ic = ihsg_i["Close"].astype(float).copy()
            ic.index = _wib(ic.index)
            ic = ic[~ic.index.duplicated()].reindex(i.index, method="ffill")
            rs = (c / prev_close - 1) * 100 - (ic / ih["c"] - 1) * 100
    batas = np.where(lemah, 6, 5)

    # Level harga (sama seperti app)
    entry_atas = _bawah(c)
    entry_bawah = np.minimum(_bawah(np.maximum(vwap, e9)), entry_atas)
    low4 = l.groupby(tgl).transform(lambda s: s.rolling(4, min_periods=1).min())
    stop = _bawah(np.minimum((entry_atas + entry_bawah) / 2 - 1.5 * atr_i, low4 - _tick(c)))
    entry = (entry_atas + entry_bawah) / 2
    r = np.maximum(entry - stop, _tick(c))
    ruang = (hk["res20"] - entry) / r
    ruang_ok = (hk["res20"] <= entry) | (ruang >= MIN_RR)

    terlalu_jauh = (c - vwap) > MAKS_JARAK_VWAP_ATR * atr_i
    cukup = skor >= batas
    beli = (cukup & (jam >= JAM_MULAI) & (c > vwap) & ~terlalu_jauh & (rsi_i <= MAKS_RSI_ENTRY)
            & ruang_ok & cukup.shift(1, fill_value=False))
    if hindari_liar:
        beli &= ~(hk["liar"] > 10)

    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "tgl": tgl,
                         "beli": beli.fillna(False), "stop": stop, "entry_bawah": entry_bawah,
                         "lemah": lemah, "kalah": (rs < 0).fillna(False)}, index=i.index)


def _keluar(o, h, l, c, mulai, akhir, stop, target):
    for j in range(mulai, akhir + 1):
        if o[j] <= stop:
            return j, o[j], "SL"
        if o[j] >= target:
            return j, o[j], "TP"
        if l[j] <= stop:
            return j, stop, "SL"
        if h[j] >= target:
            return j, target, "TP"
    return akhir, c[akhir], "TUTUP HARI"


def uji_saham(kode, s, jenis, nilai, masuk, pakai_ihsg, pakai_rs=True):
    o, h, l, c = (s[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    tgl = s["tgl"].to_numpy()
    beli = s["beli"].to_numpy(bool)
    if pakai_ihsg:
        beli = beli & ~s["lemah"].to_numpy(bool)
    if pakai_rs:
        beli = beli & ~s["kalah"].to_numpy(bool)
    stop_a, eb = s["stop"].to_numpy(float), s["entry_bawah"].to_numpy(float)
    n = len(s)
    akhir_hari = {}
    for k in range(n):
        akhir_hari[tgl[k]] = k
    hasil, sudah = [], set()
    for t in np.flatnonzero(beli):
        hari = tgl[t]
        if hari in sudah:
            continue
        akhir = akhir_hari[hari]
        stop = stop_a[t]
        if masuk == "pasar":
            e = t + 1
            if e > akhir:
                continue
            harga = c[e]                       # beli ±15 menit setelah sinyal terlihat
            mulai = e + 1
        else:
            batas = eb[t]
            e = None
            for k in range(t + 1, min(t + 1 + ANTRE_CANDLE, akhir + 1)):
                if l[k] <= batas:
                    e, harga = k, min(o[k], batas)
                    break
            if e is None:
                continue
            if l[e] <= stop:                   # candle match langsung tembus SL
                sudah.add(hari)
                hasil.append({"Kode": kode, "Waktu": s.index[e], "Beli": harga, "Jual": stop,
                              "Keluar": "SL",
                              "Hasil %": ((stop * (1 - FEE_JUAL)) / (harga * (1 + FEE_BELI)) - 1) * 100})
                continue
            mulai = e + 1
        if harga <= stop or mulai > akhir:
            continue
        r = harga - stop
        sudah.add(hari)
        if jenis == "bertahap":
            k1, k2 = nilai
            tp1, tp2 = _atas(harga + k1 * r), _atas(harga + k2 * r)
            j1, p1, t1 = _keluar(o, h, l, c, mulai, akhir, stop, tp1)
            if t1 == "TP" and j1 < akhir:
                impas = _atas(harga * (1 + FEE_BELI) / (1 - FEE_JUAL))
                j2, p2, t2 = _keluar(o, h, l, c, j1 + 1, akhir, impas, tp2)
                jual, ket = 0.5 * p1 + 0.5 * p2, f"TP1+{t2}"
            else:
                jual, ket = p1, t1
        else:
            target = _atas(harga * (1 + nilai)) if jenis == "persen" else _atas(harga + nilai * r)
            _, jual, ket = _keluar(o, h, l, c, mulai, akhir, stop, target)
        hasil.append({"Kode": kode, "Waktu": s.index[e], "Beli": harga, "Jual": round(jual, 1),
                      "Keluar": ket,
                      "Hasil %": ((jual * (1 - FEE_JUAL)) / (harga * (1 + FEE_BELI)) - 1) * 100})
    return hasil


def _ringkas(nama, tr):
    if not tr:
        return {"Strategi": nama, "Transaksi": 0}
    x = np.array([t["Hasil %"] for t in tr])
    menang, kalah = x[x > 0], x[x <= 0]
    return {"Strategi": nama, "Transaksi": len(x), "Menang %": len(menang) / len(x) * 100,
            "Rata-rata %": x.mean(),
            "Rata menang %": menang.mean() if len(menang) else 0.0,
            "Rata kalah %": kalah.mean() if len(kalah) else 0.0,
            "Rugi terbesar %": x.min(),
            "Profit factor": (menang.sum() / -kalah.sum()) if kalah.sum() < 0 else np.inf,
            "Hari tahan": 0.0, "Total %": x.sum()}


def jalankan(data_i, data_d, ihsg_i=None, ihsg_d=None, hindari_liar=True):
    """data_i/data_d: {kode: DataFrame 15m / harian}. Sama formatnya dengan backtest.jalankan."""
    sinyal = {}
    for kode, i in data_i.items():
        try:
            s = sinyal_intraday(i, data_d.get(kode), ihsg_i, ihsg_d, hindari_liar)
            if s is not None:
                sinyal[kode] = s
        except Exception:
            pass
    peta, jumlah, semua = {}, {}, {}
    for m_nama, (masuk, pakai_ihsg, pakai_rs) in CARA_MASUK.items():
        if pakai_ihsg and ihsg_d is None:
            continue
        for s_nama, (jenis, nilai) in STRATEGI.items():
            tr = [t for kode, s in sinyal.items()
                  for t in uji_saham(kode, s, jenis, nilai, masuk, pakai_ihsg, pakai_rs)]
            r = _ringkas(s_nama, tr)
            df = pd.DataFrame(tr)
            if len(df):
                df["Tgl beli"] = pd.to_datetime(df["Waktu"]).dt.strftime("%Y-%m-%d %H:%M")
                df = df.drop(columns="Waktu")[["Kode", "Tgl beli", "Beli", "Jual", "Hasil %", "Keluar"]]
            semua[(m_nama, s_nama)] = (r, df)
            peta.setdefault(m_nama, {})[s_nama] = r.get("Rata-rata %", np.nan)
            jumlah.setdefault(m_nama, {})[s_nama] = r.get("Transaksi", 0)
    return pd.DataFrame(peta).T, pd.DataFrame(jumlah).T, semua, len(sinyal)
