"""
beranda.py — tampilan HP: 6 saham dengan sinyal beli paling kuat, mode Harian & Scalping.
Setelan terkunci di hasil backtest terbaik (lihat harian.py & intraday.py).
"""
import datetime as dt
import importlib
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

for _m in ("sinyal", "trend", "intraday", "backtest", "harian"):
    if _m in sys.modules:
        importlib.reload(sys.modules[_m])

from harian import nilai_harian  # noqa: E402
from intraday import TAMBANG, ambil, analisis, info_ihsg  # noqa: E402
from sinyal import ambil_banyak, baca_daftar_syariah  # noqa: E402
from trend import LIAR_BATAS, gerak_liar  # noqa: E402

WIB = ZoneInfo("Asia/Jakarta")
FOLDER = Path(__file__).parent / "daftar_syariah"
JUMLAH_TAMPIL = 6
N_HARIAN, N_SCALPING, HARGA_MIN = 60, 30, 100
CADANGAN, MAKS_SAHAM, RISIKO = 15, 25, 1.0          # % modal (aturan Manajemen Modal)
HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]


# ---------------- Gaya kartu ----------------
st.markdown("""
<style>
.block-container {padding-top: 4.5rem; padding-bottom: 3rem; max-width: 560px;}
.judul {font-size: 1.9rem; font-weight: 800; margin: .4rem 0 0; line-height: 1.25; padding-top: .2rem;}
.subjudul {color: #8a94a6; font-size: .9rem; margin: .2rem 0 .6rem;}
.ihsg {border-radius: 12px; padding: .55rem .8rem; font-size: .88rem; margin-bottom: .6rem;
       font-weight: 600;}
.ihsg.ok {background: #e8f8ee; color: #14692f;}
.ihsg.lemah {background: #fdeaea; color: #a11d1d;}
.kartu {border-radius: 18px; padding: 1rem 1.1rem .9rem; margin-bottom: .9rem; color: #111827;
        box-shadow: 0 1px 4px rgba(0,0,0,.08); border: 1px solid rgba(0,0,0,.05);}
.kartu.BELI {background: linear-gradient(135deg, #dff7e8 0%, #ffffff 70%);}
.kartu.SIAP, .kartu.TUNGGU {background: linear-gradient(135deg, #e3edff 0%, #ffffff 70%);}
.kartu.PANTAU {background: linear-gradient(135deg, #fff1d6 0%, #ffffff 70%);}
.kartu.HINDARI {background: linear-gradient(135deg, #f0f0f0 0%, #ffffff 70%);}
.atas {display: flex; justify-content: space-between; align-items: baseline;}
.kode {font-size: 1.45rem; font-weight: 800; letter-spacing: .3px;}
.no {color: #9ca3af; font-size: .85rem; font-weight: 600; margin-right: .35rem;}
.chg {font-weight: 700; font-size: 1rem;}
.naik {color: #16a34a;} .turun {color: #dc2626;} .datar {color: #6b7280;}
.info {color: #6b7280; font-size: .8rem; margin-top: .1rem;}
.harga {display: flex; justify-content: space-around; text-align: center; margin: .7rem 0 .5rem;}
.harga .lbl {color: #6b7280; font-size: .78rem;}
.harga .val {font-size: 1.45rem; font-weight: 800;}
.level {display: flex; justify-content: space-around; font-size: .85rem; color: #374151;
        padding-bottom: .6rem; border-bottom: 1px solid rgba(0,0,0,.08);}
.bawah {display: flex; justify-content: space-between; align-items: center; margin-top: .6rem;
        gap: .6rem;}
.badge {color: white; font-weight: 800; border-radius: 10px; padding: .4rem .8rem;
        font-size: .95rem; white-space: nowrap;}
.badge.BELI {background: #16a34a;} .badge.SIAP, .badge.TUNGGU {background: #2563eb;}
.badge.PANTAU {background: #d97706;} .badge.HINDARI {background: #6b7280;}
.ket {text-align: right; font-size: .8rem; color: #374151; line-height: 1.25;}
.ket b {font-size: .9rem;}
.lot {margin-top: .5rem; font-size: .82rem; background: rgba(22,163,74,.1); color: #14692f;
      border-radius: 8px; padding: .35rem .6rem; font-weight: 600;}
.kosong {background: #f3f4f6; color: #374151; border-radius: 12px; padding: .7rem .9rem;
         font-size: .9rem; margin-bottom: .8rem;}
</style>
""", unsafe_allow_html=True)


