from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
import datetime
import io
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors


app = Flask(__name__)
# Secret key for signing session cookies. In a real app, this should be kept secret.
app.secret_key = "exam_allocation_secret_key_123"

import os
DB_FILE = os.environ.get("DB_FILE", "database.db")

# Vercel serverless environment compatibility (ephemeral database)
if "VERCEL" in os.environ:
    import shutil
    tmp_db_file = "/tmp/database.db"
    if not os.path.exists(tmp_db_file):
        if os.path.exists("database.db"):
            shutil.copy("database.db", tmp_db_file)
        else:
            from db_init import initialize_database
            os.environ["DB_FILE"] = tmp_db_file
            initialize_database(seed_csv=False)
    os.environ["DB_FILE"] = tmp_db_file
    DB_FILE = tmp_db_file

def get_db_connection():
    """
    Creates and returns a connection to the SQLite database.
    Configures the connection to return rows as dictionary-like objects.
    """
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    # Enforce foreign key constraints
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

# --- Authentication Helpers (Decorators) ---

def login_required(f):
    """
    Decorator to restrict access to routes only for logged-in users.
    If not logged in, redirects to the login page.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to access this page.", "danger")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated_function

def role_required(allowed_roles):
    """
    Decorator to restrict access to routes based on user roles (e.g., admin, coordinator, faculty).
    Usage: @role_required(['admin', 'coordinator'])
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if "user_role" not in session or session["user_role"] not in allowed_roles:
                flash("You do not have permission to view this page.", "danger")
                return redirect(url_for("login"))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# --- Routes ---

@app.route("/")
def index():
    """
    Redirects the root URL to the dashboard if logged in, or the login page otherwise.
    """
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    """
    Handles GET requests (render login page) and POST requests (validate credentials).
    """
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        if not username or not password:
            flash("Please fill in both username and password.", "warning")
            return render_template("login.html")

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM Users WHERE username = ?;", (username,))
        user = cursor.fetchone()
        conn.close()

        # Check if user exists and verify password.
        # For beginner simplicity, we check both plain text (for initial seeded admin) and hashed passwords.
        if user:
            # We seed 'admin' with plain text 'admin123'. In production, all will be hashed.
            is_valid = False
            if user["password"] == password:
                is_valid = True
            elif check_password_hash(user["password"], password):
                is_valid = True

            if is_valid:
                # Store user details in Flask session
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                session["user_role"] = user["role"]
                session["user_name"] = user["name"]
                
                flash(f"Welcome back, {user['name']}!", "success")
                return redirect(url_for("dashboard"))

        flash("Invalid username or password. Please try again.", "danger")

    return render_template("login.html")

@app.route("/logout")
def logout():
    """
    Clears the session and logs the user out.
    """
    session.clear()
    flash("You have been logged out successfully.", "info")
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    """
    Renders the central system Dashboard.
    """
    return render_template("dashboard.html")

@app.route("/dashboard/reset", methods=["POST"])
@login_required
@role_required(["admin", "coordinator"])
def dashboard_reset():
    """
    Clears all dataset records (Allocations, Exams, Rooms, Faculty, Audit_Log) and resets sqlite_sequence.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = OFF;")
        cursor.execute("DELETE FROM Allocations;")
        cursor.execute("DELETE FROM Exams;")
        cursor.execute("DELETE FROM Rooms;")
        cursor.execute("DELETE FROM Faculty;")
        cursor.execute("DELETE FROM Audit_Log;")
        cursor.execute("""
            DELETE FROM sqlite_sequence 
            WHERE name IN ('Allocations', 'Exams', 'Rooms', 'Faculty', 'Audit_Log');
        """)
        cursor.execute("PRAGMA foreign_keys = ON;")
        
        # Log this database reset action explicitly as the first audit log entry
        cursor.execute("""
            INSERT INTO Audit_Log (action, details, user_id)
            VALUES (?, ?, ?);
        """, ("DATABASE_RESET", "Reset and cleared all dataset tables.", session.get("user_id")))
        
        conn.commit()
        flash("System reset complete. All dataset tables have been cleared.", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Error resetting database: {e}", "danger")
    finally:
        conn.close()
    return redirect(url_for("dashboard"))

@app.route("/api/stats")
@login_required
def api_stats():
    """
    Returns counts of Faculty, Rooms, Exams, and Allocations for the dashboard.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) FROM Faculty;")
    faculty_count = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM Rooms;")
    rooms_count = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM Exams;")
    exams_count = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM Allocations;")
    allocations_count = cursor.fetchone()[0]
    
    conn.close()
    
    return {
        "faculty_count": faculty_count,
        "rooms_count": rooms_count,
        "exams_count": exams_count,
        "allocations_count": allocations_count
    }

# --- Faculty CRUD Routes ---

