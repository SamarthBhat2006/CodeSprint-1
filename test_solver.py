import unittest
import sqlite3
import os
from db_init import initialize_database, DB_FILE
from allocation_solver import CSPSolver

class CSPSolverTestCase(unittest.TestCase):
    def setUp(self):
        # Reset DB
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        initialize_database()

        # Seed data specifically for CSP solver tests
        self.conn = sqlite3.connect(DB_FILE)
        self.cursor = self.conn.cursor()
        
        # 1. Add Rooms
        # LH-101: Cap 50
        # LH-102: Cap 30
        self.cursor.execute("INSERT INTO Rooms (room_number, capacity, building, floor, is_available) VALUES ('LH-101', 50, 'Main Block', 1, 1);")
        self.cursor.execute("INSERT INTO Rooms (room_number, capacity, building, floor, is_available) VALUES ('LH-102', 30, 'Main Block', 1, 1);")

        # 2. Add Faculty
        # Turing: CSE, max_duties=2. Available: 2026-08-05
        # Hopper: ECE, max_duties=5. Available: 2026-08-05
        self.cursor.execute("INSERT INTO Faculty (name, department, email, max_duties, availability, assigned_duties) VALUES ('Ada Lovelace', 'CSE', 'ada@univ.edu', 3, '2026-08-05', 0);")
        self.cursor.execute("INSERT INTO Faculty (name, department, email, max_duties, availability, assigned_duties) VALUES ('Grace Hopper', 'ECE', 'grace@univ.edu', 5, '2026-08-05, 2026-08-06', 0);")

        # 3. Add Exams
        # Exam 1: Algorithms (CSE), 40 pupils. Date: 2026-08-05, 09:00-12:00
        # Exam 2: Digital Circuits (ECE), 25 pupils. Date: 2026-08-05, 09:00-12:00
        self.cursor.execute("""
            INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) 
            VALUES ('Algorithms', 'CSE', '5', '2026-08-05', '09:00', '12:00', 40);
        """)
        self.cursor.execute("""
            INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) 
            VALUES ('Digital Circuits', 'ECE', '3', '2026-08-05', '09:00', '12:00', 25);
        """)

        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_csp_solver_allocations(self):
        """Test that the CSP solver successfully allocates with correct constraints."""
        solver = CSPSolver()
        success_count, failed_exams = solver.solve()
        
        # We expect both exams to be scheduled
        self.assertEqual(success_count, 2)
        self.assertEqual(len(failed_exams), 0)

        # Connect to verify rows in database
        self.cursor.execute("SELECT * FROM Allocations;")
        allocs = self.cursor.fetchall()
        self.assertEqual(len(allocs), 2)

        # Verify no department bias
        # Algorithms (CSE exam) should NOT be invigilated by Ada Lovelace (CSE faculty)
        # Digital Circuits (ECE exam) should NOT be invigilated by Grace Hopper (ECE faculty)
        self.cursor.execute("""
            SELECT a.exam_id, e.subject, f.name, f.department, e.department
            FROM Allocations a
            JOIN Exams e ON a.exam_id = e.id
            JOIN Faculty f ON a.faculty_id = f.id;
        """)
        results = self.cursor.fetchall()
        for r in results:
            exam_subj, fac_name, fac_dept, exam_dept = r[1], r[2], r[3], r[4]
            # Assure different department
            self.assertNotEqual(fac_dept, exam_dept, f"{fac_name} ({fac_dept}) was assigned to {exam_subj} ({exam_dept})")

    def test_overload_and_overlap_constraints(self):
        """Test that solver rejects assignments if faculty is overloaded or double-booked."""
        # Add a third exam at the same time: Date: 2026-08-05, 09:00-12:00
        # Since we only have 2 faculty members (and one is CSE, one is ECE),
        # they cannot invigilate overlapping exams of their own dept, and we have time conflicts.
        self.cursor.execute("""
            INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) 
            VALUES ('Signal Processing', 'ECE', '5', '2026-08-05', '09:00', '12:00', 20);
        """)
        self.conn.commit()

        solver = CSPSolver()
        success_count, failed_exams = solver.solve()

        # The third exam should fail because we only have 2 faculty, and one cannot double book or self-invigilate
        self.assertEqual(success_count, 2)
        self.assertEqual(len(failed_exams), 1)
        self.assertEqual(failed_exams[0]["subject"], "Signal Processing")

if __name__ == "__main__":
    unittest.main()
