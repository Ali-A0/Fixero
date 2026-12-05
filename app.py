import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash, g, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime
from groq import Groq

# -----------------------
# Config
# -----------------------
APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(APP_DIR, 'database.db')
UPLOAD_FOLDER = os.path.join(APP_DIR, 'static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
SECRET_KEY = 'replace_with_a_secure_random_key'

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.config.update(
    DATABASE=DATABASE,
    UPLOAD_FOLDER=UPLOAD_FOLDER,
    ALLOWED_EXTENSIONS=ALLOWED_EXTENSIONS,
    SECRET_KEY=SECRET_KEY
)

# -----------------------
# Groq client setup
# -----------------------
GROQ_API_KEY = "replace_with_a_API_key" 
groq_client = Groq(api_key=GROQ_API_KEY)

# Store chat history per user (list of message dicts)
chat_histories = {}


# -----------------------
# DB helpers
# -----------------------
def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(app.config['DATABASE'])
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript("""
    PRAGMA foreign_keys = ON;

    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('client','worker')),
        location TEXT
    );

    CREATE TABLE IF NOT EXISTS workers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        experience TEXT NOT NULL,
        bio TEXT,
        rating REAL DEFAULT 0,
        points INTEGER DEFAULT 0,
        profile_img TEXT,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS job_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        worker_id INTEGER NOT NULL,
        description TEXT NOT NULL,
        contact_phone TEXT NOT NULL,
        status TEXT DEFAULT 'pending' CHECK(status IN ('pending','accepted','declined','cancelled','completed')),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(client_id) REFERENCES users(id),
        FOREIGN KEY(worker_id) REFERENCES workers(id)
    );

    CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        worker_id INTEGER NOT NULL,
        rating INTEGER NOT NULL CHECK(rating BETWEEN 0 AND 5),
        comment TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(client_id) REFERENCES users(id),
        FOREIGN KEY(worker_id) REFERENCES workers(id)
    );
    """)
    db.commit()


def recompute_worker_metrics(worker_id):
    db = get_db()
    row = db.execute(
        "SELECT COALESCE(SUM(rating),0) as points, COALESCE(AVG(rating),0) as avg_rating FROM reviews WHERE worker_id = ?",
        (worker_id,)
    ).fetchone()
    points = row['points'] or 0
    avg_rating = round(row['avg_rating'] or 0, 2)
    db.execute("UPDATE workers SET points = ?, rating = ? WHERE id = ?", (points, avg_rating, worker_id))
    db.commit()


# -----------------------
# Utility helpers
# -----------------------
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']


@app.context_processor
def inject_helpers():
    def is_active(endpoint_name):
        cur = request.endpoint or ''
        return 'active' if cur.startswith(endpoint_name) else ''
    return dict(is_active=is_active, session=session)


# -----------------------
# Chatbot helper
# -----------------------
# System prompt that keeps the bot focused on Fixero and concise
SYSTEM_PROMPT = {
    "role": "system",
    "content": (
        "You are Fixero Assistant, a helpful chatbot for the Fixero platform — "
        "a service marketplace where clients hire skilled workers such as Electricians, "
        "Plumbers, Welders, Carpenters, and Home Cleaners. "
        "Only answer questions related to Fixero, hiring workers, job requests, "
        "worker profiles, ratings, and general home/trade services. "
        "If a question is unrelated to Fixero or these topics, politely redirect "
        "the user back to what Fixero can help with. "
        "Keep all answers short, friendly, and to the point — no more than 3-4 sentences "
        "or a maximum of 5 bullet points. Never write long essays or lists with 10+ steps."
    )
}

def get_chat_response(user_text, session_key):
    """Generate a Groq reply, maintaining per-user chat history."""
    history = chat_histories.get(session_key, [])

    # Add the new user message to history
    history.append({"role": "user", "content": user_text})

    # Always inject system prompt at the top
    messages = [SYSTEM_PROMPT] + history

    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=messages,
        max_tokens=300
    )

    reply = response.choices[0].message.content

    # Save only user/assistant history (not the system prompt)
    history.append({"role": "assistant", "content": reply})
    chat_histories[session_key] = history

    return reply

