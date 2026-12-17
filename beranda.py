"""
beranda.py — tampilan HP (tema gelap): keputusan hari ini + kartu 6 saham terkuat.
Tiga tab: Harian (swing), Scalping, Cek Posisi.
Setelan sinyal terkunci di hasil backtest terbaik (lihat harian.py & intraday.py).
"""
import csv
import datetime as dt
import importlib
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

for _m in ("sinyal", "trend", "intraday", "backtest", "harian", "posisi"):
    if _m in sys.modules:
        importlib.reload(sys.modules[_m])

from harian import nilai_harian  # noqa: E402
from intraday import TAMBANG, ambil, analisis, info_ihsg  # noqa: E402
from posisi import _angka  # noqa: E402
from sinyal import ambil_banyak, baca_daftar_syariah, bulatkan, hitung_indikator  # noqa: E402
from trend import LIAR_BATAS, gerak_liar  # noqa: E402

WIB = ZoneInfo("Asia/Jakarta")
FOLDER = Path(__file__).parent / "daftar_syariah"
JUMLAH_TAMPIL = 6
N_HARIAN, N_SCALPING, HARGA_MIN = 60, 30, 100
CADANGAN, MAKS_SAHAM, RISIKO = 15, 25, 1.0          # % modal (aturan Manajemen Modal)
MAKS_SL_POSISI = 8.0                                 # % — SL acuan Cek Posisi paling jauh 8%
HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


