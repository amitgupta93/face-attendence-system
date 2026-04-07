import cv2
import os
import sys
import time
import json
import csv
import numpy as np
from PIL import Image
from datetime import datetime
from flask import Flask, request, jsonify, render_template, redirect, session, send_file, Response, send_from_directory
from flask_cors import CORS
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

# Flask Initialization
app = Flask(__name__, template_folder='.', static_folder='.', static_url_path='')
app.secret_key = os.getenv('SECRET_KEY', 'your_secret_key_here')
CORS(app)

# --- SERVE CAPTURED PHOTOS ---
@app.route('/get_student_photos/<roll_no>')
def get_student_photos(roll_no):
    folder_path = os.path.join(dataset_path, roll_no)
    if not os.path.exists(folder_path):
        return jsonify([])
    
    # Get first 5 photos for preview
    photos = [f for f in os.listdir(folder_path) if f.endswith('.jpg')]
    return jsonify(photos[:5])

@app.route('/dataset_files/<roll_no>/<filename>')
def serve_dataset(roll_no, filename):
    return send_from_directory(os.path.join(dataset_path, roll_no), filename)

# Global variables for camera streaming
video_capture = None
latest_frame = None  # Global buffer to store the latest camera frame
current_recognition_info = {"name": "Scanning...", "time": ""}

