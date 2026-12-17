"""
backtest.py — uji ulang sinyal BELI mode Harian pada data historis.

Asumsi (sengaja dibuat realistis / sedikit pesimis):
- Sinyal dibaca malam hari dari candle penutupan; order beli tereksekusi di harga
  OPEN hari bursa berikutnya.
- SL dari aturan app: min(close - atr_sl x ATR, low 5 hari - 1 tick).
- Bila dalam satu hari High menyentuh TP dan Low menyentuh SL, dianggap SL lebih dulu.
- Bila harga buka (gap) sudah di bawah SL / di atas TP, keluar di harga buka.
- Posisi ditutup paksa di harga penutupan setelah MAKS_HARI hari bursa.
- Biaya beli 0,15% dan jual 0,25%.
- Satu posisi per saham: sinyal baru diabaikan selama posisi masih terbuka.
- Filter Trend Template memakai 7 syarat harga/MA; syarat RS (lintas saham)
  dianggap lolos, jadi filter tren di backtest sedikit lebih longgar dari app.
"""
import numpy as np
import pandas as pd

from sinyal import hitung_indikator

FEE_BELI = 0.0015
FEE_JUAL = 0.0025
MAKS_HARI = 10

CARA_MASUK = {
    "Beli open besok (sekarang)": ("open", None),
    "Antre di harga penutupan sinyal": ("limit", 0.0),
    "Antre pullback 0,5x ATR": ("limit", 0.5),
    "Open besok, tanpa kejar (naik ≤4%)": ("open_nokejar", 4.0),
    "Open besok + IHSG di atas EMA20": ("open_ihsg", None),
    "Pullback 0,5x ATR + IHSG di atas EMA20": ("limit_ihsg", 0.5),
    "Pullback 1x ATR + IHSG": ("limit_ihsg", 1.0),
    "Antre di EMA20 + IHSG": ("ema20_ihsg", 0.5),
    "Pullback 0,5x ATR + tunggu pantulan + IHSG": ("pantul_ihsg", 0.5),
    "Pullback 0,5x ATR + IHSG + harga wajar (≤1,5 ATR di atas EMA20)": ("limit_ihsg_wajar", 0.5),
    "Tunggu pantulan + IHSG + harga wajar": ("pantul_ihsg_wajar", 0.5),
    "Aturan app + Early ≥3/4 (pantulan + IHSG + wajar)": ("pantul_ihsg_wajar_early3", 0.5),
    "Aturan app + Early 4/4 (pantulan + IHSG + wajar)": ("pantul_ihsg_wajar_early4", 0.5),
}
MAKS_REGANG = 1.5       # "harga wajar": maksimal 1,5x ATR di atas EMA20
LIMIT_HARI = 2          # antrean beli berlaku 2 hari bursa

STRATEGI = {
    "TP 2% tetap": ("persen", 0.02),
    "TP 1x risiko": ("r", 1.0),
    "TP 1,5x risiko (default app)": ("r", 1.5),
    "TP 2x risiko": ("r", 2.0),
    "Separuh di 1x, SL ke impas, sisa 2x": ("bertahap", (1.0, 2.0)),
}


def _tick(h):
    return np.select([h < 200, h < 500, h < 2000, h < 5000], [1, 2, 5, 10], 25)


def _bawah(h):
    t = _tick(h)
    return np.floor(h / t) * t


def _atas(h):
    t = _tick(h)
    return np.ceil(h / t) * t


def cek_early(d: pd.DataFrame) -> pd.DataFrame:
    """4 cek 'Early Detection' per hari (butuh kolom High/Low/Close/Volume/EMA9/RSI):
    - hl   : higher low  → low terendah 5 hari terakhir > low terendah 10 hari sebelumnya
    - ema9 : EMA9 mengarah naik (lebih tinggi dari 3 hari lalu)
    - rsi  : RSI bergerak naik (lebih tinggi dari 3 hari lalu)
    - obv  : tidak ada distribusi → OBV naik dibanding 10 hari lalu"""
    c, l, v = d["Close"], d["Low"], d["Volume"]
    arah = np.sign(c.diff()).fillna(0)
    obv = (arah * v).cumsum()
    e = pd.DataFrame(index=d.index)
    e["hl"] = l.rolling(5).min() > l.shift(5).rolling(10).min()
    e["ema9"] = d["EMA9"] > d["EMA9"].shift(3)
    e["rsi"] = d["RSI"] > d["RSI"].shift(3)
    e["obv"] = obv > obv.shift(10)
    e["n"] = e[["hl", "ema9", "rsi", "obv"]].sum(axis=1)
    return e


