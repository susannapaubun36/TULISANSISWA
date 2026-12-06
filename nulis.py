import os
import sqlite3
import hashlib
import secrets
import base64
from pathlib import Path
from datetime import datetime
from urllib.parse import quote_plus

import streamlit as st
import certifi
from PIL import Image, UnidentifiedImageError
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from bson import ObjectId


# =========================================================
# 1. KONFIGURASI APLIKASI
# =========================================================
st.set_page_config(
    page_title="Portal Karya Siswa",
    page_icon="🎓",
    layout="wide",
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data_karya_siswa"
UPLOAD_DIR = DATA_DIR / "gambar"
DB_PATH = DATA_DIR / "sekolah.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

GURU_EMAIL = os.getenv("GURU_EMAIL", "guru@sekolah.sch.id").strip().lower()
GURU_PASSWORD = os.getenv("GURU_PASSWORD", "1234")

BATAS_GAMBAR = 10 * 1024 * 1024  # 10 MB


# =========================================================
# 2. KONEKSI MONGODB ATLAS
# File konfigurasi: .streamlit/secrets.toml
# =========================================================
@st.cache_resource
def koneksi_mongodb():
    """
    Membuat koneksi ke MongoDB Atlas.
    Menggunakan sertifikat CA dari certifi untuk validasi TLS.
    """
    if "mongodb" not in st.secrets:
        raise RuntimeError(
            "Bagian [mongodb] tidak ditemukan. Periksa "
            ".streamlit/secrets.toml."
        )

    konfigurasi = st.secrets["mongodb"]
    uri = konfigurasi.get("uri", "").strip()
    nama_database = konfigurasi.get("database", "portal_siswa").strip()

    if not uri:
        raise RuntimeError("URI MongoDB belum diisi di secrets.toml.")

    client = MongoClient(
        uri,
        tls=True,
        tlsCAFile=certifi.where(),
        serverSelectionTimeoutMS=30000,
        connectTimeoutMS=30000,
        socketTimeoutMS=30000,
        retryWrites=True,
        appName="PortalKaryaSiswa",
    )

    # Memaksa tes koneksi agar kesalahan muncul saat koneksi diuji.
    client.admin.command("ping")
    return client[nama_database]


def koleksi_gambar():
    return koneksi_mongodb()["gambar_karya"]


def ambil_gambar_mongodb(mongo_id):
    """Mengambil gambar Base64 dari MongoDB dan mengembalikan bytes."""
    if not mongo_id:
        return None

    try:
        object_id = ObjectId(str(mongo_id))
    except Exception:
        return None

    dokumen = koleksi_gambar().find_one(
        {"_id": object_id},
        {"gambar_base64": 1}
    )

    if not dokumen or not dokumen.get("gambar_base64"):
        return None

    return base64.b64decode(dokumen["gambar_base64"])


# =========================================================
# 3. DATABASE SQLITE UNTUK DATA SISWA, RUBRIK, DAN NILAI
# =========================================================
def koneksi_sqlite():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def siapkan_database():
    with koneksi_sqlite() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS siswa (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nama TEXT NOT NULL,
                nisn TEXT NOT NULL UNIQUE,
                kelas TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS rubrik (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kode TEXT NOT NULL UNIQUE,
                judul TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS karya (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                siswa_id INTEGER NOT NULL,
                rubrik_id INTEGER NOT NULL,
                nama_file TEXT NOT NULL,
                waktu_upload TEXT NOT NULL,
                nilai INTEGER,
                umpan_balik TEXT,
                dinilai_oleh TEXT,
                waktu_penilaian TEXT,
                mongo_id TEXT,
                FOREIGN KEY(siswa_id) REFERENCES siswa(id),
                FOREIGN KEY(rubrik_id) REFERENCES rubrik(id)
            )
        """)

        # Menambahkan mongo_id pada database lama jika kolom belum ada.
        kolom = [
            baris[1]
            for baris in conn.execute("PRAGMA table_info(karya)").fetchall()
        ]
        if "mongo_id" not in kolom:
            conn.execute("ALTER TABLE karya ADD COLUMN mongo_id TEXT")


siapkan_database()


def baca_data(query, params=()):
    with koneksi_sqlite() as conn:
        return conn.execute(query, params).fetchall()


def jalankan(query, params=()):
    with koneksi_sqlite() as conn:
        conn.execute(query, params)


def sudah_login():
    return st.session_state.get("guru_login", False)


# =========================================================
# 4. TAMPILAN HEADER DAN SIDEBAR
# =========================================================
st.markdown("""
<style>
.main-title {
    font-family: 'Trebuchet MS', sans-serif;
    font-size: 34px;
    font-weight: 900;
    text-align: center;
    background: linear-gradient(90deg, #2563eb, #9333ea, #db2777, #059669);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}
.info-box {
    padding: 14px;
    border-radius: 12px;
    background-color: rgba(100, 116, 139, 0.10);
}
</style>
<div class="main-title">🎓 PORTAL KARYA SISWA</div>
<p style="text-align:center">
Dokumentasi, publikasi, dan penilaian hasil karya peserta didik
</p>
""", unsafe_allow_html=True)

st.sidebar.title("📚 Menu Utama")

menu = st.sidebar.radio(
    "Pilih halaman:",
    [
        "Beranda",
        "A. Daftarkan Siswa",
        "B. Daftarkan Rubrik",
        "C. Unggah Gambar Hasil",
        "D. Penilaian dan Umpan Balik Guru",
        "Login Guru",
    ],
)

st.sidebar.divider()

if sudah_login():
    st.sidebar.success("Guru sudah login")
    st.sidebar.caption(GURU_EMAIL)
    if st.sidebar.button("Keluar / Logout"):
        st.session_state["guru_login"] = False
        st.rerun()
else:
    st.sidebar.info("Mode pengunjung")


# =========================================================
# 5. BERANDA
# =========================================================
if menu == "Beranda":
    siswa_count = baca_data("SELECT COUNT(*) FROM siswa")[0][0]
    rubrik_count = baca_data("SELECT COUNT(*) FROM rubrik")[0][0]
    karya_count = baca_data("SELECT COUNT(*) FROM karya")[0][0]

    c1, c2, c3 = st.columns(3)
    c1.metric("Jumlah Siswa", siswa_count)
    c2.metric("Jumlah Rubrik", rubrik_count)
    c3.metric("Jumlah Karya", karya_count)

    st.subheader("Selamat Datang!")
    st.write(
        "Portal ini digunakan untuk mendaftarkan siswa, mengelola rubrik, "
        "mengunggah hasil karya, serta memberikan penilaian dan umpan balik."
    )
    st.info(
        "Karya yang diunggah dapat dilihat oleh pengunjung aplikasi. "
        "Jangan unggah data pribadi atau gambar yang belum mendapat izin publikasi."
    )

    st.subheader("🖼️ Karya Siswa Terbaru")
    daftar_karya = baca_data("""
        SELECT k.id, s.nama, s.kelas, r.judul,
               k.nama_file, k.waktu_upload, k.nilai,
               k.umpan_balik, k.mongo_id
        FROM karya k
        JOIN siswa s ON s.id = k.siswa_id
        JOIN rubrik r ON r.id = k.rubrik_id
        ORDER BY k.id DESC
    """)

    if not daftar_karya:
        st.caption("Belum ada gambar karya yang diunggah.")
    else:
        for item in daftar_karya:
            _, nama, kelas, judul, nama_file, waktu, nilai, feedback, mongo_id = item
            path_lokal = UPLOAD_DIR / nama_file

            with st.container(border=True):
                kiri, kanan = st.columns([1, 2])

                with kiri:
                    try:
                        gambar_bytes = ambil_gambar_mongodb(mongo_id)
                        if gambar_bytes:
                            st.image(gambar_bytes, use_container_width=True)
                        elif path_lokal.is_file():
                            st.image(str(path_lokal), use_container_width=True)
                        else:
                            st.warning("Gambar tidak ditemukan di MongoDB maupun folder lokal.")
                    except (PyMongoError, RuntimeError, ValueError, KeyError) as err:
                        if path_lokal.is_file():
                            st.image(str(path_lokal), use_container_width=True)
                            st.caption("Menampilkan salinan lokal karena MongoDB tidak terhubung.")
                        else:
                            st.error(f"Gambar gagal dimuat dari MongoDB: {err}")

                with kanan:
                    st.subheader(nama)
                    st.write(f"**Kelas:** {kelas}")
                    st.write(f"**Rubrik:** {judul}")
                    st.caption(f"Waktu unggah: {waktu}")
                    if nilai is not None:
                        st.write(f"**Nilai guru:** {nilai}/100")
                    if feedback:
                        st.write(f"**Umpan balik:** {feedback}")


# =========================================================
# 6. A. DAFTARKAN SISWA
# =========================================================
elif menu == "A. Daftarkan Siswa":
    st.header("👩‍🎓 Daftarkan Siswa")

    with st.form("form_siswa", clear_on_submit=True):
        nama = st.text_input("Nama siswa")
        nisn = st.text_input("NISN", max_chars=20)
        kelas = st.text_input("Kelas", placeholder="Contoh: VII A")
        simpan = st.form_submit_button("Simpan Data Siswa")

        if simpan:
            if not nama.strip() or not nisn.strip() or not kelas.strip():
                st.error("Semua kolom wajib diisi.")
            elif not nisn.strip().isdigit():
                st.error("NISN harus berupa angka.")
            else:
                try:
                    jalankan(
                        "INSERT INTO siswa (nama, nisn, kelas) VALUES (?, ?, ?)",
                        (nama.strip(), nisn.strip(), kelas.strip()),
                    )
                    st.success("Data siswa berhasil disimpan.")
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error("NISN sudah terdaftar.")

    st.subheader("Daftar Siswa")
    siswa = baca_data(
        "SELECT id, nama, nisn, kelas FROM siswa ORDER BY nama"
    )

    if siswa:
        st.dataframe(
            [
                {"No": i, "Nama Siswa": x[1], "NISN": x[2], "Kelas": x[3]}
                for i, x in enumerate(siswa, start=1)
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Belum ada siswa yang didaftarkan.")


# =========================================================
# 7. B. DAFTARKAN RUBRIK
# =========================================================
elif menu == "B. Daftarkan Rubrik":
    st.header("📋 Daftarkan Rubrik")

    with st.form("form_rubrik", clear_on_submit=True):
        kode = st.text_input("Kode rubrik", placeholder="Contoh: RB001")
        judul = st.text_input("Judul rubrik")
        simpan = st.form_submit_button("Simpan Rubrik")

        if simpan:
            if not kode.strip() or not judul.strip():
                st.error("Kode dan judul rubrik wajib diisi.")
            else:
                try:
                    jalankan(
                        "INSERT INTO rubrik (kode, judul) VALUES (?, ?)",
                        (kode.strip().upper(), judul.strip()),
                    )
                    st.success("Rubrik berhasil disimpan.")
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error("Kode rubrik sudah digunakan.")

    st.subheader("Daftar Rubrik")
    rubrik = baca_data(
        "SELECT id, kode, judul FROM rubrik ORDER BY kode"
    )

    if rubrik:
        st.dataframe(
            [
                {"No": i, "Kode Rubrik": x[1], "Judul Rubrik": x[2]}
                for i, x in enumerate(rubrik, start=1)
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Belum ada rubrik.")


# =========================================================
# 8. C. UNGGAH GAMBAR HASIL
# =========================================================
elif menu == "C. Unggah Gambar Hasil":
    st.header("📷 Unggah Gambar Hasil Karya")
    st.write("Pilih gambar dari laptop atau gunakan foto dari HP.")

    siswa = baca_data("SELECT id, nama, kelas FROM siswa ORDER BY nama")
    rubrik = baca_data("SELECT id, kode, judul FROM rubrik ORDER BY kode")

    if not siswa or not rubrik:
        st.warning(
            "Daftarkan siswa dan rubrik terlebih dahulu sebelum mengunggah gambar."
        )
    else:
        pilihan_siswa = st.selectbox(
            "Nama siswa",
            siswa,
            format_func=lambda x: f"{x[1]} — Kelas {x[2]}",
        )
        pilihan_rubrik = st.selectbox(
            "Rubrik",
            rubrik,
            format_func=lambda x: f"{x[1]} — {x[2]}",
        )

        file_gambar = st.file_uploader(
            "Pilih gambar",
            type=["jpg", "jpeg", "png", "webp"],
            help="Format JPG, JPEG, PNG, atau WEBP. Maksimal 10 MB. Disimpan di MongoDB Atlas.",
        )

        if file_gambar is not None:
            if file_gambar.size > BATAS_GAMBAR:
                st.error("Ukuran gambar maksimal 10 MB.")
            else:
                try:
                    gambar_bytes = file_gambar.getvalue()
                    with Image.open(file_gambar) as img:
                        img.verify()

                    st.image(
                        gambar_bytes,
                        caption="Pratinjau gambar",
                        use_container_width=True,
                    )

                    if st.button("Simpan dan Publikasikan Gambar", type="primary"):
                        waktu = datetime.now().astimezone().strftime(
                            "%d-%m-%Y %H:%M:%S %Z"
                        )

                        dokumen_gambar = {
                            "nama_file": Path(file_gambar.name).name,
                            "content_type": file_gambar.type or "image/jpeg",
                            "gambar_base64": base64.b64encode(gambar_bytes).decode("ascii"),
                            "siswa_id": pilihan_siswa[0],
                            "nama_siswa": pilihan_siswa[1],
                            "kelas": pilihan_siswa[2],
                            "rubrik_id": pilihan_rubrik[0],
                            "kode_rubrik": pilihan_rubrik[1],
                            "judul_rubrik": pilihan_rubrik[2],
                            "waktu_upload": waktu,
                            "dibuat_pada": datetime.now().astimezone(),
                        }

                        hasil_mongo = None
                        try:
                            # Koneksi dan simpan gambar ke MongoDB.
                            koleksi = koleksi_gambar()
                            hasil_mongo = koleksi.insert_one(dokumen_gambar)
                            mongo_id = str(hasil_mongo.inserted_id)

                            # Simpan metadata dan relasi karya di SQLite.
                            try:
                                jalankan(
                                    """
                                    INSERT INTO karya
                                    (siswa_id, rubrik_id, nama_file, waktu_upload, mongo_id)
                                    VALUES (?, ?, ?, ?, ?)
                                    """,
                                    (
                                        pilihan_siswa[0],
                                        pilihan_rubrik[0],
                                        Path(file_gambar.name).name,
                                        waktu,
                                        mongo_id,
                                    ),
                                )
                            except Exception:
                                # Batalkan dokumen MongoDB jika SQLite gagal.
                                koleksi.delete_one({"_id": hasil_mongo.inserted_id})
                                raise

                            st.success(
                                "Gambar berhasil disimpan di MongoDB dan tercatat di Portal Karya Siswa."
                            )
                            st.rerun()

                        except PyMongoError as err:
                            st.error(
                                "Koneksi atau penyimpanan MongoDB gagal. "
                                "Periksa koneksi internet, Network Access Atlas, "
                                "URI, serta TLS. Detail teknis:"
                            )
                            st.code(str(err))
                        except Exception as err:
                            st.error(f"Gagal menyimpan data karya: {err}")

                except (UnidentifiedImageError, OSError, ValueError):
                    st.error("File tidak dapat dibaca sebagai gambar yang valid.")

    st.caption(
        "Gambar disimpan di MongoDB Atlas dalam bentuk Base64. Data siswa, "
        "rubrik, metadata karya, dan penilaian tetap tersimpan di SQLite lokal."
    )


# =========================================================
# 9. LOGIN GURU
# =========================================================
elif menu == "Login Guru":
    st.header("🔐 Login Guru")

    if sudah_login():
        st.success("Anda sudah login sebagai guru.")
    else:
        with st.form("login_guru"):
            email = st.text_input("Email guru")
            password = st.text_input("Password", type="password")
            masuk = st.form_submit_button("Login")

            if masuk:
                if (
                    secrets.compare_digest(email.strip().lower(), GURU_EMAIL)
                    and secrets.compare_digest(password, GURU_PASSWORD)
                ):
                    st.session_state["guru_login"] = True
                    st.success("Login berhasil.")
                    st.rerun()
                else:
                    st.error("Email atau password tidak sesuai.")

        st.caption(f"Email awal demo: {GURU_EMAIL}")
        st.caption("Password awal demo: 1234")
        st.warning(
            "Akun demo hanya untuk uji coba. Ganti kredensial sebelum aplikasi dipublikasikan."
        )


# =========================================================
# 10. D. PENILAIAN DAN UMPAN BALIK GURU
# =========================================================
elif menu == "D. Penilaian dan Umpan Balik Guru":
    st.header("📝 Penilaian dan Umpan Balik Guru")

    if not sudah_login():
        st.warning("Silakan login sebagai guru untuk memberikan penilaian.")
        st.info("Buka menu Login Guru pada sidebar.")
    else:
        daftar_karya = baca_data("""
            SELECT k.id, s.nama, s.kelas, r.kode, r.judul,
                   k.nama_file, k.waktu_upload, k.nilai,
                   k.umpan_balik, k.mongo_id
            FROM karya k
            JOIN siswa s ON s.id = k.siswa_id
            JOIN rubrik r ON r.id = k.rubrik_id
            ORDER BY k.id DESC
        """)

        if not daftar_karya:
            st.info("Belum ada gambar yang dapat dinilai.")
        else:
            pilihan = st.selectbox(
                "Pilih karya siswa",
                daftar_karya,
                format_func=lambda x: (
                    f"{x[1]} ({x[2]}) — {x[4]} — unggah {x[6]}"
                ),
            )

            id_karya = pilihan[0]
            path_lokal = UPLOAD_DIR / pilihan[5]

            try:
                gambar_bytes = ambil_gambar_mongodb(pilihan[9])
                if gambar_bytes:
                    st.image(
                        gambar_bytes,
                        caption=f"Karya: {pilihan[1]}",
                        use_container_width=True,
                    )
                elif path_lokal.is_file():
                    st.image(
                        str(path_lokal),
                        caption=f"Karya: {pilihan[1]}",
                        use_container_width=True,
                    )
                else:
                    st.warning("Gambar karya tidak ditemukan.")
            except (PyMongoError, RuntimeError, ValueError, KeyError) as err:
                if path_lokal.is_file():
                    st.image(
                        str(path_lokal),
                        caption=f"Karya: {pilihan[1]}",
                        use_container_width=True,
                    )
                    st.caption("Menampilkan salinan lokal karena MongoDB tidak terhubung.")
                else:
                    st.error(f"Gagal mengambil gambar dari MongoDB: {err}")

            st.write(f"**Siswa:** {pilihan[1]}")
            st.write(f"**Kelas:** {pilihan[2]}")
            st.write(f"**Kode rubrik:** {pilihan[3]}")
            st.write(f"**Judul rubrik:** {pilihan[4]}")
            st.write(f"**Waktu unggah:** {pilihan[6]}")

            nilai_awal = pilihan[7] if pilihan[7] is not None else 0
            feedback_awal = pilihan[8] or ""

            with st.form(f"form_nilai_{id_karya}"):
                nilai = st.number_input(
                    "Nilai (0–100)",
                    min_value=0,
                    max_value=100,
                    value=int(nilai_awal),
                    step=1,
                )
                feedback = st.text_area(
                    "Umpan balik guru",
                    value=feedback_awal,
                    placeholder="Tuliskan apresiasi dan saran perbaikan...",
                )
                simpan_nilai = st.form_submit_button("Simpan Penilaian")

                if simpan_nilai:
                    waktu_nilai = datetime.now().astimezone().strftime(
                        "%d-%m-%Y %H:%M:%S %Z"
                    )
                    jalankan(
                        """
                        UPDATE karya
                        SET nilai = ?, umpan_balik = ?,
                            dinilai_oleh = ?, waktu_penilaian = ?
                        WHERE id = ?
                        """,
                        (
                            int(nilai),
                            feedback.strip(),
                            GURU_EMAIL,
                            waktu_nilai,
                            id_karya,
                        ),
                    )
                    st.success("Penilaian dan umpan balik berhasil disimpan.")
                    st.rerun()

            st.subheader("Rekap Penilaian")
            rekap = baca_data("""
                SELECT s.nama, s.kelas, r.judul, k.nilai,
                       k.umpan_balik, k.waktu_penilaian
                FROM karya k
                JOIN siswa s ON s.id = k.siswa_id
                JOIN rubrik r ON r.id = k.rubrik_id
                ORDER BY k.id DESC
            """)

            st.dataframe(
                [
                    {
                        "Nama Siswa": x[0],
                        "Kelas": x[1],
                        "Rubrik": x[2],
                        "Nilai": x[3],
                        "Umpan Balik": x[4],
                        "Waktu Penilaian": x[5],
                    }
                    for x in rekap
                ],
                use_container_width=True,
                hide_index=True,
            )


# =========================================================
# 11. FOOTER
# =========================================================
st.sidebar.divider()
st.sidebar.caption("Portal Karya Siswa • Versi pengembangan")