def gen_frames():
    global video_capture, current_recognition_info, latest_frame
    
    if video_capture is None or not video_capture.isOpened():
        video_capture = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        # Optimize camera settings
        video_capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        video_capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    
    while True:
        success, frame = video_capture.read()
        if not success:
            # Try to re-open camera if read fails
            video_capture.release()
            video_capture = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            time.sleep(1)
            continue
        
        # Store a copy for other functions (capture/recognition)
        latest_frame = frame.copy()

        # Add Face Rectangle and Name Overlay on the live stream
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, 1.3, 5)
        for (x, y, w, h) in faces:
            cv2.rectangle(frame, (x, y), (x+w, y+h), (255, 0, 0), 2)
            
            # Display name and time if recognized
            display_text = current_recognition_info["name"]
            if current_recognition_info["time"]:
                display_text += f" ({current_recognition_info['time']})"
            
            cv2.putText(frame, display_text, (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        ret, buffer = cv2.imencode('.jpg', frame)
        frame_bytes = buffer.tobytes()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

@app.route('/video_feed')
def video_feed():
    return Response(gen_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

# --- CONFIGURATION & MODELS ---
dataset_path = "dataset"
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
eye_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye.xml')
recognizer = cv2.face.LBPHFaceRecognizer_create()

# Database Connection
def get_db_connection():
    try:
        conn = mysql.connector.connect(
            host=os.getenv('DB_HOST', 'localhost'),
            user=os.getenv('DB_USER', 'root'),
            password=os.getenv('DB_PASS', '9340'),
            database=os.getenv('DB_NAME', 'attendance_system'),
            port=os.getenv('DB_PORT', 3306),
            buffered=True
        )
        return conn
    except mysql.connector.Error as err:
        print(f"Error: {err}")
        return None

def init_db():
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        # Attendance Logs Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS attendance_logs (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(255),
                time TIME,
                date DATE,
                subject VARCHAR(255),
                status VARCHAR(50)
            )
        """)
        # User Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(255) UNIQUE,
                password VARCHAR(255),
                role VARCHAR(50),
                status VARCHAR(20) DEFAULT 'Active',
                last_login DATETIME
            )
        """)
        # Students Table with all profile fields
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id INT AUTO_INCREMENT PRIMARY KEY,
                roll_no VARCHAR(255) UNIQUE,
                full_name VARCHAR(255),
                email VARCHAR(255),
                status VARCHAR(50) DEFAULT 'Pending',
                capture_status VARCHAR(50) DEFAULT 'Pending',
                aadhaar VARCHAR(255),
                course VARCHAR(255),
                address TEXT,
                state VARCHAR(255),
                city VARCHAR(255),
                pincode VARCHAR(20),
                mobile VARCHAR(20),
                dob DATE,
                gender VARCHAR(20),
                father_name VARCHAR(255),
                mother_name VARCHAR(255),
                nationality VARCHAR(100)
            )
        """)

        # Messages/Chat Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INT AUTO_INCREMENT PRIMARY KEY,
                sender VARCHAR(255),
                receiver VARCHAR(255),
                message TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                status VARCHAR(50) DEFAULT 'Unread',
                is_resolved BOOLEAN DEFAULT FALSE
            )
        """)

        # Broadcasts Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS broadcasts (
                id INT AUTO_INCREMENT PRIMARY KEY,
                sender VARCHAR(255),
                message TEXT,
                category VARCHAR(50),
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Timetable Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS timetable (
                id INT AUTO_INCREMENT PRIMARY KEY,
                day VARCHAR(20),
                subject VARCHAR(255),
                batch VARCHAR(255),
                room VARCHAR(255),
                start_time TIME,
                end_time TIME,
                teacher_name VARCHAR(255)
            )
        """)

        # Check for timetable table batch column
        try:
            cursor.execute("SELECT batch FROM timetable LIMIT 1")
        except:
            cursor.execute("ALTER TABLE timetable ADD COLUMN batch VARCHAR(255)")
            print("[INFO] Column 'batch' added to timetable table.")

        # Check for timetable table room column
        try:
            cursor.execute("SELECT room FROM timetable LIMIT 1")
        except:
            cursor.execute("ALTER TABLE timetable ADD COLUMN room VARCHAR(255)")
            print("[INFO] Column 'room' added to timetable table.")

        # Check for user table status column
        try:
            cursor.execute("SELECT status FROM user LIMIT 1")
        except:
            cursor.execute("ALTER TABLE user ADD COLUMN status VARCHAR(20) DEFAULT 'Active'")
            print("[INFO] Column 'status' added to user table.")

        # Check for user table last_login column
        try:
            cursor.execute("SELECT last_login FROM user LIMIT 1")
        except:
            cursor.execute("ALTER TABLE user ADD COLUMN last_login DATETIME")
            print("[INFO] Column 'last_login' added to user table.")
        
        # Check if subjects column exists in user table (for teachers)
        try:
            cursor.execute("SELECT subjects FROM user LIMIT 1")
        except:
            cursor.execute("ALTER TABLE user ADD COLUMN subjects TEXT")
            print("[INFO] Column 'subjects' added to user table.")
        
        # Check if full_name column exists in user table
        try:
            cursor.execute("SELECT full_name FROM user LIMIT 1")
        except:
            cursor.execute("ALTER TABLE user ADD COLUMN full_name VARCHAR(255)")
            print("[INFO] Column 'full_name' added to user table.")

        # Check if capture_status column exists, if not add it
        try:
            cursor.execute("SELECT capture_status FROM students LIMIT 1")
        except:
            cursor.execute("ALTER TABLE students ADD COLUMN capture_status VARCHAR(50) DEFAULT 'Pending'")
            print("[INFO] Column 'capture_status' added to students table.")

        conn.commit()
        conn.close()
        print("[INFO] Database initialized.")

@app.route('/get_session_user')
def get_session_user():
    if 'username' in session:
        return jsonify({"username": session['username'], "role": session.get('role'), "full_name": session.get('full_name')})
    return jsonify({"error": "Not logged in"}), 401

# --- BROADCAST SYSTEM ---
@app.route('/send_broadcast', methods=['POST'])
def send_broadcast():
    if 'role' not in session or session['role'] not in ['admin', 'teacher']:
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    data = request.json
    message = data.get('message')
    category = data.get('category', 'General')
    
    if not message:
        return jsonify({"status": "error", "message": "Message is required"}), 400
        
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("INSERT INTO broadcasts (sender, message, category) VALUES (%s, %s, %s)", 
                       (session['full_name'], message, category))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "Broadcast sent successfully!"})
    return jsonify({"status": "error", "message": "Database connection failed"}), 500

@app.route('/get_broadcasts')
def get_broadcasts():
    conn = get_db_connection()
    broadcasts = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM broadcasts ORDER BY timestamp DESC LIMIT 5")
        broadcasts = cursor.fetchall()
        for b in broadcasts:
            b['timestamp'] = b['timestamp'].strftime("%Y-%m-%d %H:%M")
        conn.close()
    return jsonify(broadcasts)

@app.route('/adjust_attendance', methods=['POST'])
def adjust_attendance():
    if 'role' not in session or session['role'] not in ['admin', 'teacher']:
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
        
    data = request.json
    roll_no = data.get('roll_no')
    subject = data.get('subject', 'Manual Adjustment')
    date = data.get('date', datetime.now().strftime("%Y-%m-%d"))
    status = data.get('status', 'Present')
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("SELECT full_name FROM students WHERE roll_no = %s", (roll_no,))
        res = cursor.fetchone()
        if not res:
            conn.close()
            return jsonify({"status": "error", "message": "Student not found"}), 404
            
        name = res[0]
        cursor.execute("INSERT INTO attendance_logs (name, subject, date, time, status) VALUES (%s, %s, %s, %s, %s)",
                       (name, subject, date, datetime.now().strftime("%H:%M:%S"), status))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": f"Attendance marked for {name}"})
    return jsonify({"status": "error", "message": "Database connection failed"}), 500

@app.route('/get_user_stats')
def get_user_stats():
    if 'username' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    
    full_name = session.get('full_name')
    conn = get_db_connection()
    stats = {
        "subjects": {},
        "monthly": {"Present": 0, "Absent": 0}
    }
    
    if conn:
        cursor = conn.cursor(dictionary=True)
        # 1. Subject-wise Stats
        cursor.execute("""
            SELECT subject, COUNT(*) as count 
            FROM attendance_logs 
            WHERE name = %s AND status IN ('Present', 'Late')
            GROUP BY subject
        """, (full_name,))
        rows = cursor.fetchall()
        
        # Get all unique subjects from timetable to show 0 if no attendance
        cursor.execute("SELECT DISTINCT subject FROM timetable")
        all_subs = [row['subject'] for row in cursor.fetchall()]
        
        for sub in all_subs:
            stats["subjects"][sub] = 0
            
        for row in rows:
            if row['subject'] in stats["subjects"]:
                # Assuming 10 total classes per subject for percentage calculation
                percent = min(100, round((row['count'] / 10) * 100))
                stats["subjects"][row['subject']] = percent

        # 2. Monthly Stats (Current Month)
        month_start = datetime.now().replace(day=1).strftime("%Y-%m-%d")
        cursor.execute("""
            SELECT status, COUNT(*) as count 
            FROM attendance_logs 
            WHERE name = %s AND date >= %s
            GROUP BY status
        """, (full_name, month_start))
        m_rows = cursor.fetchall()
        
        present_count = 0
        for r in m_rows:
            if r['status'] in ['Present', 'Late']:
                present_count += r['count']
        
        stats["monthly"]["Present"] = present_count
        # Simple logic for absent: 22 working days minus present days
        stats["monthly"]["Absent"] = max(0, 22 - present_count)
        
        conn.close()
    
    return jsonify(stats)

# --- 1. CAPTURE LOGIC ---
def capture_face_logic(username):
    global latest_frame, video_capture
    
    # Path preparation
    path = os.path.join(dataset_path, username)
    if not os.path.exists(path):
        os.makedirs(path)

    count = 0
    start_time = time.time()
    timeout = 60 # 1 minute timeout
    print(f"Starting capture for {username}...")

    while (time.time() - start_time) < timeout:
        if latest_frame is None:
            time.sleep(0.1)
            continue
            
        # Use the global buffer updated by gen_frames
        frame = latest_frame.copy()
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, 1.3, 5)

        for (x, y, w, h) in faces:
            count += 1
            cv2.imwrite(f"{path}/{username}_{count}.jpg", gray[y:y+h, x:x+w])
            print(f"Captured {count}/30 for {username}")
            time.sleep(0.3) # Wait to get different angles

        if count >= 30:
            break

    if count < 30:
        return False, f"Error: Timeout reached. Only {count} photos captured."
    
    return True, f"Done: {count} photos saved for {username}."

# --- 2. TRAINING LOGIC (Previously train.py) ---
def train_model_logic():
    user_folders = [f for f in os.listdir(dataset_path) if os.path.isdir(os.path.join(dataset_path, f))]
    face_samples, ids, names_map = [], [], []

    print("\n [INFO] Training starts...")
    for current_id, username in enumerate(user_folders):
        names_map.append(username)
        user_path = os.path.join(dataset_path, username)
        for image_name in os.listdir(user_path):
            img_path = os.path.join(user_path, image_name)
            try:
                PIL_img = Image.open(img_path).convert('L')
                img_numpy = np.array(PIL_img, 'uint8')
                faces = face_cascade.detectMultiScale(img_numpy)
                for (x, y, w, h) in faces:
                    face_samples.append(img_numpy[y:y+h, x:x+w])
                    ids.append(current_id)
            except Exception: continue

    if len(face_samples) == 0:
        return False, "No faces found in dataset folder!"

    recognizer.train(face_samples, np.array(ids))
    recognizer.save("trainer.yml")
    with open("labels.json", "w") as f:
        json.dump(names_map, f)
    return True, "Model trained successfully."

def get_current_subject():
    now = datetime.now()
    day = now.strftime("%A") 
    current_time = now.strftime("%H:%M")
    
    # Hardcoded schedule as per user's earlier requirement for fallback
    fullSchedule = { 
        "Monday": [ 
            { "sub": "Software Engineering", "start": "09:00", "end": "10:00" }, 
            { "sub": "Minor Project", "start": "11:00", "end": "13:00" }, 
            { "sub": "Deep Learning", "start": "13:30", "end": "14:30" } 
        ], 
        "Tuesday": [ 
            { "sub": "Environmental Science", "start": "09:00", "end": "10:00" }, 
            { "sub": "Software Engineering", "start": "10:00", "end": "11:00" }, 
            { "sub": "Deep Learning Lab", "start": "13:30", "end": "15:30" } 
        ], 
        "Wednesday": [ 
            { "sub": "Deep Learning", "start": "10:00", "end": "11:00" }, 
            { "sub": "Operating System Lab", "start": "13:30", "end": "15:30" } 
        ], 
        "Thursday": [ 
            { "sub": "Operating System", "start": "11:00", "end": "12:00" }, 
            { "sub": "Theory of Computation", "start": "10:00", "end": "11:00" } 
        ], 
        "Friday": [ 
            { "sub": "Operating System", "start": "10:00", "end": "11:00" }, 
            { "sub": "Personality Dev.", "start": "09:00", "end": "10:00" } 
        ], 
        "Saturday": [ 
            { "sub": "Operating System", "start": "10:00", "end": "11:00" }, 
            { "sub": "SE Lab-Practical", "start": "11:00", "end": "13:00" } 
        ] 
    }

    # First try from Database
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT subject, start_time FROM timetable WHERE day = %s AND start_time <= %s AND end_time >= %s", (day, current_time, current_time))
            slot = cursor.fetchone()
            conn.close()
            
            if slot:
                start_str = str(slot['start_time'])[:5]
                start_dt = datetime.strptime(start_str, "%H:%M")
                now_dt = datetime.strptime(current_time, "%H:%M")
                diff = (now_dt - start_dt).total_seconds() / 60
                status = "Late" if diff > 15 else "Present"
                return slot['subject'], status
        except Exception as e:
            print(f"[ERROR] DB Schedule Fetch failed: {e}")
            if conn: conn.close()

    # Fallback to hardcoded schedule
    day_classes = fullSchedule.get(day, [])
    for c in day_classes:
        if c['start'] <= current_time <= c['end']:
            start_dt = datetime.strptime(c['start'], "%H:%M")
            now_dt = datetime.strptime(current_time, "%H:%M")
            diff = (now_dt - start_dt).total_seconds() / 60
            status = "Late" if diff > 15 else "Present"
            return c['sub'], status
            
    return "No Class", "N/A"

# --- 3. RECOGNITION LOGIC ---
def recognize_face_logic():
    global latest_frame, current_recognition_info
    if not os.path.exists("trainer.yml"):
        return False, "Model not trained."
    
    recognizer.read("trainer.yml")
    with open("labels.json", "r") as f:
        names = json.load(f)

    # Reset recognition info
    current_recognition_info = {"name": "Scanning...", "time": ""}

    start_time = time.time()
    timeout = 15 
    
    print("\n [INFO] Starting Recognition...")

    while (time.time() - start_time) < timeout:
        if latest_frame is None:
            time.sleep(0.1)
            continue
            
        frame = latest_frame.copy()
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, 1.3, 5)

        current_sub, entry_status = get_current_subject()

        for (x, y, w, h) in faces:
            roi_gray = gray[y:y+h, x:x+w]
            id, confidence = recognizer.predict(roi_gray)
            
            # Simple Liveness check
            laplacian_var = cv2.Laplacian(roi_gray, cv2.CV_64F).var()
            is_real = laplacian_var > 30 

            name = names[id] if (confidence < 70 and is_real) else "Unknown"
            
            if name != "Unknown":
                # Check if the student is Approved before marking attendance
                conn = get_db_connection()
                is_approved = False
                if conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT status FROM students WHERE roll_no = %s OR full_name = %s", (name, name))
                    res = cursor.fetchone()
                    if res and res[0] == 'Approved':
                        is_approved = True
                    conn.close()

                if not is_approved:
                    current_recognition_info = {"name": "Status: Pending Approval", "time": ""}
                    continue # Skip marking attendance for this user

                now_time = datetime.now().strftime("%H:%M:%S")
                now_date = datetime.now().strftime("%Y-%m-%d")
                
                # Update global info for the video feed overlay
                current_recognition_info["name"] = name
                current_recognition_info["time"] = now_time

                # Check for duplicate
                is_duplicate = False
                conn = get_db_connection()
                if conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT * FROM attendance_logs WHERE name = %s AND date = %s AND subject = %s", 
                                   (name, now_date, current_sub))
                    if cursor.fetchone():
                        is_duplicate = True
                    conn.close()

                if not is_duplicate and current_sub != "No Class":
                    # Save to DB
                    conn = get_db_connection()
                    if conn:
                        try:
                            cursor = conn.cursor()
                            cursor.execute("INSERT INTO attendance_logs (name, time, date, subject, status) VALUES (%s, %s, %s, %s, %s)",
                                           (name, now_time, now_date, current_sub, entry_status))
                            conn.commit()
                            conn.close()
                        except Exception as e:
                            print(f"[ERROR] DB Insert failed: {e}")
                            if conn: conn.close()

                    # Save to CSV backup
                    file_exists = os.path.isfile("Attendance.csv")
                    with open("Attendance.csv", "a", newline="") as f:
                        writer = csv.writer(f)
                        if not file_exists or os.stat("Attendance.csv").st_size == 0:
                            writer.writerow(["name", "time", "date", "subject", "status"])
                        writer.writerow([name, now_time, now_date, current_sub, entry_status])
                    
                    return True, {"name": name, "time": now_time, "subject": current_sub}

    return False, "Recognition failed. Please stay steady or check if it's class time."

@app.route('/train_model')
def train_model():
    success, message = train_model_logic()
    if success:
        return jsonify({"status": "success", "message": message})
    return jsonify({"status": "error", "message": message})

@app.route('/stop_camera')
def stop_camera():
    global video_capture, latest_frame
    if video_capture is not None:
        video_capture.release()
        video_capture = None
    latest_frame = None
    return jsonify({"status": "success", "message": "Camera stopped"})

@app.route('/toggle_user_status', methods=['POST'])
def toggle_user_status():
    if 'role' not in session or session['role'] != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    data = request.json
    user_id = data.get('id')
    new_status = data.get('status') # 'Active' or 'Locked'
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE user SET status = %s WHERE id = %s", (new_status, user_id))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": f"User account is now {new_status}."})
    return jsonify({"status": "error", "message": "DB Error"}), 500

@app.route('/get_teacher_details/<username>')
def get_teacher_details(username):
    if 'role' not in session or session['role'] != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM user WHERE username = %s AND role = 'teacher'", (username,))
        teacher = cursor.fetchone()
        conn.close()
        if teacher: return jsonify(teacher)
    return jsonify({"error": "Teacher not found"}), 404

@app.route('/recognize_face')
def recognize_face():
    success, info = recognize_face_logic()
    if success:
        return jsonify({"status": "success", "info": info})
    return jsonify({"status": "error", "message": info})

# --- FLASK ROUTES ---

@app.route('/')
def index(): 
    return render_template('login.html')

@app.route('/login.html')
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        # Handling Form submission from login.html
        if request.is_json:
            data = request.json
            username = data.get('username')
            password = data.get('password')
        else:
            username = request.form.get('username')
            password = request.form.get('password')

        conn = get_db_connection()
        if conn:
            cursor = conn.cursor(dictionary=True)
            # 1. Hardcoded Admin Login
            if username == "admin" and password == "admin":
                session['username'] = 'admin'
                session['role'] = 'admin'
                session['full_name'] = 'System Admin'
                conn.close()
                return jsonify({"status": "success", "redirect": "/admin_dashboard"}) if request.is_json else redirect('/admin_dashboard')
            
            # 2. Database User Login (Admin, Teacher, or Student)
            cursor.execute("SELECT * FROM user WHERE username = %s AND password = %s", (username, password))
            user = cursor.fetchone()

            if user:
                if user.get('status') == 'Locked':
                    conn.close()
                    return jsonify({"status": "error", "message": "Account Locked. Contact Admin."}) if request.is_json else "Account Locked", 403
                
                # Update last login
                cursor.execute("UPDATE user SET last_login = %s WHERE id = %s", (datetime.now(), user['id']))
                conn.commit()

                session['username'] = user['username']
                session['role'] = user['role']
                session['full_name'] = user.get('full_name') or user['username']
                
                # Role-based redirection logic
                redirect_url = "/user_dashboard"
                if user['role'] == 'admin':
                    redirect_url = "/admin_dashboard"
                elif user['role'] == 'teacher':
                    redirect_url = "/teacher_dashboard"
                else:
                    # For students, fetch full name from students table if not in user table
                    cursor.execute("SELECT full_name FROM students WHERE roll_no = %s", (user['username'],))
                    student = cursor.fetchone()
                    if student:
                        session['full_name'] = student['full_name']

                conn.close()
                return jsonify({"status": "success", "redirect": redirect_url}) if request.is_json else redirect(redirect_url)
            else:
                conn.close()
                return jsonify({"status": "error", "message": "Invalid credentials"}) if request.is_json else "Invalid Username or Password", 401
        return "Database Connection Error", 500
    
    return render_template('login.html')

@app.route('/register_student', methods=['POST'])
def register_student():
    data = request.json
    roll_no = data.get('roll_no')
    full_name = data.get('full_name')
    email = data.get('email')
    password = data.get('password')

    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            # Insert into students table (with Pending status)
            cursor.execute("INSERT INTO students (roll_no, full_name, email, status) VALUES (%s, %s, %s, 'Pending')", 
                           (roll_no, full_name, email))
            # Insert into user table for login
            cursor.execute("INSERT INTO user (username, password, role) VALUES (%s, %s, 'student')", 
                           (roll_no, password))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "Registration Successful! Waiting for Admin Approval."})
        except mysql.connector.Error as err:
            return jsonify({"status": "error", "message": str(err)}), 500
    return jsonify({"status": "error", "message": "Database Connection Error"}), 500

@app.route('/user_dashboard.html')
@app.route('/user_dashboard')
def user_dashboard():
    if 'username' not in session or session.get('role') != 'student':
        return redirect('/login.html')
    
    # Get dynamic timetable for today
    now = datetime.now()
    day = now.strftime("%A")
    
    conn = get_db_connection()
    timetable_today = []
    full_timetable = {}
    broadcasts = []
    stats = {"today_status": "Absent", "total_percent": 0, "last_marked": "N/A"}
    
    if conn:
        cursor = conn.cursor(dictionary=True)
        # 1. Timetable
        cursor.execute("SELECT * FROM timetable WHERE day = %s ORDER BY start_time", (day,))
        timetable_today = cursor.fetchall()

        # Full Timetable for Tabs
        for d in ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']:
            cursor.execute("SELECT * FROM timetable WHERE day = %s ORDER BY start_time", (d,))
            full_timetable[d] = cursor.fetchall()
        
        # 2. Broadcasts
        cursor.execute("SELECT * FROM broadcasts ORDER BY timestamp DESC LIMIT 3")
        broadcasts = cursor.fetchall()
        
        # 3. Stats
        full_name = session.get('full_name')
        today_date = now.strftime("%Y-%m-%d")
        cursor.execute("SELECT status, time FROM attendance_logs WHERE name = %s AND date = %s ORDER BY id DESC LIMIT 1", (full_name, today_date))
        res = cursor.fetchone()
        if res:
            stats["today_status"] = res["status"]
            # Format time if it's a timedelta (MySQL TIME column)
            if hasattr(res["time"], 'total_seconds'):
                stats["last_marked"] = (datetime.min + res["time"]).strftime("%H:%M")
            else:
                stats["last_marked"] = str(res["time"])[:5]
            
        cursor.execute("SELECT COUNT(*) as count FROM attendance_logs WHERE name = %s AND status IN ('Present', 'Late')", (full_name,))
        present_count = cursor.fetchone()["count"]
        # Assuming 100 total classes for simple percentage
        stats["total_percent"] = min(100, round((present_count / 100) * 100))
        
        conn.close()

    return render_template('user_dashboard.html', 
                           full_name=session.get('full_name', 'Student'),
                           role='student',
                           day=day,
                           timetable=timetable_today,
                           full_timetable=full_timetable,
                           broadcasts=broadcasts,
                           stats=stats)

@app.route('/teacher_dashboard.html')
@app.route('/teacher_dashboard')
def teacher_dashboard():
    if 'username' not in session or session.get('role') != 'teacher':
        return redirect('/login.html')
    
    # Current day for highlighting
    now_day = datetime.now().strftime("%A")
    
    # --- Search Logic (For Teacher) ---
    student_name = request.args.get('name')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    
    history = []
    search_stats = {"total": 0, "present": 0, "late": 0, "percent": 0}
    
    conn = get_db_connection()
    total_enrolled = 0
    present_today = 0
    recent_attendance = []
    weekly_stats = [0, 0, 0, 0, 0, 0]
    timetable_today = []
    full_timetable = {}
    
    if conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM students")
        total_enrolled = cursor.fetchone()[0]
        
        today_date = datetime.now().strftime("%Y-%m-%d")
        cursor.execute("SELECT COUNT(*) FROM attendance_logs WHERE date = %s", (today_date,))
        present_today = cursor.fetchone()[0]
        
        cursor = conn.cursor(dictionary=True)
        # Timetable for today
        day = datetime.now().strftime("%A")
        cursor.execute("SELECT * FROM timetable WHERE day = %s ORDER BY start_time", (day,))
        timetable_today = cursor.fetchall()
        for slot in timetable_today:
            if hasattr(slot['start_time'], 'total_seconds'):
                slot['start_time'] = (datetime.min + slot['start_time']).strftime("%H:%M")
            if hasattr(slot['end_time'], 'total_seconds'):
                slot['end_time'] = (datetime.min + slot['end_time']).strftime("%H:%M")

        # Full Timetable for Tabs
        for d in ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']:
            cursor.execute("SELECT * FROM timetable WHERE day = %s ORDER BY start_time", (d,))
            slots = cursor.fetchall()
            for s in slots:
                if hasattr(s['start_time'], 'total_seconds'):
                    s['start_time'] = (datetime.min + s['start_time']).strftime("%H:%M")
                if hasattr(s['end_time'], 'total_seconds'):
                    s['end_time'] = (datetime.min + s['end_time']).strftime("%H:%M")
            full_timetable[d] = slots

        cursor.execute("SELECT name, time, date, subject, status FROM attendance_logs ORDER BY id DESC LIMIT 5")

        cursor.execute("""
            SELECT DAYNAME(date) as day, COUNT(*) as count 
            FROM attendance_logs 
            WHERE date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
            GROUP BY date 
            ORDER BY date ASC
        """)
        day_map = {"Monday": 0, "Tuesday": 1, "Wednesday": 2, "Thursday": 3, "Friday": 4, "Saturday": 5}
        for row in cursor.fetchall():
            if row['day'] in day_map:
                weekly_stats[day_map[row['day']]] = row['count']

        cursor.execute("SELECT subject, COUNT(*) as count FROM attendance_logs GROUP BY subject")
        subject_distribution = {row['subject']: row['count'] for row in cursor.fetchall() if row['subject'] != 'No Class'}

        if student_name:
            query = "SELECT * FROM attendance_logs WHERE name LIKE %s"
            params = [f"%{student_name}%"]
            if start_date: query += " AND date >= %s"; params.append(start_date)
            if end_date: query += " AND date <= %s"; params.append(end_date)
            query += " ORDER BY date DESC, time DESC"
            cursor.execute(query, tuple(params))
            history = cursor.fetchall()
            search_stats["total"] = len(history)
            for entry in history:
                if entry['status'] == 'Present': search_stats["present"] += 1
                elif entry['status'] == 'Late': search_stats["late"] += 1
        conn.close()

    return render_template('teacher_dashboard.html', 
                           full_name=session.get('full_name'),
                           role=session.get('role'),
                           now_day=now_day,
                           total_enrolled=total_enrolled,
                           present_today=present_today,
                           recent_attendance=recent_attendance,
                           weekly_stats=weekly_stats,
                           subject_distribution=subject_distribution,
                           timetable=timetable_today,
                           full_timetable=full_timetable,
                           history=history,
                           search_name=student_name,
                           start_date=start_date,
                           end_date=end_date,
                           search_stats=search_stats)

@app.route('/admin_dashboard.html')
@app.route('/admin_dashboard')
def admin_dashboard():
    if 'username' not in session or session.get('role') != 'admin':
        return redirect('/login.html')
    
    conn = get_db_connection()
    stats = {"teachers": 0, "students": 0, "admins": 0, "total_users": 0, "pending_enrollments": 0, "unread_messages": 0, "pending_leaves": 0}
    recent_users = []
    recent_attendance = []
    
    if conn:
        cursor = conn.cursor(dictionary=True)
        # Role wise user counts
        cursor.execute("SELECT role, COUNT(*) as count FROM user GROUP BY role")
        for row in cursor.fetchall():
            if row['role'] == 'admin': stats['admins'] = row['count']
            elif row['role'] == 'teacher': stats['teachers'] = row['count']
            elif row['role'] == 'student': stats['students'] = row['count']
        
        stats['total_users'] = stats['admins'] + stats['teachers'] + stats['students']
        
        # Pending Enrollments
        cursor.execute("SELECT COUNT(*) as count FROM students WHERE status = 'Pending'")
        stats['pending_enrollments'] = cursor.fetchone()['count']
        
        # Unread Messages
        cursor.execute("SELECT COUNT(*) as count FROM messages WHERE status = 'Unread' AND receiver = 'admin'")
        stats['unread_messages'] = cursor.fetchone()['count']
        
        # Recent registered users
        cursor.execute("SELECT full_name, roll_no, course, status FROM students ORDER BY id DESC LIMIT 5")
        recent_users = cursor.fetchall()
        
        # Recent Attendance Logs
        cursor.execute("SELECT name, subject, time, status FROM attendance_logs ORDER BY id DESC LIMIT 10")
        recent_attendance = cursor.fetchall()
        for log in recent_attendance:
            if hasattr(log['time'], 'total_seconds'):
                log['time'] = (datetime.min + log['time']).strftime("%H:%M")
        
        conn.close()

    return render_template('admin_dashboard.html', 
                           full_name=session.get('full_name', 'Admin'),
                           role='admin',
                           stats=stats,
                           recent_users=recent_users,
                           recent_attendance=recent_attendance)

@app.route('/leave_management.html')
@app.route('/leave_management')
def leave_management():
    if 'role' not in session or session['role'] != 'admin':
        return redirect('/login.html')
    
    conn = get_db_connection()
    leaves = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM leave_requests ORDER BY timestamp DESC")
        leaves = cursor.fetchall()
        conn.close()
    
    return render_template('leave_management.html', 
                           leaves=leaves, 
                           full_name=session.get('full_name'),
                           role=session.get('role'))

@app.route('/update_leave_status', methods=['POST'])
def update_leave_status():
    if 'role' not in session or session['role'] != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    data = request.json
    leave_id = data.get('id')
    status = data.get('status') # 'Approved' or 'Rejected'
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE leave_requests SET status = %s WHERE id = %s", (status, leave_id))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": f"Leave request {status}!"})
    return jsonify({"status": "error", "message": "Database error"})

@app.route('/submit_leave', methods=['POST'])
def submit_leave():
    if 'username' not in session:
        return jsonify({"status": "error", "message": "Not logged in"}), 401
    
    data = request.json
    reason = data.get('reason')
    start_date = data.get('start_date')
    end_date = data.get('end_date')
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("INSERT INTO leave_requests (username, role, reason, start_date, end_date) VALUES (%s, %s, %s, %s, %s)",
                       (session['username'], session['role'], reason, start_date, end_date))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "Leave request submitted!"})
    return jsonify({"status": "error", "message": "Database error"})

@app.route('/users.html')
@app.route('/users')
def users_page():
    if 'username' not in session or session.get('role') != 'admin':
        return redirect('/admin_dashboard')
    
    conn = get_db_connection()
    users = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM user")
        users = cursor.fetchall()
        conn.close()
    
    return render_template('users.html', users=users, role='admin', full_name=session.get('full_name'))

@app.route('/delete_user/<int:user_id>')
def delete_user(user_id):
    if 'username' not in session or session.get('role') != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM user WHERE id = %s", (user_id,))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "User account deleted."})
    return jsonify({"status": "error"})

@app.route('/update_user_role', methods=['POST'])
def update_user_role():
    if 'username' not in session or session.get('role') != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    data = request.json
    user_id = data.get('id')
    new_role = data.get('role')

    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE user SET role = %s WHERE id = %s", (new_role, user_id))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "User role updated."})
    return jsonify({"status": "error"})

@app.route('/teachers.html')
@app.route('/teachers')
def teachers_page():
    if 'username' not in session or session.get('role') != 'admin':
        return redirect('/admin_dashboard')
    
    conn = get_db_connection()
    teachers = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM user WHERE role = 'teacher'")
        teachers = cursor.fetchall()
        conn.close()
    
    return render_template('teachers.html', 
                           teachers=teachers, 
                           full_name=session.get('full_name'),
                           role=session.get('role'))

@app.route('/add_teacher', methods=['POST'])
def add_teacher():
    if 'username' not in session or session.get('role') != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    data = request.json
    username = data.get('username')
    password = data.get('password')
    full_name = data.get('full_name')
    
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO user (username, password, role, full_name) VALUES (%s, %s, 'teacher', %s)", 
                           (username, password, full_name))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "Teacher added successfully"})
        except mysql.connector.Error as err:
            return jsonify({"status": "error", "message": str(err)})
    return jsonify({"status": "error", "message": "Database error"})

@app.route('/delete_teacher/<username>')
def delete_teacher(username):
    if 'username' not in session or session.get('role') != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM user WHERE username = %s AND role = 'teacher'", (username,))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "Teacher deleted"})
    return jsonify({"status": "error"})

@app.route('/update_teacher_profile', methods=['POST'])
def update_teacher_profile():
    if 'username' not in session or session.get('role') != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    data = request.json
    username = data.get('username')
    full_name = data.get('full_name')
    subjects = data.get('subjects')

    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE user SET full_name = %s, subjects = %s WHERE username = %s AND role = 'teacher'", 
                       (full_name, subjects, username))
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "Teacher profile updated."})
    return jsonify({"status": "error", "message": "Database Error"}), 500

@app.route('/get_all_teachers')
def get_all_teachers():
    if 'role' not in session or session['role'] != 'admin':
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT username, full_name, subjects FROM user WHERE role = 'teacher'")
        teachers = cursor.fetchall()
        conn.close()
        return jsonify(teachers)
    return jsonify([])

@app.route('/export_attendance')
def export_attendance():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/')
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name, subject, date, time, status FROM attendance_logs ORDER BY date DESC, time DESC")
        logs = cursor.fetchall()
        conn.close()

        # Create CSV in memory
        import io
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Student Name', 'Subject', 'Date', 'Time', 'Status'])
        for log in logs:
            writer.writerow(log)
        
        output.seek(0)
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-disposition": "attachment; filename=Attendance_Report.csv"}
        )
    return "Database Error", 500

@app.route('/student_performance.html')
@app.route('/student_performance')
def student_performance():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/login.html')
    
    conn = get_db_connection()
    students_perf = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT s.roll_no, s.full_name, s.course, 
            COUNT(l.id) as total_present,
            (SELECT COUNT(*) FROM attendance_logs WHERE name = s.full_name AND status = 'Late') as total_late
            FROM students s
            LEFT JOIN attendance_logs l ON s.full_name = l.name
            WHERE s.status = 'Approved'
            GROUP BY s.roll_no
        """)
        students_perf = cursor.fetchall()
        conn.close()
    return render_template('student_performance.html', 
                           students=students_perf, 
                           full_name=session.get('full_name'),
                           role=session.get('role'))

