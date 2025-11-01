# Smart Generator UT
Aplikasi Flask untuk membantu mahasiswa Universitas Terbuka membuat jawaban soal secara otomatis menggunakan AI (Google Gemini).

## Cara pakai (lokal)
1. Clone repo ini.
2. Buat virtual environment dan install dependencies:
   ```
   pip install -r requirements.txt
   ```
3. Buat file `.env` di root dan tambahkan:
   ```
   GEMINI_API_KEY=your_gemini_api_key
   ```
4. Jalankan aplikasi:
   ```
   python app.py
   ```
5. Buka http://127.0.0.1:5000

## Deploy ke Railway
- Pastikan kamu sudah menambahkan file `Procfile` dan `runtime.txt` (sudah termasuk di repo).
- Push repo ke GitHub, lalu hubungkan ke Railway (Deploy from GitHub).
- Tambahkan Environment Variable `GEMINI_API_KEY` di Railway Project Settings.

## Catatan
- Aplikasi ini menggunakan SQLite (`task_manager.db`). Jika dideploy di platform dengan filesystem ephemeral, pertimbangkan pakai PostgreSQL dan ubah koneksi DB.
- Jangan commit `.env` ke repository.
