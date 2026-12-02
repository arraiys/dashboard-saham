"""
trend.py — filter "Trend Template" ala Mark Minervini untuk mode Harian (swing).

Hanya membeli saham yang trennya SUDAH kuat. 8 syarat:
 1. Harga di atas MA150 dan MA200
 2. MA150 di atas MA200
 3. MA200 sedang naik (lebih tinggi dari ~1 bulan lalu)
 4. MA50 di atas MA150 dan MA200
 5. Harga di atas MA50
 6. Harga minimal 30% di atas titik terendah 52 minggu
 7. Harga maksimal 25% di bawah puncak 52 minggu
 8. Kekuatan relatif (RS) >= 70: kinerja harga termasuk 30% teratas
    dibanding saham lain di daftar yang sedang ditampilkan
"""
import numpy as np
import pandas as pd

MIN_BAR = 200 + 22          # butuh MA200 + kemiringan 1 bulan
RS_MIN = 70


def trend_template(df: pd.DataFrame) -> dict:
    """Hitung 7 syarat harga/MA (syarat ke-8, RS, dihitung lintas saham)."""
    c = df["Close"].astype(float)
    if len(c) < MIN_BAR:
        return {"cukup": False, "lolos": 0, "detail": [], "ret_w": np.nan,
                "ma50": None, "ma150": None, "ma200": None}
    ma50, ma150, ma200 = (c.rolling(n).mean() for n in (50, 150, 200))
    h = c.iloc[-1]
    m50, m150, m200 = ma50.iloc[-1], ma150.iloc[-1], ma200.iloc[-1]
    m200_lalu = ma200.iloc[-22]
    tahun = c.tail(252)
    hi52 = float(df["High"].tail(252).max())
    lo52 = float(df["Low"].tail(252).min())

    detail = [
        ("Harga > MA150 & MA200", h > m150 and h > m200),
        ("MA150 > MA200", m150 > m200),
        ("MA200 naik 1 bulan", m200 > m200_lalu),
        ("MA50 > MA150 & MA200", m50 > m150 and m50 > m200),
        ("Harga > MA50", h > m50),
        (f"≥30% di atas low 52mg ({lo52:,.0f})", h >= 1.30 * lo52),
        (f"≤25% di bawah puncak 52mg ({hi52:,.0f})", h >= 0.75 * hi52),
    ]

    # Kinerja tertimbang (mirip peringkat RS): 3 bulan terakhir bobot terbesar
    def ret(n):
        return h / tahun.iloc[-n] - 1 if len(tahun) >= n else np.nan
    bagian = [(0.4, ret(63)), (0.2, ret(126)), (0.2, ret(189)), (0.2, ret(252))]
    sah = [(w, r) for w, r in bagian if not np.isnan(r)]
    ret_w = sum(w * r for w, r in sah) / sum(w for w, _ in sah) if sah else np.nan

    return {"cukup": True, "lolos": sum(ok for _, ok in detail), "detail": detail,
            "ret_w": ret_w, "ma50": ma50, "ma150": ma150, "ma200": ma200}


def rs_rank(ret_per_kode: dict) -> dict:
    """Ubah kinerja tertimbang menjadi peringkat persentil 1-99 dalam daftar."""
    s = pd.Series({k: v for k, v in ret_per_kode.items() if pd.notna(v)}, dtype=float)
    if s.empty:
        return {}
    if len(s) == 1:
        return {s.index[0]: 50}
    pct = s.rank(pct=True, method="average")
    return {k: int(round(1 + 98 * (p - pct.min()) / (pct.max() - pct.min())))
            for k, p in pct.items()}


def skor_tt(tt: dict, rs: int | None) -> int:
    """Total syarat lolos dari 8 (7 syarat harga + RS)."""
    if not tt.get("cukup"):
        return 0
    return tt["lolos"] + (1 if rs is not None and rs >= RS_MIN else 0)


LIAR_HARI = 20          # sekitar 1 bulan bursa
LIAR_BATAS = 10.0       # % naik/turun dalam sehari


def gerak_liar(df: pd.DataFrame, hari: int = LIAR_HARI) -> float:
    """Gerak harian terbesar (naik/turun, %) dalam `hari` hari bursa terakhir."""
    c = df["Close"].astype(float).tail(hari + 1)
    if len(c) < 2:
        return 0.0
    return float((c.pct_change().abs().max()) * 100)