@app.route('/enrollment.html')
@app.route('/enrollment')
def enrollment_page():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/admin_dashboard')
    
    conn = get_db_connection()
    pending_students = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM students WHERE status = 'Pending'")
        pending_students = cursor.fetchall()
        conn.close()
        
    return render_template('enrollment.html', pending=pending_students, full_name=session.get('full_name'), role=session.get('role'))

@app.route('/manage_student.html')
@app.route('/manage_student')
def manage_student_page():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/admin_dashboard')
    
    conn = get_db_connection()
    approved_students = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM students WHERE status = 'Approved'")
        approved_students = cursor.fetchall()
        conn.close()
        
    return render_template('manage_student.html', approved=approved_students, full_name=session.get('full_name'), role=session.get('role'))

# --- FLASK ROUTES ---

@app.route('/send_message', methods=['POST'])
def send_message():
    if 'username' not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    
    data = request.json
    message = data.get('message')
    receiver = data.get('receiver', 'admin') # Default to admin
    sender = session['username']
    
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO messages (sender, receiver, message) VALUES (%s, %s, %s)", 
                           (sender, receiver, message))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "Message sent!"})
        except mysql.connector.Error as err:
            return jsonify({"status": "error", "message": str(err)}), 500
    return jsonify({"status": "error", "message": "Database Connection Error"}), 500

