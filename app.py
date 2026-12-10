"""
Pendaftaran & Dashboard Admin — Kelas Persiapan UTBK (PK & PM)

Halaman:
  - Pendaftaran : form peserta + pembayaran QRIS + upload bukti
  - Admin       : ringkasan, verifikasi pembayaran, data, daftar peserta per subtes

Penyimpanan:
  - Google Sheets  -> jika st.secrets berisi [gcp_service_account] dan sheet_url (disarankan untuk Streamlit Cloud)
  - CSV lokal      -> fallback otomatis (data/pendaftar.csv), cocok untuk uji coba di laptop
"""

import base64
import io
import re
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

# ─────────────────────────── Konfigurasi ───────────────────────────
st.set_page_config(page_title="Kelas UTBK PK & PM", page_icon="📚", layout="wide")

TZ = ZoneInfo("Asia/Jakarta")
BASE_DIR = Path(__file__).parent
QRIS_PATH = BASE_DIR / "qris.png"          # taruh gambar QRIS yang sama di sini
LOCAL_CSV = BASE_DIR / "data" / "pendaftar.csv"
SHEET_NAME = "pendaftar"

PAKET = {
    "PK saja": {
        "nama": "Penalaran Kuantitatif (PK)",
        "subtes": ["PK"],
        "pertemuan": 4,
        "harga": 20_000,
        "grup": "https://chat.whatsapp.com/DBz2bqTBZS81RKBDM2Deao",
    },
    "PM saja": {
        "nama": "Penalaran Matematika (PM)",
        "subtes": ["PM"],
        "pertemuan": 4,
        "harga": 20_000,
        "grup": "https://chat.whatsapp.com/HsExhEsK6f6EDhX0xYWJXY",
    },
    "PK + PM": {
        "nama": "Paket Lengkap PK + PM",
        "subtes": ["PK", "PM"],
        "pertemuan": 8,
        "harga": 30_000,
        "grup": "https://chat.whatsapp.com/HKdntAbJoLGHiHZh2Eiyf3",
    },
}

STATUS = ["Menunggu verifikasi", "Terverifikasi", "Ditolak"]

COLUMNS = [
    "id", "waktu_daftar", "nama", "asal_sekolah", "jenjang", "no_wa", "email",
    "paket", "subtes", "pertemuan", "harga", "total_bayar",
    "nama_pengirim", "bukti", "status", "catatan",
]
NUMERIC = ["pertemuan", "harga", "total_bayar"]


# ─────────────────────────── Utilitas ───────────────────────────
def secret(key, default=None):
    try:
        return st.secrets[key]
    except Exception:
        return default


def rupiah(n) -> str:
    return "Rp" + f"{int(n):,}".replace(",", ".")


def normalisasi_wa(no: str) -> str:
    digits = re.sub(r"\D", "", no or "")
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    return digits


def kompres_bukti(file) -> str:
    """Kecilkan gambar bukti bayar jadi JPEG base64 (< ~45rb karakter, muat di 1 sel Sheets)."""
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(file)).convert("RGB")
    b64 = ""
    for size, q in [(700, 60), (560, 50), (440, 45), (340, 40), (260, 35)]:
        im = img.copy()
        im.thumbnail((size, size * 2))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode()
        if len(b64) < 45_000:
            break
    return b64


def bersihkan(df: pd.DataFrame) -> pd.DataFrame:
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = ""
    df = df[COLUMNS].copy().fillna("")
    for c in NUMERIC:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)
    df["status"] = df["status"].replace("", STATUS[0])
    return df


# ─────────────────────────── Penyimpanan ───────────────────────────
def pakai_sheets() -> bool:
    return bool(secret("gcp_service_account")) and bool(secret("sheet_url"))


@st.cache_resource(show_spinner=False)
def worksheet():
    import gspread

    gc = gspread.service_account_from_dict(dict(secret("gcp_service_account")))
    sh = gc.open_by_url(secret("sheet_url"))
    try:
        ws = sh.worksheet(SHEET_NAME)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(SHEET_NAME, rows=1000, cols=len(COLUMNS))
    if not ws.row_values(1):
        ws.update(range_name="A1", values=[COLUMNS])
    return ws


