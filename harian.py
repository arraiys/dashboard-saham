"""
harian.py — mesin sinyal mode Harian (swing) dengan setelan TERKUNCI di hasil backtest terbaik
(DES likuid 60 saham, 16 Des 2026: pullback 0,5x ATR + tunggu pantulan + IHSG > EMA20 + harga wajar
≤1,5x ATR di atas EMA20 + TP 2x risiko → +2,86%/transaksi dari 40; 1 tahun terakhir +2,53% dari 20).

Logika sama dengan tampilan lama (pages/), hanya dipisah agar bisa dipakai app.py versi HP.
"""
import numpy as np
import pandas as pd

from backtest import MAKS_REGANG, cek_early, cek_pantulan
from intraday import TAMBANG
from sinyal import analisa, bulatkan
from trend import LIAR_BATAS, gerak_liar, rs_rank, skor_tt, trend_template

ATR_SL, RR1, RR2, TT_MIN, MAKS_SL = 1.5, 1.0, 2.0, 7, 8
URUT = {"BELI": 0, "SIAP": 1, "PANTAU": 2}


def _batas(x, lo, hi):
    return max(lo, min(hi, x))


def skor_potensi(tt, rs, vol, skor, regang, risiko_pct, liar, early_n=0) -> int:
    """Skor potensi profit 0–100 untuk mengurutkan saham dalam status yang sama.
    Bobot: tren 25, kekuatan relatif 20, volume 20, momentum 15, posisi harga 10, jarak SL 10.
    Penalti: volume < 0,5x, saham liar, harga sudah lari jauh (MAHAL).
    early_n tidak dipakai: backtest 17 Des 2026 menunjukkan filter Early justru membuang
    transaksi terbaik (pantulan setelah pullback), jadi Early hanya tampil sebagai info."""
    n = 25 * tt / 8
    n += 20 * (rs or 0) / 99
    n += 20 * _batas(vol, 0, 2) / 2
    n += 15 * (_batas(skor, -5, 5) + 5) / 10
    n += 10 * (1 if 0 <= regang <= 1 else 0.5 if 1 < regang <= MAKS_REGANG else 0)
    n += 10 * _batas((MAKS_SL - risiko_pct) / (MAKS_SL - 3), 0, 1)
    if vol < 0.5:
        n -= 15
    if liar > LIAR_BATAS:
        n -= 20
    if regang > MAKS_REGANG:
        n -= 10
    return int(round(_batas(n, 0, 100)))


def nilai_harian(semua: dict, ihsg_lemah: bool) -> list:
    """semua = {kode: df harian ≥1 tahun}. Kembalikan list dict per saham, sudah diurutkan
    dari sinyal beli paling kuat."""
    hasil, tt_semua = {}, {}
    for kode, df in semua.items():
        try:
            r = analisa(df, ATR_SL, RR1, RR2)
            if r["sinyal"] == "DATA KURANG":
                continue
            hasil[kode] = r
            tt_semua[kode] = trend_template(df)
        except Exception:
            continue
    rs_semua = rs_rank({k: t["ret_w"] for k, t in tt_semua.items()})

    baris = []
    for kode, r in hasil.items():
        d = r["df"]
        atr_akhir = float(d["ATR"].iloc[-1])
        ema20 = float(d["Close"].ewm(span=20, adjust=False).mean().iloc[-1])
        regang = (r["harga"] - ema20) / atr_akhir if atr_akhir else 0.0
        chg = (r["harga"] / float(d["Close"].iloc[-2]) - 1) * 100 if len(d) > 1 else 0.0

        # Antre pullback 0,5x ATR di bawah penutupan
        antre = bulatkan(r["harga"] - 0.5 * atr_akhir)
        risiko = antre - r["stop_loss"]
        r["entry"] = antre
        if risiko > 0:
            r["tp2"] = bulatkan(antre + RR2 * risiko, ke_bawah=False)
            r["risiko_%"] = round(risiko / antre * 100, 2)

        tt = tt_semua[kode]
        rs = rs_semua.get(kode)
        nilai_tt = skor_tt(tt, rs)
        liar = gerak_liar(d)
        catatan = ""

        sinyal = "PANTAU" if r["sinyal"] == "TAHAN / WAIT" else r["sinyal"]
        if sinyal == "BELI":
            if not tt["cukup"] or nilai_tt < TT_MIN:
                sinyal = "PANTAU"
            elif liar > LIAR_BATAS or r["risiko_%"] > MAKS_SL or r["entry"] <= r["stop_loss"]:
                sinyal = "PANTAU"
            elif regang > MAKS_REGANG:
                sinyal = "PANTAU"
                catatan = "Harga MAHAL: tunggu turun ke zona wajar"
            elif ihsg_lemah:
                sinyal = "PANTAU"
                catatan = "Ditahan: IHSG di bawah EMA20"
        if sinyal == "BELI":
            sinyal = "SIAP"
            catatan = f"Tunggu turun ke ≤{r['entry']:,.0f} lalu tutup hijau".replace(",", ".")

        p = cek_pantulan(d, ATR_SL, TT_MIN, MAKS_SL, True, wajar=True)
        harga_beli, sl, tp = r["entry"], r["stop_loss"], r["tp2"]
        if p and not ihsg_lemah:
            risiko_p = r["harga"] - p["sl"]
            if risiko_p > 0 and risiko_p / r["harga"] * 100 <= MAKS_SL:
                sinyal = "BELI"
                harga_beli, sl = r["harga"], p["sl"]
                tp = bulatkan(r["harga"] + RR2 * risiko_p, ke_bawah=False)
                catatan = "Pantulan terkonfirmasi: beli di harga BUKA besok"

        syarat = [
            (r["skor"] >= 3, f"skor {r['skor']}/3"),
            (r["VolRasio"] >= 1, f"volume {r['VolRasio']:.1f}x"),
            (nilai_tt >= TT_MIN, f"tren {nilai_tt}/8"),
            (r["risiko_%"] <= MAKS_SL, f"SL lebar {r['risiko_%']:.0f}%"),
            (liar <= LIAR_BATAS, f"saham liar ±{liar:.0f}%"),
            (regang <= MAKS_REGANG, "harga MAHAL"),
        ]
        lolos = sum(ok for ok, _ in syarat)
        if sinyal == "PANTAU" and not catatan:
            kurang = [t for ok, t in syarat if not ok]
            catatan = ("Kurang: " + ", ".join(kurang[:2])) if kurang else (
                "Ditahan: IHSG di bawah EMA20" if ihsg_lemah else "Tunggu sinyal baru")
        if sinyal not in URUT:
            continue
        try:
            e_ = cek_early(d).iloc[-1]
            early = {k: bool(e_[k]) for k in ("hl", "ema9", "rsi", "obv")}
        except Exception:
            early = {"hl": False, "ema9": False, "rsi": False, "obv": False}
        early_n = sum(early.values())
        potensi = skor_potensi(nilai_tt, rs, r["VolRasio"], r["skor"], regang,
                               r["risiko_%"], liar, early_n)
        baris.append({
            "kode": kode, "status": sinyal, "harga": float(r["harga"]), "chg": chg,
            "beli": float(harga_beli), "sl": float(sl), "tp": float(tp),
            "catatan": catatan, "tambang": kode in TAMBANG,
            "tren": nilai_tt, "rs": rs, "vol": r["VolRasio"], "skor": r["skor"],
            "_lolos": lolos, "tgl": d.index[-1], "potensi": potensi, "early": early, "early_n": early_n,
        })

    baris.sort(key=lambda b: (URUT[b["status"]], -b["potensi"]))
    return baris