@app.route('/get_messages')
def get_messages():
    if 'username' not in session:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401
    
    username = session['username']
    role = session.get('role')
    
    conn = get_db_connection()
    messages = []
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            if role in ['admin', 'teacher']:
                # Admin/Teacher sees all messages sent to 'admin' or where they are the receiver
                cursor.execute("SELECT * FROM messages WHERE receiver = 'admin' OR receiver = %s OR sender = %s ORDER BY timestamp ASC", (username, username))
            else:
                # Student sees messages they sent or received
                cursor.execute("SELECT * FROM messages WHERE sender = %s OR receiver = %s ORDER BY timestamp ASC", (username, username))
            
            messages = cursor.fetchall()
            # Convert timestamp to string and mark as read if requested
            for m in messages:
                m['timestamp'] = m['timestamp'].strftime("%Y-%m-%d %H:%M:%S")
                # Mark as Read if the logged in user is the receiver
                if m['receiver'] == username and m['status'] == 'Unread':
                    cursor.execute("UPDATE messages SET status = 'Read' WHERE id = %s", (m['id'],))
            
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "messages": messages})
        except mysql.connector.Error as err:
            return jsonify({"status": "error", "message": str(err)}), 500
    return jsonify({"status": "error", "message": "Database Connection Error"}), 500

