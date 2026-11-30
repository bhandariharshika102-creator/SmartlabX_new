import os
import pymysql
import cloudinary
import smtplib
import time
import random
import urllib.request, json, threading

from werkzeug.utils import secure_filename
UPLOAD_FOLDER = os.path.join('static', 'images', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


otp_storage = {}
def get_db():
    return pymysql.connect(
        host=os.environ.get("TIDB_HOST"),
        user=os.environ.get("TIDB_USER"),
        password=os.environ.get("TIDB_PASSWORD"),
        database=os.environ.get("TIDB_DB"),
        port=4000,
        ssl={"ssl": True},
        cursorclass=pymysql.cursors.DictCursor
    )

cloudinary.config(
    cloud_name=os.environ.get("CLOUD_NAME"),
    api_key=os.environ.get("CLOUD_API_KEY"),
    api_secret=os.environ.get("CLOUD_API_SECRET")
)
import os, secrets, hashlib, subprocess, tempfile
from datetime import datetime, timedelta
from flask import Flask, jsonify, render_template, request, session, redirect, url_for, flash, send_from_directory
from database import get_db_connection
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "smartlabx-final-pro-2026-complete"

# ============ GLOBAL IoT DATA - TOP PE ZAROORI HAI ============
latest_iot_data = {"temperature": 28.5, "humidity": 65.0, "lab_id": 1, "updated_at": str(datetime.now())}

# ============ HELPERS ============
def login_required(): return "user_id" in session
def is_admin(): return str(session.get("user_role","")).lower() == "admin" or str(session.get("role","")).lower() == "admin"
def is_teacher(): return str(session.get("user_role","")).lower() == "teacher"
def is_student(): return str(session.get("user_role","")).lower() == "student"

def ensure_tables():
    conn = get_db_connection()
    if not conn:
        return
    try:
        cur = conn.cursor()
        cur.execute("""CREATE TABLE IF NOT EXISTS teacher_lab_assignments (
            id INT AUTO_INCREMENT PRIMARY KEY, teacher_id INT, lab_id INT, assigned_by INT,
            assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY unique_teacher_lab (teacher_id, lab_id))""")
        cur.execute("""CREATE TABLE IF NOT EXISTS teacher_branch_assignments (
            id INT AUTO_INCREMENT PRIMARY KEY, teacher_id INT, branch_id INT, assigned_by INT,
            assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY unique_teacher_branch (teacher_id, branch_id))""")
        cur.execute("""CREATE TABLE IF NOT EXISTS password_reset_tokens (
            id INT AUTO_INCREMENT PRIMARY KEY, user_id INT, token_hash VARCHAR(255),
            expires_at DATETIME, used TINYINT DEFAULT 0)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS lab_registrations (
            id INT AUTO_INCREMENT PRIMARY KEY, user_id INT, lab_id INT, purpose TEXT,
            status VARCHAR(20) DEFAULT 'pending', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")

        # 1. Quiz List
        cur.execute("""
            CREATE TABLE IF NOT EXISTS quizzes (
                id INT AUTO_INCREMENT PRIMARY KEY,
                title VARCHAR(255),
                teacher_id INT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 2. Quiz Questions
        cur.execute("""
            CREATE TABLE IF NOT EXISTS quiz_questions (
                id INT AUTO_INCREMENT PRIMARY KEY,
                quiz_id INT,
                question TEXT,
                option_a VARCHAR(500),
                option_b VARCHAR(500),
                option_c VARCHAR(500),
                option_d VARCHAR(500),
                correct_option CHAR(1)
            )
        """)

        # 3. Student Score
        cur.execute("""
            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INT AUTO_INCREMENT PRIMARY KEY,
                quiz_id INT,
                student_id INT,
                score INT,
                total INT,
                attempted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        try:
            cur.execute("ALTER TABLE equipment ADD COLUMN photo VARCHAR(255) NULL")
        except:
            pass
        conn.commit()
    except Exception as e:
        print("Table error:", e)
    finally:
        try:
            conn.close()
        except:
            pass

ensure_tables()

# ============ 1. HOME / LOGIN / REGISTER / LOGOUT / FORGOT ============
@app.route("/")
def home():
    if login_required(): return redirect(url_for("dashboard_page"))
    return render_template("index.html")

@app.route("/login")
def login_page():
    if login_required(): return redirect(url_for("dashboard_page"))
    return render_template("login.html")

@app.route("/register")
@app.route("/registration.html")
def register_page():
    if login_required(): return redirect(url_for("dashboard_page"))
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    branches = []
    try: cur.execute("SELECT id, branch_name, branch_code FROM branch ORDER BY branch_name"); branches = cur.fetchall()
    except:
        try: cur.execute("SELECT id, branch_name, branch_code FROM branches ORDER BY branch_name"); branches = cur.fetchall()
        except: branches = []
    conn.close()
    return render_template("register.html", branches=branches)

@app.route("/logout")
def logout(): session.clear(); return redirect(url_for("login_page"))


# ============ AUTH APIs ============
@app.route("/api/test")
def test_api(): return jsonify({"success": True, "message": "SmartLabX Backend Running!"})
@app.route('/api/register', methods=['POST'])
def register_api():
    data = request.get_json()
    name = data.get('name'); email = data.get('email','').strip().lower()
    password = data.get('password')
    branch_id = data.get('branch_id')

    # ===== FIX 1: Role ab user se nahi lenge =====
    role = 'student'  # Sab Student hi banenge

    if not name or not email or not password: 
        return jsonify({"success": False, "message": "All fields required"}), 400
    if not branch_id: 
        return jsonify({"success": False, "message": "Branch mandatory for student!"}), 400

    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id FROM user WHERE LOWER(email)=%s", (email,))
    if cur.fetchone(): 
        conn.close(); return jsonify({"success": False, "message": "User already exists!"}), 400
    cur = conn.cursor()
    cur.execute("INSERT INTO user (name, email, password, role, branch_id) VALUES (%s,%s,%s,%s,%s)",
                (name, email, generate_password_hash(password), role, branch_id))
    conn.commit(); conn.close()
    return jsonify({"success": True, "message": "Account created! Please login", "redirect": "/login"})

@app.route("/api/login", methods=['POST'])
def login_api():
    data = request.get_json(); email = data.get("email","").strip().lower(); password = data.get("password","")
    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM user WHERE LOWER(email)=%s", (email,)); user = cur.fetchone(); conn.close()
    if not user: return jsonify({"success": False, "message": "Invalid email"}), 401
    valid = False
    try: valid = check_password_hash(user.get("password",""), password)
    except: valid = False
    if not valid: valid = (user.get("password") == password)
    if not valid: return jsonify({"success": False, "message": "Invalid password"}), 401
    session.clear()
    session["user_id"]=user["id"]; session["user_name"]=user["name"]
    session["user_role"]=str(user["role"]).lower(); session["role"]=str(user["role"]).lower()
    session["branch_id"]=user.get("branch_id")
    return jsonify({"success": True, "message": "Login success", "redirect": url_for("dashboard_page")})
@app.route('/static/uploads/<filename>')
@app.route('/uploads/<filename>')
@app.route('/static/uploads/<filename>')
def serve_uploaded_file(filename):
    full_path = os.path.join(UPLOAD_FOLDER, filename)
    print("file :", full_path, "is available?", os.path.exists(full_path))
    if not os.path.exists(full_path):
        return "file deleted from render upload from student again", 404
    return send_from_directory(UPLOAD_FOLDER, filename)
# ============ FORGOT PASSWORD - FINAL FIX - OTP TO EMAIL ============


@app.route("/forgot-password")
def forgot_password_page():
    return render_template("forgot_password.html")

# ============ 2. DASHBOARDS ============
@app.route("/dashboard")
def dashboard_page():
    if not login_required(): return redirect(url_for("login_page"))
    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    try: cur.execute("SELECT COUNT(*) as c FROM labs"); tl = cur.fetchone()["c"]
    except: tl = 0
    try: cur.execute("SELECT COUNT(*) as c FROM equipment"); te = cur.fetchone()["c"]
    except: te = 0
    try: cur.execute("SELECT COUNT(*) as c FROM branch"); tb = cur.fetchone()["c"]
    except:
        try: cur.execute("SELECT COUNT(*) as c FROM branches"); tb = cur.fetchone()["c"]
        except: tb = 0
    conn.close()
    return render_template("dashboard.html", user_name=session.get("user_name"), is_admin=is_admin(), is_teacher=is_teacher(), is_student=is_student(), total_labs=tl, total_equipment=te, total_branches=tb)

@app.route("/admin-panel")
@app.route("/admin")
@app.route("/admin-dashboard")
def admin_panel_page():
    if not login_required() or not is_admin(): return "Admin access only", 403
    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    try: cur.execute("SELECT * FROM branches ORDER BY id"); branches = cur.fetchall()
    except: branches = []
    try: cur.execute("SELECT * FROM labs ORDER BY id DESC"); labs = cur.fetchall()
    except: labs = []
    try: cur.execute("SELECT id, name, email, branch_id FROM user WHERE role='teacher' ORDER BY id DESC"); teachers = cur.fetchall()
    except: teachers = []
    conn.close()
    return render_template("admin_panel.html", branches=branches, labs=labs, teachers=teachers, user_name=session.get("user_name"))

@app.route("/teacher-dashboard")
def teacher_dashboard_page():
    if not login_required():
        return redirect(url_for("login_page"))
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # Teacher's Labs - by Lab Assignment
    cur.execute("SELECT l.* FROM labs l JOIN teacher_lab_assignments tla ON l.id = tla.lab_id WHERE tla.teacher_id = %s", (session.get('user_id'),))
    labs_lab = cur.fetchall()

    # Teacher's Labs - by Branch Assignment
    cur.execute("SELECT l.* FROM labs l JOIN teacher_branch_assignments tba ON l.branch_id = tba.branch_id WHERE tba.teacher_id = %s", (session.get('user_id'),))
    labs_branch = cur.fetchall()

    # Teacher's Branches - for Assignment Create Dropdown + Branch Cards
    cur.execute("SELECT b.id, b.branch_name as name, b.branch_name as branch_name, b.branch_code as code, b.branch_code as branch_code, (SELECT COUNT(*) FROM labs l WHERE l.branch_id = b.id) as lab_count FROM branches b WHERE b.id IN (SELECT branch_id FROM teacher_branch_assignments WHERE teacher_id = %s) OR b.id = %s ORDER BY b.id", (session.get('user_id'), session.get('branch_id') or 0))
    branches = cur.fetchall()

    # If teacher has no assignment yet, show all branches so dashboard does not look empty
    if not branches:
        cur.execute("SELECT b.id, b.branch_name as name, b.branch_name as branch_name, b.branch_code as code, b.branch_code as branch_code, (SELECT COUNT(*) FROM labs l WHERE l.branch_id = b.id) as lab_count FROM branches b ORDER BY b.id")
        branches = cur.fetchall()

    conn.close()

    return render_template("teacher_dashboard.html",
        user_name=session.get("user_name"),
        user_role=session.get("role"),
        branches=branches,
        labs_lab=labs_lab,
        labs_branch=labs_branch)

@app.route("/student-dashboard")
def student_dashboard_page():
    if not login_required():
        return redirect(url_for("login_page"))
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # Student's Branch - Only his own branch
    branch_id = session.get('branch_id')
    if branch_id:
        cur.execute("SELECT b.id, b.branch_name as name, b.branch_name as branch_name, b.branch_code as code, b.branch_code as branch_code, (SELECT COUNT(*) FROM labs l WHERE l.branch_id = b.id) as lab_count FROM branches b WHERE b.id = %s", (branch_id,))
        branches = cur.fetchall()
    else:
        cur.execute("SELECT b.id, b.branch_name as name, b.branch_name as branch_name, b.branch_code as code, b.branch_code as branch_code, (SELECT COUNT(*) FROM labs l WHERE l.branch_id = b.id) as lab_count FROM branches b ORDER BY b.id")
        branches = cur.fetchall()

    conn.close()

    return render_template("student_dashboard.html",
        user_name=session.get("user_name"),
        branch_id=branch_id,
        user_role=session.get("role"),
        branches=branches)

# ============ 3. BRANCH / LABS / ALL LABS / EQUIPMENT ============
@app.route("/branches")
def branches_page():
    if not login_required(): return redirect(url_for("login_page"))
    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    try:
     
        cur.execute("SELECT b.id, b.branch_name as name, b.branch_name as branch_name, b.branch_code as code, b.branch_code as branch_code, b.branch_name as description, (SELECT COUNT(*) FROM labs l WHERE l.branch_id=b.id) as lab_count FROM branches b ORDER BY b.id")
        branches = cur.fetchall()
    except Exception as e:
        print("BRANCH ERROR:", e)
        branches = []

    # 1. ADMIN - Sab dikhegi
    if is_admin():
        return render_template("branches.html", branches=branches, user_name=session.get("user_name"), is_admin=True, is_student=False)

    # 2. TEACHER - Keval apni branch
    if is_teacher():
        # Teacher ki branch kisi bhi naam se save ho, sab check karo
        my_branch = session.get('branch_id') or session.get('user_branch') or session.get('branch') or session.get('user_branch_id')
        print("TEACHER BRANCH DEBUG:", my_branch, "SESSION:", dict(session)) # Render Logs me dikhega

        my_branches = []
        if my_branch:
            # ID se bhi match karo, Naam se bhi match karo
            for b in branches:
                if str(b['id']) == str(my_branch) or str(b.get('name')) == str(my_branch) or str(b.get('code')) == str(my_branch):
                    my_branches.append(b)
        # Agar teacher ki branch hi set nahi hai, to usko khaali mat dikhao, saari dikha do taaki kaam ruke nahi
        if not my_branches:
            my_branches = branches
        return render_template("branches.html", branches=my_branches, user_name=session.get("user_name"), is_admin=False, is_student=False)

    # 3. STUDENT - Purple wali
    return render_template("student_branches.html", branches=branches, user_name=session.get("user_name"), is_admin=False, is_student=True)
# ============ 4. IoT MONITORING ============
@app.route("/temperature/<int:lab_id>")
@app.route("/iot-monitoring/<int:lab_id>")
@app.route("/lab/<int:lab_id>/iot")
def temperature_page(lab_id):
    if not login_required(): return redirect(url_for("login_page"))
    if is_student(): flash("IoT access only for Admin & Teacher", "error"); return redirect(url_for("dashboard_page"))
    return render_template("temperature.html", lab_id=lab_id, iot_data=latest_iot_data)

@app.route("/iot-monitoring")
@app.route("/iot")
def iot_redirect():
    if not login_required(): return redirect(url_for("login_page"))
    return redirect("/temperature/1")

@app.route('/api/esp_data', methods=['GET','POST'])
def esp_data():
    global latest_iot_data
    if request.is_json:
        d = request.get_json()
        latest_iot_data["temperature"]=float(d.get("temperature",28.5))
        latest_iot_data["humidity"]=float(d.get("humidity",65))
        if d.get("lab_id"): latest_iot_data["lab_id"]=int(d.get("lab_id"))
        latest_iot_data["updated_at"]=str(datetime.now())
        return jsonify({"success": True, "data": latest_iot_data})
    temp = request.args.get("temp"); hum = request.args.get("hum"); lab = request.args.get("lab_id")
    if temp and hum:
        latest_iot_data["temperature"]=float(temp); latest_iot_data["humidity"]=float(hum)
        if lab: latest_iot_data["lab_id"]=int(lab)
        latest_iot_data["updated_at"]=str(datetime.now())
    return jsonify(latest_iot_data)

@app.route('/api/iot/latest')
def iot_latest(): return jsonify({"success": True, "data": latest_iot_data, **latest_iot_data})

# ============ 5. CODECOLLAB / LAB REGISTER / OTHER ============
@app.route("/codecollab")
def codecollab_page():
    if not login_required():
        return redirect(url_for("login_page"))
    conn = get_db_connection()
    cur = conn.cursor()
    branches = []
    try:
        cur.execute("SELECT id, branch_name, branch_code FROM branches ORDER BY branch_name")
        branches = cur.fetchall()
    except:
        branches = []
    conn.close()
    return render_template("codecollab_pro.html", branches=branches, current_user_id=session.get("user_id"), session_role=session.get("role"), user_name=session.get("user_name"))

@app.route("/lab-register/<int:lab_id>")
def lab_register_page(lab_id):
    if not login_required(): return redirect(url_for("login_page"))
    return render_template("lab_register.html", lab_id=lab_id)

@app.route('/maintenance')
def maintenance_page():
    if 'user_id' not in session and 'email' not in session:
        return redirect('/login')
    
    # Role kisi bhi naam se save ho, ye pakad lega
    role = session.get('role') or session.get('user_role') or session.get('user_type') or 'student'
    name = session.get('user_name') or session.get('name') or session.get('email') or 'Student'

    print("DEBUG ROLE:", role, "NAME:", name)  # Terminal me check karne ke liye

    return render_template('maintenance.html', 
        user_name=name, 
        user_role=role)

@app.route("/complaints")
def complaints_page():
    if not login_required(): return redirect(url_for("login_page"))
    return render_template("complaints.html", user_name=session.get("user_name"), is_admin=is_admin())
@app.route("/teams")
def teams_page():
    if not login_required():
        return redirect(url_for("login_page"))
    return render_template("teams.html", user_name=session.get("user_name"), branches=[], current_user_id=session.get("user_id"), session_role=session.get("role"))
# ============ 5.5 MAINTENANCE + COMPLAINTS - STUDENT -> ADMIN REAL TIME ============
# ===== MAINTENANCE MODULE - ROLE BASED =====

# 1. Student - New Request Create Karega
@app.route('/api/maintenance/create', methods=['POST'])
def create_maintenance():
    if session.get('role') != 'student':
        return jsonify({"success": False, "message": "Only students can create request"}), 403

    data = request.get_json()
    conn = mysql.connector.connect(host="localhost", user="root", password="", database="smartlabx")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO maintenance (student_id, student_name, lab_name, equipment_name, issue, status) VALUES (%s,%s,%s,%s,%s,'Pending')",
        (session.get('user_id'), session.get('user_name'), data.get('lab_name'), data.get('equipment_name'), data.get('issue'))
    )
    conn.commit()
    cursor.close(); conn.close()
    return jsonify({"success": True, "message": "Maintenance request created successfully!"})

# 2. List - Admin ko SAB, Student ko SIRF APNI
@app.route('/api/maintenance/list')
def list_maintenance():
    role = session.get('role')
    user_id = session.get('user_id')

    conn = mysql.connector.connect(host="localhost", user="root", password="", database="smartlabx")
    cursor = conn.cursor(dictionary=True)

    if role == 'admin':
        # Admin ko sab complaints
        cursor.execute("SELECT * FROM maintenance ORDER BY id DESC")
    elif role == 'student':
        # Student ko sirf apni
        cursor.execute("SELECT * FROM maintenance WHERE student_id=%s ORDER BY id DESC", (user_id,))
    else:
        # Teacher ko kuch nahi
        return jsonify({"success": False, "message": "Not allowed"}), 403

    rows = cursor.fetchall()
    cursor.close(); conn.close()
    return jsonify({"success": True, "data": rows})

# 3. Status Update - SIRF ADMIN kar sakta hai
@app.route('/api/maintenance/update-status', methods=['POST'])
def update_maintenance():
    if session.get('role') != 'admin':
        return jsonify({"success": False, "message": "Only Admin can take action!"}), 403

    data = request.get_json()
    # status = Pending / In Progress / Completed
    conn = mysql.connector.connect(host="localhost", user="root", password="", database="smartlabx")
    cursor = conn.cursor()
    cursor.execute("UPDATE maintenance SET status=%s, admin_remark=%s WHERE id=%s",
                   (data.get('status'), data.get('admin_remark',''), data.get('id')))
    conn.commit()
    cursor.close(); conn.close()
    return jsonify({"success": True, "message": "Status updated!"})
    # ============ TEAMS API - SECRET TEAM MANAGEMENT ============

# ============ TEAMS API - SECRET TEAM MANAGEMENT ============
# ===== REAL TEAM MANAGEMENT - FIXED =====

@app.route("/api/teams/my", methods=['GET'])
def api_my_teams():
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Login required"}), 401
    user_id = session.get('user_id')
    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT t.id, t.team_name, t.leader_id, u.name as leader_name,
        (SELECT COUNT(*) FROM team_member WHERE team_id=t.id) as member_count,
        tm.role_in_team as my_role
        FROM team t
        JOIN team_member tm ON tm.team_id = t.id
        JOIN user u ON u.id = t.leader_id
        WHERE tm.user_id=%s ORDER BY t.id DESC
    """, (user_id,))
    teams = cur.fetchall(); conn.close()
    return jsonify({"success": True, "teams": teams})

@app.route("/api/teams/create", methods=["POST"])
def api_create_team():
    try:
        if 'user_id' not in session:
            return jsonify({"success": False, "message": "Login required"}), 401
        
        data = request.get_json() or {}
        team_name = (data.get('team_name') or "").strip()
        branch_id = data.get('branch_id') or None

        if not team_name:
            return jsonify({"success": False, "message": "Team Name is required!"}), 400

        # Branch khali ho toh None, warna int
        if branch_id:
            try:
                branch_id = int(branch_id)
            except:
                branch_id = None

        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        # 1. Team banao
        cur.execute("INSERT INTO team (team_name, leader_id, branch_id) VALUES (%s, %s, %s)", (team_name, session.get('user_id'), branch_id))
        team_id = cur.lastrowid

        # 2. Leader ko khud member banao
        cur.execute("INSERT INTO team_member (team_id, user_id, role_in_team) VALUES (%s, %s, %s)", (team_id, session.get('user_id'), 'leader'))
        conn.commit()
        conn.close()

        return jsonify({"success": True, "message": "Team Created Successfully!", "team_id": team_id})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"success": False, "message": "REAL ERROR: " + str(e)}), 500

@app.route("/api/teams/<int:team_id>/members", methods=['GET'])
def api_team_members(team_id):
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Login required"}), 401
    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    cur.execute("SELECT team_name, leader_id FROM team WHERE id=%s", (team_id,))
    team = cur.fetchone()
    if not team:
        conn.close()
        return jsonify({"success": False, "message": "Team not found"}), 404
    cur.execute("""
        SELECT tm.user_id, tm.role_in_team, u.name, u.email, tm.role_in_team as role
        FROM team_member tm JOIN user u ON u.id = tm.user_id
        WHERE tm.team_id=%s ORDER BY tm.role_in_team DESC, u.name
    """, (team_id,))
    members = cur.fetchall(); conn.close()
    return jsonify({"success": True, "team_name": team['team_name'], "leader_id": team['leader_id'], "members": members})
@app.route("/api/teams/<int:team_id>/add-member", methods=['POST'])
def api_add_member(team_id):
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Login required"}), 401
    data = request.get_json() or {}
    member_email = (data.get('email') or "").strip()
    member_role = (data.get('role') or "member").strip()
    user_id = session.get('user_id')
    user_role = session.get('role')
    if not member_email:
        return jsonify({"success": False, "message": "Member Email is required!"}), 400

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        # Sirf Leader ya Admin add kar sakta hai
        cur.execute("SELECT * FROM team WHERE id=%s", (team_id,))
        team = cur.fetchone()
        if not team:
            conn.close()
            return jsonify({"success": False, "message": "Team not found"}), 404
        if team['leader_id'] != user_id and user_role != 'admin':
            conn.close()
            return jsonify({"success": False, "message": "Only Leader can add member!"}), 403

        # --- YAHAN SE AAGE WALA CODE MISSING THA ---
        # 1. User ko email se dhoondo
        cur.execute("SELECT id, name, email FROM user WHERE LOWER(email)=%s", (member_email.lower(),))
        member = cur.fetchone()
        if not member:
            conn.close()
            return jsonify({"success": False, "message": f"No user found with email: {member_email} - Pehle usko SmartLabX pe Register karna hoga!"}), 404

        # 2. Pehle se team me hai kya?
        cur.execute("SELECT id FROM team_member WHERE team_id=%s AND user_id=%s", (team_id, member['id']))
        if cur.fetchone():
            conn.close()
            return jsonify({"success": False, "message": "Already in team!"}), 400

        # 3. Ab add karo
        cur.execute("INSERT INTO team_member (team_id, user_id, role_in_team) VALUES (%s, %s, %s)", (team_id, member['id'], member_role))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": f"{member['name']} added successfully!"})

    except Exception as e:
        import traceback
        traceback.print_exc()
        try:
            conn.close()
        except:
            pass
        return jsonify({"success": False, "message": "REAL ERROR: " + str(e)}), 500

@app.route("/api/teams/<int:team_id>/remove-member", methods=['POST'])
def api_remove_member(team_id):
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Login required"}), 401
    data = request.get_json() or {}
    member_id = data.get('user_id')
    user_id = session.get('user_id')
    user_role = session.get('role')
    if not member_id:
        return jsonify({"success": False, "message": "Member is required!"}), 400
    if int(member_id) == int(user_id) and user_role != 'admin':
        return jsonify({"success": False, "message": "Leader cannot remove self. Transfer leadership first."}), 400

    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM team WHERE id=%s", (team_id,))
    team = cur.fetchone()
    if not team:
        conn.close()
        return jsonify({"success": False, "message": "Team not found"}), 404
    if team['leader_id'] != user_id and user_role != 'admin':
        conn.close()
        return jsonify({"success": False, "message": "Only Leader can remove!"}), 403
    cur.execute("DELETE FROM team_member WHERE team_id=%s AND user_id=%s", (team_id, member_id))
    conn.commit(); conn.close()
    return jsonify({"success": True, "message": "Member removed!"})

@app.route("/api/teams/<int:team_id>/make-leader", methods=['POST'])
def api_make_leader(team_id):
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Login required"}), 401
    data = request.get_json() or {}
    new_leader_id = data.get('user_id')
    user_id = session.get('user_id')
    if not new_leader_id:
        return jsonify({"success": False, "message": "Member is required!"}), 400

    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM team WHERE id=%s AND leader_id=%s", (team_id, user_id))
    if not cur.fetchone():
        conn.close()
        return jsonify({"success": False, "message": "Only current Leader can transfer!"}), 403
    # Check naya leader team me hai ya nahi
    cur.execute("SELECT * FROM team_member WHERE team_id=%s AND user_id=%s", (team_id, new_leader_id))
    if not cur.fetchone():
        conn.close()
        return jsonify({"success": False, "message": "User is not in this team!"}), 404
    cur.execute("UPDATE team_member SET role_in_team='member' WHERE team_id=%s AND user_id=%s", (team_id, user_id))
    cur.execute("UPDATE team_member SET role_in_team='leader' WHERE team_id=%s AND user_id=%s", (team_id, new_leader_id))
    cur.execute("UPDATE team SET leader_id=%s WHERE id=%s", (new_leader_id, team_id))
    conn.commit(); conn.close()
    return jsonify({"success": True, "message": "Leadership transferred!"})

# Purana fake route - ab iski zaroorat nahi, isliye DELETE wala bhi naya hisab se:


# ============ 6. CRUD APIs ============
# ============ FIXED - BRANCH + LAB ============
@app.route("/api/branches", methods=['POST'])
def add_branch():
    if not is_admin(): 
        return jsonify({"success": False, "message": "Admin only"}), 403
    try:
        data = request.get_json() or {}
        bname = (data.get("branch_name") or "").strip()
        bcode = (data.get("branch_code") or "").strip()
        if not bname:
            return jsonify({"success": False, "message": "Branch name required!"}), 400
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        # Ab sahi table - 'branches' - use kar rahe hain
        cur.execute("SELECT id FROM branches WHERE branch_name=%s OR branch_code=%s", (bname, bcode))
        if cur.fetchone():
            conn.close()
            return jsonify({"success": False, "message": "Branch already exists!"}), 409
        cur = conn.cursor()
        # description hataya - kyunki branches table me wo column nahi hai
        cur.execute("INSERT INTO branches (branch_name, branch_code) VALUES (%s,%s)", (bname, bcode))
        conn.commit(); conn.close()
        return jsonify({"success": True, "message": "Branch added!"}), 201
    except Exception as e:
        print("ADD BRANCH ERROR:", e)
        import traceback; traceback.print_exc()
        return jsonify({"success": False, "message": str(e)}), 500

# YE NAYA ROUTE THA HI NAHI - ISILIYE 404 AA RAHA THA
@app.route("/api/labs/add", methods=['POST'])
def add_lab():
    if not is_admin():
        return jsonify({"success": False, "message": "Admin only"}), 403
    try:
        data = request.get_json() or {}
        branch_id = data.get("branch_id")
        lab_name = (data.get("lab_name") or "").strip()
        if not branch_id or not lab_name:
            return jsonify({"success": False, "message": "Branch + Lab Name required!"}), 400
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT id FROM labs WHERE lab_name=%s AND branch_id=%s", (lab_name, branch_id))
        if cur.fetchone():
            conn.close()
            return jsonify({"success": False, "message": "Lab already exists in this branch!"}), 409
        cur = conn.cursor()
        cur.execute("INSERT INTO labs (branch_id, lab_name) VALUES (%s,%s)", (branch_id, lab_name))
        conn.commit(); conn.close()
        return jsonify({"success": True, "message": "Lab added!"}), 201
    except Exception as e:
        print("ADD LAB ERROR:", e)
        import traceback; traceback.print_exc()
        return jsonify({"success": False, "message": str(e)}), 500

@app.route('/api/equipment/add', methods=['POST'])
def add_equipment():
    try:
        lab_id = request.form.get('lab_id'); equipment_name = request.form.get('equipment_name')
        description = request.form.get('description', ''); original_price = request.form.get('original_price') or 0
        quantity = request.form.get('quantity') or 1
        if not lab_id or not equipment_name: return jsonify({"success": False, "message": "Lab ID and Name required"}), 400
        photo_filename = None
        if 'photo' in request.files:
            file = request.files['photo']
            if file and file.filename != '':
                photo_filename = secure_filename(file.filename)
                upload_path = os.path.join('static', 'equipment')
                os.makedirs(upload_path, exist_ok=True)
                file.save(os.path.join(upload_path, photo_filename))
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("INSERT INTO equipment (lab_id, equipment_name, description, original_price, current_price, quantity, photo, status) VALUES (%s,%s,%s,%s,%s,%s,%s,'Working')",
                    (lab_id, equipment_name, description, original_price, original_price, quantity, photo_filename))
        conn.commit(); conn.close()
        return jsonify({"success": True, "message": f"{equipment_name} Added with Photo!"})
    except Exception as e:
        print("ERROR:", e); import traceback; traceback.print_exc()
        return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/equipment/delete/<int:equipment_id>", methods=['DELETE'])
def delete_equipment(equipment_id):
    if not is_admin(): return jsonify({"success": False}), 403
    conn=get_db_connection(); cur=conn.cursor(); cur.execute("DELETE FROM equipment WHERE id=%s", (equipment_id,)); conn.commit(); conn.close()
    return jsonify({"success": True, "message": "Deleted"})

@app.route("/api/lab/delete/<int:lab_id>", methods=['DELETE'])
def api_lab_delete(lab_id):
    role = session.get('role') or session.get('user_role')
    if role == 'student': return jsonify({"success":False,"message":"Students cannot delete"}), 403
    conn=get_db_connection()
    if conn:
        try: cur=conn.cursor(); cur.execute("DELETE FROM labs WHERE id=%s", (lab_id,)); conn.commit(); conn.close()
        except: pass
    return jsonify({"success":True,"message":f"Lab {lab_id} deleted!"})

@app.route("/api/lab/register", methods=['POST'])
def api_lab_register():
    data=request.get_json(); conn=get_db_connection(); cur=conn.cursor()
    cur.execute("INSERT INTO lab_registrations (user_id, lab_id, purpose) VALUES (%s,%s,%s)", (session.get('user_id'), data.get('lab_id'), data.get('purpose')))
    conn.commit(); conn.close(); return jsonify({"success": True, "message": "Lab registration request sent!"})

@app.route("/api/branches/list")
def api_branches_list():
    conn=get_db_connection(); cur=conn.cursor(dictionary=True)
    try: cur.execute("SELECT id, branch_name, branch_code FROM branch ORDER BY id DESC"); data=cur.fetchall()
    except: data=[]
    conn.close(); return jsonify(data)

@app.route("/api/labs/list-all")
def api_labs_all():
    conn=get_db_connection(); cur=conn.cursor(dictionary=True)
    cur.execute("SELECT id, lab_name, branch_id FROM labs ORDER BY id DESC"); data=cur.fetchall(); conn.close(); return jsonify(data)

@app.route("/api/teachers/list")
def api_teachers_list():
    conn=get_db_connection(); cur=conn.cursor(dictionary=True)
    cur.execute("SELECT id, name, email, branch_id FROM user WHERE role='teacher' ORDER BY id DESC"); data=cur.fetchall(); conn.close(); return jsonify(data)

@app.route("/api/assign/branch", methods=['POST'])
def assign_branch():
    if not is_admin():
        return jsonify({"success": False, "message": "Admin only"}), 403
    try:
        data = request.get_json() or {}
        teacher_id = data.get("teacher_id")
        branch_id = data.get("branch_id")
        print("ASSIGN BRANCH DATA:", data) # Render Logs me dikhega
        if not teacher_id or not branch_id:
            return jsonify({"success": False, "message": "Teacher aur Branch select karo!"}), 400
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("INSERT INTO teacher_branch_assignments (teacher_id, branch_id, assigned_by) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE assigned_by=%s",
                    (int(teacher_id), int(branch_id), session.get('user_id'), session.get('user_id')))
        cur.execute("SELECT id FROM labs WHERE branch_id=%s", (int(branch_id),))
        labs = cur.fetchall()
        for lab in labs:
            lab_id = lab[0] if isinstance(lab, tuple) else lab.get('id')
            cur.execute("INSERT INTO teacher_lab_assignments (teacher_id, lab_id, assigned_by) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE assigned_by=%s",
                        (int(teacher_id), int(lab_id), session.get('user_id'), session.get('user_id')))
        conn.commit(); conn.close()
        return jsonify({"success": True, "message": "Branch + all its labs assigned to teacher!"})
    except Exception as e:
        print("ASSIGN BRANCH ERROR:", e)
        import traceback; traceback.print_exc()
        return jsonify({"success": False, "message": "Assign Error: " + str(e)}), 500

@app.route("/api/assign/lab", methods=['POST'])
def assign_lab():
    if not is_admin():
        return jsonify({"success": False, "message": "Admin only"}), 403
    try:
        data = request.get_json() or {}
        teacher_id = data.get("teacher_id")
        lab_id = data.get("lab_id")
        print("ASSIGN LAB DATA:", data) # Render Logs me dikhega
        if not teacher_id or not lab_id:
            return jsonify({"success": False, "message": "Teacher aur Lab select karo!"}), 400
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("INSERT INTO teacher_lab_assignments (teacher_id, lab_id, assigned_by) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE assigned_by=%s",
                    (int(teacher_id), int(lab_id), session.get('user_id'), session.get('user_id')))
        conn.commit(); conn.close()
        return jsonify({"success": True, "message": "Lab assigned to teacher!"})
    except Exception as e:
        print("ASSIGN LAB ERROR:", e)
        import traceback; traceback.print_exc()
        return jsonify({"success": False, "message": "Assign Error: " + str(e)}), 500
    conn.commit(); conn.close(); return jsonify({"success": True, "message": "Lab assigned to teacher!"})

@app.route('/api/code/run', methods=['POST'])
def api_run_code():
    data=request.get_json(); code=data.get('code',''); lang=data.get('language','python')
    if lang != 'python': return jsonify({"success": True, "output": f"{lang} runner enabled in pro version"})
    if not code.strip(): return jsonify({"success": False, "output": "No code"})
    try:
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, encoding='utf-8') as f: f.write(code); p=f.name
        r=subprocess.run(['python', p], capture_output=True, text=True, timeout=6)
        os.unlink(p)
        out=(r.stdout or "") + (("\n[ERROR]\n"+r.stderr) if r.stderr else "")
        return jsonify({"success": True, "output": out or "Executed with no output"})
    except subprocess.TimeoutExpired: return jsonify({"success": False, "output": "Timeout: Infinite loop?"})
    except Exception as e: return jsonify({"success": False, "output": f"Server error: {e}"})