def sinyal_historis(df, atr_sl=1.5, tt_min=7, maks_sl=8, hindari_liar=True):
    """Kembalikan DataFrame indikator + kolom 'beli' (bool) dan 'sl' per hari."""
    d = hitung_indikator(df.astype(float))
    c = d["Close"]
    d["EMA20"] = c.ewm(span=20, adjust=False).mean()
    d["regang"] = (c - d["EMA20"]) / d["ATR"]          # jarak harga dari EMA20 (dalam ATR)
    naik = c > c.shift(1)
    skor = (np.where(d["EMA9"] > d["EMA21"], 1, -1)
            + np.where(c > d["EMA50"], 1, -1)
            + np.select([(d["RSI"] >= 50) & (d["RSI"] <= 70), d["RSI"] > 70, d["RSI"] < 30],
                        [1, -1, 1], -1)
            + np.where(d["VolRasio"] >= 1.5, np.where(naik, 1, -1), 0)
            + ((d["EMA9"].shift(1) <= d["EMA21"].shift(1)) & (d["EMA9"] > d["EMA21"])).astype(int)
            - ((d["EMA9"].shift(1) >= d["EMA21"].shift(1)) & (d["EMA9"] < d["EMA21"])).astype(int))
    beli = (skor >= 3) & (d["VolRasio"] >= 1.0)

    sl = _bawah(np.minimum(c - atr_sl * d["ATR"],
                           d["Low"].rolling(5).min() - _tick(c)))
    d["sl"] = sl
    d["risiko_%"] = (c - sl) / c * 100
    beli &= d["risiko_%"] <= maks_sl

    if tt_min:
        ma50, ma150, ma200 = (c.rolling(n).mean() for n in (50, 150, 200))
        hi52 = d["High"].rolling(252, min_periods=200).max()
        lo52 = d["Low"].rolling(252, min_periods=200).min()
        lolos = ((c > ma150) & (c > ma200)).astype(int) + (ma150 > ma200).astype(int) \
            + (ma200 > ma200.shift(21)).astype(int) \
            + ((ma50 > ma150) & (ma50 > ma200)).astype(int) + (c > ma50).astype(int) \
            + (c >= 1.3 * lo52).astype(int) + (c >= 0.75 * hi52).astype(int)
        beli &= ma200.notna() & (lolos + 1 >= tt_min)      # +1 = syarat RS dianggap lolos

    if hindari_liar:
        liar = c.pct_change().abs().rolling(20).max() * 100 > 10
        beli &= ~liar

    d["beli"] = beli.fillna(False)
    d["early_n"] = cek_early(d)["n"]
    return d


def _keluar(o, h, l, c, i0, stop, target, akhir):
    """Cari hari & harga keluar mulai indeks i0. Kembalikan (indeks, harga, jenis)."""
    for j in range(i0, akhir + 1):
        if o[j] <= stop:
            return j, o[j], "SL"
        if o[j] >= target:
            return j, o[j], "TP"
        if l[j] <= stop:
            return j, stop, "SL"
        if h[j] >= target:
            return j, target, "TP"
    return akhir, c[akhir], "WAKTU"


def _isi_limit(o, l, i, harga, n):
    """Cari hari antrean beli match. Kembalikan (indeks, harga beli, match_di_open)."""
    for e in range(i + 1, min(i + 1 + LIMIT_HARI, n)):
        if o[e] <= harga:
            return e, o[e], True
        if l[e] <= harga:
            return e, harga, False
    return None, None, None