@app.route("/faculty", methods=["GET", "POST"])
@login_required
@role_required(["admin", "coordinator"])
def faculty_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        department = request.form.get("department", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        max_duties = int(request.form.get("max_duties", 5))
        availability = request.form.get("availability", "").strip()

        try:
            cursor.execute(
                "INSERT INTO Faculty (name, department, email, phone, max_duties, availability) VALUES (?, ?, ?, ?, ?, ?);",
                (name, department, email, phone if phone else None, max_duties, availability if availability else None)
            )
            conn.commit()
            flash(f"Faculty record '{name}' added successfully.", "success")
        except sqlite3.IntegrityError:
            flash(f"Error: A faculty member with email '{email}' already exists.", "danger")
        
        conn.close()
        return redirect(url_for("faculty_list"))

    cursor.execute("SELECT * FROM Faculty ORDER BY name ASC;")
    faculty_list = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return render_template("faculty.html", faculty_list=faculty_list)

@app.route("/faculty/edit/<int:faculty_id>", methods=["POST"])
@login_required
@role_required(["admin", "coordinator"])
def faculty_edit(faculty_id):
    name = request.form.get("name", "").strip()
    department = request.form.get("department", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    max_duties = int(request.form.get("max_duties", 5))
    availability = request.form.get("availability", "").strip()

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE Faculty SET name = ?, department = ?, email = ?, phone = ?, max_duties = ?, availability = ? WHERE id = ?;",
            (name, department, email, phone if phone else None, max_duties, availability if availability else None, faculty_id)
        )
        conn.commit()
        flash(f"Faculty record '{name}' updated successfully.", "success")
    except sqlite3.IntegrityError:
        flash(f"Error: A faculty member with email '{email}' already exists.", "danger")
    
    conn.close()
    return redirect(url_for("faculty_list"))

@app.route("/faculty/delete/<int:faculty_id>")
@login_required
@role_required(["admin", "coordinator"])
def faculty_delete(faculty_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Faculty WHERE id = ?;", (faculty_id,))
        conn.commit()
        flash("Faculty record removed successfully.", "success")
    except sqlite3.IntegrityError as e:
        flash(f"Database Constraint Error: Cannot delete faculty member. {e}", "danger")
    conn.close()
    return redirect(url_for("faculty_list"))


# --- Classroom CRUD Routes ---

@app.route("/rooms", methods=["GET", "POST"])
@login_required
@role_required(["admin", "coordinator"])
def rooms_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == "POST":
        room_number = request.form.get("room_number", "").strip()
        capacity = int(request.form.get("capacity", 30))
        building = request.form.get("building", "").strip()
        floor = int(request.form.get("floor", 0))
        is_available = int(request.form.get("is_available", 1))

        try:
            cursor.execute(
                "INSERT INTO Rooms (room_number, capacity, building, floor, is_available) VALUES (?, ?, ?, ?, ?);",
                (room_number, capacity, building, floor, is_available)
            )
            conn.commit()
            flash(f"Classroom '{room_number}' added successfully.", "success")
        except sqlite3.IntegrityError:
            flash(f"Error: Classroom '{room_number}' already exists.", "danger")
        
        conn.close()
        return redirect(url_for("rooms_list"))

    cursor.execute("SELECT * FROM Rooms ORDER BY room_number ASC;")
    rooms_list = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return render_template("rooms.html", rooms_list=rooms_list)

@app.route("/rooms/edit/<int:room_id>", methods=["POST"])
@login_required
@role_required(["admin", "coordinator"])
def rooms_edit(room_id):
    room_number = request.form.get("room_number", "").strip()
    capacity = int(request.form.get("capacity", 30))
    building = request.form.get("building", "").strip()
    floor = int(request.form.get("floor", 0))
    is_available = int(request.form.get("is_available", 1))

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE Rooms SET room_number = ?, capacity = ?, building = ?, floor = ?, is_available = ? WHERE id = ?;",
            (room_number, capacity, building, floor, is_available, room_id)
        )
        conn.commit()
        flash(f"Classroom '{room_number}' updated successfully.", "success")
    except sqlite3.IntegrityError:
        flash(f"Error: Classroom '{room_number}' already exists.", "danger")
    
    conn.close()
    return redirect(url_for("rooms_list"))

@app.route("/rooms/delete/<int:room_id>")
@login_required
@role_required(["admin", "coordinator"])
def rooms_delete(room_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Rooms WHERE id = ?;", (room_id,))
        conn.commit()
        flash("Classroom asset removed successfully.", "success")
    except sqlite3.IntegrityError as e:
        flash(f"Database Constraint Error: Cannot delete classroom. {e}", "danger")
    conn.close()
    return redirect(url_for("rooms_list"))

# --- Exam CRUD Routes ---

@app.route("/exams", methods=["GET", "POST"])
@login_required
@role_required(["admin", "coordinator"])
def exams_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        department = request.form.get("department", "").strip()
        semester = request.form.get("semester", "").strip()
        date = request.form.get("date", "").strip()
        start_time = request.form.get("start_time", "").strip()
        end_time = request.form.get("end_time", "").strip()
        num_students = int(request.form.get("num_students", 0))

        try:
            cursor.execute(
                "INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES (?, ?, ?, ?, ?, ?, ?);",
                (subject, department, semester, date, start_time, end_time, num_students)
            )
            conn.commit()
            flash(f"Exam for '{subject}' scheduled successfully.", "success")
        except sqlite3.Error as e:
            flash(f"Database Error: {e}", "danger")
        
        conn.close()
        return redirect(url_for("exams_list"))

    cursor.execute("SELECT * FROM Exams ORDER BY date ASC, start_time ASC;")
    exams_list = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return render_template("exams.html", exams_list=exams_list)

@app.route("/exams/edit/<int:exam_id>", methods=["POST"])
@login_required
@role_required(["admin", "coordinator"])
def exams_edit(exam_id):
    subject = request.form.get("subject", "").strip()
    department = request.form.get("department", "").strip()
    semester = request.form.get("semester", "").strip()
    date = request.form.get("date", "").strip()
    start_time = request.form.get("start_time", "").strip()
    end_time = request.form.get("end_time", "").strip()
    num_students = int(request.form.get("num_students", 0))

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE Exams SET subject = ?, department = ?, semester = ?, date = ?, start_time = ?, end_time = ?, num_students = ? WHERE id = ?;",
            (subject, department, semester, date, start_time, end_time, num_students, exam_id)
        )
        conn.commit()
        flash(f"Exam '{subject}' updated successfully.", "success")
    except sqlite3.Error as e:
        flash(f"Database Error: {e}", "danger")
    
    conn.close()
    return redirect(url_for("exams_list"))

@app.route("/exams/delete/<int:exam_id>")
@login_required
@role_required(["admin", "coordinator"])
def exams_delete(exam_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Exams WHERE id = ?;", (exam_id,))
        conn.commit()
        flash("Exam schedule entry removed successfully.", "success")
    except sqlite3.Error as e:
        flash(f"Database Error: {e}", "danger")
    conn.close()
    return redirect(url_for("exams_list"))

@app.route("/exams/import", methods=["POST"])
@login_required
@role_required(["admin", "coordinator"])
def exams_import():
    if "excel_file" not in request.files:
        flash("No file part provided.", "warning")
        return redirect(url_for("exams_list"))
    
    file = request.files["excel_file"]
    if file.filename == "":
        flash("No file selected.", "warning")
        return redirect(url_for("exams_list"))

    filename = file.filename.lower()
    if not (filename.endswith(".xlsx") or filename.endswith(".csv")):
        flash("Invalid file format. Please upload a Microsoft Excel workbook (.xlsx) or CSV file (.csv).", "danger")
        return redirect(url_for("exams_list"))

    import csv
    import re
    
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        if filename.endswith(".csv"):
            # Parse CSV
            content = file.read()
            if isinstance(content, bytes):
                content = content.decode("utf-8")
            
            # Using StringIO to read the csv contents
            csv_file = io.StringIO(content)
            reader = csv.reader(csv_file)
            
            try:
                header = next(reader)
            except StopIteration:
                raise ValueError("The uploaded CSV file is empty.")
                
            header_str = "".join(header).lower()
            
            # Determine the CSV type
            if "exam type" in header_str or "time slot" in header_str or "faculty name" in header_str:
                # Format: Full schedule/allocation CSV
                rows = list(reader)
                parsed_rows = []
                
                # Check column count
                for idx, row in enumerate(rows, start=2):
                    if not row:
                        continue
                    if len(row) < 7:
                        raise ValueError(f"Row {idx} does not have the required 7 columns.")
                    
                    parsed_rows.append({
                        "line": idx,
                        "exam_type": row[1].strip(),
                        "date": row[2].strip(),
                        "time_slot": row[3].strip(),
                        "faculty_name": row[4].strip(),
                        "room_number": row[5].strip(),
                        "status": row[6].strip()
                    })

                # Validate conflicts within the file
                faculty_slots = {}
                room_slots = {}
                
                # Helper to parse time slot
                def parse_time_slot(time_slot):
                    try:
                        parts = time_slot.split("-")
                        if len(parts) == 2:
                            start_str = parts[0].strip()
                            end_str = parts[1].strip()
                            
                            def to_24h(t_str):
                                for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M"):
                                    try:
                                        return datetime.datetime.strptime(t_str, fmt).strftime("%H:%M")
                                    except ValueError:
                                        continue
                                return t_str
                            
                            return to_24h(start_str), to_24h(end_str)
                    except Exception:
                        pass
                    return "09:00", "11:00"

                for row in parsed_rows:
                    date_val = row["date"]
                    slot_val = row["time_slot"]
                    fac_val = row["faculty_name"]
                    room_val = row["room_number"]
                    line_idx = row["line"]

                    # Populate slot tracking without blocking on conflicts
                    if fac_val:
                        key = (fac_val, date_val, slot_val)
                        faculty_slots[key] = {"line": line_idx, "room": room_val}

                    if room_val:
                        key = (room_val, date_val, slot_val)
                        room_slots[key] = {"line": line_idx}

                # If no conflicts, clear scheduling tables first
                cursor.execute("DELETE FROM Allocations;")
                cursor.execute("DELETE FROM Exams;")
                cursor.execute("DELETE FROM Rooms;")
                cursor.execute("DELETE FROM Faculty;")
                cursor.execute("DELETE FROM sqlite_sequence WHERE name IN ('Allocations', 'Exams', 'Rooms', 'Faculty');")

                imported_count = 0
                for row in parsed_rows:
                    exam_type = row["exam_type"]
                    date_str = row["date"]
                    time_slot = row["time_slot"]
                    faculty_name = row["faculty_name"]
                    room_number = row["room_number"]

                    if not faculty_name or not room_number:
                        continue

                    # Room
                    cursor.execute("SELECT id FROM Rooms WHERE room_number = ?;", (room_number,))
                    room_row = cursor.fetchone()
                    if room_row:
                        room_id = room_row["id"]
                    else:
                        floor = 1
                        match = re.search(r'\d', room_number)
                        if match:
                            floor = int(match.group(0))
                        cursor.execute("""
                            INSERT INTO Rooms (room_number, capacity, building, floor, is_available)
                            VALUES (?, 30, 'Main Block', ?, 1);
                        """, (room_number, floor))
                        room_id = cursor.lastrowid

                    # Faculty
                    cursor.execute("SELECT id FROM Faculty WHERE name = ?;", (faculty_name,))
                    fac_row = cursor.fetchone()
                    if fac_row:
                        faculty_id = fac_row["id"]
                    else:
                        email_prefix = re.sub(r'[^a-zA-Z0-9]', '', faculty_name.lower())
                        email = f"{email_prefix}@univ.edu"
                        # Check unique email constraint
                        idx_email = 1
                        while True:
                            cursor.execute("SELECT id FROM Faculty WHERE email = ?;", (email,))
                            if cursor.fetchone():
                                email = f"{email_prefix}{idx_email}@univ.edu"
                                idx_email += 1
                            else:
                                break
                        cursor.execute("""
                            INSERT INTO Faculty (name, department, email, max_duties, availability, assigned_duties)
                            VALUES (?, 'General', ?, 10, NULL, 0);
                        """, (faculty_name, email))
                        faculty_id = cursor.lastrowid

                    # Exam
                    start_time, end_time = parse_time_slot(time_slot)
                    cursor.execute("""
                        INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students)
                        VALUES (?, 'CSE', '3', ?, ?, ?, 30);
                    """, (exam_type, date_str, start_time, end_time))
                    exam_id = cursor.lastrowid

                    # Allocation
                    cursor.execute("""
                        SELECT id FROM Allocations WHERE exam_id = ? AND room_id = ?;
                    """, (exam_id, room_id))
                    if not cursor.fetchone():
                        cursor.execute("""
                            INSERT INTO Allocations (exam_id, room_id, faculty_id)
                            VALUES (?, ?, ?);
                        """, (exam_id, room_id, faculty_id))
                        imported_count += 1

                conn.commit()
                flash(f"Successfully imported {imported_count} allocations from CSV schedule.", "success")
                
            elif "subject" in header_str or "department" in header_str or "semester" in header_str:
                # Format: Standard Exams CSV
                rows = list(reader)
                imported_count = 0
                for idx, row in enumerate(rows, start=2):
                    if not row:
                        continue
                    if len(row) < 7:
                        raise ValueError(f"Row {idx} does not have the required 7 columns.")
                    
                    subject, dept, sem, date_val, start_t, end_t, num_students = row[:7]
                    
                    if not subject or not dept or not sem or not date_val or not start_t or not end_t or num_students is None:
                        raise ValueError(f"Row {idx} contains empty cells in required fields.")

                    # Insert Exam
                    cursor.execute(
                        "INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES (?, ?, ?, ?, ?, ?, ?);",
                        (str(subject).strip(), str(dept).strip(), str(sem).strip(), str(date_val).strip(), str(start_t).strip(), str(end_t).strip(), int(num_students))
                    )
                    imported_count += 1
                
                conn.commit()
                flash(f"Successfully imported {imported_count} exam schedules from CSV sheet.", "success")
            else:
                raise ValueError("Unrecognized CSV header format. Please use the expected template format.")
        
        else:
            # Parse XLSX (Excel)
            wb = openpyxl.load_workbook(file, read_only=True)
            sheet = wb.active
            
            # Read first row as header to determine file format
            header_row = next(sheet.iter_rows(max_row=1, values_only=True), None)
            if not header_row:
                raise ValueError("The uploaded Excel file is empty.")
            
            header_str = "".join(str(cell) for cell in header_row if cell is not None).lower()
            
            # Helper to parse time slot
            def parse_time_slot(time_slot):
                try:
                    parts = time_slot.split("-")
                    if len(parts) == 2:
                        start_str = parts[0].strip()
                        end_str = parts[1].strip()
                        
                        def to_24h(t_str):
                            for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M"):
                                try:
                                    return datetime.datetime.strptime(t_str, fmt).strftime("%H:%M")
                                except ValueError:
                                    continue
                            return t_str
                        
                        return to_24h(start_str), to_24h(end_str)
                except Exception:
                    pass
                return "09:00", "11:00"

            if "exam type" in header_str or "time slot" in header_str or "faculty name" in header_str:
                # Format: Full schedule/allocation XLSX
                parsed_rows = []
                for row_idx, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
                    if not any(row):
                        continue
                    if len(row) < 7:
                        raise ValueError(f"Row {row_idx} does not have the required 7 columns.")
                    
                    parsed_rows.append({
                        "line": row_idx,
                        "exam_type": str(row[1]).strip() if row[1] is not None else "",
                        "date": str(row[2]).strip() if row[2] is not None else "",
                        "time_slot": str(row[3]).strip() if row[3] is not None else "",
                        "faculty_name": str(row[4]).strip() if row[4] is not None else "",
                        "room_number": str(row[5]).strip() if row[5] is not None else "",
                        "status": str(row[6]).strip() if row[6] is not None else ""
                    })

                # Clear existing data
                cursor.execute("DELETE FROM Allocations;")
                cursor.execute("DELETE FROM Exams;")
                cursor.execute("DELETE FROM Rooms;")
                cursor.execute("DELETE FROM Faculty;")
                cursor.execute("DELETE FROM sqlite_sequence WHERE name IN ('Allocations', 'Exams', 'Rooms', 'Faculty');")

                imported_count = 0
                for row in parsed_rows:
                    exam_type = row["exam_type"]
                    date_str = row["date"]
                    time_slot = row["time_slot"]
                    faculty_name = row["faculty_name"]
                    room_number = row["room_number"]

                    if not faculty_name or not room_number:
                        continue

                    # Room
                    cursor.execute("SELECT id FROM Rooms WHERE room_number = ?;", (room_number,))
                    room_row = cursor.fetchone()
                    if room_row:
                        room_id = room_row["id"]
                    else:
                        floor = 1
                        match = re.search(r'\d', room_number)
                        if match:
                            floor = int(match.group(0))
                        cursor.execute("""
                            INSERT INTO Rooms (room_number, capacity, building, floor, is_available)
                            VALUES (?, 30, 'Main Block', ?, 1);
                        """, (room_number, floor))
                        room_id = cursor.lastrowid

                    # Faculty
                    cursor.execute("SELECT id FROM Faculty WHERE name = ?;", (faculty_name,))
                    fac_row = cursor.fetchone()
                    if fac_row:
                        faculty_id = fac_row["id"]
                    else:
                        email_prefix = re.sub(r'[^a-zA-Z0-9]', '', faculty_name.lower())
                        email = f"{email_prefix}@univ.edu"
                        idx_email = 1
                        while True:
                            cursor.execute("SELECT id FROM Faculty WHERE email = ?;", (email,))
                            if cursor.fetchone():
                                email = f"{email_prefix}{idx_email}@univ.edu"
                                idx_email += 1
                            else:
                                break
                        cursor.execute("""
                            INSERT INTO Faculty (name, department, email, max_duties, availability, assigned_duties)
                            VALUES (?, 'General', ?, 10, NULL, 0);
                        """, (faculty_name, email))
                        faculty_id = cursor.lastrowid

                    # Exam
                    start_time, end_time = parse_time_slot(time_slot)
                    cursor.execute("""
                        INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students)
                        VALUES (?, 'CSE', '3', ?, ?, ?, 30);
                    """, (exam_type, date_str, start_time, end_time))
                    exam_id = cursor.lastrowid

                    # Allocation
                    cursor.execute("""
                        SELECT id FROM Allocations WHERE exam_id = ? AND room_id = ?;
                    """, (exam_id, room_id))
                    if not cursor.fetchone():
                        cursor.execute("""
                            INSERT INTO Allocations (exam_id, room_id, faculty_id)
                            VALUES (?, ?, ?);
                        """, (exam_id, room_id, faculty_id))
                        imported_count += 1

                conn.commit()
                flash(f"Successfully imported {imported_count} allocations from Excel schedule.", "success")

            elif "subject" in header_str or "department" in header_str or "semester" in header_str:
                # Format: Standard Exams XLSX
                imported_count = 0
                for row_idx, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
                    if not any(row):
                        continue
                    if len(row) < 7:
                        raise ValueError(f"Row {row_idx} does not have the required 7 columns.")
                    
                    subject, dept, sem, date_val, start_t, end_t, num_students = row[:7]

                    if not subject or not dept or not sem or not date_val or not start_t or not end_t or num_students is None:
                        raise ValueError(f"Row {row_idx} contains empty cells in required fields.")

                    # Normalize Date
                    if isinstance(date_val, (datetime.date, datetime.datetime)):
                        date_str = date_val.strftime("%Y-%m-%d")
                    else:
                        date_str = str(date_val).strip()

                    # Normalize Start Time
                    if isinstance(start_t, datetime.time):
                        start_str = start_t.strftime("%H:%M")
                    elif isinstance(start_t, datetime.datetime):
                        start_str = start_t.time().strftime("%H:%M")
                    else:
                        start_str = str(start_t).strip()

                    # Normalize End Time
                    if isinstance(end_t, datetime.time):
                        end_str = end_t.strftime("%H:%M")
                    elif isinstance(end_t, datetime.datetime):
                        end_str = end_t.time().strftime("%H:%M")
                    else:
                        end_str = str(end_t).strip()

                    cursor.execute(
                        "INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES (?, ?, ?, ?, ?, ?, ?);",
                        (str(subject).strip(), str(dept).strip(), str(sem).strip(), date_str, start_str, end_str, int(num_students))
                    )
                    imported_count += 1

                conn.commit()
                flash(f"Successfully imported {imported_count} exam schedules from Excel sheet.", "success")
            else:
                raise ValueError("Unrecognized Excel header format. Please use the expected template format.")
            
    except Exception as e:
        conn.rollback()
        flash(f"Import Error: {e}", "danger")
    finally:
        conn.close()

    return redirect(url_for("exams_list"))

# --- Allocations Routing (AI Solver Interface) ---

@app.route("/allocations", methods=["GET"])
@login_required
@role_required(["admin", "coordinator"])
def allocations_list():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Query current allocations joined with other details
    cursor.execute("""
        SELECT a.id, a.exam_id, a.room_id, a.faculty_id,
               e.subject, e.department AS exam_dept, e.date, e.start_time, e.end_time, e.num_students,
               r.room_number, r.capacity, r.is_available AS room_available,
               f.name AS faculty_name, f.department AS faculty_dept, f.availability AS faculty_avail
        FROM Allocations a
        JOIN Exams e ON a.exam_id = e.id
        JOIN Rooms r ON a.room_id = r.id
        LEFT JOIN Faculty f ON a.faculty_id = f.id
        ORDER BY e.date ASC, e.start_time ASC;
    """)
    allocations_list = [dict(row) for row in cursor.fetchall()]

    # Calculate conflicts dynamically
    for a in allocations_list:
        a["conflicts"] = []

    # 1. Individual constraints
    for a in allocations_list:
        if a["num_students"] is not None and a["capacity"] is not None and a["num_students"] > a["capacity"]:
            a["conflicts"].append(f"Room capacity ({a['capacity']}) exceeded by student count ({a['num_students']})")
        if a["room_available"] == 0:
            a["conflicts"].append("Selected classroom is not available")
        if a["faculty_id"]:
            if a["faculty_dept"] == a["exam_dept"]:
                a["conflicts"].append(f"Department bias (Faculty from {a['faculty_dept']} department)")
            if a["faculty_avail"]:
                avail_dates = [d.strip() for d in a["faculty_avail"].split(",")]
                if a["date"] not in avail_dates:
                    a["conflicts"].append(f"Faculty not available on {a['date']}")

    # 2. Timing/overlap conflicts
    for i in range(len(allocations_list)):
        a1 = allocations_list[i]
        for j in range(i + 1, len(allocations_list)):
            a2 = allocations_list[j]
            # Check if same date and overlapping times
            if a1["date"] == a2["date"] and a1["start_time"] < a2["end_time"] and a1["end_time"] > a2["start_time"]:
                # Room double booking
                if a1["room_id"] == a2["room_id"]:
                    msg1 = f"Room double booking with '{a2['subject']}'"
                    if msg1 not in a1["conflicts"]:
                        a1["conflicts"].append(msg1)
                    msg2 = f"Room double booking with '{a1['subject']}'"
                    if msg2 not in a2["conflicts"]:
                        a2["conflicts"].append(msg2)
                # Faculty double booking
                if a1["faculty_id"] and a2["faculty_id"] and a1["faculty_id"] == a2["faculty_id"]:
                    msg1 = f"Invigilator double booking with '{a2['subject']}'"
                    if msg1 not in a1["conflicts"]:
                        a1["conflicts"].append(msg1)
                    msg2 = f"Invigilator double booking with '{a1['subject']}'"
                    if msg2 not in a2["conflicts"]:
                        a2["conflicts"].append(msg2)

    # Fetch rooms and faculty list for pre-populating override modal dropdowns
    cursor.execute("SELECT * FROM Rooms WHERE is_available = 1 ORDER BY room_number ASC;")
    rooms_list = [dict(row) for row in cursor.fetchall()]

    cursor.execute("SELECT * FROM Faculty ORDER BY name ASC;")
    faculty_list = [dict(row) for row in cursor.fetchall()]

    conn.close()

    # Get failed exams from session if any
    failed_exams = session.pop("failed_exams", None)

    return render_template("allocations.html", 
                           allocations_list=allocations_list, 
                           rooms_list=rooms_list, 
                           faculty_list=faculty_list, 
                           failed_exams=failed_exams)

@app.route("/allocations/solve", methods=["POST"])
@login_required
@role_required(["admin", "coordinator"])
def allocations_solve():
    from db_init import migrate_exams_to_one_to_one
    migrate_exams_to_one_to_one()

    from allocation_solver import CSPSolver
    
    solver = CSPSolver()
    try:
        success_count, failed_exams = solver.solve()
        if success_count > 0:
            flash(f"AI CSP Solver complete. Successfully scheduled {success_count} exam duties.", "success")
        else:
            flash("AI CSP Solver executed: No new exams were allocated.", "warning")
            
        if failed_exams:
            flash(f"Warning: {len(failed_exams)} exams could not be allocated due to scheduling conflicts.", "danger")
            session["failed_exams"] = failed_exams
            
    except Exception as e:
        flash(f"Solver Failure: {e}", "danger")
        
    return redirect(url_for("allocations_list"))

@app.route("/allocations/override", methods=["POST"])
@login_required
@role_required(["admin", "coordinator"])
def allocations_override():
    from dsa_structs import ManualChangesQueue
    
    alloc_id = int(request.form.get("allocation_id", 0))
    room_id = int(request.form.get("room_id", 0))
    fac_id_raw = request.form.get("faculty_id", "").strip()
    faculty_id = int(fac_id_raw) if fac_id_raw else None
    override_reason = request.form.get("override_reason", "").strip()

    if not alloc_id or not room_id or not override_reason:
        flash("Invalid parameters submitted for manual override.", "danger")
        return redirect(url_for("allocations_list"))

    # Instantiate DSA Queue to process overrides in FIFO sequence
    queue = ManualChangesQueue()
    queue.enqueue({
        "alloc_id": alloc_id,
        "room_id": room_id,
        "faculty_id": faculty_id,
        "override_reason": override_reason,
        "coordinator_id": session.get("user_id")
    })

    # Dequeue and process change
    payload = queue.dequeue()

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Check conflict constraints manually
        # 1. Fetch current allocation's exam details
        cursor.execute("""
            SELECT e.date, e.start_time, e.end_time, e.id AS exam_id 
            FROM Allocations a 
            JOIN Exams e ON a.exam_id = e.id 
            WHERE a.id = ?;
        """, (payload["alloc_id"],))
        exam_row = cursor.fetchone()
        
        if not exam_row:
            raise ValueError("Target allocation record not found.")

        exam_date = exam_row["date"]
        start_t = exam_row["start_time"]
        end_t = exam_row["end_time"]
        
        has_warnings = False
        warning_msg = []

        # 2. Check room double-booking in overlapping slots
        cursor.execute("""
            SELECT e.subject FROM Allocations a
            JOIN Exams e ON a.exam_id = e.id
            WHERE a.room_id = ? AND a.id != ? AND e.date = ? 
              AND e.start_time < ? AND e.end_time > ?;
        """, (payload["room_id"], payload["alloc_id"], exam_date, end_t, start_t))
        overlapping_room = cursor.fetchone()
        if overlapping_room:
            has_warnings = True
            warning_msg.append(f"Selected classroom is already allocated to exam '{overlapping_room['subject']}' in this time slot")

        # 3. Check faculty double-booking in overlapping slots
        if payload["faculty_id"]:
            cursor.execute("""
                SELECT e.subject FROM Allocations a
                JOIN Exams e ON a.exam_id = e.id
                WHERE a.faculty_id = ? AND a.id != ? AND e.date = ?
                  AND e.start_time < ? AND e.end_time > ?;
            """, (payload["faculty_id"], payload["alloc_id"], exam_date, end_t, start_t))
            overlapping_faculty = cursor.fetchone()
            if overlapping_faculty:
                has_warnings = True
                warning_msg.append(f"Selected instructor is already assigned to exam '{overlapping_faculty['subject']}' in this time slot")

        # Apply change anyway
        # Triggers check workloads and assigned counters automatically.
        cursor.execute(
            "UPDATE Allocations SET room_id = ?, faculty_id = ? WHERE id = ?;",
            (payload["room_id"], payload["faculty_id"], payload["alloc_id"])
        )

        # Log change to Audit_Log table explicitly
        log_details = f"Modified Allocation ID {payload['alloc_id']}. Room ID: {payload['room_id']}, Faculty ID: {payload['faculty_id']}. Reason: {payload['override_reason']}"
        if has_warnings:
            log_details += f" | Conflicts Overridden: {'; '.join(warning_msg)}"
        else:
            log_details += " | Conflicts Overridden: None"

        cursor.execute("""
            INSERT INTO Audit_Log (action, details, user_id)
            VALUES (?, ?, ?);
        """, (
            "MANUAL_OVERRIDE",
            log_details,
            payload["coordinator_id"]
        ))
        
        conn.commit()
        if has_warnings:
            flash(f"Manual override saved with warning: {'. '.join(warning_msg)}.", "warning")
        else:
            flash("Manual override successfully validated and saved to duty roster.", "success")
    except sqlite3.IntegrityError as ie:
        # Catch maximum duties trigger violations
        flash(f"Constraint Violation: {ie}", "danger")
    except Exception as e:
        flash(f"Override Cancelled: {e}", "danger")
    finally:
        conn.close()

    return redirect(url_for("allocations_list"))

@app.route("/allocations/clear", methods=["POST"])
@login_required
@role_required(["admin", "coordinator"])
def allocations_clear():
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Allocations;")
        cursor.execute("UPDATE Faculty SET assigned_duties = 0;")
        conn.commit()
        flash("All allocations cleared successfully and workload counts reset.", "success")
    except sqlite3.Error as e:
        flash(f"Error resetting tables: {e}", "danger")
    conn.close()
    return redirect(url_for("allocations_list"))

@app.route("/reports/export/pdf")
@login_required
@role_required(["admin", "coordinator"])
def export_pdf():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 1. Fetch Allocations
        cursor.execute("""
            SELECT e.subject, e.department AS exam_dept, e.date, e.start_time, e.end_time,
                   r.room_number, r.capacity,
                   f.name AS faculty_name, f.department AS faculty_dept
            FROM Allocations a
            JOIN Exams e ON a.exam_id = e.id
            JOIN Rooms r ON a.room_id = r.id
            LEFT JOIN Faculty f ON a.faculty_id = f.id
            ORDER BY e.date ASC, e.start_time ASC;
        """)
        allocations = [dict(row) for row in cursor.fetchall()]
        
        # 2. Fetch Faculty
        cursor.execute("""
            SELECT name, department, email, max_duties, assigned_duties
            FROM Faculty
            ORDER BY name ASC;
        """)
        faculty = [dict(row) for row in cursor.fetchall()]
        
        # 3. Fetch Rooms with occupancy metrics
        cursor.execute("""
            SELECT r.room_number, r.building, r.capacity,
                   COUNT(a.id) AS num_exams,
                   SUM(e.num_students) AS total_students
            FROM Rooms r
            LEFT JOIN Allocations a ON r.id = a.room_id
            LEFT JOIN Exams e ON a.exam_id = e.id
            GROUP BY r.id
            ORDER BY r.room_number ASC;
        """)
        rooms = [dict(row) for row in cursor.fetchall()]

        # 4. Fetch Manual Overrides & resolved conflicts
        cursor.execute("""
            SELECT al.timestamp, al.action, al.details, u.name AS user_name
            FROM Audit_Log al
            LEFT JOIN Users u ON al.user_id = u.id
            WHERE al.action IN ('MANUAL_OVERRIDE', 'CONFLICT_RESOLVED', 'SOLVER_FIX')
            ORDER BY al.timestamp DESC;
        """)
        overrides = [dict(row) for row in cursor.fetchall()]
        
        conn.close()
    except Exception as e:
        flash(f"Database Query Error: {e}", "danger")
        return redirect(url_for("allocations_list"))
        
    # Generate PDF
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, 
        pagesize=letter,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    story = []
    
    styles = getSampleStyleSheet()
    
    # Custom styles matching "Index" Blueprint aesthetic
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=18,
        leading=22,
        textColor=colors.HexColor('#1c1c1c'),
        alignment=1
    )
    subtitle_style = ParagraphStyle(
        'DocSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#808080'),
        alignment=1
    )
    section_heading = ParagraphStyle(
        'SectionHeading',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=11,
        leading=15,
        textColor=colors.HexColor('#1c1c1c'),
        spaceBefore=16,
        spaceAfter=6
    )
    th_style = ParagraphStyle(
        'TableHeader',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        leading=10,
        textColor=colors.white
    )
    td_style = ParagraphStyle(
        'TableCell',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8,
        leading=10,
        textColor=colors.HexColor('#1c1c1c')
    )
    td_bold_style = ParagraphStyle(
        'TableCellBold',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        leading=10,
        textColor=colors.HexColor('#1c1c1c')
    )
    
    # Header with Sahyadri logo
    logo_path = os.path.join(app.root_path, "static", "images", "logo.png")
    if os.path.exists(logo_path):
        logo_img = Image(logo_path, width=75, height=61)
        header_table = Table([[logo_img, [
            Paragraph("EXAMINATION ALLOCATION SYSTEM REPORT", ParagraphStyle('TitleL', parent=title_style, alignment=0)),
            Paragraph(f"Generated on: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Scope: System Coordinator | SAHYADRI SCHEDULER", ParagraphStyle('SubL', parent=subtitle_style, alignment=0))
        ]]], colWidths=[85, 455])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('ALIGN', (0,0), (0,0), 'CENTER'),
            ('LEFTPADDING', (0,0), (-1,-1), 0),
            ('RIGHTPADDING', (0,0), (-1,-1), 0),
            ('TOPPADDING', (0,0), (-1,-1), 0),
            ('BOTTOMPADDING', (0,0), (-1,-1), 10),
        ]))
        story.append(header_table)
    else:
        story.append(Paragraph("EXAMINATION ALLOCATION SYSTEM REPORT", title_style))
        story.append(Paragraph(f"Generated on: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Scope: System Coordinator", subtitle_style))
    story.append(Spacer(1, 10))
    
    # Table styling helpers
    t_style = TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1c1c1c')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#ababab')),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ])
    
    # SECTION 1: Invigilation Duty Chart
    story.append(Paragraph("1. INVIGILATION DUTY CHART", section_heading))
    if not allocations:
        story.append(Paragraph("No duty allocations scheduled.", td_style))
    else:
        data = [[
            Paragraph("Subject", th_style),
            Paragraph("Dept", th_style),
            Paragraph("Date", th_style),
            Paragraph("Time Slot", th_style),
            Paragraph("Classroom", th_style),
            Paragraph("Invigilator", th_style)
        ]]
        for a in allocations:
            fac = f"{a['faculty_name']} ({a['faculty_dept']})" if a['faculty_name'] else "UNASSIGNED"
            data.append([
                Paragraph(a['subject'], td_bold_style),
                Paragraph(a['exam_dept'], td_style),
                Paragraph(a['date'], td_style),
                Paragraph(f"{a['start_time']} - {a['end_time']}", td_style),
                Paragraph(f"{a['room_number']} (Cap: {a['capacity']})", td_style),
                Paragraph(fac, td_bold_style if a['faculty_name'] else td_style)
            ])
        t = Table(data, colWidths=[120, 50, 70, 75, 100, 125])
        t.setStyle(t_style)
        story.append(t)
        
    story.append(Spacer(1, 10))
    
    # SECTION 2: Faculty Workload Distribution Summary
    story.append(Paragraph("2. FACULTY WORKLOAD DISTRIBUTION SUMMARY", section_heading))
    if not faculty:
        story.append(Paragraph("No faculty members registered.", td_style))
    else:
        data = [[
            Paragraph("Faculty Name", th_style),
            Paragraph("Department", th_style),
            Paragraph("Email", th_style),
            Paragraph("Max Duties", th_style),
            Paragraph("Assigned Duties", th_style),
            Paragraph("Load Status", th_style)
        ]]
        for f in faculty:
            ratio = (f['assigned_duties'] / f['max_duties']) if f['max_duties'] > 0 else 0
            load_pct = f"{ratio * 100:.1f}%"
            data.append([
                Paragraph(f['name'], td_bold_style),
                Paragraph(f['department'], td_style),
                Paragraph(f['email'], td_style),
                Paragraph(str(f['max_duties']), td_style),
                Paragraph(str(f['assigned_duties']), td_style),
                Paragraph(load_pct, td_bold_style if ratio >= 1 else td_style)
            ])
        t = Table(data, colWidths=[120, 80, 160, 60, 60, 60])
        t.setStyle(t_style)
        story.append(t)
        
    story.append(Spacer(1, 10))
    
    # SECTION 3: Classroom Utilization Report
    story.append(Paragraph("3. CLASSROOM OCCUPANCY & UTILIZATION ANALYSIS", section_heading))
    if not rooms:
        story.append(Paragraph("No classroom assets registered.", td_style))
    else:
        data = [[
            Paragraph("Room Number", th_style),
            Paragraph("Building", th_style),
            Paragraph("Capacity", th_style),
            Paragraph("Exams Count", th_style),
            Paragraph("Total Students", th_style),
            Paragraph("Avg Utilization", th_style)
        ]]
        for r in rooms:
            num_exams = r['num_exams'] or 0
            total_students = r['total_students'] or 0
            capacity = r['capacity'] or 1
            max_possible = capacity * num_exams
            util_pct = f"{(total_students / max_possible) * 100:.1f}%" if max_possible > 0 else "0.0%"
            
            data.append([
                Paragraph(r['room_number'], td_bold_style),
                Paragraph(r['building'] or "N/A", td_style),
                Paragraph(f"{capacity} seats", td_style),
                Paragraph(str(num_exams), td_style),
                Paragraph(str(total_students), td_style),
                Paragraph(util_pct, td_bold_style if (max_possible > 0 and (total_students / max_possible) > 0.8) else td_style)
            ])
        t = Table(data, colWidths=[100, 120, 80, 80, 80, 80])
        t.setStyle(t_style)
        story.append(t)
    story.append(Spacer(1, 10))
    
    # SECTION 4: Manual Overrides & Resolved Conflicts Summary
    story.append(Paragraph("4. MANUAL OVERRIDES & RESOLVED CONFLICTS SUMMARY", section_heading))
    if not overrides:
        story.append(Paragraph("No manual overrides or automated scheduling fixes have been logged in the system.", td_style))
    else:
        overrides_data = [[
            Paragraph("Timestamp", th_style),
            Paragraph("Action / Source", th_style),
            Paragraph("Override/Resolution Details", th_style)
        ]]
        for o in overrides:
            action_type = o['action']
            if action_type == 'MANUAL_OVERRIDE':
                source = f"Manual Override ({o['user_name'] or 'Coordinator'})"
            elif action_type == 'CONFLICT_RESOLVED':
                source = "Conflict Auto-Resolved"
            elif action_type == 'SOLVER_FIX':
                source = "AI Solver Allocation"
            else:
                source = action_type
                
            overrides_data.append([
                Paragraph(o['timestamp'], td_style),
                Paragraph(source, td_bold_style),
                Paragraph(o['details'], td_style)
            ])
        t_overrides = Table(overrides_data, colWidths=[90, 110, 340])
        t_overrides.setStyle(t_style)
        story.append(t_overrides)
        
    doc.build(story)
    buffer.seek(0)
    
    # Log report generation to Audit_Log table
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO Audit_Log (action, details, user_id)
            VALUES (?, ?, ?);
        """, ("REPORT_EXPORT", "Exported PDF summary report.", session.get("user_id")))
        conn.commit()
        conn.close()
    except Exception:
        pass
        
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"Exam_Allocations_Report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf",
        mimetype="application/pdf"
    )

@app.route("/reports/export/excel")
@login_required
@role_required(["admin", "coordinator"])
def export_excel():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Fetch allocations, faculty, and room stats
        cursor.execute("""
            SELECT e.subject, e.department AS exam_dept, e.date, e.start_time, e.end_time,
                   r.room_number, r.capacity,
                   f.name AS faculty_name, f.department AS faculty_dept
            FROM Allocations a
            JOIN Exams e ON a.exam_id = e.id
            JOIN Rooms r ON a.room_id = r.id
            LEFT JOIN Faculty f ON a.faculty_id = f.id
            ORDER BY e.date ASC, e.start_time ASC;
        """)
        allocations = [dict(row) for row in cursor.fetchall()]
        
        cursor.execute("SELECT name, department, email, max_duties, assigned_duties FROM Faculty ORDER BY name ASC;")
        faculty = [dict(row) for row in cursor.fetchall()]
        
        # 3. Fetch Rooms
        cursor.execute("""
            SELECT r.room_number, r.building, r.capacity,
                   COUNT(a.id) AS num_exams,
                   SUM(e.num_students) AS total_students
            FROM Rooms r
            LEFT JOIN Allocations a ON r.id = a.room_id
            LEFT JOIN Exams e ON a.exam_id = e.id
            GROUP BY r.id
            ORDER BY r.room_number ASC;
        """)
        rooms = [dict(row) for row in cursor.fetchall()]

        # 4. Fetch Manual Overrides & resolved conflicts
        cursor.execute("""
            SELECT al.timestamp, al.action, al.details, u.name AS user_name
            FROM Audit_Log al
            LEFT JOIN Users u ON al.user_id = u.id
            WHERE al.action IN ('MANUAL_OVERRIDE', 'CONFLICT_RESOLVED', 'SOLVER_FIX')
            ORDER BY al.timestamp DESC;
        """)
        overrides = [dict(row) for row in cursor.fetchall()]
        
        conn.close()
    except Exception as e:
        flash(f"Database Query Error: {e}", "danger")
        return redirect(url_for("allocations_list"))

    wb = openpyxl.Workbook()
    # Remove default sheet
    default_sheet = wb.active
    wb.remove(default_sheet)
    
    # Styles
    font_header = Font(name='Segoe UI', size=11, bold=True, color='FFFFFF')
    font_data = Font(name='Segoe UI', size=10)
    fill_header = PatternFill(start_color='1C1C1C', end_color='1C1C1C', fill_type='solid')
    align_center = Alignment(horizontal='center', vertical='center')
    border_thin = Border(
        left=Side(style='thin', color='ABABAB'),
        right=Side(style='thin', color='ABABAB'),
        top=Side(style='thin', color='ABABAB'),
        bottom=Side(style='thin', color='ABABAB')
    )
    
    def apply_formatting(ws, max_cols):
        # Format Headers
        for col in range(1, max_cols + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = font_header
            cell.fill = fill_header
            cell.alignment = align_center
            cell.border = border_thin
        # Auto-adjust column widths
        for col in ws.columns:
            max_len = 0
            for cell in col:
                cell.font = font_data
                cell.border = border_thin
                val = str(cell.value or '')
                if len(val) > max_len:
                    max_len = len(val)
            col_letter = openpyxl.utils.get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

    # 1. Tab: Duty Allocations
    ws_alloc = wb.create_sheet(title="Duty Allocations")
    ws_alloc.append(["Subject", "Exam Dept", "Exam Date", "Time Slot", "Classroom", "Room Capacity", "Invigilator Name", "Faculty Dept"])
    for a in allocations:
        ws_alloc.append([
            a['subject'],
            a['exam_dept'],
            a['date'],
            f"{a['start_time']} - {a['end_time']}",
            a['room_number'],
            a['capacity'],
            a['faculty_name'] or 'UNASSIGNED',
            a['faculty_dept'] or 'N/A'
        ])
    apply_formatting(ws_alloc, 8)
    
    # 2. Tab: Faculty Workload
    ws_fac = wb.create_sheet(title="Faculty Workload")
    ws_fac.append(["Faculty Name", "Department", "Email", "Max Duties", "Assigned Duties", "Workload Utilization"])
    for f in faculty:
        ratio = (f['assigned_duties'] / f['max_duties']) if f['max_duties'] > 0 else 0
        load_pct = f"{ratio * 100:.1f}%"
        ws_fac.append([
            f['name'],
            f['department'],
            f['email'],
            f['max_duties'],
            f['assigned_duties'],
            load_pct
        ])
    apply_formatting(ws_fac, 6)
    
    # 3. Tab: Room Utilization
    ws_rooms = wb.create_sheet(title="Room Utilization")
    ws_rooms.append(["Room Number", "Building", "Capacity", "Exams Scheduled", "Total Pupils", "Avg Occupancy Rate"])
    for r in rooms:
        num_exams = r['num_exams'] or 0
        total_students = r['total_students'] or 0
        capacity = r['capacity'] or 1
        max_possible = capacity * num_exams
        util_pct = f"{(total_students / max_possible) * 100:.1f}%" if max_possible > 0 else "0.0%"
        ws_rooms.append([
            r['room_number'],
            r['building'] or 'N/A',
            capacity,
            num_exams,
            total_students,
            util_pct
        ])
    apply_formatting(ws_rooms, 6)

    # 4. Tab: Manual Overrides & Conflicts
    ws_overrides = wb.create_sheet(title="Manual Overrides & Conflicts")
    ws_overrides.append(["Timestamp", "Action / Source", "Override/Resolution Details"])
    for o in overrides:
        action_type = o['action']
        if action_type == 'MANUAL_OVERRIDE':
            source = f"Manual Override ({o['user_name'] or 'Coordinator'})"
        elif action_type == 'CONFLICT_RESOLVED':
            source = "Conflict Auto-Resolved"
        elif action_type == 'SOLVER_FIX':
            source = "AI Solver Allocation"
        else:
            source = action_type
            
        ws_overrides.append([
            o['timestamp'],
            source,
            o['details']
        ])
    apply_formatting(ws_overrides, 3)
    
    # Write to memory buffer
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    # Log report generation to Audit_Log table
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO Audit_Log (action, details, user_id)
            VALUES (?, ?, ?);
        """, ("REPORT_EXPORT", "Exported Excel workload & duty spreadsheet.", session.get("user_id")))
        conn.commit()
        conn.close()
    except Exception:
        pass
        
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"Exam_Allocations_Workbook_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

@app.route("/audit-log")
@login_required
@role_required(["admin", "coordinator"])
def audit_log_list():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT al.id, al.action, al.details, al.timestamp, u.name AS user_name, u.role AS user_role
        FROM Audit_Log al
        LEFT JOIN Users u ON al.user_id = u.id
        ORDER BY al.timestamp DESC;
    """)
    audit_logs = [dict(row) for row in cursor.fetchall()]
    conn.close()
    
    action_types = sorted(list(set(log['action'] for log in audit_logs)))
    
    return render_template("audit_log.html", audit_logs=audit_logs, action_types=action_types)

if __name__ == "__main__":
    import os
    from db_init import initialize_database, migrate_exams_to_one_to_one
    if not os.path.exists(DB_FILE):
        initialize_database(seed_csv=False)
    else:
        migrate_exams_to_one_to_one(DB_FILE)
    app.run(debug=True)

