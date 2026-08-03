import sqlite3
import os

# Define the database file name
DB_FILE = os.environ.get("DB_FILE", "database.db")

def initialize_database(seed_csv=False):
    """
    Initializes the SQLite database, creates the required 6 tables in 3NF,
    and sets up SQLite triggers for business logic enforcement.
    """
    # Connect to database (creates it if it does not exist)
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()

    # Enable foreign key support in SQLite (disabled by default!)
    cursor.execute("PRAGMA foreign_keys = ON;")

    # 1. Create Users Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL, -- 'admin', 'coordinator', 'faculty'
        name TEXT NOT NULL
    );
    """)

    # 2. Create Faculty Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Faculty (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        department TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        phone TEXT,
        availability TEXT, -- Comma-separated dates/slots when available, e.g. "2026-08-05 Morning"
        max_duties INTEGER DEFAULT 5,
        assigned_duties INTEGER DEFAULT 0
    );
    """)

    # 3. Create Rooms Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Rooms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        room_number TEXT UNIQUE NOT NULL,
        capacity INTEGER NOT NULL,
        building TEXT NOT NULL,
        floor INTEGER NOT NULL,
        is_available INTEGER DEFAULT 1 -- 1 for True, 0 for False
    );
    """)

    # 4. Create Exams Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Exams (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        department TEXT NOT NULL,
        semester TEXT NOT NULL,
        date TEXT NOT NULL,       -- YYYY-MM-DD
        start_time TEXT NOT NULL, -- HH:MM
        end_time TEXT NOT NULL,   -- HH:MM
        num_students INTEGER NOT NULL
    );
    """)

    # 5. Create Allocations Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Allocations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_id INTEGER NOT NULL,
        room_id INTEGER NOT NULL,
        faculty_id INTEGER,
        FOREIGN KEY (exam_id) REFERENCES Exams(id) ON DELETE CASCADE,
        FOREIGN KEY (room_id) REFERENCES Rooms(id) ON DELETE CASCADE,
        FOREIGN KEY (faculty_id) REFERENCES Faculty(id) ON DELETE SET NULL
    );
    """)

    # 6. Create Audit_Log Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Audit_Log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        action TEXT NOT NULL,
        details TEXT NOT NULL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        user_id INTEGER,
        FOREIGN KEY (user_id) REFERENCES Users(id) ON DELETE SET NULL
    );
    """)

    # --- SQLite Triggers ---

    # Trigger 1: Automatically increase assigned_duties after a faculty allocation is inserted
    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS increase_assigned_duties
    AFTER INSERT ON Allocations
    FOR EACH ROW
    WHEN NEW.faculty_id IS NOT NULL
    BEGIN
        UPDATE Faculty
        SET assigned_duties = assigned_duties + 1
        WHERE id = NEW.faculty_id;
    END;
    """)

    # Trigger 2: Automatically decrease assigned_duties after an allocation is deleted
    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS decrease_assigned_duties
    AFTER DELETE ON Allocations
    FOR EACH ROW
    WHEN OLD.faculty_id IS NOT NULL
    BEGIN
        UPDATE Faculty
        SET assigned_duties = assigned_duties - 1
        WHERE id = OLD.faculty_id;
    END;
    """)

    # Trigger 2b: Automatically adjust assigned_duties when an allocation's faculty member is updated
    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS adjust_assigned_duties_on_update
    AFTER UPDATE OF faculty_id ON Allocations
    FOR EACH ROW
    BEGIN
        -- Decrease old faculty duties if it was not NULL
        UPDATE Faculty
        SET assigned_duties = assigned_duties - 1
        WHERE OLD.faculty_id IS NOT NULL AND id = OLD.faculty_id;
        
        -- Increase new faculty duties if it is not NULL
        UPDATE Faculty
        SET assigned_duties = assigned_duties + 1
        WHERE NEW.faculty_id IS NOT NULL AND id = NEW.faculty_id;
    END;
    """)

    # Trigger 3: Record allocation updates into the Audit_Log table
    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS log_allocation_update
    AFTER UPDATE ON Allocations
    FOR EACH ROW
    BEGIN
        INSERT INTO Audit_Log (action, details)
        VALUES (
            'UPDATE_ALLOCATION',
            'Allocation ID ' || OLD.id || ' modified. Exam ID: ' || OLD.exam_id || 
            '. Room: ' || OLD.room_id || ' -> ' || NEW.room_id || 
            '. Faculty: ' || COALESCE(OLD.faculty_id, 'None') || ' -> ' || COALESCE(NEW.faculty_id, 'None')
        );
    END;
    """)

    # Trigger 4: Prevent assigning duties beyond a faculty member's maximum allowed duties
    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS check_max_duties_before_insert
    BEFORE INSERT ON Allocations
    FOR EACH ROW
    WHEN NEW.faculty_id IS NOT NULL
    BEGIN
        SELECT CASE
            WHEN (SELECT assigned_duties FROM Faculty WHERE id = NEW.faculty_id) >= 
                 (SELECT max_duties FROM Faculty WHERE id = NEW.faculty_id)
            THEN RAISE(ABORT, 'Constraint Violation: Faculty has reached their maximum allowed duties limit.')
        END;
    END;
    """)

    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS check_max_duties_before_update
    BEFORE UPDATE OF faculty_id ON Allocations
    FOR EACH ROW
    WHEN NEW.faculty_id IS NOT NULL AND (OLD.faculty_id IS NULL OR NEW.faculty_id != OLD.faculty_id)
    BEGIN
        SELECT CASE
            WHEN (SELECT assigned_duties FROM Faculty WHERE id = NEW.faculty_id) >= 
                 (SELECT max_duties FROM Faculty WHERE id = NEW.faculty_id)
            THEN RAISE(ABORT, 'Constraint Violation: Faculty has reached their maximum allowed duties limit.')
        END;
    END;
    """)

    # --- Seed Initial Admin User ---
    # Password will be stored in plain text here for simplicity, or we can hash it.
    # To keep it beginner-friendly, we can hash it when building the authentication module.
    # Let's seed an initial admin user if the table is empty.
    cursor.execute("SELECT COUNT(*) FROM Users;")
    if cursor.fetchone()[0] == 0:
        cursor.execute("""
        INSERT INTO Users (username, password, role, name)
        VALUES ('admin', 'admin123', 'admin', 'Sam');
        """)
        cursor.execute("""
        INSERT INTO Users (username, password, role, name)
        VALUES ('Sam', 'Sam123', 'admin', 'Sam');
        """)
        print("[INFO] Seeded default admin user ('admin' / 'admin123') and user ('Sam' / 'Sam123')")

    # --- Seed DataSet CSV ---
    if seed_csv:
        import csv
        import re
        from datetime import datetime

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
                                return datetime.strptime(t_str, fmt).strftime("%H:%M")
                            except ValueError:
                                continue
                        return t_str
                    
                    return to_24h(start_str), to_24h(end_str)
            except Exception:
                pass
            return "09:00", "11:00"

        script_dir = os.path.dirname(os.path.abspath(__file__))
        csv_path = os.path.join(script_dir, "DataSet", "sampledatanoconflict - Sheet1.csv")
        if os.path.exists(csv_path):
            print(f"[INFO] Seeding database from {csv_path}...")
            with open(csv_path, mode="r", encoding="utf-8") as f:
                reader = csv.reader(f)
                header = next(reader)
                for row in reader:
                    if not row or len(row) < 7:
                        continue
                    
                    exam_type = row[1].strip()
                    date_str = row[2].strip()
                    time_slot = row[3].strip()
                    faculty_name = row[4].strip()
                    room_number = row[5].strip()
                    status = row[6].strip()

                    if not faculty_name or not room_number:
                        continue

                    # 1. Room
                    cursor.execute("SELECT id FROM Rooms WHERE room_number = ?;", (room_number,))
                    room_row = cursor.fetchone()
                    if room_row:
                        room_id = room_row[0]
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

                    # 2. Faculty
                    cursor.execute("SELECT id FROM Faculty WHERE name = ?;", (faculty_name,))
                    fac_row = cursor.fetchone()
                    if fac_row:
                        faculty_id = fac_row[0]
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

                    # 3. Exam
                    start_time, end_time = parse_time_slot(time_slot)
                    cursor.execute("""
                        INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students)
                        VALUES (?, 'CSE', '3', ?, ?, ?, 30);
                    """, (exam_type, date_str, start_time, end_time))
                    exam_id = cursor.lastrowid

                    # 4. Allocation
                    cursor.execute("""
                        SELECT id FROM Allocations WHERE exam_id = ? AND room_id = ?;
                    """, (exam_id, room_id))
                    if not cursor.fetchone():
                        cursor.execute("""
                            INSERT INTO Allocations (exam_id, room_id, faculty_id)
                            VALUES (?, ?, ?);
                        """, (exam_id, room_id, faculty_id))
            print("[INFO] Seeding completed successfully.")

    # Commit changes and close connection
    conn.commit()
    conn.close()

    # Run one-to-one exam migration
    migrate_exams_to_one_to_one(DB_FILE)

    print("[SUCCESS] Database initialized successfully with all tables and triggers.")

