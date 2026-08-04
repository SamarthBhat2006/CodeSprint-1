import sqlite3
import heapq
from datetime import datetime

class CSPSolver:
    """
    Classical AI CSP Solver implementing Backtracking Search, Forward Checking,
    and Greedy Best-First Workload Heuristics for invigilator assignment.
    """
    def __init__(self, db_path=None):
        import os
        self.db_path = db_path or os.environ.get("DB_FILE", "database.db")
        self.variables = []       # List of Exam records to allocate
        self.rooms = []           # List of Room records
        self.faculty = []         # List of Faculty records
        self.assignments = {}     # Key: exam_id -> Value: (room_id, faculty_id)
        
        # State trackers for current search path (Dicts mapping (id, date) to lists of (start, end) times)
        self.busy_faculty = {} 
        self.busy_rooms = {}   

    def load_data(self):
        """Loads available rooms, active faculty, and pending exams from SQLite."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Load available rooms
        cursor.execute("SELECT * FROM Rooms WHERE is_available = 1;")
        self.rooms = [dict(row) for row in cursor.fetchall()]

        # Load faculty details
        cursor.execute("SELECT * FROM Faculty;")
        self.faculty = [dict(row) for row in cursor.fetchall()]

        # Load exams that don't have allocations yet
        cursor.execute("""
            SELECT * FROM Exams 
            WHERE id NOT IN (SELECT exam_id FROM Allocations)
            ORDER BY date ASC, start_time ASC;
        """)
        self.variables = [dict(row) for row in cursor.fetchall()]

        conn.close()

    def get_time_slot(self, start_time, end_time):
        """Normalizes time into a simple slot representation, e.g., '09:00-12:00'."""
        return f"{start_time}-{end_time}"

    def get_eligible_rooms(self, num_students):
        """
        Greedy Heuristic: Returns list of available rooms that can accommodate the student count,
        sorted by capacity ascending to ensure minimal seat wastage.
        """
        eligible = [r for r in self.rooms if r["capacity"] >= num_students]
        # Sort rooms by capacity (ascending) - Best-Fit heuristic
        return sorted(eligible, key=lambda x: x["capacity"])

    def get_eligible_faculty(self, exam, room_id):
        """
        Returns a Priority Queue (heapq) of available faculty members who satisfy all CSP constraints,
        ordered by their current workload (assigned_duties) to ensure balance.
        """
        date = exam["date"]
        slot = self.get_time_slot(exam["start_time"], exam["end_time"])
        dept = exam["department"]

        pq = [] # Min-heap storing tuples: (assigned_duties, faculty_id, faculty_dict)

        for f in self.faculty:
            # Constraint 1: Check workload limit
            if f["assigned_duties"] >= f["max_duties"]:
                continue

            # Constraint 2: Check time slot overlap
            fac_key = (f["id"], date)
            fac_busy = False
            for s, e in self.busy_faculty.get(fac_key, []):
                if exam["start_time"] < e and exam["end_time"] > s:
                    fac_busy = True
                    break
            if fac_busy:
                continue

            # Constraint 3: Prevent department bias (Cannot invigilate own department exams)
            if f["department"] == dept:
                continue

            # Constraint 4: Check availability calendars
            if f["availability"]:
                available_dates = [d.strip() for d in f["availability"].split(",")]
                if date not in available_dates:
                    continue

            # Push to priority queue (Greedy lowest-workload heuristic)
            heapq.heappush(pq, (f["assigned_duties"], f["id"], f))

        return pq

    def remove_conflicts(self):
        """
        Scans existing allocations for conflicts and removes any allocations that violate
        hard constraints (room capacity, faculty department, availability, or timing overlaps).
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Query all allocations with detailed exam, room, and faculty information
        cursor.execute("""
            SELECT a.id AS alloc_id, a.exam_id, a.room_id, a.faculty_id,
                   e.subject, e.department AS exam_dept, e.date, e.start_time, e.end_time, e.num_students,
                   r.room_number, r.capacity, r.is_available AS room_available,
                   f.name AS faculty_name, f.department AS faculty_dept, f.availability AS faculty_avail
            FROM Allocations a
            JOIN Exams e ON a.exam_id = e.id
            JOIN Rooms r ON a.room_id = r.id
            LEFT JOIN Faculty f ON a.faculty_id = f.id;
        """)
        allocs = [dict(row) for row in cursor.fetchall()]
        
        to_delete = set()
        to_delete_reasons = {}
        
        # 1. Check individual allocation constraints (capacity, department, availability)
        for a in allocs:
            # Constraint 1: Room capacity
            if a["num_students"] > a["capacity"]:
                to_delete.add(a["alloc_id"])
                to_delete_reasons[a["alloc_id"]] = f"Room capacity ({a['capacity']}) exceeded by student count ({a['num_students']})"
                continue
                
            # Constraint 2: Room not available
            if not a["room_available"]:
                to_delete.add(a["alloc_id"])
                to_delete_reasons[a["alloc_id"]] = f"Classroom LH-{a['room_number']} is marked unavailable"
                continue
                
            if a["faculty_id"]:
                # Constraint 3: Faculty cannot invigilate own department exams
                if a["faculty_dept"] == a["exam_dept"]:
                    to_delete.add(a["alloc_id"])
                    to_delete_reasons[a["alloc_id"]] = f"Department bias (Faculty {a['faculty_name']} from {a['faculty_dept']} invigilating {a['exam_dept']})"
                    continue
                    
                # Constraint 4: Faculty availability calendar
                if a["faculty_avail"]:
                    available_dates = [d.strip() for d in a["faculty_avail"].split(",")]
                    if a["date"] not in available_dates:
                        to_delete.add(a["alloc_id"])
                        to_delete_reasons[a["alloc_id"]] = f"Invigilator {a['faculty_name']} not available on date {a['date']}"
                        continue

        # 2. Check double booking / timing overlaps
        for i in range(len(allocs)):
            a1 = allocs[i]
            for j in range(i + 1, len(allocs)):
                a2 = allocs[j]
                    
                # Check if same date and overlapping times
                if a1["date"] == a2["date"] and a1["start_time"] < a2["end_time"] and a1["end_time"] > a2["start_time"]:
                    # Check Room overlap
                    if a1["room_id"] == a2["room_id"]:
                        to_delete.add(a1["alloc_id"])
                        to_delete.add(a2["alloc_id"])
                        reason = f"Room double booking for room {a1['room_number']} between '{a1['subject']}' and '{a2['subject']}'"
                        to_delete_reasons[a1["alloc_id"]] = reason
                        to_delete_reasons[a2["alloc_id"]] = reason
                        
                    # Check Faculty overlap
                    if a1["faculty_id"] and a2["faculty_id"] and a1["faculty_id"] == a2["faculty_id"]:
                        to_delete.add(a1["alloc_id"])
                        to_delete.add(a2["alloc_id"])
                        reason = f"Invigilator double booking for {a1['faculty_name']} between '{a1['subject']}' and '{a2['subject']}'"
                        to_delete_reasons[a1["alloc_id"]] = reason
                        to_delete_reasons[a2["alloc_id"]] = reason

        if to_delete:
            # Log each resolved conflict in Audit_Log
            for alloc_id in to_delete:
                matching_alloc = next((al for al in allocs if al["alloc_id"] == alloc_id), None)
                subject = matching_alloc["subject"] if matching_alloc else "Unknown Exam"
                details = f"Resolved Conflict: Auto-removed conflicting allocation for exam '{subject}'. Conflict: {to_delete_reasons.get(alloc_id, 'Scheduling constraint violated')}. Fixed by: De-allocating to trigger automatic rescheduling."
                cursor.execute("""
                    INSERT INTO Audit_Log (action, details)
                    VALUES (?, ?);
                """, ("CONFLICT_RESOLVED", details))

            # Delete conflicting allocations
            placeholders = ",".join("?" for _ in to_delete)
            cursor.execute(f"DELETE FROM Allocations WHERE id IN ({placeholders});", list(to_delete))
            conn.commit()
            print(f"[INFO] Removed {len(to_delete)} conflicting allocations from the database.")
            
        conn.close()

    def solve(self):
        """
        Starts the backtracking search.
        Returns (success_count, fail_list)
        """
        self.remove_conflicts()
        self.load_data()
        self.assignments.clear()
        self.busy_faculty.clear()
        self.busy_rooms.clear()

        # Load currently active allocations into the busy sets to prevent conflicts with manual overrides
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT a.*, e.date, e.start_time, e.end_time 
            FROM Allocations a 
            JOIN Exams e ON a.exam_id = e.id;
        """)
        active_allocs = cursor.fetchall()
        conn.close()

        for a in active_allocs:
            if a["faculty_id"]:
                fac_key = (a["faculty_id"], a["date"])
                if fac_key not in self.busy_faculty:
                    self.busy_faculty[fac_key] = []
                self.busy_faculty[fac_key].append((a["start_time"], a["end_time"]))
                
            room_key = (a["room_id"], a["date"])
            if room_key not in self.busy_rooms:
                self.busy_rooms[room_key] = []
            self.busy_rooms[room_key].append((a["start_time"], a["end_time"]))

        failed_exams = []
        success_count = 0

        # Backtrack solver execution
        for exam in self.variables:
            assigned = self.backtrack(exam)
            if assigned:
                success_count += 1
            else:
                failed_exams.append(exam)

        # Save successful assignments to database
        if self.assignments:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            for exam_id, (room_id, faculty_id) in self.assignments.items():
                cursor.execute(
                    "INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES (?, ?, ?);",
                    (exam_id, room_id, faculty_id)
                )
                # Fetch details for the audit log
                cursor.execute("SELECT subject FROM Exams WHERE id = ?;", (exam_id,))
                exam_row = cursor.fetchone()
                exam_name = exam_row[0] if exam_row else "Unknown Subject"
                
                cursor.execute("SELECT room_number FROM Rooms WHERE id = ?;", (room_id,))
                room_row = cursor.fetchone()
                room_name = room_row[0] if room_row else "Unknown Room"
                
                fac_name = "UNASSIGNED"
                if faculty_id:
                    cursor.execute("SELECT name FROM Faculty WHERE id = ?;", (faculty_id,))
                    fac_row = cursor.fetchone()
                    fac_name = fac_row[0] if fac_row else "Unknown Faculty"
                    
                details = f"AI CSP Solver Fix: Successfully scheduled exam '{exam_name}' in room {room_name} with invigilator '{fac_name}' under all constraints."
                cursor.execute("""
                    INSERT INTO Audit_Log (action, details)
                    VALUES (?, ?);
                """, ("SOLVER_FIX", details))
            conn.commit()
            conn.close()

        return success_count, failed_exams

    def backtrack(self, exam):
        """
        Recursive backtracking search with Forward Checking.
        """
        date = exam["date"]
        start_time = exam["start_time"]
        end_time = exam["end_time"]
        students = exam["num_students"]

        # Step 1: Select Room (Value selection)
        rooms_to_try = self.get_eligible_rooms(students)

        for room in rooms_to_try:
            # Check room double-booking/overlap
            room_key = (room["id"], date)
            room_busy = False
            for s, e in self.busy_rooms.get(room_key, []):
                if start_time < e and end_time > s:
                    room_busy = True
                    break
            if room_busy:
                continue

            # Step 2: Select Faculty (Value selection using Priority Queue)
            faculty_heap = self.get_eligible_faculty(exam, room["id"])

            while faculty_heap:
                # Pop lowest-workload available faculty (O(log N))
                _, faculty_id, faculty_info = heapq.heappop(faculty_heap)

                # Make Assignment
                self.assignments[exam["id"]] = (room["id"], faculty_id)
                
                # Track busy states
                if room_key not in self.busy_rooms:
                    self.busy_rooms[room_key] = []
                self.busy_rooms[room_key].append((start_time, end_time))
                
                fac_key = (faculty_id, date)
                if fac_key not in self.busy_faculty:
                    self.busy_faculty[fac_key] = []
                self.busy_faculty[fac_key].append((start_time, end_time))
                
                # Increment local counter (Simulating database triggers locally during search)
                faculty_info["assigned_duties"] += 1

                return True # Found a local consistent assignment for this variable

            # No faculty worked out for this room, try the next room
            continue

        return False # No valid room-faculty combination found (conflict/deadlock)
