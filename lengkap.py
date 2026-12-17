"""
lengkap.py — tampilan lama (tabel lengkap, Intraday, Backtest). Dibuka dari menu app.py.
"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from pathlib import Path
import importlib
import sys

# Muat ulang modul buatan sendiri setiap kali app jalan, agar setelah update di GitHub
# Streamlit tidak memakai versi lama yang masih tersimpan di memori (ImportError).
for _m in ("sinyal", "trend", "intraday", "backtest", "backtest_intraday"):
    if _m in sys.modules:
        importlib.reload(sys.modules[_m])

from sinyal import ambil_banyak, analisa, baca_daftar_syariah
from backtest import MAKS_REGANG, cek_pantulan  # noqa: E402
from trend import LIAR_BATAS, RS_MIN, gerak_liar, rs_rank, skor_tt, trend_template

st.set_page_config(page_title="Sinyal Syariah — Lengkap", page_icon="📊", layout="wide")
try:
    st.page_link("beranda.py", label="⬅️ Kembali ke Sinyal (HP)")
except Exception:
    pass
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

    lanjutan = st.toggle("Tampilan lanjutan", value=bool(qp_int("lanjut", 0, 0, 1)),
                         help="Mati = tampilan sederhana: setelan terkunci di hasil backtest "
                              "terbaik, langsung berisi keputusan. Nyalakan untuk tabel "
                              "lengkap, mode Intraday, dan Backtest.")
    qp_set(lanjut=int(lanjutan))
    if lanjutan:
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
        hindari_liar = st.checkbox(
            "Hindari saham liar", value=True,
            help="Saham yang pernah naik/turun >10% dalam sehari selama sebulan terakhir "
                 "ditandai ⚠️ liar dan BELI diturunkan (Harian → PANTAU, Intraday → PANTAU).")
        mode_analisa = st.radio("Mode analisa",
                                ["Harian (swing)", "Intraday 15m (SahamAI)",
                                 "Backtest Harian (3 tahun)", "Backtest Intraday (60 hari)",
                                 "Backtest BSJP (3 tahun)"])
        if mode_analisa in ("Harian (swing)", "Backtest Harian (3 tahun)"):
            periode = st.selectbox("Periode data", ["6mo", "1y", "2y"], index=1)
            atr_sl = st.slider("Jarak Stop Loss (x ATR)", 1.0, 3.0, 1.5, 0.1)
            pakai_pullback = st.checkbox(
                "Entry antre pullback + filter IHSG", value=True,
                help="Hasil backtest JII 3 tahun: satu-satunya cara yang untung. Beli BUKAN di "
                     "harga buka, tapi antre di harga penutupan − 0,5x ATR (berlaku 2 hari), dan "
                     "hanya saat IHSG di atas EMA20.")
            PILIHAN_ANTRE = ["Tunggu pantulan (terbaik di backtest)", "0,5x ATR di bawah penutupan",
                     "1x ATR di bawah penutupan", "Di EMA20 (zona wajar bawah)"]
            cara_antre = st.selectbox(
                "Cara beli", PILIHAN_ANTRE, index=qp_int("antre2", 0, 0, 3),
                help="Backtest DES likuid 3 tahun: 'Tunggu pantulan' terbaik (+1,9%/transaksi). "
                     "Sinyal pertama = SIAP (jangan beli). Kalau dalam 3 hari harga turun ke zona "
                     "pullback lalu ditutup hijau di atasnya, app memberi BELI: beli di harga buka "
                     "besok paginya.")
            qp_set(antre2=PILIHAN_ANTRE.index(cara_antre))
            pantulan = cara_antre.startswith("Tunggu pantulan")
            wajib_wajar = st.checkbox(
                "Hanya BELI di harga wajar", value=bool(qp_int("wajar", 1, 0, 1)),
                help="Harga wajar = paling jauh 1,5x ATR di atas EMA20. Kalau harga sudah lari "
                     "lebih jauh (MAHAL), BELI diturunkan ke PANTAU sampai harga turun.")
            qp_set(wajar=int(wajib_wajar))
            rr1 = st.slider("Take Profit 1 (x risiko)", 1.0, 3.0, 1.0, 0.5,
                            help="Info saja saat 'Tunggu pantulan' (backtest: jual semua di TP2).")
            rr2 = st.slider("Take Profit 2 (x risiko)", 1.5, 5.0, 2.0, 0.5,
                            help="Backtest terbaik: Tunggu pantulan + TP 2x risiko untuk semua lot.")
            tt_pilihan = st.selectbox(
                "Filter Trend Template (Minervini)",
                ["Minimal 7 dari 8", "Wajib 8 dari 8", "Minimal 6 dari 8", "Mati"],
                help="BELI hanya untuk saham yang trennya sudah kuat (MA50/150/200, "
                     "posisi vs puncak & dasar 52 minggu, kekuatan relatif).")
            tt_min = {"Minimal 7 dari 8": 7, "Wajib 8 dari 8": 8,
                      "Minimal 6 dari 8": 6, "Mati": 0}[tt_pilihan]
            if tt_min and periode == "6mo":
                st.caption("Trend Template butuh ≥1 tahun data → periode otomatis 1y.")
            maks_sl = st.slider(
                "Maks jarak Stop Loss (%)", 4, 15, qp_int("maks_sl", 8, 4, 15), 1,
                help="Saham dengan SL lebih jauh dari ini terlalu volatil: BELI "
                     "diturunkan ke PANTAU agar rugi per transaksi tetap kecil.")
            qp_set(maks_sl=maks_sl)
        else:
            risiko_pct = st.slider("Maks rugi per transaksi (% modal)", 0.5, 3.0, 1.0, 0.5)
    else:
        # Setelan terkunci = kombinasi terbaik backtest Harian (DES likuid, 9 Des 2026)
        mode, jumlah_likuid, harga_min = "DES likuid", 60, 100
        kode_list = None
        hanya_beli, hindari_liar = False, True
        mode_analisa, periode, atr_sl = "Harian (swing)", "1y", 1.5
        pakai_pullback, cara_antre, pantulan = True, "Tunggu pantulan", True
        wajib_wajar, rr1, rr2, tt_min, maks_sl = True, 1.0, 2.0, 7, 8
        st.caption("Tampilan sederhana: 60 saham DES paling likuid • cara beli 'tunggu "
                   "pantulan' + IHSG di atas EMA20 • TP 2x risiko (hasil backtest terbaik).")

    st.header("💰 Manajemen Modal")
    BATAS = 10_000_000_000
    modal = st.number_input("Total modal / equity (Rp)", 500_000, BATAS,
                            qp_int("modal", 5_000_000, 500_000, BATAS), 100_000, format="%d")
    kas = st.number_input("Kas tersedia sekarang (Rp)", 0, BATAS,
                          qp_int("kas", 1_500_000, 0, BATAS), 100_000, format="%d")
    if lanjutan:
        cadangan = st.slider("Kas cadangan minimal (% modal)", 0, 50, qp_int("cad", 15, 0, 50), 5)
        maks_saham = st.slider("Maksimal per saham (% modal)", 10, 100,
                               qp_int("maks", 40, 10, 100), 5)
        maks_posisi = int(st.number_input("Maksimal jumlah posisi", 1, 10,
                                          qp_int("npos", 3, 1, 10), 1))
        jumlah_posisi = int(st.number_input("Saham yang sedang dipegang (jumlah)", 0, 20,
                                            qp_int("pegang", 0, 0, 20), 1))
    else:
        cadangan, maks_saham, maks_posisi = 15, 25, 3
        jumlah_posisi = int(st.number_input("Saham yang sedang dipegang (jumlah)", 0, 20,
                                            qp_int("pegang", 0, 0, 20), 1))
        st.caption("Terkunci: cadangan kas 15%, maks 25% modal per saham (masa uji 10 "
                   "transaksi pertama), maks 3 posisi, rugi maks ±1% modal per transaksi.")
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
           npos=maks_posisi, puncak=int(puncak), sl=sl_beruntun,
           pegang=jumlah_posisi)
    st.caption("Bukan ajakan jual/beli. Selalu cek ulang sebelum transaksi.")

from intraday import ambil, analisis, auto_order, info_ihsg, kondisi_ihsg  # noqa: E402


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


nilai_pegang = {}                 # Posisi Saya dinonaktifkan (lihat posisi.py)
posisi_penuh = jumlah_posisi >= maks_posisi


if not kode_list:
    st.info("Belum ada saham syariah untuk ditampilkan.")
    st.stop()

# ================= MODE BACKTEST =================
if mode_analisa.startswith("Backtest"):
    from backtest import MAKS_HARI, jalankan  # noqa: E402
    import backtest_intraday as bti  # noqa: E402

    @st.cache_data(ttl=12 * 3600, show_spinner=False)
    def muat_backtest(kode_tuple):
        return ambil_banyak(list(kode_tuple), "3y")

    @st.cache_data(ttl=12 * 3600, show_spinner=False)
    def muat_ihsg_3y():
        import yfinance as yf
        df = yf.download("^JKSE", period="3y", interval="1d", auto_adjust=False,
                         progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df.dropna()

    @st.cache_data(ttl=6 * 3600, show_spinner=False)
    def muat_15m(kode_tuple):
        import yfinance as yf
        peta_t = {k: (k if "." in k or k.startswith("^") else k + ".JK") for k in kode_tuple}
        data = yf.download(list(peta_t.values()), period="60d", interval="15m",
                           group_by="ticker", auto_adjust=False, threads=True, progress=False)
        hasil = {}
        for k, t in peta_t.items():
            try:
                df = data[t] if isinstance(data.columns, pd.MultiIndex) else data
                df = df.dropna()
                if len(df):
                    hasil[k] = df
            except KeyError:
                pass
        return hasil

    @st.cache_data(ttl=6 * 3600, show_spinner=False)
    def muat_harian_1y(kode_tuple):
        return ambil_banyak(list(kode_tuple), "1y")

    if mode_analisa.startswith("Backtest BSJP"):
        import backtest_bsjp as bsjp  # noqa: E402
        st.subheader("Backtest BSJP — Beli Sore Jual Pagi")
        st.caption(f"Beli di harga PENUTUPAN hari sinyal, jual besoknya. Data harian ±3 tahun, "
                   f"{len(kode_list)} saham. Syarat dasar: naik 2–7%, volume ≥1,5x rata-rata 20 "
                   "hari, tutup dekat high (≤1,5% dari high & di 30% teratas rentang hari itu), di "
                   "atas EMA20 yang naik, nilai transaksi ≥Rp10 M/hari. Biaya 0,4% dipotong. "
                   "Bila TP & cut sama-sama tersentuh dalam sehari, dianggap cut dulu.")
        with st.spinner("Mengambil data 3 tahun & menguji BSJP (pertama kali ±1–2 menit)..."):
            data_bt = muat_backtest(tuple(kode_list))
            try:
                ihd = muat_ihsg_3y()
            except Exception:
                ihd = None
            hasil_b = bsjp.jalankan(data_bt, ihd)
        MIN_B = 30
        terbaik, nilai_terbaik = None, -99
        for k_, isi in hasil_b.items():
            for j_, (r_, _) in isi.items():
                if r_.get("Transaksi", 0) >= MIN_B and r_["Rata-rata %"] > nilai_terbaik:
                    terbaik, nilai_terbaik = (k_, j_), r_["Rata-rata %"]
        if terbaik and nilai_terbaik > 0:
            r_ = hasil_b[terbaik[0]][terbaik[1]][0]
            st.success(f"Terbaik (≥{MIN_B} transaksi): **{terbaik[0]}** + **{terbaik[1]}** → "
                       f"{r_['Rata-rata %']:+.2f}% bersih per transaksi, menang "
                       f"{r_['Menang %']:.0f}%, {r_['Transaksi']} transaksi.")
        elif terbaik:
            st.error("Semua kombinasi BSJP (≥30 transaksi) RUGI setelah biaya. Jangan dipakai.")
        else:
            st.warning("Transaksi terlalu sedikit untuk disimpulkan.")
        st.markdown("**Hasil per kriteria** — 🟢 untung · 🔴 rugi · ⚪ transaksi <30. "
                    "Format: rata-rata bersih · menang % · jumlah transaksi · rugi terbesar")
        for k_, isi in hasil_b.items():
            with st.container(border=True):
                st.markdown(f"**{k_}**")
                baris_ = []
                for j_, (r_, _) in isi.items():
                    n_ = r_.get("Transaksi", 0)
                    if not n_:
                        baris_.append(f"- ⚪ {j_}: tidak ada transaksi")
                        continue
                    ikon = "⚪" if n_ < MIN_B else ("🟢" if r_["Rata-rata %"] > 0 else "🔴")
                    tb = "**" if (k_, j_) == terbaik else ""
                    baris_.append(f"- {ikon} {j_}: {tb}{r_['Rata-rata %']:+.2f}%{tb} · menang "
                                  f"{r_['Menang %']:.0f}% · {n_} transaksi · rugi terbesar "
                                  f"{r_['Rugi terbesar %']:.1f}%")
                st.markdown("\n".join(baris_))
        st.markdown("#### Detail satu kombinasi")
        k_pil = st.selectbox("Kriteria", list(hasil_b))
        j_pil = st.selectbox("Cara jual", list(hasil_b[k_pil]),
                             index=list(hasil_b[k_pil]).index("TP 1,5% + cut di bawah low kemarin"))
        r_, tr_ = hasil_b[k_pil][j_pil]
        if r_.get("Transaksi", 0):
            c1, c2, c3 = st.columns(3)
            c1.metric("Menang", f"{r_['Menang %']:.0f}%")
            c2.metric("Rata-rata bersih", f"{r_['Rata-rata %']:+.2f}%")
            c3.metric("Transaksi", r_["Transaksi"])
            c1.metric("Rata menang", f"{r_['Rata menang %']:+.2f}%")
            c2.metric("Rata kalah", f"{r_['Rata kalah %']:+.2f}%")
            c3.metric("Profit factor", f"{r_['Profit factor']:.2f}")
            impas = (-r_["Rata kalah %"] / (r_["Rata menang %"] - r_["Rata kalah %"]) * 100
                     if r_["Rata menang %"] > r_["Rata kalah %"] else 100)
            st.caption(f"Dengan rata menang {r_['Rata menang %']:+.2f}% dan rata kalah "
                       f"{r_['Rata kalah %']:+.2f}%, win rate minimal untuk impas ±{impas:.0f}%. "
                       f"Rugi terbesar {r_['Rugi terbesar %']:.1f}% (biasanya karena gap down).")
            g_ = tr_["Gap buka %"]
            st.markdown(f"**Harga buka besok paginya:** naik {(g_ > 0).mean() * 100:.0f}% · "
                        f"datar {(g_ == 0).mean() * 100:.0f}% · turun {(g_ < 0).mean() * 100:.0f}% "
                        f"· gap down ≤−3%: {(g_ <= -3).sum()} kali")
            st.markdown("**Cara keluar:** " + " · ".join(
                f"{k} {v}" for k, v in tr_["Keluar"].value_counts().items()))
            with st.expander("30 transaksi terakhir"):
                st.dataframe(tr_.sort_values("Tgl beli").tail(30).iloc[::-1]
                             .style.format({"Beli": "{:,.0f}", "Jual": "{:,.0f}",
                                            "Gap buka %": "{:+.2f}", "Hasil %": "{:+.2f}"}),
                             use_container_width=True, hide_index=True)
        st.caption("Catatan: data harian tidak memuat urutan harga, VWAP, atau data asing/broker. "
                   "Saham dipilih dari likuiditas hari ini, jadi hasil masa lalu bisa sedikit "
                   "lebih bagus dari kenyataan.")
        st.stop()

    if mode_analisa.startswith("Backtest Intraday"):
        st.subheader("Backtest Intraday 15m — apakah aturan scalping untung?")
        st.caption(f"Aturan mode Intraday diuji pada ±60 hari terakhir ({len(kode_list)} saham; "
                   "Yahoo hanya menyimpan data 15 menit ±60 hari, jadi ini gambaran kasar). "
                   "Beli ±15 menit setelah sinyal (data tertunda), atau antre di VWAP/EMA9 "
                   "selama 1 jam. Keluar di TP/SL atau dijual di penutupan hari itu. "
                   "Sudah dipotong biaya 0,4%.")
        with st.spinner("Mengambil data 15 menit 60 hari & menguji (pertama kali ±1–2 menit)..."):
            d15 = muat_15m(tuple(kode_list))
            dhar = muat_harian_1y(tuple(kode_list))
            try:
                ih15 = muat_15m(("^JKSE",)).get("^JKSE")
                ihd = muat_ihsg_3y()
            except Exception:
                ih15, ihd = None, None
            peta, jumlah, semua, n_saham = bti.jalankan(d15, dhar, ih15, ihd, hindari_liar)
        MIN_TR = 20
        harian_bt = False
    else:
        harian_bt = True
    if harian_bt:
        st.subheader("Backtest Harian — cara masuk & TP mana yang benar-benar untung?")
        st.caption(f"Sinyal BELI mode Harian diuji ulang pada data ±3 tahun ({len(kode_list)} "
                   f"saham, SL x{atr_sl} ATR, maks SL {maks_sl}%, Trend Template "
                   f"{'≥' + str(tt_min) + '/8' if tt_min else 'mati'}, saham liar "
                   f"{'dihindari' if hindari_liar else 'diikutkan'}). Sudah dipotong biaya 0,4%, "
                   f"ditutup paksa setelah {MAKS_HARI} hari bursa. Antrean beli berlaku 2 hari.")
        with st.spinner("Mengambil data 3 tahun & menguji semua kombinasi (pertama kali ±1–2 menit)..."):
            data_bt = muat_backtest(tuple(kode_list))
            try:
                ihsg_bt = muat_ihsg_3y()
            except Exception:
                ihsg_bt = None
            peta, jumlah, semua, n_saham = jalankan(data_bt, atr_sl, tt_min, maks_sl,
                                                    hindari_liar, ihsg_bt)
        MIN_TR = 30
    if jumlah.empty or jumlah.to_numpy().sum() == 0:
        st.info("Tidak ada sinyal BELI di periode ini dengan filter sekarang. "
                "Coba pakai DES likuid atau longgarkan filter.")
        st.stop()
    layak = peta.where(jumlah >= MIN_TR)
    if layak.notna().any().any():
        m_best, s_best = layak.stack().idxmax()
        nilai_best = peta.loc[m_best, s_best]
        (st.success if nilai_best > 0 else st.error)(
            f"Terbaik (≥{MIN_TR} transaksi): **{m_best}** + **{s_best}** → "
            f"{nilai_best:+.2f}% bersih per transaksi dari {int(jumlah.loc[m_best, s_best])} "
            "transaksi." + ("" if nilai_best > 0 else
                            " Semua kombinasi masih rugi: jangan dipakai dulu."))
    else:
        m_best, s_best = peta.index[0], peta.columns[0]

    def warna_hasil(v):
        if pd.isna(v):
            return ""
        return "background-color:#1b5e20;color:white" if v > 0.3 else (
            "background-color:#33691e;color:white" if v > 0 else
            "background-color:#b71c1c;color:white" if v < -0.5 else
            "background-color:#5d4037;color:white")

    st.markdown("**Hasil per cara masuk** — rata-rata % bersih per transaksi. "
                "🟢 untung · 🔴 rugi · ⚪ transaksi <" + str(MIN_TR) + " (belum bisa dipercaya)")
    for m_ in peta.index:
        with st.container(border=True):
            st.markdown(f"**{m_}**")
            baris_ = []
            for s_ in peta.columns:
                v_, n_ = peta.loc[m_, s_], int(jumlah.loc[m_, s_]) if pd.notna(jumlah.loc[m_, s_]) else 0
                if pd.isna(v_) or n_ == 0:
                    baris_.append(f"- ⚪ {s_}: tidak ada transaksi")
                    continue
                ikon = "⚪" if n_ < MIN_TR else ("🟢" if v_ > 0 else "🔴")
                tebal = "**" if (m_, s_) == (m_best, s_best) else ""
                baris_.append(f"- {ikon} {s_}: {tebal}{v_:+.2f}%{tebal} · {n_} transaksi")
            st.markdown("\n".join(baris_))
    with st.expander("Tabel lebar (untuk laptop)"):
        st.dataframe(peta.style.map(warna_hasil).format("{:+.2f}%", na_rep="-"),
                     use_container_width=True)
    mae = pd.DataFrame({m: {s_: semua[(m, s_)][0].get("Turun setelah beli %", np.nan)
                             for s_ in peta.columns} for m in peta.index}).T
    if harian_bt:
        with st.expander("Rata-rata harga TURUN DULU setelah beli (makin kecil makin nyaman)"):
            st.dataframe(mae.style.format("{:+.2f}%", na_rep="-"), use_container_width=True)
            st.caption("Contoh −2,5% = setelah dibeli, harga rata-rata sempat turun 2,5% di "
                       "bawah harga beli sebelum keluar di TP/SL. Turun dulu itu NORMAL selama "
                       "belum menyentuh SL.")
    with st.expander("Jumlah transaksi per kombinasi"):
        st.dataframe(jumlah, use_container_width=True)
    st.caption(f"Kombinasi dengan <{MIN_TR} transaksi belum bisa dipercaya. Hasil masa lalu bukan "
               "jaminan, tapi kombinasi yang rugi di backtest hampir pasti rugi juga di pasar.")

    st.markdown("**Detail satu kombinasi**")
    c1, c2 = st.columns(2)
    m_pilih = c1.selectbox("Cara masuk", list(peta.index), index=list(peta.index).index(m_best))
    s_pilih = c2.selectbox("Cara ambil untung", list(peta.columns),
                           index=list(peta.columns).index(s_best))
    r, tr = semua[(m_pilih, s_pilih)]
    if r.get("Transaksi", 0):
        k = st.columns(4)
        k[0].metric("Transaksi", int(r["Transaksi"]))
        k[1].metric("Menang", f"{r['Menang %']:.0f}%")
        k[2].metric("Rata-rata bersih", f"{r['Rata-rata %']:+.2f}%")
        k[3].metric("Profit factor", f"{r['Profit factor']:.2f}")
        st.caption(f"Setelah beli harga rata-rata turun dulu {r.get('Turun setelah beli %', 0):+.2f}% "
                   f"(transaksi yang akhirnya UNTUNG pun turun dulu "
                   f"{r.get('Turun dulu (yang untung) %', 0):+.2f}%) • "
                   f"Rata menang {r['Rata menang %']:+.2f}% • rata kalah {r['Rata kalah %']:+.2f}% "
                   f"• rugi terbesar {r['Rugi terbesar %']:+.1f}%"
                   + (f" • tahan rata-rata {r['Hari tahan']:.1f} hari" if harian_bt else ""))
        per_saham = (tr.groupby("Kode")["Hasil %"].agg(["count", "mean", "sum"])
                     .rename(columns={"count": "Transaksi", "mean": "Rata-rata %",
                                      "sum": "Total %"})
                     .sort_values("Total %", ascending=False))
        k1, k2 = st.columns(2)
        k1.markdown("**Per saham**")
        k1.dataframe(per_saham.style.format({"Rata-rata %": "{:+.2f}%", "Total %": "{:+.1f}%"}),
                     use_container_width=True)
        k2.markdown("**Transaksi terakhir**")
        k2.dataframe(tr.sort_values("Tgl beli", ascending=False).head(50)
                     .style.format({"Beli": "{:,.0f}", "Jual": "{:,.0f}", "Hasil %": "{:+.2f}%",
                                    "Turun maks %": "{:+.1f}%"}),
                     hide_index=True, use_container_width=True)

        if harian_bt:
            from backtest import simulasi_portofolio, uji_luar_sampel  # noqa: E402

            # ---------- 1. Uji data baru ----------
            st.markdown("### 1. Uji data baru (1 tahun terakhir)")
            latih, uji, potong = uji_luar_sampel(tr)
            if latih and uji:
                u1, u2 = st.columns(2)
                u1.metric(f"Sebelum {potong:%d-%m-%Y}",
                          f"{latih.get('Rata-rata %', 0):+.2f}%" if latih["Transaksi"] else "-",
                          f"{latih['Transaksi']} transaksi", delta_color="off")
                u2.metric(f"Sejak {potong:%d-%m-%Y}",
                          f"{uji.get('Rata-rata %', 0):+.2f}%" if uji["Transaksi"] else "-",
                          f"{uji['Transaksi']} transaksi", delta_color="off")
                n_uji, v_uji = uji["Transaksi"], uji.get("Rata-rata %", 0)
                if n_uji < 15:
                    st.info(f"Transaksi 1 tahun terakhir baru {n_uji} — belum cukup untuk "
                            "menilai. Coba DES likuid dengan saham lebih banyak.")
                elif v_uji > 0.3:
                    st.success("✅ Tetap untung di data 1 tahun terakhir → aturan ini kemungkinan "
                               "bukan kebetulan.")
                elif v_uji > 0:
                    st.warning("🟡 Masih untung tapi tipis di 1 tahun terakhir → pakai lot kecil "
                               "dan evaluasi tiap bulan.")
                else:
                    st.error("🔴 Rugi di 1 tahun terakhir → hasil gabungan kemungkinan terbantu "
                             "periode lama. Jangan naikkan lot; evaluasi ulang aturannya.")
                st.caption(f"Menang {uji.get('Menang %', 0):.0f}% • rugi terbesar "
                           f"{uji.get('Rugi terbesar %', 0):+.1f}% (1 tahun terakhir). Catatan: "
                           "60 saham dipilih dari likuiditas HARI INI, jadi hasil masa lalu bisa "
                           "sedikit lebih bagus dari kenyataan.")

            # ---------- 2. Simulasi portofolio ----------
            st.markdown("### 2. Simulasi rekening dengan modal Anda")
            s1, s2, s3 = st.columns(3)
            modal_sim = s1.number_input("Modal awal (Rp)", 500_000, 10_000_000_000,
                                        int(modal), 100_000, format="%d")
            porsi_sim = s2.slider("Per saham (% modal)", 10, 40, 25, 5)
            npos_sim = s3.slider("Maks posisi", 1, 5, 3, 1)
            sim = simulasi_portofolio(tr, modal_sim, porsi_sim / 100, npos_sim, 0.15)
            if sim:
                m1, m2, m3 = st.columns(3)
                m1.metric("Modal akhir", f"Rp{sim['modal_akhir']:,.0f}",
                          f"{sim['total_pct']:+.1f}% total")
                m2.metric("Rata-rata per bulan", f"Rp{sim['per_bulan_rp']:,.0f}")
                m3.metric("Turun terdalam", f"{sim['turun_terdalam_pct']:.1f}%",
                          delta_color="off")
                st.caption(f"{sim['jumlah_bulan']} bulan: {sim['bulan_untung']} untung, "
                           f"{sim['bulan_rugi']} rugi, {sim['bulan_kosong']} tanpa transaksi • "
                           f"jeda terlama tanpa sinyal {sim['jeda_terlama_hari']} hari • "
                           f"{sim['diambil']} transaksi diambil, {sim['dilewati']} dilewati "
                           "(slot/kas penuh). Biaya 0,4% sudah dipotong; lot dibulatkan tidak "
                           "dihitung.")
                st.line_chart(sim["kurva"].rename("Modal (Rp)"), height=220)
                with st.expander("Hasil per bulan (Rp)"):
                    bln = sim["bulanan"].rename("Laba/rugi Rp").to_frame()
                    bln.index = bln.index.strftime("%b %Y")
                    st.dataframe(bln.style.format("{:+,.0f}"), use_container_width=True)
                st.caption("Gunakan ini sebagai gambaran realistis: ada bulan rugi dan bulan "
                           "tanpa sinyal. Kalau rekening nyata Anda jauh lebih buruk dari "
                           "simulasi, biasanya penyebabnya eksekusi (beli di luar sinyal, SL "
                           "tidak dipasang), bukan sinyalnya.")
    else:
        st.info("Tidak ada transaksi untuk kombinasi ini.")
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
            h = analisis(kode, d, i, modal, risiko_pct, ihsg=ihsg, dana=dana_kode)
            liar = gerak_liar(d) if d is not None and len(d) > 2 else 0.0
            if liar > LIAR_BATAS:
                h["Catatan"] = ", ".join(x for x in [f"⚠️ liar (±{liar:.0f}%/hari)",
                                                     h.get("Catatan", "")] if x)
                if hindari_liar and h.get("Status") in ("BELI", "TUNGGU"):
                    h["Status"] = "PANTAU"
            hasil_i.append(h)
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
               "baru 1 candle) • PANTAU = skor 3–4, di bawah VWAP, atau resisten terlalu "
               "dekat • vs IHSG = selisih % saham dengan IHSG hari ini • "
               "**Cara pakai BELI (hasil backtest 60 hari):** pasang ANTREAN beli di harga "
               "Entry (VWAP/EMA9), berlaku 1 jam; tidak match → batalkan. TP = +1% (TP1) untuk "
               "semua lot, SL di kolom Stop, belum kena sampai 15:45 → jual. Saat IHSG di bawah "
               "EMA20 tidak ada BELI. Untung backtest tipis (+0,25%/transaksi): pakai lot kecil.")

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
    periode_muat = "1y" if (tt_min and periode == "6mo") else periode
    semua = muat_semua(tuple(kode_list), periode_muat)
    tt_semua = {}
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
            tt_semua[kode] = trend_template(df)
        except Exception as e:
            st.warning(f"{kode}: gagal ambil data ({e})")

# ---------- Trend Template + kekuatan relatif (lintas saham) ----------
from intraday import TAMBANG  # noqa: E402
from sinyal import bulatkan  # noqa: E402
rs_semua = rs_rank({k: t["ret_w"] for k, t in tt_semua.items()})
ihsg_lemah = False
if pakai_pullback:
    try:
        ih = muat_ihsg()
        ihsg_lemah = bool(ih["bawah_ema20"])
        (st.error if ihsg_lemah else st.info)(
            f"IHSG {ih['harga']:,.0f} ({ih['chg']:+.2f}%) — "
            + ("di BAWAH EMA20: tidak ada BELI baru (hasil backtest: rugi saat pasar lemah)."
               if ihsg_lemah else "di atas EMA20: pasar sehat, sinyal BELI boleh dipakai."))
    except Exception as e:
        st.warning(f"IHSG gagal diambil ({e}); filter IHSG dilewati.")
for kode, r in hasil.items():
    atr_akhir = float(r["df"]["ATR"].iloc[-1])
    ema20 = float(r["df"]["Close"].ewm(span=20, adjust=False).mean().iloc[-1])
    regang = (r["harga"] - ema20) / atr_akhir if atr_akhir else 0.0
    r["ema20"], r["regang"] = ema20, regang
    r["zona_wajar"] = f"{bulatkan(ema20):,.0f}–{bulatkan(ema20 + MAKS_REGANG * atr_akhir):,.0f}"
    r["posisi_harga"] = ("MAHAL" if regang > MAKS_REGANG else
                         "Wajar" if regang >= 0 else "Di bawah EMA20")
    if pakai_pullback:
        if cara_antre.startswith("1x"):
            antre = bulatkan(r["harga"] - 1.0 * atr_akhir)
        elif cara_antre.startswith("Di EMA20"):
            antre = bulatkan(min(r["harga"] - 0.5 * atr_akhir, ema20))
        else:
            antre = bulatkan(r["harga"] - 0.5 * atr_akhir)
        risiko = antre - r["stop_loss"]
        r["entry"] = antre
        if risiko > 0:
            r["tp1"] = bulatkan(antre + rr1 * risiko, ke_bawah=False)
            r["tp2"] = bulatkan(antre + rr2 * risiko, ke_bawah=False)
            r["risiko_%"] = round(risiko / antre * 100, 2)
    tt = tt_semua[kode]
    rs = rs_semua.get(kode)
    nilai_tt = skor_tt(tt, rs)
    r["tt"], r["rs"], r["tt_skor"] = tt, rs, nilai_tt
    catatan = []
    if tt_min and r["sinyal"] == "BELI":
        if not tt["cukup"]:
            r["sinyal"] = "PANTAU"
            catatan.append("data < 1 tahun, tren belum bisa dinilai")
        elif nilai_tt < tt_min:
            r["sinyal"] = "PANTAU"
            catatan.append(f"tren belum kuat (Trend Template {nilai_tt}/8)")
    if r["sinyal"] == "PANTAU" and r["VolRasio"] < 1:
        catatan.append(f"volume sepi ({r['VolRasio']:.2f}x), tunggu ≥1x rata-rata")
        if r["risiko_%"] > maks_sl:
            catatan.append(f"SL juga terlalu lebar ({r['risiko_%']:.0f}% > {maks_sl}%)")
    liar = gerak_liar(r["df"])
    if liar > LIAR_BATAS and hindari_liar and r["sinyal"] == "BELI":
        r["sinyal"] = "PANTAU"
        catatan.append(f"saham liar (pernah ±{liar:.0f}% sehari)")
    elif liar > LIAR_BATAS:
        catatan.append(f"⚠️ liar (±{liar:.0f}%/hari)")
    if r["sinyal"] == "BELI" and r["risiko_%"] > maks_sl:
        r["sinyal"] = "PANTAU"
        catatan.append(f"SL terlalu lebar ({r['risiko_%']:.0f}% > {maks_sl}%), terlalu volatil")
    if pakai_pullback and r["sinyal"] == "BELI" and r["entry"] <= r["stop_loss"]:
        r["sinyal"] = "PANTAU"
        catatan.append("SL terlalu dekat dengan harga antre")
    if wajib_wajar and r["sinyal"] == "BELI" and r["regang"] > MAKS_REGANG:
        r["sinyal"] = "PANTAU"
        catatan.append(f"harga MAHAL ({r['regang']:.1f}x ATR di atas EMA20), tunggu turun ke "
                       f"zona wajar {r['zona_wajar']}")
    if pakai_pullback and r["sinyal"] == "BELI" and ihsg_lemah:
        r["sinyal"] = "PANTAU"
        catatan.append("IHSG di bawah EMA20")
    if pakai_pullback and pantulan:
        if r["sinyal"] == "BELI":
            r["sinyal"] = "SIAP"
            catatan.insert(0, f"JANGAN beli dulu: tunggu harga turun ke ≤{r['entry']:,.0f} lalu "
                              "ditutup hijau di atasnya (1–3 hari ke depan)")
        p = cek_pantulan(r["df"], atr_sl, tt_min, maks_sl, hindari_liar, wajar=wajib_wajar)
        if p and not ihsg_lemah:
            risiko_p = r["harga"] - p["sl"]
            if risiko_p > 0 and risiko_p / r["harga"] * 100 <= maks_sl:
                r["sinyal"] = "BELI"
                r["entry"], r["stop_loss"] = r["harga"], p["sl"]
                r["tp1"] = bulatkan(r["harga"] + rr1 * risiko_p, ke_bawah=False)
                r["tp2"] = bulatkan(r["harga"] + rr2 * risiko_p, ke_bawah=False)
                r["risiko_%"] = round(risiko_p / r["harga"] * 100, 2)
                catatan = [c for c in catatan if not c.startswith(("JANGAN", "tren", "volume"))]
                catatan.insert(0, f"PANTULAN terkonfirmasi (sinyal {p['tgl']:%d-%m}): beli di "
                                  "harga BUKA besok, SL & TP dari kolom ini")
    turun = [c for c in catatan if c.startswith(("tren", "data <", "SL terlalu", "saham liar",
                                                  "IHSG", "harga MAHAL"))]
    if kode in TAMBANG:
        catatan.append("⚠️ tambang")
    for c in turun:
        r["alasan"] = r["alasan"] + [f"Diturunkan ke PANTAU: {c}"]
    # Seberapa dekat ke BELI: syarat yang sudah/belum terpenuhi (selain kondisi IHSG)
    syarat = [
        (r["skor"] >= 3, f"skor {r['skor']} (perlu ≥3)"),
        (r["VolRasio"] >= 1, f"volume {r['VolRasio']:.2f}x rata-rata (perlu ≥1x)"),
        (not tt_min or nilai_tt >= tt_min, f"tren {nilai_tt}/8 (perlu ≥{tt_min})"),
        (r["risiko_%"] <= maks_sl, f"SL {r['risiko_%']:.0f}% terlalu lebar (maks {maks_sl}%)"),
        (not (hindari_liar and liar > LIAR_BATAS), f"saham liar (pernah ±{liar:.0f}%/hari)"),
        (r["regang"] <= MAKS_REGANG, "harga MAHAL, sudah lari jauh di atas EMA20"),
    ]
    baris.append({
        "_lolos": sum(ok for ok, _ in syarat),
        "_kurang": "; ".join(t for ok, t in syarat if not ok),
        "Kode": kode, "Harga": int(r["harga"]), "Sinyal": r["sinyal"],
        "Skor": r["skor"], "TT": f"{nilai_tt}/8" if tt["cukup"] else "-",
        "RS": rs, "RSI": r["RSI"], "Vol x": r["VolRasio"],
        "Harga Wajar": r["posisi_harga"], "Zona Wajar": r["zona_wajar"],
        "Antre Beli": int(r["entry"]), "Stop Loss": int(r["stop_loss"]), "TP1": int(r["tp1"]),
        "TP2": int(r["tp2"]), "Risiko %": r["risiko_%"],
        "Catatan": ", ".join(catatan), "_tt": nilai_tt,
    })

if not baris:
    st.stop()

tabel = pd.DataFrame(baris)
tabel["_u"] = tabel["Sinyal"].map({"BELI": 0, "SIAP": 1, "PANTAU": 2}).fillna(3)
tabel = tabel.sort_values(["_u", "_tt", "Skor"], ascending=[True, False, False])
urut_dekat = (tabel[tabel["Sinyal"] != "BELI"]
              .sort_values(["_lolos", "_tt", "RS", "Vol x"], ascending=False, na_position="last"))
tabel = tabel.drop(columns=["_u", "_tt", "_lolos", "_kurang"])

# ================= TAMPILAN SEDERHANA: langsung keputusan =================
if not lanjutan:
    from zoneinfo import ZoneInfo  # noqa: E402
    import math  # noqa: E402
    WIB_ = ZoneInfo("Asia/Jakarta")
    sekarang = dt.datetime.now(WIB_)
    tgl_d = max(r["df"].index[-1] for r in hasil.values()).date()
    HARI_ = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
    sementara = (tgl_d == sekarang.date() and sekarang.weekday() < 5
                 and dt.time(9, 0) <= sekarang.time() < dt.time(16, 15))

    st.header("Keputusan malam ini")
    st.caption(f"Data penutupan {HARI_[tgl_d.weekday()]} {tgl_d:%d-%m-%Y}"
               + (" (SEMENTARA — bursa masih buka, keputusan final setelah 16:15)"
                  if sementara else ""))
    if rem_aktif:
        st.error("🛑 Rem darurat aktif: istirahat dulu, jangan buka posisi baru.")

    beli_df = tabel[tabel["Sinyal"] == "BELI"]
    siap_df = tabel[tabel["Sinyal"] == "SIAP"]

    if posisi_penuh:
        st.warning(f"Posisi sudah penuh ({jumlah_posisi}/{maks_posisi}): jangan beli saham baru. "
                   "Biarkan Auto Order SL/TP yang sudah terpasang bekerja.")
    elif beli_df.empty:
        st.success("✅ Tidak ada BELI malam ini — tidak perlu pasang order beli apa pun.")
    else:
        st.subheader(f"🟢 BELI besok pagi ({len(beli_df)})")
        for _, b_ in beli_df.iterrows():
            kd = b_["Kode"]
            harga_b, sl_b, tp_b = float(b_["Harga"]), float(b_["Stop Loss"]), float(b_["TP2"])
            rugi_lot = (harga_b - sl_b) * 100 + harga_b * 100 * 0.004
            lot_r = math.floor(modal * 0.01 / rugi_lot) if rugi_lot > 0 else 0
            jatah = min(dana, modal * maks_saham / 100)
            lot_d = math.floor(jatah / (harga_b * 100 * 1.0015))
            lot = max(0, min(lot_r, lot_d))
            batas_jual = np.busday_offset(np.datetime64(tgl_d), 10, roll="forward")
            batas_jual = pd.Timestamp(batas_jual).date()
            with st.container(border=True):
                st.markdown(f"### {kd}  ·  beli di harga BUKA besok (±{harga_b:,.0f})")
                if lot <= 0:
                    st.warning("Dana/risiko tidak cukup untuk 1 lot — lewati saham ini.")
                    continue
                untung = (tp_b * 0.9975 - harga_b * 1.0015) * 100 * lot
                rugi = (harga_b * 1.0015 - sl_b * 0.9975) * 100 * lot
                k1, k2, k3 = st.columns(3)
                k1.metric("Beli", f"{lot} lot", f"≈Rp{harga_b * 100 * lot:,.0f}", delta_color="off")
                k2.metric("Stop Loss", f"{sl_b:,.0f}", f"rugi maks ≈Rp{rugi:,.0f}", delta_color="inverse")
                k3.metric("Take Profit", f"{tp_b:,.0f}", f"untung ≈Rp{untung:,.0f}")
                st.code(f"{kd}  BELI {lot} lot di harga pembukaan besok\n"
                        f"   Setelah match → Auto Order:\n"
                        f"   SL  {sl_b:,.0f}  ({lot} lot)\n"
                        f"   TP  {tp_b:,.0f}  ({lot} lot)\n"
                        f"   Belum kena sampai {batas_jual:%d-%m-%Y} → jual", language=None)
                if "⚠️ tambang" in str(b_.get("Catatan", "")):
                    st.caption("⚠️ Saham tambang: gerak bisa tajam, disiplin SL.")
        st.caption("Kalau harga buka besok sudah DI ATAS TP atau DI BAWAH SL, batalkan "
                   "(jangan beli).")

    if beli_df.empty and not urut_dekat.empty:
        st.subheader("🔎 3 saham paling mendekati BELI")
        st.caption("Ini BUKAN sinyal beli — hanya daftar pantau. Hasil backtest hanya berlaku "
                   "kalau saham ini nanti benar-benar muncul sebagai BELI hijau.")
        if ihsg_lemah:
            st.caption("⏸️ Semua saham juga masih menunggu IHSG ditutup di atas EMA20.")
        for _, b_ in urut_dekat.head(3).iterrows():
            with st.container(border=True):
                st.markdown(f"**{b_['Kode']}** · {b_['Harga']:,.0f} · lolos "
                            f"**{int(b_['_lolos'])}/6** syarat"
                            + (" · 🔵 SIAP (tunggu pantulan)" if b_["Sinyal"] == "SIAP" else ""))
                if b_["_kurang"]:
                    st.markdown(f"Masih kurang: {b_['_kurang']}")
                else:
                    st.markdown("Semua syarat saham sudah lolos — tinggal menunggu "
                                + ("IHSG pulih / " if ihsg_lemah else "")
                                + "pantulan harga.")
                st.caption(f"Zona tunggu ≤{b_['Antre Beli']:,.0f} • SL acuan "
                           f"{b_['Stop Loss']:,.0f} • tren {b_['TT']} • RS {b_['RS']}")

    tunggu_ihsg = tabel[tabel["Catatan"].astype(str).str.contains("IHSG di bawah EMA20")]
    if not tunggu_ihsg.empty:
        with st.expander(f"⏸️ Menunggu IHSG pulih ({len(tunggu_ihsg)}) — sinyal bagus, tapi "
                         "ditahan karena pasar lemah"):
            st.caption("Saham ini lolos semua syarat lain. Begitu IHSG ditutup di atas EMA20, "
                       "saham ini kembali dinilai (SIAP → BELI setelah pantulan). Jangan dibeli "
                       "sekarang.")
            for _, b_ in tunggu_ihsg.iterrows():
                st.markdown(f"**{b_['Kode']}** — harga {b_['Harga']:,.0f} • zona tunggu "
                            f"≤{b_['Antre Beli']:,.0f} • SL {b_['Stop Loss']:,.0f}")

    if not siap_df.empty:
        with st.expander(f"🔵 Calon BELI berikutnya ({len(siap_df)}) — belum perlu tindakan"):
            for _, b_ in siap_df.iterrows():
                st.markdown(f"**{b_['Kode']}** — tunggu harga turun ke ≤{b_['Antre Beli']:,.0f} "
                            "lalu ditutup hijau. Kalau terjadi, besok malam muncul BELI di sini.")

    st.divider()
    st.markdown("**Saham yang sudah Anda pegang:** cukup pastikan Auto Order SL & TP masih "
                "terpasang. Tidak perlu dipantau setiap jam.")
    st.caption("Setelah membeli, ubah *Saham yang sedang dipegang* di sidebar (ikon » di "
               "kiri atas). Tabel lengkap, Intraday & Backtest: nyalakan *Tampilan lanjutan*. "
               "Bukan ajakan jual/beli; selalu cek ulang sebelum transaksi.")
    st.stop()
if hanya_beli:
    tabel = tabel[tabel["Sinyal"] == "BELI"]
    if tabel.empty:
        st.info("Tidak ada sinyal BELI hari ini.")
        st.stop()


def warna(v):
    return {"BELI": "background-color:#1b5e20;color:white",
            "SIAP": "background-color:#1565c0;color:white",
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
from zoneinfo import ZoneInfo  # noqa: E402
SEKARANG = dt.datetime.now(ZoneInfo("Asia/Jakarta"))
sesi_jalan = (tgl_data == SEKARANG.date() and SEKARANG.weekday() < 5
              and dt.time(9, 0) <= SEKARANG.time() < dt.time(16, 15))
st.caption(f"Data harga {'SEMENTARA (sesi berjalan)' if sesi_jalan else 'per penutupan'} "
           f"{HARI[tgl_data.weekday()]}, {tgl_data:%d-%m-%Y} • "
           "diperbarui otomatis tiap 10 menit")
if sesi_jalan:
    st.warning("Bursa masih buka: candle hari ini belum selesai, jadi volume (Vol x) "
               "masih separuh hari dan sinyal bisa berubah. Sinyal Harian FINAL "
               "setelah 16:15 WIB — pakai malam hari untuk pasang order.")
if tgl_data < hari_bursa_terakhir:
    st.warning("Data belum terbaru (mungkin hari libur bursa atau Yahoo terlambat).")
def warna_wajar(v):
    return ("color:#e53935;font-weight:bold" if v == "MAHAL" else
            "color:#43a047;font-weight:bold" if v == "Wajar" else "color:#9e9e9e")


gaya = (tabel.style.map(warna, subset=["Sinyal"])
        .map(warna_wajar, subset=["Harga Wajar"])
        .map(warna_vol, subset=["Vol x"])
        .format({"Harga": "{:,.0f}", "Antre Beli": "{:,.0f}", "Stop Loss": "{:,.0f}", "TP1": "{:,.0f}",
                 "TP2": "{:,.0f}", "RSI": "{:.1f}", "Vol x": "{:.2f}x",
                 "Risiko %": "{:.1f}%", "RS": "{:.0f}"}, na_rep="-"))
st.dataframe(gaya, hide_index=True, use_container_width=True)
st.caption("BELI = skor ≥3 + volume ≥ rata-rata"
           + (f" + Trend Template ≥{tt_min}/8" if tt_min else "")
           + f" + SL ≤{maks_sl}%"
           + " • PANTAU = teknikal bagus tapi volume sepi / tren belum kuat / terlalu volatil • "
           "TT = syarat Trend Template yang lolos • RS = kekuatan relatif 1–99 "
           f"dibanding saham lain di daftar (≥{RS_MIN} = kuat) • "
           "Risiko % = jarak Antre Beli ke Stop Loss • **Harga Wajar**: Wajar = harga di dalam "
           "*Zona Wajar* (EMA20 s/d EMA20 + 1,5x ATR); MAHAL = sudah lari terlalu jauh, rawan "
           "turun lagi setelah dibeli — tunggu masuk zona wajar"
           + ((" • **SIAP** = sinyal baru, JANGAN beli dulu; tunggu harga turun ke *Antre Beli* "
               "lalu ditutup hijau di atasnya • **BELI** = pantulan sudah terjadi hari ini: beli "
               "di harga BUKA besok pagi, lalu Auto Order SL (Stop Loss) dan TP2 untuk semua lot "
               "(backtest terbaik: TP 2x risiko). Belum kena dalam 10 hari bursa → jual.")
              if pakai_pullback and pantulan else
              (" • **Cara pakai BELI:** pasang antrean beli di harga *Antre Beli* (berlaku 2 hari "
               "bursa, kalau tidak match batalkan, jangan kejar). Setelah match: Auto Order SL, "
               "jual separuh di TP1, lalu naikkan SL sisa ke harga beli + biaya, sisa di TP2.")
              if pakai_pullback else ""))

# ---------- Detail per saham ----------
st.subheader("Detail")
pilih = st.selectbox("Pilih saham", tabel["Kode"].tolist())
r = hasil[pilih]
df = r["df"].tail(120)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Sinyal", r["sinyal"], f"skor {r['skor']:+d}")
c2.metric("Antre Beli" if pakai_pullback else "Entry", f"{r['entry']:,.0f}")
c3.metric("Stop Loss", f"{r['stop_loss']:,.0f}", f"-{r['risiko_%']}%")
c4.metric("TP1 / TP2", f"{r['tp1']:,.0f} / {r['tp2']:,.0f}")

st.markdown("**Alasan:**\n" + "\n".join(f"- {x}" for x in r["alasan"]))
if r["tt"]["cukup"]:
    cek = [f"- {'✅' if ok else '❌'} {nama}" for nama, ok in r["tt"]["detail"]]
    cek.append(f"- {'✅' if (r['rs'] or 0) >= RS_MIN else '❌'} Kekuatan relatif "
               f"RS {r['rs'] if r['rs'] is not None else '-'} (≥{RS_MIN})")
    st.markdown(f"**Trend Template: {r['tt_skor']}/8**\n" + "\n".join(cek))
else:
    st.markdown("**Trend Template:** data kurang dari 1 tahun")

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
if r["tt"]["cukup"]:
    for nama_ma, w in [("ma50", "#4caf50"), ("ma150", "#795548"), ("ma200", "#e91e63")]:
        seri = r["tt"][nama_ma].reindex(df.index)
        fig.add_trace(go.Scatter(x=df.index, y=seri, name=nama_ma.upper(),
                                 line=dict(color=w, width=1, dash="dot")), 1, 1)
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