def rp(x) -> str:
    return f"{x:,.0f}".replace(",", ".")


def pct(a, b) -> str:
    return f"{(a / b - 1) * 100:+.1f}%".replace(".", ",") if b else "-"


def qp_int(nama, default):
    try:
        return max(0, int(float(st.query_params.get(nama, default))))
    except Exception:
        return default


def kartu(no, b, harga_beli_lbl, ket_html, lot_html=""):
    kelas_chg = "naik" if b["chg"] > 0 else "turun" if b["chg"] < 0 else "datar"
    info = b.get("info", "")
    html = f"""
<div class="kartu {b['status']}">
  <div class="atas">
    <div><span class="no">#{no}</span><span class="kode">{b['kode']}</span></div>
    <div class="chg {kelas_chg}">({b['chg']:+.1f}%)</div>
  </div>
  <div class="info">{info}</div>
  <div class="harga">
    <div><div class="lbl">Harga Sekarang</div><div class="val">Rp {rp(b['harga'])}</div></div>
    <div><div class="lbl">{harga_beli_lbl}</div><div class="val">Rp {rp(b['beli'])}</div></div>
  </div>
  <div class="level">
    <span>🛑 SL <b>{rp(b['sl'])}</b> ({pct(b['sl'], b['beli'])})</span>
    <span>🎯 TP <b>{rp(b['tp'])}</b> ({pct(b['tp'], b['beli'])})</span>
  </div>
  <div class="bawah">
    <div class="badge {b['status']}">{'📈 ' if b['status'] == 'BELI' else ''}{b['status']}</div>
    <div class="ket">{ket_html}</div>
  </div>
  {lot_html}
</div>"""
    return "".join(baris.strip() for baris in html.splitlines())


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
    """Skor potensi 0–100 untuk scalping: skor intraday 35, volume relatif 25,
    kekuatan vs IHSG 20, RSI 15m di zona sehat 10, harga dekat di atas VWAP 10."""
    def b_(x, lo, hi):
        return max(lo, min(hi, x))
    rvol = h.get("RVOL") or 0
    rs = h.get("vs IHSG")
    rsi_i = h.get("RSI_i") or 50
    vwap, harga = h.get("VWAP") or 0, h.get("Harga") or 0
    n = 35 * b_(h.get("Skor", 0), 0, 7) / 7
    n += 25 * b_(rvol, 0, 3) / 3
    n += 20 * ((b_(rs, -2, 3) + 2) / 5 if rs is not None else 0.4)
    n += 10 * (1 if 50 <= rsi_i <= 65 else 0.5 if 45 <= rsi_i <= 70 else 0)
    jarak = (harga / vwap - 1) * 100 if vwap else -1
    n += 10 * (1 if 0 <= jarak <= 1.5 else 0.4 if 1.5 < jarak <= 3 else 0)
    if rvol < 0.8:
        n -= 15
    if liar > LIAR_BATAS:
        n -= 20
    return int(round(b_(n, 0, 100)))


# ---------------- Kepala halaman ----------------
st.markdown('<p class="judul">📈 Sinyal Syariah</p>'
            '<p class="subjudul">6 saham dengan sinyal beli paling kuat</p>',
            unsafe_allow_html=True)

PILIHAN = ["📅 Harian", "⚡ Scalping"]
awal = PILIHAN[1] if st.query_params.get("mode") == "scalping" else PILIHAN[0]
if hasattr(st, "segmented_control"):
    mode = st.segmented_control("Mode", PILIHAN, default=awal, label_visibility="collapsed")