# ============ 7. REAL ASSIGNMENT + MY LABS (Student Real Data) ============
@app.route("/assignments")
def assignments_page():
    if not login_required():
        return redirect(url_for("login_page"))
    return render_template("assignments.html",
        user_name=session.get("user_name"),
        user_role=session.get("role"),
        branch_id=session.get("branch_id"))

# ================= 1. LIST - Real Time =================
# Teacher sees all assignments. Student sees all assignments + his own status / marks
@app.route('/api/assignments/list')
def api_assignments_list():
    if not login_required():
        return jsonify([])
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    role = session.get('role') or session.get('user_role')
    try:
        # Get all assignments - newest first so teacher's new assignment shows on top instantly
        cur.execute("SELECT * FROM assignments ORDER BY created_at DESC")
        data = cur.fetchall()

        if role == 'student':
            # Get this student's answers status
            try:
                cur.execute("SELECT assignment_id, COUNT(*) as answered FROM assignment_answers WHERE student_id = %s GROUP BY assignment_id", (session.get('user_id'),))
                answered_map = {r['assignment_id']: r['answered'] for r in cur.fetchall()}
                # Get checked total marks
                cur.execute("SELECT assignment_id, total FROM assignment_submissions2 WHERE student_id = %s", (session.get('user_id'),))
                total_map = {r['assignment_id']: r['total'] for r in cur.fetchall()}
            except Exception as e:
                print("SUBMISSION FETCH ERROR:", e)
                answered_map = {}
                total_map = {}

            for d in data:
                if d['id'] in answered_map:
                    d['is_submitted'] = 1
                    d['status'] = 'checked' if total_map.get(d['id']) is not None else 'submitted'
                    d['my_marks'] = total_map.get(d['id'])
                else:
                    d['is_submitted'] = 0
                    d['status'] = 'pending'
                    d['my_marks'] = None
        else:
            for d in data:
                d['status'] = 'published'

        for d in data:
            d['due'] = d['due_date'].strftime('%d %b %Y') if d.get('due_date') and hasattr(d['due_date'], 'strftime') else str(d.get('due_date') or 'No due date')
            # Frontend needs both names
            d['due_date_str'] = d['due']

    except Exception as e:
        print("LIST ERROR:", e)
        import traceback; traceback.print_exc()
        data = []
    finally:
        conn.close()
    return jsonify(data)