@st.cache_data(ttl=20, show_spinner="Memuat data...")
def muat_data() -> pd.DataFrame:
    if pakai_sheets():
        rows = worksheet().get_all_records(numericise_ignore=["all"])
        df = pd.DataFrame(rows)
    elif LOCAL_CSV.exists():
        df = pd.read_csv(LOCAL_CSV, dtype=str)
    else:
        df = pd.DataFrame(columns=COLUMNS)
    return bersihkan(df)


def simpan_pendaftar(row: dict):
    if pakai_sheets():
        worksheet().append_row([str(row[c]) for c in COLUMNS], value_input_option="RAW")
    else:
        LOCAL_CSV.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([row])[COLUMNS].to_csv(
            LOCAL_CSV, mode="a", header=not LOCAL_CSV.exists(), index=False
        )
    muat_data.clear()


def update_status(pid: str, status: str, catatan: str):
    if pakai_sheets():
        ws = worksheet()
        ids = ws.col_values(1)
        baris = ids.index(pid) + 1
        ws.update_cell(baris, COLUMNS.index("status") + 1, status)
        ws.update_cell(baris, COLUMNS.index("catatan") + 1, catatan)
    else:
        df = pd.read_csv(LOCAL_CSV, dtype=str).fillna("")
        df.loc[df["id"] == pid, ["status", "catatan"]] = [status, catatan]
        df.to_csv(LOCAL_CSV, index=False)
    muat_data.clear()


# ─────────────────────────── Halaman Pendaftaran ───────────────────────────
def kartu_harga():
    cols = st.columns(3)
    for col, (key, p) in zip(cols, PAKET.items()):
        with col.container(border=True):
            if key == "PK + PM":
                st.caption("⭐ PALING HEMAT — hemat " + rupiah(40_000 - p["harga"]))
            else:
                st.caption("Per subtes")
            st.markdown(f"**{p['nama']}**")
            st.markdown(f"### {rupiah(p['harga'])}")
            st.write(f"{p['pertemuan']}x pertemuan")