@app.route('/get_unread_count')
def get_unread_count():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return jsonify({"count": 0})
    
    conn = get_db_connection()
    count = 0
    if conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM messages WHERE receiver = 'admin' AND status = 'Unread'")
        count = cursor.fetchone()[0]
        conn.close()
    return jsonify({"count": count})

@app.route('/resolve_message', methods=['POST'])
def resolve_message():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    data = request.json
    msg_id = data.get('id')
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE messages SET is_resolved = TRUE, status = 'Read' WHERE id = %s", (msg_id,))
        conn.commit()
        conn.close()
        return jsonify({"status": "success"})
    return jsonify({"status": "error"})

@app.route('/check_student_absence')
def check_student_absence():
    if 'username' not in session:
        return jsonify({"absent_days": 0})
    
    full_name = session.get('full_name')
    username = session['username']
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        # Get last attendance date
        cursor.execute("SELECT MAX(date) FROM attendance_logs WHERE name = %s OR name = %s", (full_name, username))
        last_date = cursor.fetchone()[0]
        conn.close()
        
        if last_date:
            if isinstance(last_date, str):
                last_date = datetime.strptime(last_date, "%Y-%m-%d").date()
            
            today = datetime.now().date()
            diff = (today - last_date).days
            
            # Simple logic: if more than 3 days since last attendance
            if diff >= 3:
                return jsonify({
                    "absent_days": diff,
                    "strict_message": "WARNING: Your attendance is critically low. Maintaining 75% attendance is MANDATORY. Failure to do so will result in strict disciplinary action and debarment from exams."
                })
    
    return jsonify({"absent_days": 0})

