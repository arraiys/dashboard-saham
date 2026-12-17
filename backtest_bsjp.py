"""
backtest_bsjp.py — uji metode BSJP (Beli Sore Jual Pagi) pada data harian.

Hari sinyal (t): saham lolos kriteria → BELI di harga penutupan t.
Hari berikutnya (t+1), cara jual:
  - "Jual di harga buka"              : jual di Open t+1
  - "TP x%, sisa jual di penutupan"   : Open ≥ target → jual di Open; High ≥ target → target;
                                        selain itu jual di Close t+1
  - "TP x% + cut di bawah low kemarin": seperti di atas, tetapi kalau harga menyentuh
                                        stop (low hari t − 1 tick) → jual di stop.
                                        Bila TP & stop sama-sama tersentuh, dianggap stop dulu
                                        (konservatif). Open di bawah stop → jual di Open.
Biaya beli 0,15% + jual 0,25% dipotong.

Keterbatasan data harian: tidak tahu urutan harga dalam sehari, data asing/broker dan VWAP
tidak tersedia; harga penutupan dianggap bisa didapat (antre di pre-closing).
"""
import numpy as np
import pandas as pd

from backtest import FEE_BELI, FEE_JUAL, _atas, _bawah, _tick

KRITERIA = {
    # nama: (naik min %, naik maks %, volume min x, jarak tutup-ke-high maks %, pakai IHSG)
    "Dasar (naik 2–7%, volume ≥1,5x, tutup dekat high)": (2, 7, 1.5, 1.5, None),
    "Dasar + IHSG hari itu hijau": (2, 7, 1.5, 1.5, "hijau"),
    "Dasar + IHSG di atas EMA20": (2, 7, 1.5, 1.5, "ema20"),
    "Ketat (naik 3–6%, volume ≥2x, tutup ≤1% dari high) + IHSG hijau": (3, 6, 2.0, 1.0, "hijau"),
}
CARA_JUAL = {
    "Jual di harga buka besok": ("open", None),
    "TP 1%, sisa jual di penutupan": ("tp", 0.01),
    "TP 1,5%, sisa jual di penutupan": ("tp", 0.015),
    "TP 2%, sisa jual di penutupan": ("tp", 0.02),
    "TP 1% + cut di bawah low kemarin": ("tp_sl", 0.01),
    "TP 1,5% + cut di bawah low kemarin": ("tp_sl", 0.015),
    "TP 2% + cut di bawah low kemarin": ("tp_sl", 0.02),
}
NILAI_MIN = 10e9       # likuid: rata-rata nilai transaksi 20 hari ≥ Rp10 M
HARGA_MIN = 100


def _ihsg_flag(ihsg_df):
    if ihsg_df is None or len(ihsg_df) < 30:
        return None, None
    c = ihsg_df["Close"].astype(float)
    idx = pd.DatetimeIndex(c.index).tz_localize(None).normalize()
    c.index = idx
    hijau = c > c.shift(1)
    atas = c > c.ewm(span=20, adjust=False).mean()
    return hijau, atas


def sinyal_bsjp(df, naik_min, naik_maks, vol_min, jarak_high):
    d = df.astype(float).copy()
    d.index = pd.DatetimeIndex(d.index).tz_localize(None).normalize()
    c, h, l, v = d["Close"], d["High"], d["Low"], d["Volume"]
    naik = (c / c.shift(1) - 1) * 100
    vol_rata = v.shift(1).rolling(20).mean()
    nilai_rata = (c * v).shift(1).rolling(20).mean()
    ema20 = c.ewm(span=20, adjust=False).mean()
    rentang = (h - l).replace(0, np.nan)
    d["sinyal"] = ((naik >= naik_min) & (naik <= naik_maks)
                   & (v >= vol_min * vol_rata)
                   & ((h - c) / h * 100 <= jarak_high)
                   & (((c - l) / rentang) >= 0.7)
                   & (c > ema20) & (ema20 > ema20.shift(5))
                   & (nilai_rata >= NILAI_MIN) & (c >= HARGA_MIN)).fillna(False)
    return d


def uji(kode, d, jenis, tp, ihsg_ok=None):
    o, h, l, c = (d[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    sig = d["sinyal"].to_numpy(bool)
    if ihsg_ok is not None:
        sig = sig & ihsg_ok.reindex(d.index).fillna(False).to_numpy(bool)
    hasil = []
    for i in np.flatnonzero(sig):
        if i + 1 >= len(d):
            continue
        beli, j = c[i], i + 1
        if jenis == "open":
            jual, ket = o[j], "OPEN"
        else:
            target = _atas(beli * (1 + tp))
            stop = _bawah(l[i] - _tick(l[i])) if jenis == "tp_sl" else -np.inf
            if o[j] >= target:
                jual, ket = o[j], "TP (gap)"
            elif o[j] <= stop:
                jual, ket = o[j], "SL (gap)"
            elif l[j] <= stop:
                jual, ket = stop, "SL"
            elif h[j] >= target:
                jual, ket = target, "TP"
            else:
                jual, ket = c[j], "TUTUP"
        bersih = (jual * (1 - FEE_JUAL)) / (beli * (1 + FEE_BELI)) - 1
        hasil.append({"Kode": kode, "Tgl beli": d.index[i].date(), "Beli": beli,
                      "Jual": round(float(jual), 1), "Keluar": ket,
                      "Gap buka %": (o[j] / beli - 1) * 100, "Hasil %": bersih * 100})
    return hasil


def ringkas(tr):
    if not tr:
        return {"Transaksi": 0}
    x = pd.DataFrame(tr)["Hasil %"]
    menang, kalah = x[x > 0], x[x <= 0]
    pf = menang.sum() / -kalah.sum() if kalah.sum() < 0 else np.inf
    return {"Transaksi": len(x), "Menang %": (x > 0).mean() * 100, "Rata-rata %": x.mean(),
            "Rata menang %": menang.mean() if len(menang) else 0.0,
            "Rata kalah %": kalah.mean() if len(kalah) else 0.0,
            "Rugi terbesar %": x.min(), "Profit factor": pf}


def jalankan(data: dict, ihsg_df=None):
    """Kembalikan {kriteria: {cara_jual: (ringkas, DataFrame transaksi)}}."""
    hijau, atas = _ihsg_flag(ihsg_df)
    hasil = {}
    for k_nama, (nmin, nmaks, vmin, jh, pakai) in KRITERIA.items():
        flag = {"hijau": hijau, "ema20": atas}.get(pakai) if pakai else None
        if pakai and flag is None:
            continue
        sig = {}
        for kode, df in data.items():
            if len(df) >= 60:
                try:
                    sig[kode] = sinyal_bsjp(df, nmin, nmaks, vmin, jh)
                except Exception:
                    pass
        for j_nama, (jenis, tp) in CARA_JUAL.items():
            tr = [t for kode, d in sig.items() for t in uji(kode, d, jenis, tp, flag)]
            hasil.setdefault(k_nama, {})[j_nama] = (ringkas(tr), pd.DataFrame(tr))
    return hasil