# ---------------- Gaya (tema gelap) ----------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap');
:root{--bg:#0F172A;--card:#1E293B;--card2:#243247;--line:#334155;--teks:#F1F5F9;
      --redup:#94A3B8;--samar:#64748B;--hijau:#22C55E;--biru:#3B82F6;--oranye:#F59E0B;
      --merah:#EF4444;}
html, body, [class*="css"], .stMarkdown, .stCaption, button, input, textarea {
  font-family: 'Inter', system-ui, sans-serif !important;}
.stApp {background: var(--bg);}
[data-testid="stToolbarActions"], .stDeployButton {display:none !important;}
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] {display:flex !important; visibility: visible !important;}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding-top: 3.2rem; padding-bottom: 3rem; max-width: 520px;}
.judul {font-size: 2.6rem; line-height: 1.15; font-weight: 800; letter-spacing: -.3px; margin: 0; color: var(--teks);}
.subjudul {color: var(--redup); font-size: 1rem; margin: .1rem 0 .8rem;}
.banner {border-radius: 16px; padding: .85rem 1rem; margin: .2rem 0 .7rem;}
.banner .b1 {font-size: 1.25rem; font-weight: 800;}
.banner .b2 {font-size: .98rem; margin-top: .2rem; opacity: .9; line-height: 1.35;}
.banner.merah {background: rgba(239,68,68,.13); border: 1px solid rgba(239,68,68,.45); color: #FCA5A5;}
.banner.hijau {background: rgba(34,197,94,.13); border: 1px solid rgba(34,197,94,.45); color: #86EFAC;}
.banner.oranye {background: rgba(245,158,11,.12); border: 1px solid rgba(245,158,11,.45); color: #FCD34D;}
.banner.abu {background: var(--card); border: 1px solid var(--line); color: var(--redup);}
.ringkas {display: flex; gap: .45rem; margin-bottom: 1rem;}
.chip {flex: 1; background: var(--card); border-radius: 12px; padding: .5rem .65rem; min-width: 0;}
.chip .l {color: var(--samar); font-size: .82rem;}
.chip .v {font-size: 1.05rem; font-weight: 700; color: var(--teks); margin-top: .1rem;
          line-height: 1.25; overflow-wrap: anywhere;}
.h2 {font-size: .9rem; font-weight: 700; color: var(--redup); text-transform: uppercase;
     letter-spacing: .8px; margin: .5rem .1rem .55rem;}
.kartu {background: var(--card); border-radius: 18px; padding: .75rem .9rem .65rem; margin-bottom: .6rem;
        border-left: 4px solid var(--oranye); color: var(--teks);}
.kartu.BELI {border-left-color: var(--hijau);
             background: linear-gradient(135deg, rgba(34,197,94,.12), var(--card) 55%);}
.kartu.SIAP, .kartu.TUNGGU {border-left-color: var(--biru);}
.kartu.HINDARI {border-left-color: var(--samar);}
.atas {display: flex; justify-content: space-between; align-items: flex-start; gap: .5rem;}
.kode {font-size: 1.85rem; font-weight: 800; letter-spacing: .3px; line-height: 1.1;}
.no {color: var(--samar); font-size: .95rem; font-weight: 700; margin-right: .3rem;}
.nama {color: var(--samar); line-height: 1.2; font-size: .92rem; margin-top: .1rem;}
.pill {font-size: .9rem; font-weight: 800; padding: .3rem .7rem; border-radius: 999px;
       letter-spacing: .5px; white-space: nowrap;}
.pill.BELI {background: var(--hijau); color: #052E16;}
.pill.SIAP, .pill.TUNGGU {background: rgba(59,130,246,.18); color: #93C5FD;}
.pill.PANTAU {background: rgba(245,158,11,.16); color: #FBBF24;}
.pill.HINDARI {background: rgba(100,116,139,.2); color: var(--redup);}
.grid {display: grid; grid-template-columns: 1fr 1fr; gap: .25rem .8rem; margin: .45rem 0 .35rem;}
.grid .l, .grid .v {line-height: 1.15;}
.grid .l {color: var(--samar); font-size: .86rem;}
.grid .v {font-size: 1.5rem; font-weight: 800; margin-top: 0; font-variant-numeric: tabular-nums;}
.grid .v small {font-size: .88rem; font-weight: 600; color: var(--redup);}
.mrh {color: #F87171 !important;} .hjs {color: #4ADE80 !important;}
.syarat {display: flex; align-items: center; gap: .35rem; font-size: .9rem; color: var(--redup);}
.dot {width: 11px; height: 11px; border-radius: 50%; background: var(--line); display: inline-block;}
.dot.ok {background: var(--hijau);}
.aksi {margin-top: .4rem; padding-top: .4rem; border-top: 1px solid var(--line); font-size: .97rem;
       color: var(--redup); line-height: 1.28;}
.aksi b {color: var(--teks);}
.uang {display: flex; gap: .5rem; margin-top: .35rem;}
.uang div {flex: 1; background: var(--card2); border-radius: 10px; padding: .45rem .6rem;
           font-size: .86rem; color: var(--redup);}
.uang b {display: block; font-size: 1.12rem; margin-top: .1rem;}
.pos {background: var(--card); border-radius: 14px; padding: .6rem .85rem; margin-bottom: .45rem;
      display: flex; justify-content: space-between; align-items: center; gap: .6rem;
      border-left: 4px solid var(--line);}
.pos.bahaya {border-left-color: var(--merah);} .pos.aman {border-left-color: var(--hijau);}
.pos.waspada {border-left-color: var(--oranye);} .pos.untung {border-left-color: var(--biru);}
.pos .k {font-weight: 800; font-size: 1.2rem; color: var(--teks);}
.pos .d {color: var(--samar); font-size: .9rem; margin-top: .1rem; line-height: 1.35;}
.st_ {font-size: .92rem; font-weight: 700; text-align: right; line-height: 1.35; white-space: nowrap;}
.st_.bahaya {color: #F87171;} .st_.aman {color: #4ADE80;} .st_.waspada {color: #FBBF24;}
.st_.untung {color: #93C5FD;}
.kecil {color: var(--samar); font-size: .9rem; line-height: 1.4;}
/* Teks bawaan Streamlit sedikit lebih besar */
[data-testid="stCaptionContainer"], .stCaption {font-size: .95rem !important;}
.stButton button p, [data-testid="stBaseButton-segmented_control"] p,
[data-testid="stBaseButton-segmented_controlActive"] p, .stTabs button p {font-size: 1.08rem !important;}
[data-testid="stExpander"] summary p {font-size: 1.02rem !important;}
/* Kartu gaya contoh: putih + semburat warna status, huruf hitam tebal */
.kartu, .pos {--card:#FFFFFF; --card2:#F3F4F6; --line:#E5E7EB; --teks:#0B0F19;
              --redup:#374151; --samar:#6B7280; color: var(--teks);
              box-shadow: 0 2px 10px rgba(0,0,0,.18);}
.pos {background: #FFFFFF;}
.kartu {border-left: none !important; border-radius: 14px; padding: .8rem .95rem .7rem;
        margin-bottom: .6rem; background: linear-gradient(90deg, #FDF1DC 0%, #FFFBF3 100%);}
.kartu.BELI {background: linear-gradient(90deg, #DDF7E6 0%, #F5FDF8 100%);}
.kartu.SIAP, .kartu.TUNGGU {background: linear-gradient(90deg, #E1ECFE 0%, #F6F9FF 100%);}
.kartu.HINDARI {background: linear-gradient(90deg, #EEF0F3 0%, #FAFAFB 100%);}
.kartu .kode {font-size: 1.5rem; font-weight: 800; letter-spacing: -.2px; color: #0B0F19;}
.kartu .no {font-size: .8rem; color: #9CA3AF;}
.kartu .chgk {font-size: 1.1rem; font-weight: 800; white-space: nowrap;}
.kartu .nama {font-size: .86rem; color: #1F2937; margin-top: .05rem;}
.kartu .harga2 {display: flex; justify-content: space-around; text-align: center;
                margin: .5rem 0 .25rem; gap: .5rem;}
.kartu .harga2 .l {font-size: .8rem; color: #374151;}
.kartu .harga2 .v {font-size: 1.55rem; font-weight: 800; letter-spacing: -.5px; color: #0B0F19;
                   line-height: 1.15; font-variant-numeric: tabular-nums;}
.kartu .level2 {display: flex; justify-content: space-around; font-size: .84rem; color: #374151;
                margin-bottom: .25rem;}
.kartu .level2 b {font-size: .95rem;}
.kartu .bawah2 {display: flex; justify-content: space-between; align-items: center; gap: .7rem;
                margin-top: .4rem; padding-top: .5rem; border-top: 1px solid rgba(0,0,0,.1);}
.kartu .badge2 {color: #FFFFFF; font-weight: 800; font-size: .98rem; border-radius: 9px;
                padding: .35rem .75rem; white-space: nowrap; letter-spacing: .3px;}
.kartu .badge2.BELI {background: #1FA34A;}
.kartu .badge2.SIAP, .kartu .badge2.TUNGGU {background: #2563EB;}
.kartu .badge2.PANTAU {background: #D97706;}
.kartu .badge2.HINDARI {background: #9CA3AF;}
.kartu .ket2 {text-align: right; font-size: .8rem; color: #1F2937; line-height: 1.28;}
.kartu .ket2 b {font-size: .88rem; color: #0B0F19; font-weight: 800;}
.kartu .mrh, .pos .mrh {color: #DC2626 !important;}
.kartu .hjs, .pos .hjs {color: #1FA34A !important;}
.kartu .chgk.hjs {color: #22B573 !important;}
.kartu .dot {background: #D1D5DB;} .kartu .dot.ok {background: #1FA34A;}
.kartu .uang div {background: rgba(255,255,255,.7); font-size: .74rem; padding: .35rem .5rem;}
.kartu .uang b {font-size: .92rem;}
.kartu .kecil {font-size: .78rem;}
.kartu .syarat {font-size: .78rem;} .kartu .dot {width: 9px; height: 9px;}
.pos .st_.bahaya {color: #DC2626;} .pos .st_.aman {color: #1FA34A;}
.pos .st_.waspada {color: #D97706;} .pos .st_.untung {color: #2563EB;}
</style>
""", unsafe_allow_html=True)


def rp(x) -> str:
    return f"{x:,.0f}".replace(",", ".")


def rb(x) -> str:
    """Rupiah ringkas: 1.150.000 → Rp1,15 jt; 50.000 → Rp50 rb."""
    a = abs(x)
    s = f"{a / 1e6:,.2f} jt" if a >= 1e6 else f"{a / 1e3:,.0f} rb"
    return ("−" if x < 0 else "+" if x > 0 else "") + "Rp" + s.replace(".", ",")


def pct(a, b) -> str:
    return f"{(a / b - 1) * 100:+.1f}%".replace(".", ",") if b else "-"


def qp_int(nama, default):
    try:
        return max(0, int(float(st.query_params.get(nama, default))))
    except Exception:
        return default


def tgl_id(d) -> str:
    return f"{HARI[d.weekday()][:3]} {d.day} {BULAN[d.month - 1]}"


@st.cache_data(show_spinner=False)
def nama_emiten() -> dict:
    f = FOLDER / "nama_emiten.csv"
    try:
        with open(f, encoding="utf-8") as fh:
            return {r["kode"]: r["nama"] for r in csv.DictReader(fh)}
    except Exception:
        return {}


NAMA = nama_emiten()


def bersih(html: str) -> str:
    return "".join(b.strip() for b in html.splitlines())


def banner(warna, b1, b2=""):
    st.markdown(bersih(f'<div class="banner {warna}"><div class="b1">{b1}</div>'
                       + (f'<div class="b2">{b2}</div>' if b2 else "") + "</div>"),
                unsafe_allow_html=True)


def chips(isi):
    st.markdown(bersih('<div class="ringkas">' + "".join(
        f'<div class="chip"><div class="l">{l}</div><div class="v">{v}</div></div>'
        for l, v in isi) + "</div>"), unsafe_allow_html=True)


def titik(n, total=6):
    return ('<div class="syarat">' + "".join(
        f'<span class="dot{" ok" if i < n else ""}"></span>' for i in range(total))
        + f'&nbsp;{n}/{total} syarat</div>')


def kartu(no, b, sel, info="", syarat_html="", aksi="", uang_html=""):
    """Gaya contoh: kode + % di atas, 2 harga besar di tengah, SL/TP kecil,
    lalu badge status di kiri bawah dan keterangan di kanan bawah.
    sel = 4 tuple (label, nilai_html): 2 pertama harga besar, 2 terakhir SL & TP."""
    kelas_chg = "hjs" if b["chg"] > 0 else "mrh" if b["chg"] < 0 else ""
    nama = NAMA.get(b["kode"], "")
    (l1, v1), (l2, v2), (l3, v3), (l4, v4) = sel
    ikon = "↗ " if b["status"] == "BELI" else ""
    return bersih(f"""
<div class="kartu {b['status']}">
  <div class="atas">
    <div><span class="no">#{no}</span><span class="kode">{b['kode']}</span></div>
    <div class="chgk {kelas_chg}">({f"{b['chg']:+.1f}".replace(".", ",")}%)</div>
  </div>
  <div class="nama">{nama}</div>
  <div class="harga2">
    <div><div class="l">{l1}:</div><div class="v">{v1}</div></div>
    <div><div class="l">{l2}:</div><div class="v">{v2}</div></div>
  </div>
  <div class="level2"><span>{l3} <b>{v3}</b></span><span>{l4} <b>{v4}</b></span></div>
  {uang_html}{syarat_html}
  {f'<div class="kecil" style="margin-top:.3rem;line-height:1.3">{info}</div>' if info else ''}
  <div class="bawah2">
    <div class="badge2 {b['status']}">{ikon}{b['status']}</div>
    <div class="ket2">{aksi}</div>
  </div>
</div>""")


# ---------------- Data ----------------
def daftar_aktif(folder: Path) -> list:
    berkas = []
    for f in folder.glob("*.txt"):
        try:
            berkas.append((dt.date.fromisoformat(f.stem), f))
        except ValueError:
            pass
    if not berkas:
        return []
    berkas.sort()
    hari_ini = dt.datetime.now(WIB).date()
    berlaku = [b for b in berkas if b[0] <= hari_ini]
    return baca_daftar_syariah((berlaku or berkas)[-1][1])


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def peringkat_likuid(kode_tuple):
    data = ambil_banyak(list(kode_tuple), "2mo")
    hasil = {}
    for k, df in data.items():
        df = df.tail(20)
        if len(df) >= 10 and float(df["Close"].iloc[-1]) >= HARGA_MIN:
            hasil[k] = float((df["Close"] * df["Volume"]).mean())
    return sorted(hasil, key=lambda k: -hasil[k])


@st.cache_data(ttl=300, show_spinner=False)
def muat_ihsg():
    return info_ihsg()


@st.cache_data(ttl=600, show_spinner=False)
def muat_harian(kode_tuple):
    return ambil_banyak(list(kode_tuple), "1y")


@st.cache_data(ttl=300, show_spinner=False)
def muat_scalping(kode_tuple):
    def satu(k):
        try:
            return k, ambil(k)
        except Exception:
            return k, None
    with ThreadPoolExecutor(max_workers=8) as ex:
        return {k: v for k, v in ex.map(satu, kode_tuple) if v is not None}


def potensi_scalping(h, liar) -> int:
    """Skor potensi 0–100 untuk scalping: skor intraday 40, volume relatif 35,
    RSI 15m di zona sehat 12,5, harga dekat di atas VWAP 12,5."""
    def b_(x, lo, hi):
        return max(lo, min(hi, x))
    rvol = h.get("RVOL") or 0
    rsi_i = h.get("RSI_i") or 50
    vwap, harga = h.get("VWAP") or 0, h.get("Harga") or 0
    n = 40 * b_(h.get("Skor", 0), 0, 7) / 7
    n += 35 * b_(rvol, 0, 3) / 3
    n += 12.5 * (1 if 50 <= rsi_i <= 65 else 0.5 if 45 <= rsi_i <= 70 else 0)
    jarak = (harga / vwap - 1) * 100 if vwap else -1
    n += 12.5 * (1 if 0 <= jarak <= 1.5 else 0.4 if 1.5 < jarak <= 3 else 0)
    if rvol < 0.8:
        n -= 15
    if liar > LIAR_BATAS:
        n -= 20
    return int(round(b_(n, 0, 100)))


# ---------------- Cek Posisi ----------------
@st.cache_data(ttl=600, show_spinner=False)
def muat_posisi(kode_tuple):
    return ambil_banyak(list(kode_tuple), "6mo")


def baca_posisi(teks: str):
    """Satu saham per baris: KODE lot harga_beli [SL]. Contoh: PTBA 6 2934 2850"""
    hasil, salah = [], []
    for baris in teks.splitlines():
        b = baris.strip()
        if not b:
            continue
        bag = [x for x in re.split(r"[\s;|]+", b) if x]
        try:
            kode = bag[0].upper()
            lot = int(_angka(bag[1]))
            beli = _angka(bag[2])
            sl = _angka(bag[3]) if len(bag) > 3 else None
            if not kode.isalpha() or lot <= 0 or beli <= 0:
                raise ValueError
            hasil.append((kode, lot, beli, sl))
        except (IndexError, ValueError):
            salah.append(b)
    return hasil, salah


def nilai_posisi(kode, lot, beli, sl_user, df):
    d = hitung_indikator(df.astype(float))
    harga = float(d["Close"].iloc[-1])
    atr_ = float(d["ATR"].iloc[-1])
    sl = sl_user or float(bulatkan(max(beli - 1.5 * atr_, beli * (1 - MAKS_SL_POSISI / 100))))
    tp = float(bulatkan(beli + 2 * (beli - sl), ke_bawah=False))
    modal_ = beli * lot * 100 * 1.0015
    pl = harga * lot * 100 * 0.9975 - modal_
    if harga <= sl:
        kls, st_ = "bahaya", f"🔴 Di bawah SL {rp(sl)}<br>JUAL besok pagi"
    elif harga >= tp:
        kls, st_ = "untung", f"🔵 Sudah lewat TP {rp(tp)}<br>Ambil untung"
    elif harga < beli and (harga - sl) < 0.5 * atr_:
        kls, st_ = "waspada", f"🟠 Dekat SL {rp(sl)}<br>Pastikan Auto Order SL"
    else:
        kls, st_ = "aman", f"🟢 Aman<br>SL {rp(sl)} · TP {rp(tp)}"
    return {"kode": kode, "lot": lot, "beli": beli, "harga": harga, "sl": sl, "tp": tp,
            "pl": pl, "plp": pl / modal_ * 100, "kls": kls, "st": st_,
            "sl_sendiri": sl_user is not None, "tgl": d.index[-1].date()}


def tab_cek_posisi():
    st.markdown('<div class="h2">Saham yang sedang dipegang</div>', unsafe_allow_html=True)
    awal = st.query_params.get("pos", "").replace("~", "\n")
    teks = st.text_area(
        "Posisi", awal, height=110, label_visibility="collapsed",
        placeholder="Satu saham per baris: KODE lot harga_beli [SL]\nPTBA 6 2934 2850\nUNVR 10 1672")
    st.caption("Format: **KODE lot harga beli**, boleh ditambah **SL** Anda sendiri. Tanpa SL, "
               "app memakai SL acuan (1,5x ATR, paling jauh 8%). Ketuk di luar kotak untuk "
               "menyimpan.")
    simpan = "~".join(x.strip() for x in teks.splitlines() if x.strip())
    if simpan != st.query_params.get("pos", ""):
        st.query_params["pos"] = simpan
    posisi, salah = baca_posisi(teks)
    if salah:
        st.warning("Baris tidak terbaca: " + " · ".join(salah))
    if not posisi:
        banner("abu", "Belum ada posisi", "Isi saham yang Anda pegang untuk dicek terhadap SL & TP.")
        return
    with st.spinner("Mengambil harga terakhir..."):
        data = muat_posisi(tuple(sorted({p[0] for p in posisi})))
    hasil = []
    for kode, lot, beli, sl in posisi:
        if kode not in data or len(data[kode]) < 20:
            st.warning(f"{kode}: data harga tidak ditemukan.")
            continue
        hasil.append(nilai_posisi(kode, lot, beli, sl, data[kode]))
    if not hasil:
        return
    n_bahaya = sum(h["kls"] == "bahaya" for h in hasil)
    total = sum(h["pl"] for h in hasil)
    if n_bahaya:
        banner("merah", f"🔴 {n_bahaya} saham sudah di bawah SL",
               "Jual besok pagi. Menahan setelah SL tembus = berharap, bukan rencana.")
    else:
        banner("hijau", "🟢 Semua posisi masih di atas SL",
               "Pastikan setiap saham punya DUA Auto Order di Stockbit: SL dan TP.")
    chips([("Data", tgl_id(max(h["tgl"] for h in hasil))), ("Posisi", f"{len(hasil)} saham"),
           ("Untung/rugi", rb(total))])
    for h in sorted(hasil, key=lambda h: ["bahaya", "waspada", "untung", "aman"].index(h["kls"])):
        warna = "hjs" if h["pl"] > 0 else "mrh"
        st.markdown(bersih(f"""
<div class="pos {h['kls']}">
  <div><div class="k">{h['kode']} <span class="{warna}" style="font-size:.8rem">
       {h['plp']:+.1f}%</span></div>
    <div class="d">{h['lot']} lot @{rp(h['beli'])} · sekarang {rp(h['harga'])}<br>
       {rb(h['pl'])}{' · SL Anda' if h['sl_sendiri'] else ' · SL acuan'}</div></div>
  <div class="st_ {h['kls']}">{h['st']}</div>
</div>"""), unsafe_allow_html=True)
    st.caption("SL acuan dipakai bila Anda tidak mengisi SL. TP = 2x jarak SL. Harga dari "
               "penutupan terakhir (data Yahoo, bisa tertunda).")


# ---------------- Kepala halaman ----------------
st.markdown('<p class="judul">📈 Sinyal Syariah</p>'
            '<p class="subjudul">Swing harian · 60 saham DES terlikuid</p>',
            unsafe_allow_html=True)

PILIHAN = ["Harian", "Scalping", "Cek Posisi"]
KUNCI = {"harian": 0, "scalping": 1, "posisi": 2}
awal = PILIHAN[KUNCI.get(st.query_params.get("mode", "harian"), 0)]
if hasattr(st, "segmented_control"):
    mode = st.segmented_control("Mode", PILIHAN, default=awal, label_visibility="collapsed")
else:
    mode = st.radio("Mode", PILIHAN, index=PILIHAN.index(awal), horizontal=True,
                    label_visibility="collapsed")
mode = mode or awal
try:
    st.query_params["mode"] = list(KUNCI)[PILIHAN.index(mode)]
except Exception:
    pass

modal = qp_int("modal", 5_000_000)
kas = qp_int("kas", 1_500_000)
dana = max(0, kas - modal * CADANGAN / 100)
sekarang = dt.datetime.now(WIB)

if mode == "Cek Posisi":
    tab_cek_posisi()
else:
    scalping = mode == "Scalping"
    if st.button("🔄 Muat ulang data", use_container_width=True):
        muat_ihsg.clear()
        (muat_scalping if scalping else muat_harian).clear()
        st.rerun()

    SYARIAH = daftar_aktif(FOLDER / "des") or daftar_aktif(FOLDER)
    if not SYARIAH:
        st.error("Daftar saham syariah belum ada di folder daftar_syariah.")
        st.stop()
    with st.spinner("Menyaring saham syariah paling likuid (pertama kali ±1–2 menit)..."):
        try:
            likuid = peringkat_likuid(tuple(SYARIAH))
        except Exception:
            likuid = []
    if not likuid:
        st.error("Data harga gagal dimuat. Coba muat ulang beberapa saat lagi.")
        st.stop()

    ihsg = None
    try:
        ihsg = muat_ihsg()
        lemah = bool(ihsg["bawah_ema20"])
        ihsg_txt = f'{rp(ihsg["harga"])} ({ihsg["chg"]:+.2f}%)'
    except Exception:
        lemah, ihsg_txt = False, "-"

    # ================= HARIAN =================
    if not scalping:
        with st.spinner("Menghitung sinyal Harian..."):
            semua = muat_harian(tuple(likuid[:N_HARIAN]))
            baris = nilai_harian(semua, lemah)
        if not baris:
            st.info("Belum ada data sinyal. Coba muat ulang.")
            st.stop()
        tgl = max(b["tgl"] for b in baris).date()
        sementara = (tgl == sekarang.date() and sekarang.weekday() < 5
                     and dt.time(9, 0) <= sekarang.time() < dt.time(16, 15))
        n_beli = sum(b["status"] == "BELI" for b in baris)
        n_siap = sum(b["status"] == "SIAP" for b in baris)

        if sementara:
            banner("abu", "⏳ Bursa masih buka",
                   "Data masih sementara. Keputusan final setelah 16:15 — buka lagi malam ini.")
        elif n_beli:
            banner("hijau", f"🟢 {n_beli} saham BELI besok pagi",
                   "Beli di harga pembukaan, lalu langsung pasang Auto Order SL dan TP.")
        elif lemah:
            banner("merah", "🔴 Hari ini: JANGAN BELI",
                   f"IHSG {ihsg_txt} di bawah EMA20 → pasar lemah. Simpan kas, cek lagi besok malam.")
        else:
            banner("oranye", "🟠 Belum ada BELI",
                   "Pasar sehat, tapi belum ada saham yang memantul di harga wajar. Cek lagi "
                   "besok malam.")
        chips([("Data", tgl_id(tgl)), ("BELI · SIAP", f"{n_beli} · {n_siap}"),
               ("IHSG", ihsg_txt)])

        tampil = baris[:JUMLAH_TAMPIL]
        judul_ada = False
        for no, b in enumerate(tampil, 1):
            info = (f"Potensi {b['potensi']}/100 · Tren {b['tren']}/8 · RS "
                    f"{b['rs'] if b['rs'] is not None else '-'} · Volume {b['vol']:.1f}x"
                    + (" · ⚠️ tambang" if b["tambang"] else ""))
            ea = b.get("early", {})
            if ea:
                tanda = lambda k: "✓" if ea.get(k) else "✗"
                info += (f"<br>Info Early {b['early_n']}/4: Higher low {tanda('hl')} · EMA9↑ {tanda('ema9')}"
                         f" · RSI↑ {tanda('rsi')} · OBV↑ {tanda('obv')}")
            if b["status"] == "BELI":
                if no == 1:
                    st.markdown('<div class="h2">Beli besok pagi</div>', unsafe_allow_html=True)
                rugi_lot = (b["beli"] - b["sl"]) * 100 + b["beli"] * 100 * 0.004
                lot_r = math.floor(modal * RISIKO / 100 / rugi_lot) if rugi_lot > 0 else 0
                lot_d = math.floor(min(dana, modal * MAKS_SAHAM / 100) / (b["beli"] * 100 * 1.0015))
                lot = max(0, min(lot_r, lot_d))
                rugi = -(b["beli"] * 1.0015 - b["sl"] * 0.9975) * 100 * lot
                untung = (b["tp"] * 0.9975 - b["beli"] * 1.0015) * 100 * lot
                sel = [("Harga Sekarang", f"Rp {rp(b['harga'])}"),
                       ("Harga Beli", f"Rp {rp(b['beli'])}"),
                       ("Stop Loss", f'<span class="mrh">{rp(b["sl"])}</span> '
                                     f'<small>{pct(b["sl"], b["beli"])}</small>'),
                       ("Take Profit", f'<span class="hjs">{rp(b["tp"])}</span> '
                                       f'<small>{pct(b["tp"], b["beli"])}</small>')]
                uang = (f'<div class="uang"><div>Jumlah<b>{lot} lot</b></div>'
                        f'<div>Rugi maks<b class="mrh">{rb(rugi)}</b></div>'
                        f'<div>Untung target<b class="hjs">{rb(untung)}</b></div></div>'
                        if lot else "")
                info += " · Harga buka di atas TP / di bawah SL → batal"
                aksi = ("Beli pada:<br><b>Buka besok pagi</b>" if lot else
                        "Lewati:<br><b>Dana/risiko kurang 1 lot</b>")
                st.markdown(kartu(no, b, sel, info=info, aksi=aksi, uang_html=uang),
                            unsafe_allow_html=True)
                if lot:
                    batas = (dt.datetime.combine(tgl, dt.time()) + dt.timedelta(days=14)).date()
                    st.code(f"{b['kode']}  BELI {lot} lot di harga pembukaan besok (±{rp(b['beli'])})\n"
                            f"Setelah match → pasang Auto Order:\n"
                            f"  SL  {rp(b['sl'])}  ({lot} lot)\n"
                            f"  TP  {rp(b['tp'])}  ({lot} lot)\n"
                            f"Belum kena s/d {batas:%d-%m} → jual", language=None)
            else:
                if not judul_ada:
                    st.markdown('<div class="h2">Calon terkuat — belum dibeli</div>',
                                unsafe_allow_html=True)
                    judul_ada = True
                siap = b["status"] == "SIAP"
                sel = [("Harga Sekarang", f"Rp {rp(b['harga'])}"),
                       ("Zona Antre" if siap else "Zona Tunggu", f"Rp {rp(b['beli'])}"),
                       ("Stop Loss", f'<span class="mrh">{rp(b["sl"])}</span>'),
                       ("Take Profit", f'<span class="hjs">{rp(b["tp"])}</span>')]
                aksi = (f"Jangan beli dulu:<br><b>{b['catatan']}</b>" if siap
                        else f"Belum beli:<br><b>{b['catatan']}</b>")
                st.markdown(kartu(no, b, sel, info=info, syarat_html=titik(b["_lolos"]),
                                  aksi=aksi), unsafe_allow_html=True)
        st.caption("BELI = harga sudah memantul dan masih di harga wajar → beli di harga buka "
                   "besok, TP 2x risiko (backtest 3 tahun +2,86%/transaksi; 1 tahun terakhir "
                   "+2,53%). SIAP & PANTAU = belum boleh dibeli.")

    # ================= SCALPING =================
    else:
        kode_s = tuple(likuid[:N_SCALPING])
        with st.spinner(f"Mengambil data 15 menit {len(kode_s)} saham..."):
            data = muat_scalping(kode_s)
        hasil = []
        for k, (d, i) in data.items():
            try:
                h = analisis(k, d, i, modal, RISIKO, ihsg=ihsg,
                             dana=max(0, min(dana, modal * MAKS_SAHAM / 100)))
            except Exception:
                continue
            if h.get("Status") not in ("BELI", "TUNGGU", "PANTAU", "HINDARI"):
                continue
            liar = gerak_liar(d) if d is not None and len(d) > 2 else 0.0
            catatan = h.get("Catatan", "")
            if liar > LIAR_BATAS and h["Status"] in ("BELI", "TUNGGU"):
                h["Status"] = "PANTAU"
                catatan = f"saham liar ±{liar:.0f}%/hari"
            hasil.append({
                "kode": k, "status": h["Status"], "harga": h["Harga"], "chg": h["Chg%"],
                "beli": h["_entry"], "sl": h["Stop"], "tp": h["TP1"], "lot": h["Lot"],
                "catatan": catatan, "data": h.get("Data", ""),
                "potensi": potensi_scalping(h, liar),
                "info": (f"Skor {h['Skor']} · VWAP {rp(h['VWAP'])} · RSI {h['RSI_i']:.0f}"
                         + (" · ⚠️ tambang" if k in TAMBANG else "")),
            })
        urut = {"BELI": 0, "TUNGGU": 1, "PANTAU": 2, "HINDARI": 3}
        hasil.sort(key=lambda b: (urut[b["status"]], -b["potensi"]))
        if not hasil:
            st.info("Data 15 menit belum tersedia. Coba muat ulang.")
            st.stop()
        buka = sekarang.weekday() < 5 and dt.time(9, 0) <= sekarang.time() <= dt.time(16, 0)
        n_beli = sum(b["status"] == "BELI" for b in hasil)
        if not buka:
            banner("abu", "⏸️ Bursa tutup",
                   "Sinyal scalping hanya berlaku saat jam bursa. Kartu di bawah = posisi sesi "
                   "terakhir, bukan untuk order besok.")
        elif lemah:
            banner("merah", "🔴 Jangan scalping", f"IHSG {ihsg_txt} di bawah EMA20 → pasar lemah.")
        elif n_beli:
            banner("hijau", f"🟢 {n_beli} saham BELI scalping",
                   "Antre di harga Entry (berlaku 1 jam), TP +1%, jual sebelum 15:45.")
        else:
            banner("oranye", "🟠 Belum ada BELI scalping", "Tunggu, cek lagi 15–30 menit lagi.")
        chips([("Data 15m", str(hasil[0]["data"]) or "-"), ("BELI", str(n_beli)),
               ("IHSG", ihsg_txt)])
        for no, b in enumerate(hasil[:JUMLAH_TAMPIL], 1):
            sel = [("Harga Sekarang", f"Rp {rp(b['harga'])}"), ("Antre Beli", f"Rp {rp(b['beli'])}"),
                   ("Stop Loss", f'<span class="mrh">{rp(b["sl"])}</span>'),
                   ("Take Profit", f'<span class="hjs">{rp(b["tp"])}</span>')]
            if b["status"] == "BELI":
                aksi = (f"Antre beli sekarang:<br><b>{b['lot']} lot · 1 jam</b>" if b["lot"] > 0
                        else "Lewati:<br><b>Dana/risiko kurang 1 lot</b>")
                b["info"] += " · Tidak match 1 jam → batal · belum kena s/d 15:45 → jual"
            elif b["status"] == "TUNGGU":
                aksi = f"Hampir:<br><b>{b['catatan']}</b>"
            else:
                aksi = f"Belum beli:<br><b>{b['catatan'] or 'skor belum cukup'}</b>"
            st.markdown(kartu(no, b, sel, info=f"Potensi {b['potensi']}/100 · " + b["info"],
                              aksi=aksi), unsafe_allow_html=True)
        st.caption("Scalping: antre di VWAP/EMA9, TP +1% semua lot, SL wajib, tidak menginap. "
                   "Backtest 60 hari tipis — pakai lot kecil.")

# ---------------- Pengaturan modal ----------------
with st.expander("⚙️ Modal (untuk hitung lot)"):
    m = st.number_input("Total modal (Rp)", 500_000, 10_000_000_000, max(modal, 500_000),
                        100_000, format="%d")
    k_ = st.number_input("Kas tersedia (Rp)", 0, 10_000_000_000, kas, 100_000, format="%d")
    if (m, k_) != (modal, kas):
        st.query_params["modal"], st.query_params["kas"] = str(int(m)), str(int(k_))
        st.rerun()
    st.caption(f"Cadangan kas {CADANGAN}% · maks {MAKS_SAHAM}% modal per saham · rugi maks "
               f"{RISIKO:.0f}% modal per transaksi. Dana boleh dipakai: Rp {rp(dana)}")

with st.expander("📲 Pasang di layar utama HP"):
    st.markdown("Chrome: ketuk **⋮** → **Tambahkan ke layar utama**. App terbuka seperti "
                "aplikasi biasa. Simpan setelah mengisi Modal & Cek Posisi agar isinya ikut "
                "tersimpan.")

try:
    st.page_link("lengkap.py", label="Buka Versi lengkap (tabel, grafik, Backtest)", icon="📊",
                 use_container_width=True)
except Exception:
    st.caption("Tabel lengkap & Backtest: menu » kiri atas → Versi lengkap.")
st.caption("Bukan ajakan jual/beli; selalu cek ulang sebelum transaksi.")