@app.route('/delete_attendance/<int:log_id>')
def delete_attendance(log_id):
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM attendance_logs WHERE id = %s", (log_id,))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": "Log deleted successfully."})
        except mysql.connector.Error as err:
            return jsonify({"status": "error", "message": str(err)}), 500
    return jsonify({"status": "error", "message": "Database Connection Error"}), 500

@app.route('/reset_student_password', methods=['POST'])
def reset_student_password():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    data = request.json
    roll_no = data.get('roll_no')
    new_password = data.get('password', '123456') # Default password if not provided

    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE user SET password = %s WHERE username = %s", (new_password, roll_no))
            conn.commit()
            conn.close()
            return jsonify({"status": "success", "message": f"Password reset for {roll_no} to '{new_password}'"})
        except mysql.connector.Error as err:
            return jsonify({"status": "error", "message": str(err)}), 500
    return jsonify({"status": "error", "message": "Database Connection Error"}), 500

@app.route('/delete_student/<roll_no>')
def delete_student(roll_no):
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/login.html')
    
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            # Student table se delete
            cursor.execute("DELETE FROM students WHERE roll_no = %s", (roll_no,))
            # User table se delete
            cursor.execute("DELETE FROM user WHERE username = %s", (roll_no,))
            # Attendance logs se bhi delete kar sakte hain agar zaroorat ho
            # cursor.execute("DELETE FROM attendance_logs WHERE name = %s", (roll_no,)) 
            conn.commit()
            conn.close()
            
            # Dataset folder delete karna optional hai, par accha rahega space ke liye
            # import shutil
            # student_folder = os.path.join(dataset_path, roll_no)
            # if os.path.exists(student_folder):
            #     shutil.rmtree(student_folder)
            
            return redirect('/manage_student.html')
        except mysql.connector.Error as err:
            print(f"Error deleting student: {err}")
    return redirect('/manage_student.html')

