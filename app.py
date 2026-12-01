"""
app.py — Dashboard Sinyal Saham
Jalankan:  streamlit run app.py
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from pathlib import Path

from sinyal import ambil_banyak, analisa, baca_daftar_syariah

st.set_page_config(page_title="Dashboard Sinyal Saham Syariah", page_icon="📈", layout="wide")
st.title("📈 Dashboard Sinyal Saham Syariah")

import datetime as dt

# Folder berisi daftar per periode. Nama file = tanggal efektif, mis. 2026-12-01.txt
FOLDER = Path(__file__).parent / "daftar_syariah"
FOLDER.mkdir(exist_ok=True)
LAMA = Path(__file__).parent / "syariah.txt"                 # pindahkan file versi lama
if LAMA.exists() and not any(FOLDER.glob("*.txt")):
    (FOLDER / "2026-06-02.txt").write_text(LAMA.read_text())

HARI_INI = dt.date.today()


def periode_berikut(tgl: dt.date) -> dt.date:
    """Tanggal efektif berikutnya: 1 Juni atau 1 Desember."""
    if tgl < dt.date(tgl.year, 6, 1):
        return dt.date(tgl.year, 6, 1)
    if tgl < dt.date(tgl.year, 12, 1):
        return dt.date(tgl.year, 12, 1)
    return dt.date(tgl.year + 1, 6, 1)


def daftar_aktif(folder=None):
    """Pilih file dengan tanggal efektif terbaru yang sudah berlaku hari ini."""
    berkas = []
    for f in (folder or FOLDER).glob("*.txt"):
        try:
            berkas.append((dt.date.fromisoformat(f.stem), f))
        except ValueError:
            pass
    berlaku = sorted([b for b in berkas if b[0] <= HARI_INI])
    menunggu = sorted([b for b in berkas if b[0] > HARI_INI])
    return (berlaku[-1] if berlaku else None), menunggu


def qp_int(nama, default, lo, hi):
    """Ambil angka tersimpan di alamat halaman (agar tidak perlu ketik ulang)."""
    try:
        v = int(float(st.query_params.get(nama, default)))
    except Exception:
        v = int(default)
    return max(lo, min(hi, v))


def qp_set(**nilai):
    try:
        for k, v in nilai.items():
            if st.query_params.get(k) != str(v):
                st.query_params[k] = str(v)
    except Exception:
        pass


# ---------- Sidebar ----------
with st.sidebar:
    st.header("Daftar Syariah")
    with st.expander("Unggah daftar periode baru"):
        tgl_efektif = st.date_input("Tanggal mulai berlaku",
                                    periode_berikut(HARI_INI))
        unggah = st.file_uploader("File Excel/CSV/TXT dari IDX atau OJK",
                                  type=["xlsx", "xls", "csv", "txt"])
        if unggah:
            baru = baca_daftar_syariah(unggah)
            if baru:
                (FOLDER / f"{tgl_efektif.isoformat()}.txt").write_text("\n".join(baru))
                st.success(f"{len(baru)} saham disimpan, berlaku mulai "
                           f"{tgl_efektif:%d-%m-%Y}")

    aktif, menunggu = daftar_aktif()
    if not aktif and menunggu:                       # cadangan: pakai daftar terdekat
        aktif = menunggu.pop(0)
        st.warning("Belum ada daftar yang berlaku hari ini, sementara memakai "
                   f"daftar {aktif[0]:%d-%m-%Y}.")
    if aktif:
        tgl_aktif, file_aktif = aktif
        SYARIAH = baca_daftar_syariah(file_aktif)
        batas = periode_berikut(tgl_aktif)
        st.caption(f"{len(SYARIAH)} saham • berlaku sejak {tgl_aktif:%d-%m-%Y}")
        if HARI_INI >= batas:
            st.error(f"Daftar sudah kedaluwarsa sejak {batas:%d-%m-%Y}. "
                     "Unggah daftar periode terbaru.")
        elif (batas - HARI_INI).days <= 14 and not menunggu:
            st.warning(f"Periode baru mulai {batas:%d-%m-%Y}. "
                       "Siapkan daftar barunya.")
    else:
        SYARIAH = []
        st.error("Belum ada daftar yang berlaku.")
    for tgl, _ in menunggu:
        st.info(f"Daftar baru siap, otomatis aktif {tgl:%d-%m-%Y}")

    # Daftar Efek Syariah lengkap (OJK) untuk cek status syariah & pilihan "DES likuid"
    des_aktif, _ = daftar_aktif(FOLDER / "des")
    SYARIAH_DES = baca_daftar_syariah(des_aktif[1]) if des_aktif else list(SYARIAH)
    if des_aktif:
        st.caption(f"DES OJK: {len(SYARIAH_DES)} saham • berlaku sejak {des_aktif[0]:%d-%m-%Y}")
    SYARIAH_CEK = sorted(set(SYARIAH_DES) | set(SYARIAH))

    st.header("Pengaturan")
    mode = st.radio("Saham yang ditampilkan",
                    [f"JII ({len(SYARIAH)} saham)", "DES likuid (nilai transaksi terbesar)",
                     "Pilih sendiri"])
    if mode == "Pilih sendiri":
        daftar = st.text_area("Kode saham (pisah koma)", "ANTM, BUMI, BRIS, TLKM")
        diketik = [k.strip().upper() for k in daftar.split(",") if k.strip()]
        ditolak = [k for k in diketik if k not in SYARIAH_CEK]
        if ditolak:
            st.error("Bukan syariah / tidak ada di DES: " + ", ".join(ditolak))
        kode_list = [k for k in diketik if k in SYARIAH_CEK]
    elif mode.startswith("DES"):
        jumlah_likuid = st.slider("Jumlah saham teratas", 20, 150, 60, 10)
        harga_min = st.number_input("Harga minimal (hindari saham gocap)", 50, 5000, 100, 50)
        st.caption("Peringkat dari rata-rata nilai transaksi 20 hari, dihitung ulang tiap 12 jam. "
                   "Mode Intraday: makin banyak saham makin lama dimuat (saran ≤ 40).")
        kode_list = None          # diisi setelah data likuiditas dimuat
    else:
        kode_list = SYARIAH
    hanya_beli = st.checkbox("Tampilkan hanya sinyal BELI", value=False)
    mode_analisa = st.radio("Mode analisa",
                            ["Harian (swing)", "Intraday 15m (SahamAI)"])
    if mode_analisa.startswith("Harian"):
        periode = st.selectbox("Periode data", ["6mo", "1y", "2y"], index=1)
        atr_sl = st.slider("Jarak Stop Loss (x ATR)", 1.0, 3.0, 1.5, 0.1)
        rr1 = st.slider("Take Profit 1 (x risiko)", 1.0, 3.0, 1.5, 0.5)
        rr2 = st.slider("Take Profit 2 (x risiko)", 2.0, 5.0, 3.0, 0.5)
    else:
        risiko_pct = st.slider("Maks rugi per transaksi (% modal)", 0.5, 3.0, 1.0, 0.5)

    st.header("💰 Manajemen Modal")
    BATAS = 10_000_000_000
    modal = st.number_input("Total modal / equity (Rp)", 500_000, BATAS,
                            qp_int("modal", 5_000_000, 500_000, BATAS), 100_000, format="%d")
    kas = st.number_input("Kas tersedia sekarang (Rp)", 0, BATAS,
                          qp_int("kas", 1_500_000, 0, BATAS), 100_000, format="%d")
    cadangan = st.slider("Kas cadangan minimal (% modal)", 0, 50, qp_int("cad", 15, 0, 50), 5)
    maks_saham = st.slider("Maksimal per saham (% modal)", 10, 100,
                           qp_int("maks", 40, 10, 100), 5)
    maks_posisi = int(st.number_input("Maksimal jumlah posisi", 1, 10,
                                      qp_int("npos", 3, 1, 10), 1))
    with st.expander("🛑 Rem darurat"):
        puncak = st.number_input("Modal tertinggi yang pernah dicapai (Rp)", 0, BATAS,
                                 qp_int("puncak", modal, 0, BATAS), 100_000, format="%d")
        sl_beruntun = int(st.number_input("Kena SL berturut-turut (terakhir)", 0, 20,
                                          qp_int("sl", 0, 0, 20), 1))
        st.caption("Aktif bila kena SL 3x berturut-turut atau modal turun ≥10% dari "
                   "puncak → kas cadangan otomatis minimal 30%.")
    puncak = max(puncak, modal)
    turun = (1 - modal / puncak) * 100 if puncak else 0
    rem_aktif = sl_beruntun >= 3 or turun >= 10
    cadangan_efektif = max(cadangan, 30) if rem_aktif else cadangan
    if rem_aktif:
        st.error(f"🛑 Rem darurat AKTIF (SL beruntun {sl_beruntun}x, modal turun "
                 f"{turun:.1f}% dari puncak) — kas cadangan dinaikkan ke "
                 f"{cadangan_efektif}%. Kurangi frekuensi, evaluasi dulu.")
    dana = max(0, kas - modal * cadangan_efektif / 100)
    st.caption(f"Dana yang boleh dipakai beli: Rp{dana:,.0f} • maks per saham "
               f"Rp{modal * maks_saham / 100:,.0f} • maks {maks_posisi} posisi")
    qp_set(modal=int(modal), kas=int(kas), cad=cadangan, maks=maks_saham,
           npos=maks_posisi, puncak=int(puncak), sl=sl_beruntun)
    st.header("💼 Posisi Saya")
    try:
        awal_pos = st.query_params.get("posisi", "").replace("|", "\n")
    except Exception:
        awal_pos = ""
    teks_pos = st.text_area("Saham yang sedang dipegang — satu per baris: KODE, lot, harga beli",
                            awal_pos, placeholder="contoh (hapus & ketik posisi Anda):\nPGAS, 13, 1542\nADRO, 6, 2404",
                            height=110)
    st.caption("Setelah mengetik: ketuk di luar kotak (HP) atau tekan Ctrl+Enter (laptop).")
    simpan_pos = "|".join(b.strip() for b in teks_pos.splitlines() if b.strip())
    try:
        if simpan_pos != st.query_params.get("posisi", ""):
            st.query_params["posisi"] = simpan_pos
    except Exception:
        pass
    st.caption("Harga beli = Avg Price di portofolio Stockbit. Posisi tersimpan di "
               "alamat halaman — simpan/bookmark halamannya agar tidak perlu ketik ulang.")
    st.caption("Bukan ajakan jual/beli. Selalu cek ulang sebelum transaksi.")

from intraday import ambil, analisis, auto_order, info_ihsg, kondisi_ihsg  # noqa: E402
from posisi import analisa_posisi, auto_order_posisi, parse_posisi  # noqa: E402


@st.cache_data(ttl=300)          # intraday: perbarui tiap 5 menit
def muat_intraday(kode):
    return ambil(kode)


@st.cache_data(ttl=300)
def muat_ihsg():
    return info_ihsg()


@st.cache_data(ttl=12 * 3600, show_spinner=False)
def peringkat_likuid(kode_tuple):
    """Rata-rata nilai transaksi 20 hari & harga terakhir semua saham DES."""
    data = ambil_banyak(list(kode_tuple), "2mo")
    hasil = {}
    for k, df in data.items():
        df = df.tail(20)
        if len(df) >= 10:
            hasil[k] = (float((df["Close"] * df["Volume"]).mean()), float(df["Close"].iloc[-1]))
    return hasil


if kode_list is None:
    with st.spinner(f"Menyaring {len(SYARIAH_DES)} saham DES berdasarkan likuiditas "
                    "(pertama kali bisa 1–2 menit)..."):
        try:
            nilai = peringkat_likuid(tuple(SYARIAH_DES))
        except Exception as e:
            nilai = {}
            st.warning(f"Data likuiditas gagal dimuat ({e}). Sementara memakai JII.")
    lolos = sorted([k for k, (v, h) in nilai.items() if h >= harga_min],
                   key=lambda k: -nilai[k][0])
    kode_list = lolos[:jumlah_likuid] if lolos else list(SYARIAH)
    if lolos:
        st.caption(f"DES likuid: {len(kode_list)} saham teratas dari {len(nilai)} saham "
                   f"ber-data • terkecil Rp{nilai[kode_list[-1]][0] / 1e9:,.1f} M/hari")


# ================= POSISI SAYA (tampil di kedua mode) =================
posisi_list, posisi_salah = parse_posisi(teks_pos)
nilai_pegang = {}
for _k, _l, _h in posisi_list:
    nilai_pegang[_k] = nilai_pegang.get(_k, 0) + _l * _h * 100
jumlah_posisi = len(nilai_pegang)
posisi_penuh = jumlah_posisi >= maks_posisi
if posisi_salah:
    st.sidebar.error("Format tidak terbaca: " + " | ".join(posisi_salah))
if not posisi_list:
    st.info("💼 Punya saham yang sedang dipegang? Ketik di sidebar bagian **Posisi Saya** "
            "(KODE, lot, harga beli) untuk mendapat saran TAHAN / JUAL / NAIKKAN SL.")
if posisi_list:
    st.subheader("💼 Posisi Saya")
    try:
        ihsg_pos = muat_ihsg()
    except Exception:
        ihsg_pos = None
    hasil_p = []
    for kode, lot, hb in posisi_list:
        try:
            d, i = muat_intraday(kode)
            hasil_p.append(analisa_posisi(kode, lot, hb, d, i, ihsg_pos, SYARIAH_CEK))
        except Exception as e:
            hasil_p.append({"Kode": kode, "Saran": f"ERROR: {e}"})
    tp = pd.DataFrame(hasil_p)
    if "Harga" in tp:
        porsi = (tp["Harga"] * tp["Lot"] * 100 / modal * 100).round(1)
        tp.insert(list(tp.columns).index("U/R %") + 1, "Porsi %", porsi)
        lebih = tp["Porsi %"] > maks_saham
        tp.loc[lebih, "Catatan"] = tp.loc[lebih, "Catatan"].fillna("").map(
            lambda c: (c + ", " if c else "") + f"⚠️ porsi > {maks_saham}% modal")
    warna_p = {"JUAL": "background-color:#b71c1c;color:white",
               "WASPADA": "background-color:#f9a825;color:black",
               "JUAL SEBAGIAN": "background-color:#1b5e20;color:white",
               "AMBIL UNTUNG": "background-color:#1b5e20;color:white",
               "NAIKKAN SL": "background-color:#1565c0;color:white",
               "TAHAN": "background-color:#424242;color:white"}
    kol_p = [c for c in tp.columns if not c.startswith("_")]
    fmt_p = {k: v for k, v in {"Chg%": "{:+.2f}%", "U/R (Rp)": "{:+,.0f}", "U/R %": "{:+.2f}%",
                               "Harga beli": "{:,.2f}", "Porsi %": "{:.1f}%"}.items() if k in kol_p}
    st.dataframe(tp[kol_p].style.map(lambda v: warna_p.get(v, ""), subset=["Saran"])
                 .format(fmt_p, na_rep="-"), hide_index=True, use_container_width=True)
    if "U/R (Rp)" in tp:
        st.caption(f"Total untung/rugi (setelah biaya jual): Rp{tp['U/R (Rp)'].sum():+,.0f} • "
                   "SL awal = harga beli − 1x ATR harian • TP1/TP2 = 1,5x/2,5x risiko • "
                   "SL dinaikkan otomatis saat untung ≥ 1x ATR • BEP = harga jual minimal "
                   "agar tidak rugi setelah biaya")
    if "Porsi %" in tp:
        st.caption(f"Total terpakai di saham: {tp['Porsi %'].sum():.1f}% modal • "
                   f"{jumlah_posisi}/{maks_posisi} posisi")
    st.code("\n\n".join(auto_order_posisi(x) for _, x in tp.iterrows()), language=None)
    st.divider()

if not kode_list:
    st.info("Belum ada saham syariah untuk ditampilkan.")
    st.stop()

# ================= MODE INTRADAY (SahamAI) =================
if mode_analisa.startswith("Intraday"):
    ihsg = None
    try:
        ihsg = muat_ihsg()
        teks, bahaya = kondisi_ihsg(ihsg)
        (st.error if bahaya or ihsg["bawah_ema20"] else st.info)(
            teks + (" — IHSG turun >1%, kurangi ukuran posisi." if bahaya else ""))
    except Exception as e:
        st.warning(f"IHSG gagal diambil: {e}")

    if posisi_penuh:
        st.warning(f"Sudah {jumlah_posisi} posisi (maksimal {maks_posisi}) — "
                   "tidak ada saran beli baru (Lot = 0).")
    elif dana <= 0:
        st.warning("Kas di bawah batas cadangan — tidak ada saran beli baru (Lot = 0).")

    hasil_i = []
    bar = st.progress(0.0, text="Mengambil data intraday...")
    for n, kode in enumerate(kode_list, 1):
        try:
            d, i = muat_intraday(kode)
            sisa_jatah = modal * maks_saham / 100 - nilai_pegang.get(kode, 0)
            dana_kode = 0 if posisi_penuh else max(0, min(dana, sisa_jatah))
            hasil_i.append(analisis(kode, d, i, modal, risiko_pct, ihsg=ihsg, dana=dana_kode))
        except Exception as e:
            hasil_i.append({"Kode": kode, "Status": f"ERROR: {e}"})
        bar.progress(n / len(kode_list), text=f"{kode} ({n}/{len(kode_list)})")
    bar.empty()

    tb = pd.DataFrame(hasil_i)
    urut = {"BELI": 0, "TUNGGU": 1, "PANTAU": 2, "HINDARI": 3}
    tb["_u"] = tb["Status"].map(urut).fillna(4)
    tb = tb.sort_values(["_u", "Skor"], ascending=[True, False]).drop(columns="_u")
    if hanya_beli:
        tb = tb[tb["Status"] == "BELI"]

    st.subheader("Screener Intraday 15 menit — kondisi BELUM PUNYA")
    st.caption("Data dari Yahoo Finance (tertunda ±15 menit) • tanda BASI = data "
               "lebih dari 30 menit • diperbarui tiap 5 menit")
    if tb.empty:
        st.info("Tidak ada sinyal BELI saat ini.")
        st.stop()
    warna_i = {"BELI": "background-color:#1b5e20;color:white",
               "TUNGGU": "background-color:#1565c0;color:white",
               "PANTAU": "background-color:#f9a825;color:black",
               "HINDARI": "background-color:#b71c1c;color:white"}
    kolom = [c for c in tb.columns if c not in ("Alasan", "_entry")]
    fmt = {"Chg%": "{:+.2f}%", "vs IHSG": "{:+.2f}%", "RSI_i": "{:.1f}",
           "RSI_d": "{:.1f}", "RVOL": "{:.2f}x"}
    fmt = {k: v for k, v in fmt.items() if k in kolom}
    st.dataframe(tb[kolom].style.map(lambda v: warna_i.get(v, ""), subset=["Status"])
                 .format(fmt, na_rep="-"),
                 hide_index=True, use_container_width=True)
    st.caption("BELI = skor ≥5 (≥6 saat IHSG di bawah EMA20) + lolos semua filter • "
               "TUNGGU = skor cukup tapi belum waktunya (09:30 / terlalu jauh dari VWAP / "
               "baru 1 candle) • PANTAU = skor 3–4, kalah dari IHSG, atau resisten terlalu "
               "dekat • vs IHSG = selisih % saham dengan IHSG hari ini")

    beli = tb[tb["Status"] == "BELI"]
    if not beli.empty:
        st.subheader("📋 Auto Order siap pasang")
        st.caption("Pasang SL dalam 1 menit setelah order beli terisi.")
        st.code("\n\n".join(auto_order(x) for _, x in beli.iterrows()), language=None)
    with st.expander("Alasan tiap saham"):
        for _, x in tb.iterrows():
            st.markdown(f"- **{x['Kode']}** [{x['Status']}]: {x.get('Alasan', '') or '-'}")
    st.stop()

# ================= MODE HARIAN =================
@st.cache_data(ttl=600)          # data disimpan 10 menit agar cepat
def muat_semua(kode_tuple, periode):
    return ambil_banyak(list(kode_tuple), periode)


# ---------- Tabel ringkasan ----------
hasil = {}
baris = []
with st.spinner(f"Mengambil data {len(kode_list)} saham..."):
    semua = muat_semua(tuple(kode_list), periode)
    for kode in kode_list:
        try:
            if kode not in semua:
                st.warning(f"{kode}: data tidak tersedia")
                continue
            df = semua[kode]
            r = analisa(df, atr_sl, rr1, rr2)
            if r["sinyal"] == "DATA KURANG":
                continue
            hasil[kode] = r
            baris.append({
                "Kode": kode, "Harga": int(r["harga"]), "Sinyal": r["sinyal"],
                "Skor": r["skor"], "RSI": r["RSI"], "Vol x": r["VolRasio"],
                "Stop Loss": int(r["stop_loss"]), "TP1": int(r["tp1"]),
                "TP2": int(r["tp2"]), "Risiko %": r["risiko_%"],
            })
        except Exception as e:
            st.warning(f"{kode}: gagal ambil data ({e})")

if not baris:
    st.stop()

tabel = pd.DataFrame(baris).sort_values("Skor", ascending=False)
if hanya_beli:
    tabel = tabel[tabel["Sinyal"] == "BELI"]
    if tabel.empty:
        st.info("Tidak ada sinyal BELI hari ini.")
        st.stop()


def warna(v):
    return {"BELI": "background-color:#1b5e20;color:white",
            "PANTAU": "background-color:#f9a825;color:black",
            "JUAL": "background-color:#b71c1c;color:white"}.get(v, "")


def warna_vol(v):
    return "color:#1b5e20;font-weight:bold" if v >= 1.5 else (
        "color:#9e9e9e" if v < 1 else "")


st.subheader("Ringkasan Sinyal")
tgl_data = max(r["df"].index[-1] for r in hasil.values()).date()
hari_bursa_terakhir = HARI_INI - dt.timedelta(days=1)       # penutupan kemarin
while hari_bursa_terakhir.weekday() >= 5:                       # lewati Sabtu/Minggu
    hari_bursa_terakhir -= dt.timedelta(days=1)
HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
st.caption(f"Data harga per penutupan {HARI[tgl_data.weekday()]}, {tgl_data:%d-%m-%Y} • "
           "diperbarui otomatis tiap 10 menit")
if tgl_data < hari_bursa_terakhir:
    st.warning("Data belum terbaru (mungkin hari libur bursa atau Yahoo terlambat).")
gaya = (tabel.style.map(warna, subset=["Sinyal"])
        .map(warna_vol, subset=["Vol x"])
        .format({"Harga": "{:,.0f}", "Stop Loss": "{:,.0f}", "TP1": "{:,.0f}",
                 "TP2": "{:,.0f}", "RSI": "{:.1f}", "Vol x": "{:.2f}x",
                 "Risiko %": "{:.1f}%"}))
st.dataframe(gaya, hide_index=True, use_container_width=True)
st.caption("BELI = skor ≥3 + volume ≥ rata-rata • PANTAU = teknikal bagus tapi "
           "volume masih sepi • Risiko % = jarak entry ke Stop Loss")

# ---------- Detail per saham ----------
st.subheader("Detail")
pilih = st.selectbox("Pilih saham", tabel["Kode"].tolist())
r = hasil[pilih]
df = r["df"].tail(120)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Sinyal", r["sinyal"], f"skor {r['skor']:+d}")
c2.metric("Entry", f"{r['entry']:,.0f}")
c3.metric("Stop Loss", f"{r['stop_loss']:,.0f}", f"-{r['risiko_%']}%")
c4.metric("TP1 / TP2", f"{r['tp1']:,.0f} / {r['tp2']:,.0f}")

st.markdown("**Alasan:**\n" + "\n".join(f"- {x}" for x in r["alasan"]))

fig = make_subplots(rows=3, cols=1, shared_xaxes=True,
                    row_heights=[0.6, 0.2, 0.2], vertical_spacing=0.03)
fig.add_trace(go.Candlestick(x=df.index, open=df["Open"], high=df["High"],
                             low=df["Low"], close=df["Close"], name="Harga"), 1, 1)
for ema, w in [("EMA9", "#2196f3"), ("EMA21", "#ff9800"), ("EMA50", "#9c27b0")]:
    fig.add_trace(go.Scatter(x=df.index, y=df[ema], name=ema,
                             line=dict(color=w, width=1.3)), 1, 1)
for lvl, nama, w in [(r["stop_loss"], "SL", "red"), (r["tp1"], "TP1", "green"),
                     (r["tp2"], "TP2", "darkgreen")]:
    fig.add_hline(y=lvl, line_dash="dash", line_color=w,
                  annotation_text=f"{nama} {lvl:,.0f}", row=1, col=1)
fig.add_trace(go.Bar(x=df.index, y=df["Volume"], name="Volume",
                     marker_color="#90a4ae"), 2, 1)
fig.add_trace(go.Scatter(x=df.index, y=df["VolMA20"], name="Vol MA20",
                         line=dict(color="black", width=1)), 2, 1)
fig.add_trace(go.Scatter(x=df.index, y=df["RSI"], name="RSI",
                         line=dict(color="#673ab7")), 3, 1)
fig.add_hline(y=70, line_dash="dot", row=3, col=1)
fig.add_hline(y=30, line_dash="dot", row=3, col=1)
fig.update_layout(height=750, xaxis_rangeslider_visible=False,
                  margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h"))
st.plotly_chart(fig, use_container_width=True)