def halaman_pendaftaran():
    st.title("📚 Kelas Persiapan UTBK — PK & PM")
    st.write(
        "Kelas intensif **Penalaran Kuantitatif (PK)** dan **Penalaran Matematika (PM)**. "
        "Pilih satu subtes atau ambil keduanya biar lebih hemat."
    )
    kartu_harga()

    if st.session_state.get("terdaftar"):
        r = st.session_state["terdaftar"]
        st.success(f"Pendaftaran berhasil dikirim! ID pendaftaranmu: **{r['id']}**")
        st.write(
            f"Paket **{r['paket']}** ({r['pertemuan']}x pertemuan) — dibayar **{rupiah(r['total_bayar'])}**. "
            "Admin akan memverifikasi pembayaranmu dan menghubungi lewat WhatsApp."
        )
        grup = PAKET.get(r["paket"], {}).get("grup")
        if grup:
            with st.container(border=True):
                st.markdown(f"**Langkah selanjutnya: gabung grup WhatsApp kelas {r['paket']}**")
                st.caption("Info jadwal, link kelas, dan materi dibagikan di grup ini.")
                st.link_button(f"👥 Gabung grup kelas {r['paket']}", grup, type="primary", width="stretch")
        admin_wa = secret("admin_wa")
        if admin_wa:
            pesan = (
                f"Halo kak, saya {r['nama']} sudah daftar kelas UTBK paket {r['paket']}. "
                f"ID: {r['id']}, sudah bayar {rupiah(r['total_bayar'])}."
            )
            st.link_button("💬 Konfirmasi ke admin via WhatsApp",
                           f"https://wa.me/{normalisasi_wa(admin_wa)}?text={quote(pesan)}")
        if st.button("Daftarkan orang lain"):
            st.session_state.pop("terdaftar", None)
            st.rerun()
        return

    st.divider()
    kiri, kanan = st.columns([1.2, 1], gap="large")

    with kiri:
        st.subheader("1. Data diri")
        nama = st.text_input("Nama lengkap *")
        c1, c2 = st.columns(2)
        sekolah = c1.text_input("Asal sekolah *")
        jenjang = c2.selectbox("Status", ["Kelas 12", "Gap year / alumni", "Kelas 11", "Lainnya"])
        c3, c4 = st.columns(2)
        wa = c3.text_input("No. WhatsApp *", placeholder="08xxxxxxxxxx")
        email = c4.text_input("Email (opsional)")

        st.subheader("2. Pilih paket")
        paket = st.radio(
            "Paket *",
            list(PAKET.keys()),
            format_func=lambda k: f"{PAKET[k]['nama']} — {rupiah(PAKET[k]['harga'])} / {PAKET[k]['pertemuan']}x pertemuan",
            index=2,
        )

    p = PAKET[paket]
    total = p["harga"]

    with kanan:
        st.subheader("3. Pembayaran")
        with st.container(border=True):
            st.write(f"Paket: **{p['nama']}** ({p['pertemuan']}x pertemuan)")
            st.markdown(f"## Total bayar {rupiah(total)}")
            st.caption("Scan QRIS di bawah, masukkan nominal sesuai total, lalu screenshot bukti pembayarannya.")
        if QRIS_PATH.exists():
            st.image(str(QRIS_PATH), caption="Scan QRIS dengan e-wallet / m-banking apa pun", width="stretch")
        else:
            st.warning("Gambar QRIS belum dipasang (qris.png).")

    st.divider()
    st.subheader("4. Konfirmasi pembayaran")
    c5, c6 = st.columns(2)
    pengirim = c5.text_input("Nama akun pengirim *", help="Nama yang tertera di e-wallet / rekening yang dipakai bayar")
    bukti = c6.file_uploader("Upload bukti pembayaran *", type=["png", "jpg", "jpeg"])
    setuju = st.checkbox("Saya sudah membayar sesuai nominal dan data di atas benar.")

    if st.button("Kirim pendaftaran", type="primary", width="stretch"):
        error = []
        if not nama.strip():
            error.append("Nama lengkap wajib diisi.")
        if not sekolah.strip():
            error.append("Asal sekolah wajib diisi.")
        no_wa = normalisasi_wa(wa)
        if not (10 <= len(no_wa) <= 15):
            error.append("Nomor WhatsApp tidak valid.")
        if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()):
            error.append("Format email tidak valid.")
        if not pengirim.strip():
            error.append("Nama akun pengirim wajib diisi.")
        if bukti is None:
            error.append("Bukti pembayaran wajib diupload.")
        if not setuju:
            error.append("Centang pernyataan pembayaran terlebih dahulu.")
        if error:
            for e in error:
                st.error(e)
            return

        row = {
            "id": "UTBK-" + uuid.uuid4().hex[:6].upper(),
            "waktu_daftar": datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
            "nama": nama.strip().title(),
            "asal_sekolah": sekolah.strip(),
            "jenjang": jenjang,
            "no_wa": no_wa,
            "email": email.strip(),
            "paket": paket,
            "subtes": ", ".join(p["subtes"]),
            "pertemuan": p["pertemuan"],
            "harga": p["harga"],
            "total_bayar": total,
            "nama_pengirim": pengirim.strip(),
            "bukti": kompres_bukti(bukti),
            "status": STATUS[0],
            "catatan": "",
        }
        with st.spinner("Mengirim pendaftaran..."):
            try:
                simpan_pendaftar(row)
            except Exception as e:
                st.error(f"Gagal menyimpan pendaftaran, coba lagi sebentar. ({e})")
                return
        st.session_state["terdaftar"] = row
        st.rerun()


# ─────────────────────────── Halaman Admin ───────────────────────────
def link_wa(no, pesan=""):
    url = f"https://wa.me/{no}"
    return url + (f"?text={quote(pesan)}" if pesan else "")


