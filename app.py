# app.py
import os, sqlite3, time
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory, jsonify
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

# ---------------- CONFIG ----------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
RECYCLE_FOLDER = os.path.join(BASE_DIR, 'recyclebin')
DB_PATH = os.path.join(BASE_DIR, 'database.db')

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RECYCLE_FOLDER, exist_ok=True)

TOTAL_STORAGE_BYTES = 30 * 1024**3  # 30 GB

app = Flask(__name__)
app.secret_key = 'replace_with_a_strong_secret_here'
app.config['MAX_CONTENT_LENGTH'] = 35 * 1024**3

CHUNK_SIZE = 4096 * 16  # for large file uploads

# ---------------- DATABASE ----------------
def get_db():
    db = getattr(app, '_database', None)
    if db is None:
        db = sqlite3.connect(DB_PATH, check_same_thread=False)
        db.row_factory = sqlite3.Row
        app._database = db
    return db

def init_db():
    db = get_db()
    db.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        filename_stored TEXT NOT NULL,
        filename_orig TEXT NOT NULL,
        size INTEGER NOT NULL,
        uploaded_at TEXT NOT NULL,
        deleted INTEGER DEFAULT 0,
        deleted_at TEXT,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")
    db.commit()

if not os.path.exists(DB_PATH):
    init_db()
    print("✅ Database initialized")

# ---------------- HELPERS ----------------
def user_folder(user_id):
    folder = os.path.join(UPLOAD_FOLDER, str(user_id))
    os.makedirs(folder, exist_ok=True)
    return folder

def recycle_folder(user_id):
    folder = os.path.join(RECYCLE_FOLDER, str(user_id))
    os.makedirs(folder, exist_ok=True)
    return folder

def allowed_file(filename):
    return True  # allow all; you can restrict types if needed

def human_size(n):
    for unit in ['B','KB','MB','GB','TB']:
        if n < 1024: return f"{n:.2f} {unit}"
        n /= 1024
    return f"{n:.2f} PB"

def get_folder_size(folder):
    total = 0
    for path, dirs, files in os.walk(folder):
        for f in files:
            try: total += os.path.getsize(os.path.join(path, f))
            except OSError: pass
    return total

def unique_filename(folder, filename):
    base, ext = os.path.splitext(filename)
    candidate = filename
    if os.path.exists(os.path.join(folder, candidate)):
        candidate = f"{base}_{int(time.time())}{ext}"
    return candidate

def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            flash("Please log in first", "warning")
            return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapper

# ---------------- AUTH ----------------
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','')
        if not username or not password:
            flash("Username & password required", "danger")
            return redirect(url_for('register'))
        db = get_db()
        try:
            db.execute("INSERT INTO users (username, password_hash, created_at) VALUES (?,?,?)",
                       (username, generate_password_hash(password), datetime.utcnow().isoformat()))
            db.commit()
            flash("Account created, please log in", "success")
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash("Username already taken", "danger")
            return redirect(url_for('register'))
    return render_template('register.html')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','')
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['username'] = username
            flash("Logged in successfully", "success")
            return redirect(url_for('dashboard'))
        flash("Invalid credentials", "danger")
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out", "info")
    return redirect(url_for('login'))

# ---------------- DASHBOARD ----------------
@app.route('/')
@login_required
def dashboard():
    user_id = session['user_id']
    folder = user_folder(user_id)
    recycle = recycle_folder(user_id)
    used_bytes = get_folder_size(folder)
    recycle_bytes = get_folder_size(recycle)
    db = get_db()
    files = db.execute("SELECT * FROM files WHERE user_id=? AND deleted=0 ORDER BY uploaded_at DESC",(user_id,)).fetchall()
    return render_template('dashboard.html', files=files,
                           used_bytes=used_bytes, recycle_bytes=recycle_bytes,
                           total_bytes=TOTAL_STORAGE_BYTES, human_size=human_size)