@app.route('/reset_capture_status')
def reset_capture_status():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
    
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE students SET capture_status = 'Pending'")
            row_count = cursor.rowcount
            conn.commit()
            conn.close()
            return jsonify({
                "status": "success", 
                "message": f"Successfully reset capture_status for {row_count} students."
            })
        except mysql.connector.Error as err:
            return jsonify({"status": "error", "message": str(err)}), 500
    return jsonify({"status": "error", "message": "Database Connection Error"}), 500

@app.route('/get_student_details/<roll_no>')
def get_student_details(roll_no):
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return jsonify({"error": "Unauthorized"}), 403
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM students WHERE roll_no = %s", (roll_no,))
        student = cursor.fetchone()
        conn.close()
        if student:
            # Format date for JSON
            if student['dob']:
                student['dob'] = student['dob'].strftime("%Y-%m-%d")
            return jsonify(student)
    return jsonify({"error": "Student not found"}), 404

@app.route('/reset_face_data/<roll_no>')
def reset_face_data(roll_no):
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/login.html')
    
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            # Set capture_status to Pending
            cursor.execute("UPDATE students SET capture_status = 'Pending' WHERE roll_no = %s", (roll_no,))
            conn.commit()
            conn.close()
            
            # Delete student folder in dataset
            import shutil
            student_folder = os.path.join(dataset_path, roll_no)
            if os.path.exists(student_folder):
                shutil.rmtree(student_folder)
            
            # Retrain model after deleting data
            train_model_logic()
            
            return redirect('/manage_student.html')
        except mysql.connector.Error as err:
            print(f"Error resetting face data: {err}")
    return redirect('/manage_student.html')

@app.route('/attendance_list.html')
@app.route('/attendance_list')
def attendance_list():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/login.html')
    
    all_logs = []
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM attendance_logs ORDER BY id DESC")
        all_logs = cursor.fetchall()
        for log in all_logs:
            if hasattr(log['time'], 'total_seconds'):
                log['time'] = (datetime.min + log['time']).strftime("%H:%M")
        conn.close()
    
    return render_template('attendance_list.html', 
                           full_name=session.get('full_name', 'Admin'),
                           logs=all_logs,
                           role=session.get('role'))

@app.route('/camera_status')
def camera_status():
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return jsonify({"status": "error", "message": "Unauthorized"}), 403
        
    cap = cv2.VideoCapture(0)
    if cap.isOpened():
        cap.release()
        return jsonify({"status": "online", "message": "Camera is working perfectly"})
    else:
        return jsonify({"status": "offline", "message": "Camera not found or busy"})

@app.route('/approve_student/<roll_no>')
def approve_student(roll_no):
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/login.html')
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE students SET status = 'Approved' WHERE roll_no = %s", (roll_no,))
        conn.commit()
        conn.close()
    
    return redirect('/enrollment')

@app.route('/reject_student/<roll_no>')
def reject_student(roll_no):
    if 'username' not in session or session.get('role') not in ['admin', 'teacher']:
        return redirect('/login.html')
    
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM students WHERE roll_no = %s", (roll_no,))
        cursor.execute("DELETE FROM user WHERE username = %s", (roll_no,))
        conn.commit()
        conn.close()
    
    return redirect('/enrollment')

@app.route('/profile.html')
@app.route('/profile')
def profile():
    if 'username' not in session:
        return redirect('/login.html')
    return render_template('profile.html', role=session.get('role'), full_name=session.get('full_name'))

@app.route('/mark.html')
@app.route('/mark_attendance')
def mark_attendance():
    if 'username' not in session:
        return redirect('/login.html')
    
    day = datetime.now().strftime("%A")
    conn = get_db_connection()
    timetable = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM timetable WHERE day = %s ORDER BY start_time", (day,))
        timetable = cursor.fetchall()
        for slot in timetable:
            if hasattr(slot['start_time'], 'total_seconds'):
                slot['start_time'] = (datetime.min + slot['start_time']).strftime("%H:%M")
            if hasattr(slot['end_time'], 'total_seconds'):
                slot['end_time'] = (datetime.min + slot['end_time']).strftime("%H:%M")
        conn.close()

    return render_template('mark.html', role=session.get('role'), full_name=session.get('full_name'), day=day, timetable=timetable)

@app.route('/capture.html')
@app.route('/capture_page')
def capture_page():
    if 'username' not in session:
        return redirect('/login.html')
    
    # Check capture status and fetch details
    conn = get_db_connection()
    student = None
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM students WHERE roll_no = %s", (session['username'],))
        student = cursor.fetchone()
        conn.close()
        
    return render_template('capture.html', student=student, role=session.get('role'), full_name=session.get('full_name'))

@app.route('/capture_face', methods=['POST'])
def trigger_capture():
    data = request.json
    name = data.get('name') if data else None
    roll_no = data.get('roll_no') if data else None
    
    if not name or not roll_no:
        return jsonify({"status": "error", "message": "Name and Roll No are required"}), 400

    # Step 1: Capture (Uses roll_no for unique folder name)
    success, message = capture_face_logic(roll_no)
    if not success:
        return jsonify({"status": "error", "message": message}), 500
    
    # Update capture status in DB
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE students SET capture_status = 'Completed' WHERE roll_no = %s", (roll_no,))
        conn.commit()
        conn.close()

    # Step 2: Training (Automatic)
    print("[INFO] Starting automatic training...")
    success, message = train_model_logic()
    if not success:
        return jsonify({"status": "error", "message": "Capture done, but Training failed: " + message}), 500
        
    return jsonify({"status": "success", "message": f"Face data for {name} captured and AI Training completed automatically!"})