# -----------------------
# Main routes
# -----------------------
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    experiences = ['Electrician', 'Plumber', 'Welder', 'Carpenter', 'Home Cleaner']
    locations = ['Cairo', 'Giza', 'Alexandria', 'Aswan', 'Luxor']
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        role = request.form.get('role')
        location = request.form.get('location')
        if not (name and email and password and role):
            flash('Please fill required fields', 'danger')
            return redirect(url_for('signup'))
        hashed = generate_password_hash(password)
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO users (name,email,password,role,location) VALUES (?,?,?,?,?)",
                (name, email, hashed, role, location)
            )
            user_id = cur.lastrowid
            if role == 'worker':
                experience = request.form.get('experience')
                if experience not in experiences:
                    experience = experiences[0]
                db.execute(
                    "INSERT INTO workers (user_id,experience,bio,points,rating) VALUES (?,?,?,?,?)",
                    (user_id, experience, '', 0, 0)
                )
            db.commit()
            flash('Signup successful. Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Email already registered', 'danger')
    return render_template('signup.html', experiences=experiences, locations=locations)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user['password'], password):
            session.clear()
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['name'] = user['name']
            flash('Logged in successfully', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid credentials', 'danger')
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out', 'success')
    return redirect(url_for('index'))


@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    db = get_db()
    uid = session['user_id']
    role = session['role']
    if role == 'client':
        jobs = db.execute("""
            SELECT jr.*, w.id as worker_id, u.name as worker_name, u.email as worker_email, w.experience
            FROM job_requests jr
            JOIN workers w ON jr.worker_id = w.id
            JOIN users u ON w.user_id = u.id
            WHERE jr.client_id = ?
            ORDER BY jr.created_at DESC
        """, (uid,)).fetchall()
        recommended = db.execute(
            "SELECT w.*, u.name FROM workers w JOIN users u ON w.user_id = u.id ORDER BY w.rating DESC LIMIT 10"
        ).fetchall()
        leaderboard = db.execute(
            "SELECT w.*, u.name FROM workers w JOIN users u ON w.user_id = u.id ORDER BY w.points DESC LIMIT 10"
        ).fetchall()
        return render_template('dashboard.html', role=role, jobs=jobs, recommended=recommended, leaderboard=leaderboard)
    else:
        worker_row = db.execute("SELECT id FROM workers WHERE user_id = ?", (uid,)).fetchone()
        worker_id = worker_row['id'] if worker_row else None
        jobs = []
        if worker_id:
            jobs = db.execute("""
                SELECT jr.*, u.name as client_name, u.email as client_email
                FROM job_requests jr
                JOIN users u ON jr.client_id = u.id
                WHERE jr.worker_id = ?
                ORDER BY jr.created_at DESC
            """, (worker_id,)).fetchall()
        stats = {}
        if worker_id:
            completed_count = db.execute(
                "SELECT COUNT(*) as cnt FROM job_requests WHERE worker_id = ? AND status = 'completed'",
                (worker_id,)
            ).fetchone()['cnt']
            points_row = db.execute("SELECT points, rating FROM workers WHERE id = ?", (worker_id,)).fetchone()
            stats['completed'] = completed_count
            stats['points'] = points_row['points'] if points_row else 0
            stats['rating'] = points_row['rating'] if points_row else 0
        return render_template('dashboard.html', role=role, jobs=jobs, stats=stats)


@app.route('/workers')
def workers():
    db = get_db()
    experience = request.args.get('experience', '')
    query = "SELECT w.*, u.name, u.email FROM workers w JOIN users u ON w.user_id = u.id"
    params = []
    if experience:
        query += " WHERE w.experience = ?"
        params.append(experience)
    query += " ORDER BY w.rating DESC"
    rows = db.execute(query, params).fetchall()
    experiences = ['Electrician', 'Plumber', 'Welder', 'Carpenter', 'Home Cleaner']
    return render_template('workers.html', workers=rows, experiences=experiences)


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    db = get_db()
    uid = session['user_id']
    user = db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    worker = db.execute("SELECT * FROM workers WHERE user_id = ?", (uid,)).fetchone()
    experiences = ['Electrician', 'Plumber', 'Welder', 'Carpenter', 'Home Cleaner']
    locations = ['Cairo', 'Giza', 'Alexandria', 'Aswan', 'Luxor']
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        location = request.form.get('location', '')
        if not name or not email:
            flash('Name and email required', 'danger')
            return redirect(url_for('profile'))
        try:
            db.execute("UPDATE users SET name = ?, email = ?, location = ? WHERE id = ?", (name, email, location, uid))
        except sqlite3.IntegrityError:
            flash('Email already in use', 'danger')
            return redirect(url_for('profile'))
        if worker:
            bio = request.form.get('bio', '')
            experience = request.form.get('experience', worker['experience'])
            if experience not in experiences:
                experience = experiences[0]
            db.execute("UPDATE workers SET bio = ?, experience = ? WHERE user_id = ?", (bio, experience, uid))
            file = request.files.get('profile_img')
            if file and file.filename:
                if allowed_file(file.filename):
                    filename = secure_filename(
                        f"user_{uid}_{int(datetime.utcnow().timestamp())}_{file.filename}"
                    )
                    file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                    db.execute("UPDATE workers SET profile_img = ? WHERE user_id = ?", (filename, uid))
                else:
                    flash('Invalid image type', 'danger')
        db.commit()
        flash('Profile updated', 'success')
        return redirect(url_for('profile'))
    completed_count = 0
    if worker:
        completed_count = db.execute(
            "SELECT COUNT(*) as cnt FROM job_requests WHERE worker_id = ? AND status = 'completed'",
            (worker['id'],)
        ).fetchone()['cnt']
    return render_template('profile.html', user=user, worker=worker,
                           experiences=experiences, locations=locations,
                           completed_count=completed_count)


@app.route('/job_requests', methods=['GET', 'POST'])
def job_requests():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    db = get_db()
    uid = session['user_id']
    role = session['role']
    if request.method == 'POST':
        if role != 'client':
            flash('Only clients can create job requests', 'danger')
            return redirect(url_for('job_requests'))
        worker_id = request.form.get('worker_id')
        description = request.form.get('description', '').strip()
        contact_phone = request.form.get('contact_phone', '').strip()
        if not (worker_id and description and contact_phone):
            flash('Please fill all required fields including contact phone', 'danger')
            return redirect(url_for('job_requests'))
        db.execute(
            "INSERT INTO job_requests (client_id, worker_id, description, contact_phone, status) VALUES (?,?,?,?,?)",
            (uid, worker_id, description, contact_phone, 'pending')
        )
        db.commit()
        flash('Job request sent', 'success')
        return redirect(url_for('job_requests'))

    if role == 'client':
        jobs = db.execute("""
            SELECT jr.*, w.id as worker_id, u.name as worker_name, u.email as worker_email, w.experience
            FROM job_requests jr
            JOIN workers w ON jr.worker_id = w.id
            JOIN users u ON w.user_id = u.id
            WHERE jr.client_id = ?
            ORDER BY jr.created_at DESC
        """, (uid,)).fetchall()
        workers_list = db.execute(
            "SELECT w.*, u.name FROM workers w JOIN users u ON w.user_id = u.id ORDER BY w.rating DESC"
        ).fetchall()
        return render_template('job_requests.html', role=role, jobs=jobs, workers=workers_list)
    else:
        worker_row = db.execute("SELECT id FROM workers WHERE user_id = ?", (uid,)).fetchone()
        worker_id = worker_row['id'] if worker_row else None
        jobs = []
        if worker_id:
            jobs = db.execute("""
                SELECT jr.*, u.name as client_name, u.email as client_email
                FROM job_requests jr
                JOIN users u ON jr.client_id = u.id
                WHERE jr.worker_id = ?
                ORDER BY jr.created_at DESC
            """, (worker_id,)).fetchall()
        return render_template('job_requests.html', role=role, jobs=jobs)


@app.route('/job_requests/<int:job_id>/status', methods=['POST'])
def update_job_status(job_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    uid = session['user_id']
    role = session['role']
    new_status = request.form.get('status')
    db = get_db()
    job = db.execute("SELECT * FROM job_requests WHERE id = ?", (job_id,)).fetchone()
    if not job:
        flash('Job not found', 'danger')
        return redirect(url_for('job_requests'))
    if role == 'worker':
        worker_row = db.execute("SELECT id FROM workers WHERE user_id = ?", (uid,)).fetchone()
        if not worker_row or worker_row['id'] != job['worker_id']:
            flash('Not authorized', 'danger')
            return redirect(url_for('job_requests'))
        if new_status not in ('accepted', 'declined', 'completed'):
            flash('Invalid status', 'danger')
            return redirect(url_for('job_requests'))
        db.execute("UPDATE job_requests SET status = ? WHERE id = ?", (new_status, job_id))
        db.commit()
        flash(f'Job status updated to {new_status}', 'success')
    else:
        flash('Only worker can perform this action', 'danger')
    return redirect(url_for('job_requests'))


@app.route('/job_requests/<int:job_id>/cancel', methods=['POST'])
def cancel_job(job_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    uid = session['user_id']
    role = session['role']
    db = get_db()
    job = db.execute("SELECT * FROM job_requests WHERE id = ?", (job_id,)).fetchone()
    if not job:
        flash('Job not found', 'danger')
        return redirect(url_for('job_requests'))
    if role != 'client' or job['client_id'] != uid:
        flash('Not authorized to cancel', 'danger')
        return redirect(url_for('job_requests'))
    if job['status'] in ('accepted', 'completed'):
        flash('Cannot cancel after accepted or completed', 'danger')
        return redirect(url_for('job_requests'))
    db.execute("UPDATE job_requests SET status = 'cancelled' WHERE id = ?", (job_id,))
    db.commit()
    flash('Job request cancelled', 'success')
    return redirect(url_for('job_requests'))


@app.route('/job_requests/<int:job_id>/complete', methods=['POST'])
def complete_and_rate(job_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    uid = session['user_id']
    role = session['role']
    if role != 'client':
        flash('Only client can complete and rate', 'danger')
        return redirect(url_for('job_requests'))
    rating = request.form.get('rating')
    comment = request.form.get('comment', '')
    try:
        rating = int(rating)
    except (ValueError, TypeError):
        flash('Invalid rating', 'danger')
        return redirect(url_for('job_requests'))
    if rating < 0 or rating > 5:
        flash('Rating must be 0..5', 'danger')
        return redirect(url_for('job_requests'))
    db = get_db()
    job = db.execute("SELECT * FROM job_requests WHERE id = ?", (job_id,)).fetchone()
    if not job:
        flash('Job not found', 'danger')
        return redirect(url_for('job_requests'))
    if job['client_id'] != uid:
        flash('Not authorized', 'danger')
        return redirect(url_for('job_requests'))
    db.execute(
        "INSERT INTO reviews (client_id, worker_id, rating, comment) VALUES (?,?,?,?)",
        (uid, job['worker_id'], rating, comment)
    )
    db.execute("UPDATE job_requests SET status = 'completed' WHERE id = ?", (job_id,))
    db.commit()
    recompute_worker_metrics(job['worker_id'])
    flash('Thank you — job marked complete and worker rated', 'success')
    return redirect(url_for('job_requests'))


@app.route('/clients')
def clients():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    db = get_db()
    rows = db.execute("SELECT * FROM users WHERE role = 'client' ORDER BY name").fetchall()
    return render_template('clients.html', clients=rows)


# -----------------------
# Chatbot routes
# -----------------------
@app.route('/chat')
def chat_page():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    db = get_db()
    uid = session['user_id']
    worker = db.execute("SELECT profile_img FROM workers WHERE user_id = ?", (uid,)).fetchone()
    profile_img = None
    if worker and worker['profile_img']:
        profile_img = '/static/uploads/' + worker['profile_img']
    return render_template('chat.html', profile_img=profile_img)


@app.route('/get', methods=['GET', 'POST'])
def chat():
    """Return a Groq (Llama 3) response as plain text."""
    if 'user_id' not in session:
        return jsonify({'error': 'Login required'}), 401

    msg = request.form.get('msg', '').strip()
    if not msg:
        return jsonify({'error': 'Empty message'}), 400

    # Use user_id as the history key so each user has their own conversation
    session_key = str(session['user_id'])
    reply = get_chat_response(msg, session_key)
    return reply


@app.route('/chat/reset', methods=['POST'])
def chat_reset():
    """Clear the chat history for the current user."""
    if 'user_id' not in session:
        return jsonify({'error': 'Login required'}), 401
    session_key = str(session['user_id'])
    chat_histories.pop(session_key, None)
    return jsonify({'status': 'reset'})


# -----------------------
# Entry point
# -----------------------
if __name__ == '__main__':
    if not os.path.exists(app.config['DATABASE']):
        with app.app_context():
            init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)