@app.route('/upload', methods=['POST'])
@login_required
def upload_file():
    user_id = session['user_id']
    if 'file' not in request.files:
        flash("No file selected", "danger")
        return redirect(url_for('dashboard'))
    file = request.files['file']
    if file.filename == '':
        flash("No file selected", "danger")
        return redirect(url_for('dashboard'))
    filename_orig = secure_filename(file.filename)
    folder = user_folder(user_id)
    filename_stored = unique_filename(folder, filename_orig)
    filepath = os.path.join(folder, filename_stored)
    with open(filepath,'wb') as f:
        while True:
            chunk = file.stream.read(CHUNK_SIZE)
            if not chunk: break
            f.write(chunk)
    size = os.path.getsize(filepath)
    db = get_db()
    db.execute("INSERT INTO files (user_id, filename_stored, filename_orig, size, uploaded_at) VALUES (?,?,?,?,?)",
               (user_id, filename_stored, filename_orig, size, datetime.utcnow().isoformat()))
    db.commit()
    flash(f"Uploaded {filename_orig} ({human_size(size)})", "success")
    return redirect(url_for('dashboard'))

@app.route('/download/<int:file_id>')
@login_required
def download_file(file_id):
    user_id = session['user_id']
    db = get_db()
    row = db.execute("SELECT * FROM files WHERE id=? AND user_id=?",(file_id,user_id)).fetchone()
    if not row:
        flash("File not found", "danger")
        return redirect(url_for('dashboard'))
    folder = recycle_folder(user_id) if row['deleted'] else user_folder(user_id)
    try:
        return send_from_directory(folder, row['filename_stored'], as_attachment=True, download_name=row['filename_orig'])
    except TypeError:  # for older Flask
        return send_from_directory(folder, row['filename_stored'], as_attachment=True, attachment_filename=row['filename_orig'])

@app.route('/delete/<int:file_id>', methods=['POST'])
@login_required
def delete_file(file_id):
    user_id = session['user_id']
    db = get_db()
    row = db.execute("SELECT * FROM files WHERE id=? AND user_id=? AND deleted=0",(file_id,user_id)).fetchone()
    if not row:
        flash("File not found", "warning")
        return redirect(url_for('dashboard'))
    os.rename(os.path.join(user_folder(user_id), row['filename_stored']),
              os.path.join(recycle_folder(user_id), row['filename_stored']))
    db.execute("UPDATE files SET deleted=1, deleted_at=? WHERE id=?",(datetime.utcnow().isoformat(),file_id))
    db.commit()
    flash("Moved to Recycle Bin", "info")
    return redirect(url_for('dashboard'))

@app.route('/recyclebin')
@login_required
def recyclebin():
    user_id = session['user_id']
    db = get_db()
    files = db.execute("SELECT * FROM files WHERE user_id=? AND deleted=1 ORDER BY deleted_at DESC",(user_id,)).fetchall()
    recycle_bytes = get_folder_size(recycle_folder(user_id))
    return render_template('recyclebin.html', files=files, recycle_bytes=recycle_bytes, human_size=human_size)

@app.route('/restore/<int:file_id>', methods=['POST'])
@login_required
def restore_file(file_id):
    user_id = session['user_id']
    db = get_db()
    row = db.execute("SELECT * FROM files WHERE id=? AND user_id=? AND deleted=1",(file_id,user_id)).fetchone()
    if not row:
        flash("File not found in recycle bin", "warning")
        return redirect(url_for('recyclebin'))
    os.rename(os.path.join(recycle_folder(user_id), row['filename_stored']),
              os.path.join(user_folder(user_id), row['filename_stored']))
    db.execute("UPDATE files SET deleted=0, deleted_at=NULL WHERE id=?",(file_id,))
    db.commit()
    flash("File restored", "success")
    return redirect(url_for('recyclebin'))

@app.route('/permanent_delete/<int:file_id>', methods=['POST'])
@login_required
def permanent_delete(file_id):
    user_id = session['user_id']
    db = get_db()
    row = db.execute("SELECT * FROM files WHERE id=? AND user_id=? AND deleted=1",(file_id,user_id)).fetchone()
    if not row:
        flash("File not found", "warning")
        return redirect(url_for('recyclebin'))
    try: os.remove(os.path.join(recycle_folder(user_id), row['filename_stored']))
    except OSError: pass
    db.execute("DELETE FROM files WHERE id=?",(file_id,))
    db.commit()
    flash("File permanently deleted", "danger")
    return redirect(url_for('recyclebin'))

# ---------------- RUN ----------------
if __name__ == "__main__":
    import os
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), threaded=True)
