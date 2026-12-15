"""
app.py — pintu masuk. Jalankan:  streamlit run app.py
Halaman utama  : beranda.py (tampilan HP, 6 sinyal terkuat, Harian & Scalping)
Versi lengkap  : lengkap.py (tabel, Intraday, Backtest — tampilan lama)
"""
import streamlit as st

st.set_page_config(page_title="Sinyal Syariah", page_icon="📈", layout="centered",
                   initial_sidebar_state="collapsed")

halaman = st.navigation([
    st.Page("beranda.py", title="Sinyal (HP)", icon="📈", default=True),
    st.Page("lengkap.py", title="Versi lengkap", icon="📊"),
])
halaman.run()