# ================= 2. CREATE - Question Paper Style =================
# Teacher creates assignment with questions one by one. No dummy assignment.
@app.route('/api/assignment/create-paper', methods=['POST'])
def api_assignment_create_paper():
    if session.get('role') not in ['teacher', 'admin']:
        return jsonify({"success": False, "message": "Teacher/Admin only - Your role is: " + str(session.get('role'))}), 403
    try:
        data = request.get_json() or {}
        print("CREATE PAPER RECEIVED:", data)

        title = data.get('title')
        questions = data.get('questions') or []
        if not title:
            return jsonify({"success": False, "message": "Title is required"}), 400
        if not questions:
            return jsonify({"success": False, "message": "At least 1 Question is required"}), 400

        branch_id = data.get('branch_id')
        if not branch_id or str(branch_id).strip() == '' or str(branch_id) == 'null':
            branch_id = None

        due = data.get('due_date') or data.get('due')
        if not due or str(due).strip() == '':
            due = None

        total_marks = sum(int(q.get('marks') or 10) for q in questions)

        conn = get_db_connection()
        cur = conn.cursor()

        # Create tables if not exist
        cur.execute("""CREATE TABLE IF NOT EXISTS assignment_questions (
            id INT AUTO_INCREMENT PRIMARY KEY,
            assignment_id INT,
            question TEXT,
            marks INT DEFAULT 10
        )""")
        cur.execute("""CREATE TABLE IF NOT EXISTS assignment_answers (
            id INT AUTO_INCREMENT PRIMARY KEY,
            assignment_id INT,
            student_id INT,
            question_id INT,
            answer TEXT,
            obtained INT DEFAULT NULL
        )""")
        cur.execute("""CREATE TABLE IF NOT EXISTS assignment_submissions2 (
            id INT AUTO_INCREMENT PRIMARY KEY,
            assignment_id INT,
            student_id INT,
            total INT DEFAULT NULL,
            status VARCHAR(20) DEFAULT 'submitted',
            UNIQUE KEY uniq_sub (assignment_id, student_id)
        )""")
        conn.commit()

        # Save Assignment
        cur.execute("INSERT INTO assignments (title, subject, description, due_date, branch_id, created_by, time_limit, total_marks) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (title, data.get('subject') or 'General', data.get('description') or '', due, branch_id, session.get('user_id'), int(data.get('time_limit') or 30), total_marks))
        aid = cur.lastrowid

        # Save Questions
        for q in questions:
            cur.execute("INSERT INTO assignment_questions (assignment_id, question, marks) VALUES (%s,%s,%s)",
                        (aid, q['question'], int(q.get('marks') or 10)))
        conn.commit()
        print("ASSIGNMENT PAPER SAVED ID:", aid)
        conn.close()
        return jsonify({"success": True, "message": "Assignment Published! Students can see it now."})
    except Exception as e:
        print("CREATE PAPER FAILED:", e)
        import traceback; traceback.print_exc()
        return jsonify({"success": False, "message": "Save Failed: " + str(e)}), 500

# ================= 3. GET PAPER - Student opens assignment =================
@app.route('/api/assignment/paper/<int:aid>')
def api_assignment_paper(aid):
    if not login_required():
        return jsonify({"assignment": None, "questions": []})
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM assignments WHERE id = %s", (aid,))
    a = cur.fetchone()
    cur.execute("SELECT * FROM assignment_questions WHERE assignment_id = %s ORDER BY id", (aid,))
    qs = cur.fetchall()
    conn.close()
    return jsonify({"assignment": a, "questions": qs})

# ================= 4. START - Timer starts when student opens =================
@app.route('/api/assignment/start/<int:aid>', methods=['POST'])
def api_assignment_start(aid):
    if not login_required():
        return jsonify({"success": False})
    # We do not block re-open, timer is handled on frontend
    return jsonify({"success": True, "message": "Timer Started"})

# ================= 5. SUBMIT - Student types answers, No File =================
@app.route('/api/assignment/submit-paper', methods=['POST'])
def api_assignment_submit_paper():
    if session.get('role') not in ['student']:
        return jsonify({"success": False, "message": "Only student can submit"}), 403
    data = request.get_json() or {}
    aid = data.get('assignment_id')
    answers = data.get('answers', [])
    student_id = session.get('user_id')
    print(f"SUBMIT ATTEMPT: student={student_id} assignment={aid} answers={len(answers)}")

    if not aid or not answers:
        return jsonify({"success": False, "message": "No answers to submit"}), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # 1. Table hai ya nahi - nahi hai to banao, warna insert fail hoga
        cur.execute("""CREATE TABLE IF NOT EXISTS assignment_answers (
            id INT AUTO_INCREMENT PRIMARY KEY,
            assignment_id INT,
            question_id INT,
            student_id INT,
            answer TEXT,
            obtained INT DEFAULT NULL,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        cur.execute("""CREATE TABLE IF NOT EXISTS assignment_submissions2 (
            id INT AUTO_INCREMENT PRIMARY KEY,
            assignment_id INT,
            student_id INT,
            total INT DEFAULT NULL,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uniq_sub (assignment_id, student_id)
        )""")
        conn.commit()

        # 2. Purana submit delete karo - taaki duplicate na ho
        cur.execute("DELETE FROM assignment_answers WHERE assignment_id=%s AND student_id=%s", (aid, student_id))
        # 3. Har answer save karo
        for ans in answers:
            qid = ans.get('question_id')
            txt = ans.get('answer', '')
            cur.execute("INSERT INTO assignment_answers (assignment_id, question_id, student_id, answer) VALUES (%s,%s,%s,%s)", (aid, qid, student_id, txt))
        # 4. Submissions2 me bhi entry - taaki Teacher ko naam dikhe
        cur.execute("INSERT INTO assignment_submissions2 (assignment_id, student_id) VALUES (%s,%s) ON DUPLICATE KEY UPDATE submitted_at=NOW()", (aid, student_id))
        conn.commit()
        print(f"SUBMIT SAVED: student={student_id} assignment={aid}")
        return jsonify({"success": True, "message": "Assignment Submitted Successfully!"})
    except Exception as e:
        print("SUBMIT FAILED:", e)
        import traceback; traceback.print_exc()
        conn.rollback()
        return jsonify({"success": False, "message": f"Submit Failed: {str(e)}"}), 500
    finally:
        conn.close()

# ================= 6. TEACHER - Who submitted? =================
@app.route('/api/assignment/submissions/<int:aid>')
def api_assignment_submissions(aid):
    if session.get('role') not in ['teacher', 'admin']:
        return jsonify([]), 403
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        # Check ALL 3 tables - old file system + new paper system
        ids = set()
        for tbl in ['assignment_answers', 'assignment_submissions2', 'assignment_submissions']:
            try:
                cur.execute(f"SELECT student_id FROM {tbl} WHERE assignment_id = %s", (aid,))
                for r in cur.fetchall():
                    ids.add(r['student_id'])
            except Exception as e:
                print(f"TABLE {tbl} SKIP: {e}")
                conn.rollback()
        print(f"SUBMITTED IDS FOR {aid} FROM ALL TABLES: {list(ids)}")
        if not ids:
            return jsonify([])

        # Get names
        cur.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME='users'")
        cols = [r['COLUMN_NAME'] for r in cur.fetchall()]
        name_col = None
        for c in ['name', 'username', 'user_name', 'full_name', 'student_name']:
            if c in cols:
                name_col = c
                break

        ids = list(ids)
        fmt = ','.join(['%s'] * len(ids))
        if name_col:
            cur.execute(f"SELECT id as student_id, {name_col} as student_name, email FROM users WHERE id IN ({fmt})", tuple(ids))
        else:
            cur.execute(f"SELECT id as student_id, email as student_name, email FROM users WHERE id IN ({fmt})", tuple(ids))
        students = cur.fetchall()
        for s in students:
            if not s.get('student_name'):
                s['student_name'] = s.get('email') or f"Student {s['student_id']}"
            try:
                cur.execute("SELECT total FROM assignment_submissions2 WHERE assignment_id=%s AND student_id=%s LIMIT 1", (aid, s['student_id']))
                t = cur.fetchone()
                s['total'] = t['total'] if t else None
            except:
                s['total'] = None
        print(f"FINAL STUDENTS: {students}")
        return jsonify(students)
    except Exception as e:
        print("SUBMISSIONS ERROR:", e)
        import traceback; traceback.print_exc()
        return jsonify([]), 500
    finally:
        conn.close()

@app.route('/api/assignment/check/<int:aid>/<int:sid>')
def api_assignment_check(aid, sid):
    if session.get('role') not in ['teacher', 'admin']:
        return jsonify([]), 403
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        # New paper system - typed answers
        cur.execute("""SELECT q.id as question_id, q.question, q.marks, a.answer, a.obtained
            FROM assignment_questions q
            LEFT JOIN assignment_answers a ON a.question_id = q.id AND a.student_id = %s
            WHERE q.assignment_id = %s ORDER BY q.id""", (sid, aid))
        rows = cur.fetchall()
        # If no questions (old file system), show file info
        if not rows:
            cur.execute("SELECT file_name, feedback, marks FROM assignment_submissions WHERE assignment_id=%s AND student_id=%s LIMIT 1", (aid, sid))
            old = cur.fetchone()
            if old:
                rows = [{"question_id": 0, "question": "File Submission (Old System)", "marks": 100, "answer": f"File: {old.get('file_name') or 'No file'}", "obtained": old.get('marks')}]
        return jsonify(rows)
    finally:
        conn.close()

# ================= 8. TEACHER - Give marks question-wise, Total auto =================
@app.route('/api/assignment/grade', methods=['POST'])
def api_assignment_grade():
    if session.get('role') not in ['teacher', 'admin']:
        return jsonify({"success": False, "message": "Teacher only"}), 403
    try:
        data = request.get_json() or {}
        conn = get_db_connection()
        cur = conn.cursor()
        total = 0
        for g in data.get('grades', []):
            cur.execute("UPDATE assignment_answers SET obtained = %s WHERE assignment_id = %s AND student_id = %s AND question_id = %s",
                        (int(g['obtained'] or 0), data['assignment_id'], data['student_id'], g['question_id']))
            total += int(g['obtained'] or 0)
        cur.execute("UPDATE assignment_submissions2 SET total = %s, status = 'checked' WHERE assignment_id = %s AND student_id = %s",
                    (total, data['assignment_id'], data['student_id']))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": f"Checked! Total Marks: {total}"})
    except Exception as e:
        print("GRADE FAILED:", e)
        return jsonify({"success": False, "message": str(e)}), 500

# ================= DEBUG =================
@app.route('/api/debug/assignments')
def debug_assignments():
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id, title, subject, branch_id, created_by, created_at FROM assignments ORDER BY id DESC LIMIT 20")
    data = cur.fetchall()
    conn.close()
    return jsonify({"total": len(data), "data": data, "your_role": session.get('role'), "your_id": session.get('user_id')})

# ================= 5. YE PAGE ROUTE BHI ADD KARO - Nahi to 404 aayega =================


@app.route('/api/my-labs')
def api_my_labs():
    if not login_required(): return jsonify([])
    branch_id = session.get('branch_id'); conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    try: cur.execute("SELECT * FROM labs WHERE branch_id=%s ORDER BY id DESC", (str(branch_id),)); labs = cur.fetchall()
    except: labs = []
    conn.close(); return jsonify(labs)
# ===== ADMIN SE TEACHER BANANE WALA API =====
@app.route("/api/create-teacher", methods=['POST'])
def create_teacher():
    # Sirf Admin hi chala sakta hai
    if not is_admin():
        return jsonify({"success": False, "message": "only admin can make teachers!"}), 403
    
    data = request.get_json()
    name = data.get('name')
    email = data.get('email','').strip().lower()
    password = data.get('password')
    branch_id = data.get('branch_id')

    if not name or not email or not password or not branch_id:
        return jsonify({"success": False, "message": "Fill all fields!"}), 400

    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id FROM user WHERE LOWER(email)=%s", (email,))
    if cur.fetchone():
        conn.close()
        return jsonify({"success": False, "message": "Ye registered already!"}), 400
    
    cur = conn.cursor()
    cur.execute("INSERT INTO user (name, email, password, role, branch_id) VALUES (%s,%s,%s,'teacher',%s)",
                (name, email, generate_password_hash(password), branch_id))
    conn.commit(); conn.close()
    return jsonify({"success": True, "message": "Teacher created!"})
# ===== ADMIN RESET PASSWORD MODULE START =====
@app.route('/admin/reset-password-page')
def reset_page():
    if session.get('role') != 'admin':
        return "Admin only!"
    
    conn = mysql.connector.connect(host="localhost", user="root", password="", database="smartlabx")
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, name, email, role FROM users WHERE role IN ('teacher','student')")
    users = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('reset-password.html', users=users)

@app.route('/admin/reset-password', methods=['POST'])
def admin_reset_password():
    if session.get('role') != 'admin':
        return jsonify({"success": False, "message": "Admin only!"}), 403

    data = request.get_json()
    user_id = data.get('user_id')
    new_password = data.get('new_password')

    if not user_id or not new_password or len(new_password) < 6:
        return jsonify({"success": False, "message": "Password kam se kam 6 character ka ho"}), 400

    hashed_pw = generate_password_hash(new_password)

    conn = mysql.connector.connect(host="localhost", user="root", password="", database="smartlabx")
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET password=%s WHERE id=%s", (hashed_pw, user_id))
    conn.commit()
    cursor.close()
    conn.close()

    return jsonify({"success": True, "message": "Password reset ho gaya!"})
# ===== MODULE END =====
from flask import send_from_directory

# ===== FIX 1: Table me Feedback/Marks wale column add karo =====
def fix_submission_table():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        try: cur.execute("ALTER TABLE assignment_submissions ADD COLUMN feedback TEXT")
        except: pass
        try: cur.execute("ALTER TABLE assignment_submissions ADD COLUMN marks VARCHAR(20)")
        except: pass
        conn.commit()
        conn.close()
    except Exception as e:
        print("Fix table error:", e)
fix_submission_table()

# ===== FIX 2: Teacher ko Submissions dikhane wala route - YE MISSING THA =====
@app.route('/api/assignments/submissions')
def api_assignments_submissions():
    if 'user_id' not in session:
        return jsonify({'success': False, 'data': []})
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
# ================= QUIZ API - START =================

# TEACHER: Create Quiz
@app.route('/api/quiz/create', methods=['POST'])
def api_quiz_create():
    if session.get('role') != 'teacher':
        return jsonify({"success": False, "message": "Only Teacher Can Create Quiz"}), 403
    data = request.get_json()
    title = data.get('title')
    questions = data.get('questions', [])
    if not title or not questions:
        return jsonify({"success": False, "message": "Title and Questions Required"}), 400
    conn = get_db_connection()
    if not conn:
        return jsonify({"success": False, "message": "DB Connection Failed"}), 500
    try:
        cur = conn.cursor()
        cur.execute("INSERT INTO quizzes (title, teacher_id) VALUES (%s, %s)", (title, session.get('user_id')))
        quiz_id = cur.lastrowid
        for q in questions:
            cur.execute("INSERT INTO quiz_questions (quiz_id, question, option_a, option_b, option_c, option_d, correct_option) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        (quiz_id, q.get('question'), q.get('a'), q.get('b'), q.get('c'), q.get('d'), q.get('correct')))
        conn.commit()
        return jsonify({"success": True, "message": "Quiz Created Successfully!", "quiz_id": quiz_id})
    except Exception as e:
        print("Quiz Create Error:", e)
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        try: conn.close()
        except: pass

# EVERYONE: Show Quiz List
@app.route('/api/quiz/list')
def api_quiz_list():
    conn = get_db_connection()
    if not conn:
        return jsonify({"success": False, "message": "DB Connection Failed"}), 500
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, title, created_at FROM quizzes ORDER BY id DESC")
        rows = cur.fetchall()
        quizzes = []
        for r in rows:
            if isinstance(r, dict):
                quizzes.append({"id": r['id'], "title": r['title'], "date": str(r['created_at'])})
            else:
                quizzes.append({"id": r[0], "title": r[1], "date": str(r[2])})
        return jsonify({"success": True, "quizzes": quizzes})
    except Exception as e:
        print("Quiz List Error:", e)
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        try: conn.close()
        except: pass

# STUDENT: Get One Quiz Questions (Without Answer)
@app.route('/api/quiz/<int:quiz_id>')
def api_quiz_get(quiz_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"success": False}), 500
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, question, option_a, option_b, option_c, option_d FROM quiz_questions WHERE quiz_id=%s", (quiz_id,))
        rows = cur.fetchall()
        questions = []
        for r in rows:
            if isinstance(r, dict):
                questions.append({"id": r['id'], "q": r['question'], "a": r['option_a'], "b": r['option_b'], "c": r['option_c'], "d": r['option_d']})
            else:
                questions.append({"id": r[0], "q": r[1], "a": r[2], "b": r[3], "c": r[4], "d": r[5]})
        return jsonify({"success": True, "questions": questions})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        try: conn.close()
        except: pass

# STUDENT: Submit Quiz
@app.route('/api/quiz/submit', methods=['POST'])
def api_quiz_submit():
    if session.get('role') != 'student':
        return jsonify({"success": False, "message": "Only Student Can Attempt"}), 403
    data = request.get_json()
    quiz_id = data.get('quiz_id')
    answers = data.get('answers', {})
    conn = get_db_connection()
    if not conn:
        return jsonify({"success": False}), 500
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, correct_option FROM quiz_questions WHERE quiz_id=%s", (quiz_id,))
        rows = cur.fetchall()
        score = 0
        total = len(rows)
        for r in rows:
            qid = r['id'] if isinstance(r, dict) else r[0]
            correct = r['correct_option'] if isinstance(r, dict) else r[1]
            if str(answers.get(str(qid))) == str(correct) or str(answers.get(qid)) == str(correct):
                score += 1
        cur.execute("INSERT INTO quiz_attempts (quiz_id, student_id, score, total) VALUES (%s,%s,%s,%s)", (quiz_id, session.get('user_id'), score, total))
        conn.commit()
        return jsonify({"success": True, "score": score, "total": total})
    except Exception as e:
        print("Quiz Submit Error:", e)
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        try: conn.close()
        except: pass

# TEACHER: Who Scored How Much
@app.route('/api/quiz/results/<int:quiz_id>')
def api_quiz_results(quiz_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"success": False, "message": "DB Connection Failed"}), 500
    try:
        cur = conn.cursor()
        cur.execute("SELECT u.name, qa.score, qa.total, qa.attempted_at FROM quiz_attempts qa JOIN users u ON qa.student_id=u.id WHERE qa.quiz_id=%s ORDER BY qa.score DESC", (quiz_id,))
        rows = cur.fetchall()
        results = []
        for r in rows:
            if isinstance(r, dict):
                results.append({"name": r['name'], "score": r['score'], "total": r['total'], "date": str(r['attempted_at'])})
            else:
                results.append({"name": r[0], "score": r[1], "total": r[2], "date": str(r[3])})
        return jsonify({"success": True, "results": results})
    except Exception as e:
        print("Quiz Results Error:", e)
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        try: conn.close()
        except: pass

# LIVE DATA - For Dashboard
@app.route('/api/live_data')
def api_live_data():
    conn = get_db_connection()
    if not conn:
        return jsonify({"success": False}), 500
    try:
        lab_id = request.args.get('lab_id', 1)
        cur = conn.cursor()
        cur.execute("SELECT temp, hum, created_at FROM esp_data WHERE lab_id=%s ORDER BY id DESC LIMIT 1", (lab_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"success": False, "message": "No ESP Data Yet"})
        if isinstance(row, dict):
            return jsonify({"success": True, "temp": row['temp'], "hum": row['hum'], "time": str(row['created_at'])})
        else:
            return jsonify({"success": True, "temp": row[0], "hum": row[1], "time": str(row[2])})
    except Exception as e:
        print("Live Data Error:", e)
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        try: conn.close()
        except: pass

# ================= QUIZ API - END =================
# ... tumhara purana code ...

# YAHAN PASTE KARO - Naya Student Branch Route
@app.route('/student/branches')
def student_branches():
    if session.get('role') != 'student':
        return redirect('/login')
    return render_template('student_branches.html')

@app.route('/student/labs')
def student_labs():
    if session.get('role') != 'student':
        return redirect('/login')
    return render_template('student_labs.html')


# ===== MISSING LABS ROUTES - YAHI NOT FOUND KI WAJAH THI =====
@app.route("/all-labs")
def labs_home():
    if not login_required(): return redirect(url_for("login_page"))
    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    try: cur.execute("SELECT *, lab_name as name FROM labs ORDER BY id DESC"); labs = cur.fetchall()
    except: labs = []
    conn.close()
    return render_template("all_labs.html", labs=labs, user_name=session.get("user_name"))

@app.route("/labs")
@app.route("/labs/<branch_id>")
@app.route("/branch/<branch_id>")
@app.route("/branches/<branch_id>")
def labs(branch_id=None):
    if not login_required():
        return redirect(url_for("login_page"))
    role = session.get('role') or session.get('user_role')
    user_branch = session.get('branch_id')
    user_branch_id = str(user_branch) if user_branch else ""

    # STUDENT / TEACHER apni branch se bahar nahi ja sakta
    if role == 'student':
        if not branch_id:
            branch_id = user_branch_id
        if str(branch_id) != user_branch_id:
            return f"<h3>Access Denied</h3><a href='/labs/{user_branch}'>Go to My Branch</a>", 403

    if role == 'teacher':
        if not branch_id:
            branch_id = user_branch_id
        # Teacher ki assign ki hui saari branch check karo
        allowed = [user_branch_id]
        try:
            conn2 = get_db_connection(); cur2 = conn2.cursor(dictionary=True)
            cur2.execute("SELECT branch_id FROM teacher_branch_assignments WHERE teacher_id=%s", (session.get('user_id'),))
            for r in cur2.fetchall():
                allowed.append(str(r['branch_id']))
            conn2.close()
        except:
            pass
        if str(branch_id) not in allowed:
            # Agar teacher ko koi assign hi nahi hai, to usko apni branch dikhao, deny mat karo
            if len(allowed) <= 1 and not user_branch_id:
                pass
            else:
                return f"<h3>Access Denied - Ye branch aapko assign nahi hai</h3><a href='/branches'>Back to Branches</a>", 403

    labs_list = []
    branch_name = f"Branch {branch_id}"
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        if branch_id:
            cur.execute("SELECT *, lab_name as name FROM labs WHERE branch_id = %s", (branch_id,))
            labs_list = cur.fetchall()
            # Branch ka naam alag se lao
            cur.execute("SELECT branch_name FROM branches WHERE id=%s", (branch_id,))
            brow = cur.fetchone()
            if brow: branch_name = brow.get('branch_name')
        else:
            cur.execute("SELECT *, lab_name as name FROM labs")
            labs_list = cur.fetchall()
        conn.close()
    except Exception as e:
        print("LABS ERROR:", e)
        pass

    can_add_delete = (role == 'admin') or (role == 'teacher' and str(branch_id) == user_branch_id)

    if role == 'student':
        return render_template("student_labs.html", labs=labs_list, branch_id=branch_id, branch_name=branch_name, lab_count=len(labs_list), role=role, user_branch=user_branch)

    return render_template("labs.html", labs=labs_list, branch_id=branch_id, branch_name=branch_name, lab_count=len(labs_list), can_add_delete=can_add_delete, role=role, user_branch=user_branch)

@app.route("/lab/<int:lab_id>")
@app.route("/equipment/<int:lab_id>")
@app.route("/lab-equipment/<int:lab_id>")
def lab_equipment_page(lab_id):
    if not login_required(): return redirect(url_for("login_page"))
    conn = get_db_connection(); cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM labs WHERE id=%s", (lab_id,)); lab = cur.fetchone()
    if not lab: conn.close(); return f"Lab {lab_id} not found", 404
    if is_student() and str(lab['branch_id']) != str(session.get('branch_id')):
        conn.close(); flash("This lab is not from your branch!", "error")
        return redirect(url_for('labs', branch_id=session.get('branch_id')))
    cur.execute("SELECT * FROM equipment WHERE lab_id=%s ORDER BY id", (lab_id,)); equipments = cur.fetchall(); conn.close()
    return render_template("lab_equipment.html", lab=lab, equipments=equipments, equipment=equipments, is_admin=is_admin(), is_teacher=is_teacher(), is_student=is_student())
@app.route('/api/debug/check/<int:aid>')
def debug_check(aid):
    if session.get('role') not in ['teacher','admin','student']:
        return jsonify({"error":"login first"}), 403
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    out = {"assignment_id": aid, "your_id": session.get('user_id'), "your_role": session.get('role')}
    # 1. Assignment exists?
    try:
        cur.execute("SELECT * FROM assignments WHERE id=%s", (aid,))
        out["assignment"] = cur.fetchone()
    except Exception as e:
        out["assignment_error"] = str(e)
    # 2. Questions?
    try:
        cur.execute("SELECT id, question FROM assignment_questions WHERE assignment_id=%s", (aid,))
        out["questions"] = cur.fetchall()
    except Exception as e:
        out["questions_error"] = str(e)
    # 3. Check all 3 tables
    for tbl in ['assignment_answers','assignment_submissions2','assignment_submissions']:
        try:
            cur.execute(f"SELECT * FROM {tbl} WHERE assignment_id=%s LIMIT 10", (aid,))
            out[tbl] = cur.fetchall()
        except Exception as e:
            out[tbl+"_error"] = str(e)
            conn.rollback()
    # 4. Users
    try:
        cur.execute("SELECT id, email FROM users LIMIT 10")
        out["users_sample"] = cur.fetchall()
    except Exception as e:
        out["users_error"] = str(e)
    conn.close()
    return jsonify(out)
if __name__ == '__main__':
    app.run(debug=True)