def uji_saham(kode, d, jenis, nilai, masuk_jenis="open", masuk_nilai=None, ihsg_ok=None):
    o, h, l, c = (d[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    beli, sl = d["beli"].to_numpy(), d["sl"].to_numpy(float)
    atr = d["ATR"].to_numpy(float)
    idx = d.index
    n, hasil, bebas_mulai = len(d), [], 0
    ema20 = d["EMA20"].to_numpy(float)
    for k_ in (4, 3):
        if f"_early{k_}" in masuk_jenis:
            beli = beli & (d["early_n"].to_numpy(float) >= k_)
            masuk_jenis = masuk_jenis.replace(f"_early{k_}", "")
    if "_wajar" in masuk_jenis:
        beli = beli & (d["regang"].to_numpy(float) <= MAKS_REGANG)
        masuk_jenis = masuk_jenis.replace("_wajar", "")
    if "_ihsg" in masuk_jenis:
        if ihsg_ok is not None:
            beli = beli & ihsg_ok.reindex(idx).ffill().fillna(False).to_numpy(bool)
        masuk_jenis = masuk_jenis.replace("_ihsg", "")
    if masuk_jenis == "open_nokejar":
        naik = np.r_[np.nan, c[1:] / c[:-1] - 1] * 100
        beli = beli & (naik <= masuk_nilai)
        masuk_jenis = "open"
    for i in np.flatnonzero(beli):
        if i < bebas_mulai or i + 1 >= n:
            continue
        stop = sl[i]
        if masuk_jenis == "open":
            e, masuk, di_open = i + 1, o[i + 1], True
        elif masuk_jenis == "pantul":
            # tunggu harga menyentuh zona pullback lalu ditutup kembali di atasnya (candle hijau),
            # baru beli di harga buka besoknya
            batas = c[i] - masuk_nilai * atr[i]
            e = None
            for k in range(i + 1, min(i + 1 + LIMIT_HARI + 1, n - 1)):
                if l[k] <= stop:
                    break                           # setup gagal sebelum ada pantulan
                if l[k] <= batas and c[k] > batas and c[k] > o[k]:
                    e = k + 1
                    break
            if e is None:
                continue
            masuk, di_open = o[e], True
        else:
            if masuk_jenis == "ema20":
                batas = _bawah(min(c[i] - masuk_nilai * atr[i], ema20[i]))
            else:
                batas = _bawah(c[i] - masuk_nilai * atr[i])
            e, masuk, di_open = _isi_limit(o, l, i, batas, n)
            if e is None:
                continue                            # antrean tidak match: tidak jadi beli
        if not np.isfinite(stop) or masuk <= stop:
            continue
        r = masuk - stop
        akhir = min(e + MAKS_HARI - 1, n - 1)
        mulai = e
        if not di_open:
            # match di tengah hari: hari itu hanya cek SL (TP mungkin terjadi sebelum match)
            if l[e] <= stop:
                hasil.append({"Kode": kode, "Tgl beli": idx[e].date(), "Beli": masuk,
                              "Jual": stop, "Hari": 1, "Keluar": "SL",
                              "Tgl jual": idx[e].date(),
                              "Turun maks %": (stop / masuk - 1) * 100,
                              "Hasil %": ((stop * (1 - FEE_JUAL)) / (masuk * (1 + FEE_BELI)) - 1) * 100})
                bebas_mulai = e + 1
                continue
            if e == akhir:
                continue
            mulai = e + 1
        if jenis == "bertahap":
            k1, k2 = nilai
            tp1, tp2 = _atas(masuk + k1 * r), _atas(masuk + k2 * r)
            j1, p1, t1 = _keluar(o, h, l, c, mulai, stop, tp1, akhir)
            if t1 == "TP":
                impas = _atas(masuk * (1 + FEE_BELI) / (1 - FEE_JUAL))
                if j1 < akhir:
                    j2, p2, t2 = _keluar(o, h, l, c, j1 + 1, impas, tp2, akhir)
                else:
                    j2, p2, t2 = j1, c[j1], "WAKTU"
                jual = 0.5 * p1 + 0.5 * p2
                j_akhir, ket = j2, f"TP1+{t2}"
            else:
                jual, j_akhir, ket = p1, j1, t1
        else:
            target = _atas(masuk * (1 + nilai)) if jenis == "persen" else _atas(masuk + nilai * r)
            j_akhir, jual, ket = _keluar(o, h, l, c, mulai, stop, target, akhir)
        bersih = (jual * (1 - FEE_JUAL)) / (masuk * (1 + FEE_BELI)) - 1
        terendah = max(float(l[e:j_akhir + 1].min()), stop)
        hasil.append({"Kode": kode, "Tgl beli": idx[e].date(), "Beli": masuk,
                      "Jual": round(jual, 1), "Hasil %": bersih * 100,
                      "Turun maks %": (terendah / masuk - 1) * 100,
                      "Hari": j_akhir - e + 1, "Keluar": ket,
                      "Tgl jual": idx[j_akhir].date()})
        bebas_mulai = j_akhir + 1
    return hasil


def _ringkas(nama, tr):
    if not tr:
        return {"Strategi": nama, "Transaksi": 0}
    x = np.array([t["Hasil %"] for t in tr])
    menang, kalah = x[x > 0], x[x <= 0]
    mae = np.array([t.get("Turun maks %", np.nan) for t in tr])
    return {
        "Turun setelah beli %": np.nanmean(mae),
        "Turun dulu (yang untung) %": np.nanmean(mae[x > 0]) if len(menang) else np.nan,
        "Strategi": nama,
        "Transaksi": len(x),
        "Menang %": len(menang) / len(x) * 100,
        "Rata-rata %": x.mean(),
        "Rata menang %": menang.mean() if len(menang) else 0.0,
        "Rata kalah %": kalah.mean() if len(kalah) else 0.0,
        "Rugi terbesar %": x.min(),
        "Profit factor": (menang.sum() / -kalah.sum()) if kalah.sum() < 0 else np.inf,
        "Hari tahan": np.mean([t["Hari"] for t in tr]),
        "Total %": x.sum(),
    }


def ihsg_di_atas_ema20(ihsg_df):
    if ihsg_df is None or len(ihsg_df) < 30:
        return None
    c = ihsg_df["Close"].astype(float)
    ok = c > c.ewm(span=20, adjust=False).mean()
    ok.index = pd.DatetimeIndex(ok.index).tz_localize(None).normalize()
    return ok


def jalankan(data, atr_sl=1.5, tt_min=7, maks_sl=8, hindari_liar=True, ihsg_df=None):
    """Kembalikan (peta rata-rata %, peta jumlah transaksi, {(masuk, strategi): (ringkas, df)}, n)."""
    sinyal = {}
    for kode, df in data.items():
        if len(df) >= 260:
            try:
                dd = sinyal_historis(df, atr_sl, tt_min, maks_sl, hindari_liar)
                dd.index = pd.DatetimeIndex(dd.index).tz_localize(None).normalize()
                sinyal[kode] = dd
            except Exception:
                pass
    ihsg_ok = ihsg_di_atas_ema20(ihsg_df)
    peta, jumlah, semua = {}, {}, {}
    for m_nama, (m_jenis, m_nilai) in CARA_MASUK.items():
        if "_ihsg" in m_jenis and ihsg_ok is None:
            continue
        for s_nama, (jenis, nilai) in STRATEGI.items():
            tr = [t for kode, d in sinyal.items()
                  for t in uji_saham(kode, d, jenis, nilai, m_jenis, m_nilai, ihsg_ok)]
            r = _ringkas(s_nama, tr)
            semua[(m_nama, s_nama)] = (r, pd.DataFrame(tr))
            peta.setdefault(m_nama, {})[s_nama] = r.get("Rata-rata %", np.nan)
            jumlah.setdefault(m_nama, {})[s_nama] = r.get("Transaksi", 0)
    return pd.DataFrame(peta).T, pd.DataFrame(jumlah).T, semua, len(sinyal)


def cek_pantulan(df, atr_sl=1.5, tt_min=7, maks_sl=8, hindari_liar=True, mundur=3, m_atr=0.5,
                 wajar=False):
    """Apakah HARI TERAKHIR adalah hari 'pantulan' dari sinyal BELI 1–3 hari sebelumnya?
    Pantulan = low menyentuh zona (close sinyal − 0,5x ATR) lalu ditutup hijau di atas zona,
    tanpa menyentuh SL sejak sinyal. Kalau ya, kembalikan {tgl sinyal, sl}; kalau tidak, None.
    Aturan ini sama persis dengan cara masuk 'tunggu pantulan' di backtest."""
    try:
        d = sinyal_historis(df, atr_sl, tt_min, maks_sl, hindari_liar)
    except Exception:
        return None
    o, l, c = (d[k].to_numpy(float) for k in ("Open", "Low", "Close"))
    atr, sl, beli = d["ATR"].to_numpy(float), d["sl"].to_numpy(float), d["beli"].to_numpy(bool)
    if wajar:
        beli = beli & (d["regang"].to_numpy(float) <= MAKS_REGANG)
    k = len(d) - 1
    for i in range(k - 1, max(-1, k - 1 - mundur), -1):
        if not beli[i]:
            continue
        batas = c[i] - m_atr * atr[i]
        if np.nanmin(l[i + 1:k + 1]) <= sl[i]:
            return None
        # pantulan harus terjadi PERTAMA KALI hari ini (bukan sudah terjadi kemarin)
        for j in range(i + 1, k):
            if l[j] <= batas and c[j] > batas and c[j] > o[j]:
                return None
        if l[k] <= batas and c[k] > batas and c[k] > o[k]:
            return {"tgl": d.index[i], "sl": float(sl[i])}
        return None
    return None


# ---------------------------------------------------------------------------
# Uji data baru (out-of-sample) & simulasi portofolio
# ---------------------------------------------------------------------------
def uji_luar_sampel(tr: pd.DataFrame, hari_uji: int = 365):
    """Pisahkan transaksi: 'latih' (sebelum tanggal potong) dan 'uji' (±1 tahun terakhir).
    Aturan dipilih dari seluruh data, jadi hasil 'uji' baru benar-benar bersih kalau
    aturan tidak diubah lagi setelah melihatnya — tapi tetap jauh lebih jujur daripada
    satu angka gabungan. Kembalikan (ringkas_latih, ringkas_uji, tanggal_potong)."""
    if tr is None or tr.empty:
        return None, None, None
    tgl = pd.to_datetime(tr["Tgl beli"])
    potong = tgl.max() - pd.Timedelta(days=hari_uji)
    latih = tr[tgl < potong].to_dict("records")
    uji = tr[tgl >= potong].to_dict("records")
    return _ringkas("latih", latih), _ringkas("uji", uji), potong.date()


def simulasi_portofolio(tr: pd.DataFrame, modal: float = 4_500_000, porsi: float = 0.25,
                        maks_posisi: int = 3, cadangan: float = 0.15) -> dict | None:
    """Jalankan semua transaksi backtest seperti di rekening sungguhan:
    maks `maks_posisi` saham sekaligus, tiap saham `porsi` x modal saat itu, kas cadangan
    `cadangan` tidak dipakai. Transaksi yang datang saat slot/kas penuh dilewati."""
    if tr is None or tr.empty or "Tgl jual" not in tr:
        return None
    t = tr.copy()
    t["Tgl beli"] = pd.to_datetime(t["Tgl beli"])
    t["Tgl jual"] = pd.to_datetime(t["Tgl jual"])
    t = t.sort_values(["Tgl beli", "Kode"]).reset_index(drop=True)

    kas, buka, diambil, dilewati = float(modal), [], [], 0

    def tutup_sampai(tgl):
        nonlocal kas
        sisa = []
        for p in sorted(buka, key=lambda x: x["jual"]):
            if p["jual"] < tgl:
                hasil = p["alokasi"] * p["pct"] / 100
                kas += p["alokasi"] + hasil
                diambil.append({"Tgl jual": p["jual"], "Laba Rp": hasil})
            else:
                sisa.append(p)
        buka[:] = sisa

    for _, x in t.iterrows():
        tutup_sampai(x["Tgl beli"])
        ekuitas = kas + sum(p["alokasi"] for p in buka)
        alokasi = min(porsi * ekuitas, kas - cadangan * ekuitas)
        if len(buka) >= maks_posisi or alokasi <= 0:
            dilewati += 1
            continue
        kas -= alokasi
        buka.append({"jual": x["Tgl jual"], "alokasi": alokasi, "pct": x["Hasil %"]})
    tutup_sampai(pd.Timestamp.max)

    if not diambil:
        return None
    hist = pd.DataFrame(diambil).sort_values("Tgl jual")
    ekuitas = modal + hist["Laba Rp"].cumsum()
    kurva = pd.Series(ekuitas.to_numpy(), index=hist["Tgl jual"].to_numpy())
    puncak = kurva.cummax().clip(lower=modal)
    dd = ((kurva / puncak) - 1).min() * 100
    bulanan = hist.groupby(hist["Tgl jual"].dt.to_period("M"))["Laba Rp"].sum()
    rentang = pd.period_range(t["Tgl beli"].min().to_period("M"),
                              t["Tgl jual"].max().to_period("M"), freq="M")
    bulanan = bulanan.reindex(rentang, fill_value=0.0)
    jeda = t["Tgl beli"].drop_duplicates().sort_values().diff().dt.days.max()
    return {
        "modal_awal": modal,
        "modal_akhir": float(kurva.iloc[-1]),
        "total_pct": (kurva.iloc[-1] / modal - 1) * 100,
        "per_bulan_rp": float(bulanan.mean()),
        "bulan_untung": int((bulanan > 0).sum()),
        "bulan_rugi": int((bulanan < 0).sum()),
        "bulan_kosong": int((bulanan == 0).sum()),
        "jumlah_bulan": len(bulanan),
        "turun_terdalam_pct": float(dd),
        "jeda_terlama_hari": int(jeda) if pd.notna(jeda) else 0,
        "diambil": len(hist), "dilewati": dilewati,
        "kurva": kurva, "bulanan": bulanan,
    }