else:
    mode = st.radio("Mode", PILIHAN, index=PILIHAN.index(awal), horizontal=True,
                    label_visibility="collapsed")
mode = mode or awal
scalping = mode == PILIHAN[1]
try:
    st.query_params["mode"] = "scalping" if scalping else "harian"
except Exception:
    pass

if st.button("🔄 Refresh", use_container_width=True):
    muat_ihsg.clear()
    (muat_scalping if scalping else muat_harian).clear()
    st.rerun()

modal = qp_int("modal", 5_000_000)
kas = qp_int("kas", 1_500_000)
dana = max(0, kas - modal * CADANGAN / 100)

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
    st.error("Data harga gagal dimuat. Coba Refresh beberapa saat lagi.")
    st.stop()

ihsg = None
try:
    ihsg = muat_ihsg()
    lemah = bool(ihsg["bawah_ema20"])
    st.markdown(
        f'<div class="ihsg {"lemah" if lemah else "ok"}">IHSG {rp(ihsg["harga"])} '
        f'({ihsg["chg"]:+.2f}%) · '
        + ("di bawah EMA20 → pasar lemah, tidak ada BELI baru" if lemah
           else "di atas EMA20 → pasar sehat") + "</div>", unsafe_allow_html=True)
except Exception:
    lemah = False
    st.caption("IHSG gagal dimuat; filter IHSG dilewati.")

sekarang = dt.datetime.now(WIB)