@app.route('/logout.html')
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login.html')

# --- PROFILE ROUTES ---

@app.route('/get_profile/<username>')
def get_profile(username):
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        # Try finding by roll_no or full_name
        cursor.execute("SELECT * FROM students WHERE roll_no = %s OR full_name = %s", (username, username))
        profile = cursor.fetchone()
        conn.close()
        if profile:
            return jsonify(profile)
    return jsonify({"error": "Profile not found"}), 404

@app.route('/save_profile', methods=['POST'])
def save_profile():
    data = request.json
    name = data.get('name')
    dob = data.get('dob')
    if dob == "": dob = None # MySQL requires None for empty date

    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE students 
                SET aadhaar = %s, course = %s, address = %s, city = %s, 
                    state = %s, pincode = %s, mobile = %s, dob = %s, 
                    gender = %s, father_name = %s, mother_name = %s, nationality = %s
                WHERE full_name = %s OR roll_no = %s
            """, (
                data.get('aadhaar'), data.get('course'), data.get('address'),
                data.get('city'), data.get('state'), data.get('pin'),
                data.get('mobile'), dob, data.get('gender'),
                data.get('father'), data.get('mother'), data.get('nation'),
                name, name
            ))
            conn.commit()
            conn.close()

            # --- SAVE A COPY FOR ADMIN (JSON FILE) ---
            if not os.path.exists('admin_profiles'):
                os.makedirs('admin_profiles')
            
            with open(f'admin_profiles/{name}.json', 'w') as f:
                json.dump(data, f)

            return jsonify({"status": "success", "message": "Profile updated successfully in DB."})
        except mysql.connector.Error as err:
            return jsonify({"status": "error", "message": str(err)}), 500
    return jsonify({"status": "error", "message": "Database connection failed"}), 500

@app.route('/ai_assistant', methods=['POST'])
def ai_assistant():
    if 'username' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    
    user_query = request.json.get('query', '').lower()
    username = session['username']
    role = session.get('role', 'student')
    full_name = session.get('full_name', 'User')

    response = ""
    
    if role == 'teacher' or role == 'admin':
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        
        if "present" in user_query or "attendance" in user_query or "stats" in user_query:
            today = datetime.now().strftime("%Y-%m-%d")
            cursor.execute("SELECT COUNT(*) as count FROM attendance_logs WHERE date = %s", (today,))
            present_today = cursor.fetchone()['count']
            cursor.execute("SELECT COUNT(*) as count FROM students WHERE status = 'Approved'")
            total = cursor.fetchone()['count']
            response = f"Professor {full_name}, here is the current status: {present_today} students are present today out of {total} total approved students. That's an attendance rate of {((present_today/total)*100) if total > 0 else 0:.1f}%."
            
        elif "absent" in user_query or "who is not here" in user_query:
            today = datetime.now().strftime("%Y-%m-%d")
            cursor.execute("SELECT COUNT(*) as count FROM students WHERE status = 'Approved' AND full_name NOT IN (SELECT name FROM attendance_logs WHERE date = %s)", (today,))
            absent_count = cursor.fetchone()['count']
            response = f"There are currently {absent_count} students absent today. You can see the full list in the 'Logs' or 'Manage Students' section."
            
        elif "risk" in user_query or "low attendance" in user_query or "poor" in user_query:
            # Assuming 20 classes total, risk if < 10 (50%)
            cursor.execute("""
                SELECT full_name, COUNT(l.id) as presence 
                FROM students s 
                LEFT JOIN attendance_logs l ON s.full_name = l.name 
                WHERE s.status = 'Approved' 
                GROUP BY s.roll_no 
                HAVING presence < 10
            """)
            at_risk = cursor.fetchall()
            if at_risk:
                names = ", ".join([r['full_name'] for r in at_risk[:5]])
                response = f"I've identified {len(at_risk)} students with critically low attendance. Some of them are: {names}. I recommend sending them a warning from the 'Performance' page."
            else:
                response = "Great news! Currently, no students are at critical attendance risk. Everyone is meeting the minimum requirements."
                
        elif "enroll" in user_query or "pending" in user_query or "approve" in user_query:
            cursor.execute("SELECT COUNT(*) as count FROM students WHERE status = 'Pending'")
            pending = cursor.fetchone()['count']
            if pending > 0:
                response = f"You have {pending} new enrollment requests waiting for approval. Please check the 'Enrollment' section to verify their face data."
            else:
                response = "There are no pending enrollment requests at the moment. All students are verified."
                
        elif "last" in user_query and "marked" in user_query:
            cursor.execute("SELECT name, time, subject FROM attendance_logs ORDER BY date DESC, time DESC LIMIT 1")
            last = cursor.fetchone()
            if last:
                response = f"The last attendance was marked by **{last['name']}** for **{last['subject']}** at **{last['time']}** today."
            else:
                response = "No attendance has been marked today yet."
                
        elif "how" in user_query and ("reset" in user_query or "face" in user_query):
            response = "To reset a student's face data, go to 'Manage Students', find the student, and click the 'Face' button with the camera icon. They will then need to re-enroll from their dashboard."
            
        elif "manual" in user_query:
            response = "You can mark attendance manually by going to 'Manage Students' and clicking the 'Manual' button next to any student. This is useful for special permissions or missing scans."
            
        elif "hi" in user_query or "hello" in user_query or "hey" in user_query:
            response = f"Hello Professor {full_name}! I am your AI Faculty Assistant. I can help you with attendance analytics, identifying at-risk students, or explaining system features. What would you like to know?"
            
        elif "thank" in user_query:
            response = "You're very welcome, Professor! Let me know if you need anything else to manage your class efficiently."
            
        else:
            response = f"I'm here to help, Professor. You can ask me about today's attendance, who is absent, students at risk, or how to use features like manual attendance and face resets."
            
        conn.close()
    else:
        # Student logic
        if "attendance" in user_query or "percent" in user_query:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM attendance_logs WHERE name = %s OR name = %s", (username, full_name))
            count = cursor.fetchone()[0]
            conn.close()
            response = f"Hi {full_name}, your current total attendance is {count} sessions. Keep it up!"
        elif "hi" in user_query or "hello" in user_query:
            response = f"Hello {full_name}! I am your AI Student Assistant. How can I help you today?"
        elif "status" in user_query:
            response = "The system is currently operational. All face recognition modules are running optimally."
        else:
            response = "I can help you track your attendance trends and profile status. Ask me about your attendance count!"

    return jsonify({"response": response})

if __name__ == '__main__':
    init_db()
    if not os.path.exists(dataset_path):
        os.makedirs(dataset_path)
    app.run(debug=True, port=5000)