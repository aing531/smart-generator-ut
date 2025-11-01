from flask import Flask, render_template, request, redirect, url_for
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
import sqlite3
import requests
import pytesseract
from PIL import Image
import os
import logging

# --- 1. SETUP LINGKUNGAN & KONFIGURASI ---
load_dotenv()

app = Flask(__name__)
DATABASE_NAME = 'task_manager.db'
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

logging.basicConfig(level=logging.INFO)

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# --- 2. DATABASE FUNGSI & SETUP ---

def get_db_connection():
    conn = sqlite3.connect(DATABASE_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def setup_database():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Tabel Mata Kuliah
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS MATA_KULIAH (
            mk_kode TEXT PRIMARY KEY,
            nama_mk TEXT NOT NULL
        )
    """)

    # Tabel Prompt Konteks
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS CONTEXT_PROMPT (
            mk_kode TEXT PRIMARY KEY,
            system_prompt TEXT NOT NULL,
            FOREIGN KEY (mk_kode) REFERENCES MATA_KULIAH (mk_kode)
        )
    """)

    # Tabel Riwayat Jawaban
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS RIWAYAT_JAWABAN (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mk_kode TEXT,
            soal TEXT,
            jawaban TEXT,
            contoh_kode TEXT,
            tanggal TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Data awal MK
    mk_data = [
        ('STSI4103', 'Sistem Operasi'),
        ('STSI4202', 'Analisis & Desain SI'),
        ('STSI4203', 'Basis Data'),
        ('STSI4205', 'Manajemen Proyek SI')
    ]
    prompt_data = [
        ('STSI4103', "Anda adalah ahli Sistem Operasi. Fokus pada penjadwalan CPU dan deadlock. Jawaban harus sangat teknis."),
        ('STSI4203', "Anda adalah Pakar Basis Data Relasional. Fokus pada Normalisasi, SQL, dan Desain ERD. Jawaban harus metodologis."),
        ('STSI4202', "Anda adalah Analis Sistem. Fokus pada tahapan SDLC, UML/DFD, dan analisis kebutuhan.")
    ]

    for kode, nama in mk_data:
        conn.execute("INSERT OR IGNORE INTO MATA_KULIAH VALUES (?, ?)", (kode, nama))
    for kode, prompt in prompt_data:
        conn.execute("INSERT OR IGNORE INTO CONTEXT_PROMPT VALUES (?, ?)", (kode, prompt))

    conn.commit()
    conn.close()

def get_all_mata_kuliah():
    conn = get_db_connection()
    mk_list = conn.execute("SELECT mk_kode, nama_mk FROM MATA_KULIAH").fetchall()
    conn.close()
    return mk_list

def get_system_prompt_by_mk(mk_kode):
    conn = get_db_connection()
    prompt = conn.execute("SELECT system_prompt FROM CONTEXT_PROMPT WHERE mk_kode = ?", (mk_kode,)).fetchone()
    conn.close()
    if prompt:
        return prompt['system_prompt']
    return "Anda adalah Asisten Akademik. Berikan jawaban yang terstruktur dan formal."

def simpan_riwayat(mk_kode, soal, jawaban, contoh_kode):
    """Simpan hasil AI ke database"""
    conn = get_db_connection()
    conn.execute(""
        INSERT INTO RIWAYAT_JAWABAN (mk_kode, soal, jawaban, contoh_kode)
        VALUES (?, ?, ?, ?)
    "", (mk_kode, soal, jawaban, contoh_kode))
    conn.commit()
    conn.close()

def ambil_semua_riwayat():
    conn = get_db_connection()
    riwayat = conn.execute("""
        SELECT r.id, r.mk_kode, m.nama_mk, r.soal, r.jawaban, r.contoh_kode, r.tanggal
        FROM RIWAYAT_JAWABAN r
        LEFT JOIN MATA_KULIAH m ON r.mk_kode = m.mk_kode
        ORDER BY r.tanggal DESC
    """).fetchall()
    conn.close()
    return riwayat

# --- 3. OCR & AI INTEGRATION ---

def ocr_image_to_text(image_path):
    """Membaca teks dari gambar"""
    try:
        text = pytesseract.image_to_string(Image.open(image_path), lang='ind')
        logging.info(f"OCR berhasil: {text[:80]}...")
        return text.strip()
    except Exception as e:
        logging.error(f"OCR gagal: {e}")
        return "Gagal membaca teks dari gambar."

def parse_ai_response(raw_text):
    parsed_data = {"jawaban_detail": raw_text, "contoh_kode": "Tidak ada contoh kode."}
    if "[[KODE_START]]" in raw_text:
        try:
            parts = raw_text.split("[[KODE_START]]", 1)
            parsed_data["jawaban_detail"] = parts[0].strip()
            code_part = parts[1].split("[[KODE_END]]", 1)[0]
            parsed_data["contoh_kode"] = code_part.strip()
        except:
            pass
    return parsed_data

def call_ai_api(prompt_final_ai):
    if not GEMINI_API_KEY:
        return {"status": "FAILED", "jawaban_detail": "Error: API Key tidak ditemukan di .env"}

    headers = {"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY}
    payload = {"contents": [{"parts": [{"text": prompt_final_ai}]}]}

    try:
        response = requests.post(
            "https://generativelanguage.googleapis.com/v1/models/gemini-2.5-flash:generateContent",
            headers=headers, json=payload, timeout=60
        )
        response.raise_for_status()
        data = response.json()
        raw_text = data['candidates'][0]['content']['parts'][0]['text']
        parsed = parse_ai_response(raw_text)
        return {"status": "SUCCESS", **parsed}
    except Exception as e:
        logging.error(f"Error API: {e}")
        return {"status": "FAILED", "jawaban_detail": f"Gagal menghubungi API ({e})"}

# --- 4. ROUTING FLASK ---

@app.route('/')
def home():
    return redirect(url_for('smart_generator'))

@app.route('/generator', methods=['GET', 'POST'])
def smart_generator():
    mk_list = get_all_mata_kuliah()

    if request.method == 'POST':
        if 'file' not in request.files or request.files['file'].filename == '':
            return render_template('generator_form.html', mk_list=mk_list, error="File wajib diunggah.")

        file = request.files['file']
        if not allowed_file(file.filename):
            return render_template('generator_form.html', mk_list=mk_list, error="Ekstensi file tidak diizinkan.")

        mk_kode = request.form.get('mk_kode')
        prompt_tambahan = request.form.get('prompt_tambahan', '').strip()

        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)

        text_soal = ocr_image_to_text(file_path)
        system_prompt = get_system_prompt_by_mk(mk_kode)

        prompt_final_ai = f"""
        --- SYSTEM CONTEXT ---
        {system_prompt}

        --- SOAL MENTAH ---
        {text_soal}

        --- INSTRUKSI TAMBAHAN ---
        {prompt_tambahan}

        Berikan jawaban yang terperinci dan tambahkan contoh kode dengan tag [[KODE_START]] dan [[KODE_END]] jika relevan.
        """

        ai_response = call_ai_api(prompt_final_ai)
        os.remove(file_path)

        if ai_response['status'] == 'SUCCESS':
            simpan_riwayat(mk_kode, text_soal, ai_response['jawaban_detail'], ai_response['contoh_kode'])
            return render_template('result.html', mk_kode=mk_kode, soal_diunggah=text_soal, jawaban=ai_response)
        else:
            return render_template('result.html', mk_kode=mk_kode, soal_diunggah=text_soal, error=ai_response['jawaban_detail'])

    return render_template('generator_form.html', mk_list=mk_list)

@app.route('/riwayat')
def riwayat():
    data = ambil_semua_riwayat()
    return render_template('riwayat.html', data=data)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# --- RUN APP ---
if __name__ == '__main__':
    setup_database()
    app.run(debug=True)
