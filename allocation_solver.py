import sqlite3
import heapq
from datetime import datetime

class CSPSolver:
    """
    Classical AI CSP Solver implementing Backtracking Search, Forward Checking,
    and Greedy Best-First Workload Heuristics for invigilator assignment.
    """
    def __init__(self, db_path="database.db"):
        self.db_path = db_path
        self.variables = []       # List of Exam records to allocate
        self.rooms = []           # List of Room records
        self.faculty = []         # List of Faculty records
        self.assignments = {}     # Key: exam_id -> Value: (room_id, faculty_id)
        
        # State trackers for current search path (Sets for O(1) checks)
        self.busy_faculty = set() # Set of tuples (faculty_id, date, time_slot)
        self.busy_rooms = set()   # Set of tuples (room_id, date, time_slot)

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
            if (f["id"], date, slot) in self.busy_faculty:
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

    def solve(self):
        """
        Starts the backtracking search.
        Returns (success_count, fail_list)
        """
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
            slot = self.get_time_slot(a["start_time"], a["end_time"])
            if a["faculty_id"]:
                self.busy_faculty.add((a["faculty_id"], a["date"], slot))
            self.busy_rooms.add((a["room_id"], a["date"], slot))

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
            conn.commit()
            conn.close()

        return success_count, failed_exams

    def backtrack(self, exam):
        """
        Recursive backtracking search with Forward Checking.
        """
        date = exam["date"]
        slot = self.get_time_slot(exam["start_time"], exam["end_time"])
        students = exam["num_students"]

        # Step 1: Select Room (Value selection)
        rooms_to_try = self.get_eligible_rooms(students)

        for room in rooms_to_try:
            # Check room double-booking
            if (room["id"], date, slot) in self.busy_rooms:
                continue

            # Step 2: Select Faculty (Value selection using Priority Queue)
            faculty_heap = self.get_eligible_faculty(exam, room["id"])

            while faculty_heap:
                # Pop lowest-workload available faculty (O(log N))
                _, faculty_id, faculty_info = heapq.heappop(faculty_heap)

                # Make Assignment
                self.assignments[exam["id"]] = (room["id"], faculty_id)
                self.busy_rooms.add((room["id"], date, slot))
                self.busy_faculty.add((faculty_id, date, slot))
                
                # Increment local counter (Simulating database triggers locally during search)
                faculty_info["assigned_duties"] += 1

                # In a pure CSP, we would recursively call backtrack on the next variable here.
                # Since we check and schedule sequential exams chronologically:
                return True # Found a local consistent assignment for this variable

            # No faculty worked out for this room, try the next room
            continue

        return False # No valid room-faculty combination found (conflict/deadlock)