# ================= HARIAN =================
if not scalping:
    with st.spinner("Menghitung sinyal Harian..."):
        semua = muat_harian(tuple(likuid[:N_HARIAN]))
        baris = nilai_harian(semua, lemah)
    if not baris:
        st.info("Belum ada data sinyal. Coba Refresh.")
        st.stop()
    tgl = max(b["tgl"] for b in baris).date()
    sementara = (tgl == sekarang.date() and sekarang.weekday() < 5
                 and dt.time(9, 0) <= sekarang.time() < dt.time(16, 15))
    n_beli = sum(b["status"] == "BELI" for b in baris)
    st.caption(f"Data penutupan {HARI[tgl.weekday()]} {tgl:%d-%m-%Y}"
               + (" · SEMENTARA, final setelah 16:15" if sementara else "")
               + f" · {len(semua)} saham DES terlikuid")
    if n_beli == 0:
        st.markdown('<div class="kosong">✅ <b>Tidak ada BELI malam ini.</b> Kartu di bawah '
                    'adalah calon terkuat, belum untuk dibeli.</div>', unsafe_allow_html=True)

    html = []
    for no, b in enumerate(baris[:JUMLAH_TAMPIL], 1):
        b["info"] = (f"Potensi <b>{b['potensi']}</b>/100 · Tren {b['tren']}/8 · RS {b['rs'] if b['rs'] is not None else '-'} · "
                     f"Volume {b['vol']:.1f}x" + (" · ⚠️ tambang" if b["tambang"] else ""))
        lot_html = ""
        if b["status"] == "BELI":
            label = "Harga Beli (±buka)"
            ket = "Beli pada:<br><b>Buka besok pagi</b>"
            rugi_lot = (b["beli"] - b["sl"]) * 100 + b["beli"] * 100 * 0.004
            lot_r = math.floor(modal * RISIKO / 100 / rugi_lot) if rugi_lot > 0 else 0
            lot_d = math.floor(min(dana, modal * MAKS_SAHAM / 100) / (b["beli"] * 100 * 1.0015))
            lot = max(0, min(lot_r, lot_d))
            batas = (dt.datetime.combine(tgl, dt.time()) + dt.timedelta(days=14)).date()
            lot_html = (f'<div class="lot">Beli {lot} lot (≈Rp {rp(lot * b["beli"] * 100)}) · '
                        f'pasang SL & TP setelah match · belum kena s/d ±{batas:%d-%m} → jual</div>'
                        if lot > 0 else
                        '<div class="lot">Dana/risiko tidak cukup untuk 1 lot — lewati.</div>')
        elif b["status"] == "SIAP":
            label = "Zona Antre"
            ket = f"<b>Jangan beli dulu</b><br>{b['catatan']}"
        else:
            label = "Zona Tunggu"
            ket = f"<b>Belum beli</b><br>{b['catatan']}"
        html.append(kartu(no, b, label, ket, lot_html))
    st.markdown("".join(html), unsafe_allow_html=True)
    st.caption("BELI hijau = pantulan terkonfirmasi, beli di harga buka besok, TP 2x risiko "
               "(backtest terbaik +1,9%/transaksi). Harga buka di atas TP / di bawah SL → batal. "
               "SIAP biru & PANTAU kuning = belum boleh dibeli.")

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
            "skor": h["Skor"], "rs": h.get("vs IHSG"), "catatan": catatan,
            "info": (f"Skor {h['Skor']} · VWAP {rp(h['VWAP'])} · RSI {h['RSI_i']:.0f}"
                     + (f" · vs IHSG {h['vs IHSG']:+.1f}%" if h.get("vs IHSG") is not None else "")
                     + (" · ⚠️ tambang" if k in TAMBANG else "")),
            "data": h.get("Data", ""),
            "potensi": potensi_scalping(h, liar),
        })
        hasil[-1]["info"] = f"Potensi <b>{hasil[-1]['potensi']}</b>/100 · " + hasil[-1]["info"]
    urut = {"BELI": 0, "TUNGGU": 1, "PANTAU": 2, "HINDARI": 3}
    hasil.sort(key=lambda b: (urut[b["status"]], -b["potensi"]))
    if not hasil:
        st.info("Data 15 menit belum tersedia. Coba Refresh.")
        st.stop()

    buka = (sekarang.weekday() < 5 and dt.time(9, 0) <= sekarang.time() <= dt.time(16, 0))
    st.caption(f"Data 15 menit terakhir: {hasil[0]['data']} (tertunda ±15 menit)"
               + ("" if buka else " · bursa TUTUP, ini posisi sesi terakhir"))
    if not any(b["status"] == "BELI" for b in hasil):
        st.markdown('<div class="kosong">⏸️ <b>Tidak ada BELI scalping saat ini.</b> '
                    'Kartu di bawah adalah calon terkuat.</div>', unsafe_allow_html=True)

    html = []
    for no, b in enumerate(hasil[:JUMLAH_TAMPIL], 1):
        lot_html = ""
        if b["status"] == "BELI":
            ket = "Antre beli sekarang<br><b>berlaku 1 jam</b>"
            lot_html = (f'<div class="lot">Antre {b["lot"]} lot @{rp(b["beli"])} · tidak match '
                        f'1 jam → batal · belum kena s/d 15:45 → jual</div>' if b["lot"] > 0 else
                        '<div class="lot">Dana/risiko tidak cukup untuk 1 lot — lewati.</div>')
        elif b["status"] == "TUNGGU":
            ket = f"<b>Hampir</b><br>{b['catatan']}"
        else:
            ket = f"<b>Belum beli</b><br>{b['catatan'] or 'skor belum cukup'}"
        html.append(kartu(no, b, "Antre Beli", ket, lot_html))
    st.markdown("".join(html), unsafe_allow_html=True)
    st.caption("BELI hijau = antre di VWAP/EMA9, TP +1% semua lot, SL wajib. Tidak menginap. "
               "Backtest 60 hari tipis (+0,25%/transaksi): pakai lot kecil.")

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
                "aplikasi biasa. Simpan setelah mengisi Modal agar angka modal ikut tersimpan.")

st.caption("Tabel lengkap & Backtest: menu ☰ kiri atas → Versi lengkap. "
           "Bukan ajakan jual/beli; selalu cek ulang sebelum transaksi.")
