"""
posisi.py — mode "Posisi Saya": saran untuk saham yang SUDAH dipegang.

Untuk tiap posisi (kode, lot, harga beli rata-rata dari Stockbit):
- Untung/rugi bersih (sudah dipotong biaya jual)
- BEP (harga jual minimal agar tidak rugi setelah biaya)
- SL & TP berbasis ATR harian dari harga beli; SL dinaikkan (trailing) saat sudah untung
- Saran: JUAL / AMBIL UNTUNG / JUAL SEBAGIAN / NAIKKAN SL / WASPADA / TAHAN
"""
import math
import re

from intraday import TAMBANG, _hitung, atr, bulat

FEE_JUAL = 0.0025          # perkiraan biaya jual (termasuk pajak) di Stockbit


def _angka(teks):
    """Baca angka gaya Stockbit/Indonesia:
    '1,542.31' / '1.542,31' / '1542.31' / '1542,31' / '1.542' / '1,542' / '1542'."""
    t = teks.strip()
    if "," in t and "." in t:                       # dua jenis pemisah: yang terakhir = desimal
        if t.rfind(".") > t.rfind(","):
            t = t.replace(",", "")
        else:
            t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):   # hanya pemisah ribuan
        t = t.replace(".", "").replace(",", "")
    else:
        t = t.replace(",", ".")
    return float(t)


def parse_posisi(teks):
    """Satu posisi per baris: KODE lot harga.
    Pemisah kolom: spasi, titik koma, garis tegak, atau koma diikuti spasi."""
    hasil, salah = [], []
    for baris in teks.splitlines():
        b = baris.strip()
        if not b:
            continue
        bagian = [x for x in re.split(r"\s*[;|]\s*|,\s+|\s+", b) if x]
        if len(bagian) < 3:                        # mis. 'KLBF,7,776.16' tanpa spasi
            bagian = [x for x in b.split(",") if x.strip()]
        try:
            kode = bagian[0].upper()
            lot = int(_angka(bagian[1]))
            harga = _angka(bagian[2])
            if not kode.isalpha() or lot <= 0 or harga <= 0:
                raise ValueError
            hasil.append((kode, lot, harga))
        except (IndexError, ValueError):
            salah.append(b)
    return hasil, salah


def analisa_posisi(kode, lot, harga_beli, d, i, ihsg=None, syariah=None):
    i = i[i["Volume"] > 0]
    if d is None or len(d) < 30 or len(i) < 30:
        return {"Kode": kode, "Saran": "DATA KURANG"}

    m = _hitung(d, i)
    harga = m["harga"]
    atr_d = float(atr(d).iloc[-1])

    bep = bulat(harga_beli / (1 - FEE_JUAL), "atas")
    sl_awal = bulat(harga_beli - atr_d, "bawah")
    r = max(harga_beli - sl_awal, 1)
    tp1 = bulat(harga_beli + 1.5 * r, "atas")
    tp2 = bulat(harga_beli + 2.5 * r, "atas")

    # SL dinaikkan bila untung sudah >= 1x ATR harian (minimal ke BEP)
    untung_atr = (harga - harga_beli) / atr_d if atr_d else 0
    sl = sl_awal
    if untung_atr >= 1:
        sl = max(bep, bulat(harga - atr_d, "bawah"))

    lot1 = math.ceil(lot / 2) if lot > 1 else lot
    lot2 = lot - lot1

    chg = (harga / m["prev_close"] - 1) * 100
    rs = chg - ihsg["chg"] if ihsg and ihsg.get("chg") is not None else None
    lemah = harga < m["vwap"] and m["e9"] < m["e21"]

    if harga <= sl_awal:
        saran, aksi = "JUAL", f"harga sudah di/bawah SL {sl_awal}, jual semua {lot} lot"
    elif harga >= tp2:
        saran, aksi = "AMBIL UNTUNG", f"sudah lewat TP2 {tp2}, jual semua atau SL ketat {sl}"
    elif harga >= tp1:
        saran = "JUAL SEBAGIAN"
        aksi = (f"jual {lot1} lot (TP1 {tp1} terlewati), SL sisa ke {sl}"
                if lot2 else f"jual {lot} lot (TP1 {tp1} terlewati)")
    elif untung_atr >= 1:
        saran, aksi = "NAIKKAN SL", f"naikkan SL ke {sl} (kunci untung)"
    elif harga < harga_beli and lemah:
        saran = "WASPADA"
        aksi = f"tekanan jual intraday, siap jual bila tembus SL {sl_awal}"
    else:
        saran, aksi = "TAHAN", f"SL {sl}, TP1 {tp1}"

    catatan = []
    if rs is not None and rs < 0:
        catatan.append(f"kalah dari IHSG ({rs:+.2f}%)")
    resisten = float(d["High"].tail(20).max())
    if harga < resisten < tp1:
        catatan.append(f"resisten 20h {resisten:,.0f} sebelum TP1")
    if kode in TAMBANG:
        catatan.append("⚠️ tambang")
    if syariah is not None and kode not in syariah:
        catatan.append("⚠️ tidak ada di daftar syariah aktif")

    modal = harga_beli * lot * 100
    bersih = harga * lot * 100 * (1 - FEE_JUAL)
    pl = bersih - modal

    return {
        "Kode": kode, "Lot": lot, "Harga beli": round(harga_beli, 2), "Harga": int(harga),
        "Chg%": round(chg, 2), "U/R (Rp)": round(pl), "U/R %": round(pl / modal * 100, 2),
        "Saran": saran, "Aksi": aksi, "SL": sl, "TP1": tp1, "TP2": tp2, "BEP": bep,
        "Catatan": ", ".join(catatan),
        "_lot1": lot1, "_lot2": lot2,
    }


def auto_order_posisi(x):
    """Teks Auto Order (SL + TP) siap salin untuk satu posisi."""
    if x.get("Saran") in (None, "DATA KURANG") or str(x.get("Saran", "")).startswith("ERROR"):
        return f"{x['Kode']}: {x.get('Saran')}"
    lot, lot1, lot2 = int(x["Lot"]), int(x["_lot1"]), int(x["_lot2"])
    sl, tp1, tp2 = int(x["SL"]), int(x["TP1"]), int(x["TP2"])
    judul = f"{x['Kode']}  ({lot} lot, beli {x['Harga beli']:g})"
    if x["Saran"] == "JUAL":
        return f"{judul}\n   -> JUAL SEKARANG {lot} lot"
    if x["Saran"] == "AMBIL UNTUNG":
        return f"{judul}\n   -> jual semua {lot} lot, atau pasang SL ketat {sl} ({lot} lot)"
    if x["Saran"] == "JUAL SEBAGIAN" and lot2:
        return (f"{judul}\n   -> jual {lot1} lot sekarang\n"
                f"   SL  {sl}  ({lot2} lot sisa)\n   TP2 {tp2}  ({lot2} lot sisa)")
    if x["Saran"] == "JUAL SEBAGIAN":
        return f"{judul}\n   -> jual {lot} lot sekarang (TP1 terlewati)"
    teks = f"{judul}\n   SL  {sl}  ({lot} lot)\n   TP1 {tp1}  ({lot1} lot)"
    if lot2:
        teks += f"\n   TP2 {tp2}  ({lot2} lot)"
    return teks