def halaman_admin():
    st.title("🛠️ Dashboard Admin — Kelas UTBK")

    pw = secret("admin_password")
    if not pw:
        st.error("Set `admin_password` di secrets terlebih dahulu.")
        return
    if not st.session_state.get("admin_ok"):
        masuk = st.text_input("Password admin", type="password")
        if st.button("Masuk"):
            if masuk == pw:
                st.session_state["admin_ok"] = True
                st.rerun()
            else:
                st.error("Password salah.")
        return

    top = st.columns([6, 1])
    top[0].caption("Sumber data: " + ("Google Sheets" if pakai_sheets() else "CSV lokal (data/pendaftar.csv)"))
    if top[1].button("🔄 Refresh"):
        muat_data.clear()
        st.rerun()

    df = muat_data()
    if df.empty:
        st.info("Belum ada pendaftar.")
        return

    df["waktu_daftar"] = pd.to_datetime(df["waktu_daftar"], errors="coerce")
    ok = df[df["status"] == "Terverifikasi"]

    tab1, tab2, tab3, tab4 = st.tabs(["📊 Ringkasan", "✅ Verifikasi", "📋 Data pendaftar", "👥 Daftar peserta"])

    # ── Ringkasan
    with tab1:
        m = st.columns(4)
        m[0].metric("Total pendaftar", len(df))
        m[1].metric("Menunggu verifikasi", int((df["status"] == STATUS[0]).sum()))
        m[2].metric("Terverifikasi", len(ok))
        m[3].metric("Pemasukan terverifikasi", rupiah(ok["total_bayar"].sum()))

        s = st.columns(3)
        pk = ok["subtes"].str.contains("PK").sum()
        pm = ok["subtes"].str.contains("PM").sum()
        s[0].metric("Peserta kelas PK", int(pk), help="Terverifikasi, termasuk paket PK + PM")
        s[1].metric("Peserta kelas PM", int(pm), help="Terverifikasi, termasuk paket PK + PM")
        s[2].metric("Potensi pemasukan (menunggu)", rupiah(df.loc[df["status"] == STATUS[0], "total_bayar"].sum()))

        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**Pendaftar per paket**")
            per_paket = (
                df.groupby(["paket", "status"]).size().unstack(fill_value=0)
                .reindex(index=list(PAKET.keys()), fill_value=0)
            )
            st.bar_chart(per_paket)
        with g2:
            st.markdown("**Pendaftar per hari**")
            harian = df.dropna(subset=["waktu_daftar"]).set_index("waktu_daftar").resample("D").size()
            st.line_chart(harian.rename("pendaftar"))

        st.markdown("**Asal sekolah teratas**")
        st.dataframe(
            df["asal_sekolah"].str.strip().str.upper().value_counts().head(10)
            .rename_axis("Asal sekolah").reset_index(name="Jumlah"),
            hide_index=True, width="stretch",
        )

    # ── Verifikasi
    with tab2:
        urut = df.assign(_o=df["status"].map({s: i for i, s in enumerate(STATUS)})).sort_values(["_o", "waktu_daftar"])
        hanya_pending = st.toggle("Tampilkan yang menunggu verifikasi saja", value=True)
        if hanya_pending:
            urut = urut[urut["status"] == STATUS[0]]
        if urut.empty:
            st.success("Tidak ada pembayaran yang menunggu verifikasi. 🎉")
        else:
            pid = st.selectbox(
                "Pilih pendaftar",
                urut["id"],
                format_func=lambda i: (lambda r: f"{r['id']} · {r['nama']} · {r['paket']} · {rupiah(r['total_bayar'])} · {r['status']}")(
                    urut.set_index("id").loc[i].to_dict() | {"id": i}
                ),
            )
            r = df.set_index("id").loc[pid]
            a, b = st.columns([1, 1.3], gap="large")
            with a:
                if r["bukti"]:
                    st.image(base64.b64decode(r["bukti"]), caption="Bukti pembayaran", width="stretch")
                else:
                    st.warning("Tidak ada bukti.")
            with b:
                st.markdown(f"### {r['nama']}")
                st.write(f"**Sekolah:** {r['asal_sekolah']} ({r['jenjang']})")
                st.write(f"**Paket:** {r['paket']} — {r['pertemuan']}x pertemuan")
                st.write(f"**Harus bayar:** {rupiah(r['total_bayar'])}")
                st.write(f"**Nama pengirim:** {r['nama_pengirim']}")
                st.write(f"**Waktu daftar:** {r['waktu_daftar']}")
                st.write(f"**WhatsApp:** +{r['no_wa']}" + (f" · **Email:** {r['email']}" if r["email"] else ""))

                status = st.radio("Status", STATUS, index=STATUS.index(r["status"]) if r["status"] in STATUS else 0, horizontal=True)
                catatan = st.text_input("Catatan (opsional)", value=r["catatan"])
                if st.button("Simpan status", type="primary"):
                    update_status(pid, status, catatan)
                    st.success("Status disimpan.")
                    st.rerun()

                if r["status"] == "Terverifikasi":
                    pesan = (
                        f"Halo {r['nama']}! Pembayaran kelas UTBK paket {r['paket']} ({r['pertemuan']}x pertemuan) "
                        f"sudah terverifikasi ✅. Kalau belum masuk grup kelas, gabung di sini ya: "
                        f"{PAKET.get(r['paket'], {}).get('grup', '')}"
                    )
                elif r["status"] == "Ditolak":
                    pesan = f"Halo {r['nama']}, pembayaran pendaftaran kelas UTBK (ID {pid}) belum bisa kami verifikasi. {catatan}"
                else:
                    pesan = f"Halo {r['nama']}, terima kasih sudah mendaftar kelas UTBK paket {r['paket']}."
                st.link_button("💬 Chat peserta via WhatsApp", link_wa(r["no_wa"], pesan))

    # ── Data pendaftar
    with tab3:
        f1, f2, f3 = st.columns([1, 1, 1.4])
        fs = f1.multiselect("Status", STATUS, default=STATUS)
        fp = f2.multiselect("Paket", list(PAKET.keys()), default=list(PAKET.keys()))
        cari = f3.text_input("Cari nama / sekolah / ID")
        view = df[df["status"].isin(fs) & df["paket"].isin(fp)]
        if cari:
            q = cari.lower()
            view = view[
                view["nama"].str.lower().str.contains(q, regex=False)
                | view["asal_sekolah"].str.lower().str.contains(q, regex=False)
                | view["id"].str.lower().str.contains(q, regex=False)
            ]
        tampil = view.drop(columns=["bukti"]).sort_values("waktu_daftar", ascending=False)
        tampil["wa"] = "https://wa.me/" + tampil["no_wa"]
        st.dataframe(
            tampil,
            hide_index=True,
            width="stretch",
            column_config={
                "waktu_daftar": st.column_config.DatetimeColumn("Waktu daftar", format="DD MMM YYYY, HH:mm"),
                "harga": st.column_config.NumberColumn("Harga", format="Rp%d"),
                "total_bayar": st.column_config.NumberColumn("Total bayar", format="Rp%d"),
                "wa": st.column_config.LinkColumn("Chat", display_text="WhatsApp"),
            },
        )
        st.caption(f"{len(view)} dari {len(df)} pendaftar")
        st.download_button(
            "⬇️ Download CSV",
            view.drop(columns=["bukti"]).to_csv(index=False).encode("utf-8"),
            file_name=f"pendaftar_utbk_{datetime.now(TZ):%Y%m%d}.csv",
            mime="text/csv",
        )

    # ── Daftar peserta per subtes
    with tab4:
        st.caption("Hanya peserta yang sudah terverifikasi. Berguna untuk mengisi grup kelas / absensi.")
        kpk, kpm = st.columns(2)
        for kol, sub, judul in [(kpk, "PK", "Kelas PK"), (kpm, "PM", "Kelas PM")]:
            peserta = ok[ok["subtes"].str.contains(sub)].sort_values("nama")[["nama", "asal_sekolah", "no_wa", "paket"]]
            with kol:
                st.markdown(f"**{judul} — {len(peserta)} peserta**")
                st.dataframe(peserta, hide_index=True, width="stretch")
                st.download_button(
                    f"⬇️ Download daftar {sub}",
                    peserta.to_csv(index=False).encode("utf-8"),
                    file_name=f"peserta_{sub.lower()}.csv",
                    mime="text/csv",
                    key=f"dl_{sub}",
                )

    st.sidebar.button("Keluar", on_click=lambda: st.session_state.pop("admin_ok", None))


# ─────────────────────────── Navigasi ───────────────────────────
halaman = st.sidebar.radio("Halaman", ["Pendaftaran", "Admin"], label_visibility="collapsed")
if halaman == "Pendaftaran":
    halaman_pendaftaran()
else:
    halaman_admin()