def migrate_exams_to_one_to_one(db_path=None):
    """
    Finds any exam records that are shared by multiple allocations, 
    and splits them into distinct exam records to enforce a 1-to-1 relationship.
    """
    if db_path is None:
        db_path = DB_FILE
    if not os.path.exists(db_path):
        return

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Query all allocations grouped by exam_id to find duplicates
    cursor.execute("""
        SELECT exam_id, COUNT(*) as c 
        FROM Allocations 
        GROUP BY exam_id 
        HAVING c > 1;
    """)
    shared_exams = cursor.fetchall()

    for row in shared_exams:
        exam_id = row["exam_id"]
        
        # Get all allocations pointing to this exam
        cursor.execute("SELECT id FROM Allocations WHERE exam_id = ? ORDER BY id ASC;", (exam_id,))
        alloc_ids = [r["id"] for r in cursor.fetchall()]
        
        # Get the original exam details
        cursor.execute("SELECT * FROM Exams WHERE id = ?;", (exam_id,))
        exam_row = cursor.fetchone()
        if not exam_row:
            continue
        exam = dict(exam_row)
        
        # Keep the first allocation pointing to the original exam.
        # For the remaining allocations, duplicate the exam and re-point them.
        for alloc_id in alloc_ids[1:]:
            cursor.execute("""
                INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students)
                VALUES (?, ?, ?, ?, ?, ?, ?);
            """, (
                exam["subject"], exam["department"], exam["semester"],
                exam["date"], exam["start_time"], exam["end_time"], exam["num_students"]
            ))
            new_exam_id = cursor.lastrowid
            
            cursor.execute("""
                UPDATE Allocations 
                SET exam_id = ? 
                WHERE id = ?;
            """, (new_exam_id, alloc_id))
            
    conn.commit()
    conn.close()

if __name__ == "__main__":
    initialize_database(seed_csv=False)
