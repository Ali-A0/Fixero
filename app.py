from flask import Flask, render_template, request, redirect, session, url_for
from werkzeug.utils import secure_filename
import sqlite3, os

app = Flask(__name__)
app.secret_key = "fixero123"

UPLOAD_FOLDER = "static/uploads/"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# ------------------------------
# DATABASE INIT
# ------------------------------
def get_db():
    conn = sqlite3.connect("database.db")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    db = get_db()
    db.execute("""CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    email TEXT UNIQUE,
                    password TEXT,
                    user_type TEXT,
                    skills TEXT,
                    bio TEXT,
                    experience TEXT,
                    location TEXT,
                    photo TEXT
                )""")

    db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER,
                    worker_id INTEGER,
                    status TEXT,
                    message TEXT
                )""")

    db.execute("""CREATE TABLE IF NOT EXISTS ratings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    worker_id INTEGER,
                    client_id INTEGER,
                    stars INTEGER
                )""")
    db.commit()

init_db()

# ------------------------------
# ROUTES
# ------------------------------

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/signup", methods=["GET","POST"])
def signup():
    if request.method=="POST":
        name=request.form["name"]
        email=request.form["email"]
        password=request.form["password"]
        user_type=request.form["type"]

        db=get_db()
        db.execute("INSERT INTO users (name,email,password,user_type) VALUES (?,?,?,?)",
                   (name,email,password,user_type))
        db.commit()
        return redirect("/login")
    return render_template("signup.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form["email"]
        password=request.form["password"]

        db=get_db()
        user=db.execute("SELECT * FROM users WHERE email=? AND password=?",
                        (email,password)).fetchone()
        if user:
            session["user_id"]=user["id"]
            return redirect("/dashboard")
        else:
            return "Invalid credentials"
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect("/login")
    db=get_db()
    user=db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    return render_template("dashboard.html", user=user)

@app.route("/profile", methods=["GET","POST"])
def profile():
    if "user_id" not in session:
        return redirect("/login")
    db=get_db()
    if request.method=="POST":
        skills=request.form["skills"]
        bio=request.form["bio"]
        experience=request.form["experience"]
        location=request.form["location"]
        file=request.files.get("photo")
        filename=None
        if file:
            filename=secure_filename(file.filename)
            file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
        db.execute("""UPDATE users SET skills=?,bio=?,experience=?,location=?,photo=?
                      WHERE id=?""",
                   (skills,bio,experience,location,filename,session["user_id"]))
        db.commit()
    user=db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    return render_template("profile.html", user=user)

@app.route("/workers")
def workers():
    db=get_db()
    skill=request.args.get("skill","")
    if skill:
        workers=db.execute("SELECT * FROM users WHERE user_type='worker' AND skills LIKE ?",
                           ('%'+skill+'%',)).fetchall()
    else:
        workers=db.execute("SELECT * FROM users WHERE user_type='worker'").fetchall()
    return render_template("workers.html", workers=workers)

@app.route("/request_job/<int:worker_id>", methods=["POST"])
def request_job(worker_id):
    if "user_id" not in session:
        return redirect("/login")
    message=request.form["message"]
    db=get_db()
    db.execute("INSERT INTO jobs (client_id,worker_id,status,message) VALUES (?,?,?,?)",
               (session["user_id"], worker_id, "pending", message))
    db.commit()
    return redirect("/workers")

@app.route("/job_requests")
def job_requests():
    if "user_id" not in session:
        return redirect("/login")
    db=get_db()
    user=db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    if user["user_type"]=="worker":
        jobs=db.execute("""SELECT j.*, u.name as client_name FROM jobs j 
                           JOIN users u ON j.client_id=u.id
                           WHERE worker_id=?""",
                        (session["user_id"],)).fetchall()
    else:
        jobs=db.execute("""SELECT j.*, u.name as worker_name FROM jobs j 
                           JOIN users u ON j.worker_id=u.id
                           WHERE client_id=?""",
                        (session["user_id"],)).fetchall()
    return render_template("job_requests.html", jobs=jobs, user=user)

@app.route("/job/update/<int:job_id>/<string:action>")
def update_job(job_id, action):
    db=get_db()
    new_status="accepted" if action=="accept" else "declined"
    db.execute("UPDATE jobs SET status=? WHERE id=?", (new_status,job_id))
    db.commit()
    return redirect("/job_requests")

@app.route("/rate/<int:worker_id>", methods=["POST"])
def rate(worker_id):
    stars=request.form["stars"]
    db=get_db()
    db.execute("INSERT INTO ratings (worker_id,client_id,stars) VALUES (?,?,?)",
               (worker_id, session["user_id"], stars))
    db.commit()
    return redirect("/workers")

if __name__=="__main__":
    app.run(debug=True)
