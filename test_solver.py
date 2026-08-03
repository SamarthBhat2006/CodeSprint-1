import os
os.environ["DB_FILE"] = "test_database.db"
import unittest
import sqlite3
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

    def test_conflicting_allocations_are_resolved(self):
        """Test that the solver detects existing conflicting allocations, deletes them, and re-solves them successfully."""
        # Let's query the faculty IDs from setup
        self.cursor.execute("SELECT id FROM Faculty WHERE name = 'Ada Lovelace';")
        ada_id = self.cursor.fetchone()[0]
        self.cursor.execute("SELECT id FROM Faculty WHERE name = 'Grace Hopper';")
        grace_id = self.cursor.fetchone()[0]

        # Let's query the room IDs
        self.cursor.execute("SELECT id FROM Rooms WHERE room_number = 'LH-101';")
        lh101_id = self.cursor.fetchone()[0]
        self.cursor.execute("SELECT id FROM Rooms WHERE room_number = 'LH-102';")
        lh102_id = self.cursor.fetchone()[0]

        # Let's query the exam IDs
        self.cursor.execute("SELECT id FROM Exams WHERE subject = 'Algorithms';")
        algo_id = self.cursor.fetchone()[0]
        self.cursor.execute("SELECT id FROM Exams WHERE subject = 'Digital Circuits';")
        digital_id = self.cursor.fetchone()[0]

        # Let's insert a conflict manually into the database:
        # Conflict: Double book Grace Hopper to BOTH exams at the same time
        self.cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({algo_id}, {lh101_id}, {grace_id});")
        self.cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({digital_id}, {lh102_id}, {grace_id});")
        self.conn.commit()

        # Check that they exist in the DB first
        self.cursor.execute("SELECT COUNT(*) FROM Allocations;")
        self.assertEqual(self.cursor.fetchone()[0], 2)

        # Run solver
        solver = CSPSolver()
        success_count, failed_exams = solver.solve()

        # The solver should remove the conflicting allocations and re-schedule them cleanly.
        # It should allocate Algorithms to Grace Hopper and Digital Circuits to Ada Lovelace.
        # We expect both to be solved successfully.
        self.assertEqual(success_count, 2)
        self.assertEqual(len(failed_exams), 0)

        # Verify that double booking has been resolved and no conflicts remain
        self.cursor.execute("SELECT faculty_id FROM Allocations;")
        allocated_faculty = [r[0] for r in self.cursor.fetchall()]
        self.assertEqual(len(allocated_faculty), 2)
        # They should be assigned to different faculty members now (one for each exam)
        self.assertEqual(len(set(allocated_faculty)), 2)

    def test_overlapping_time_slot_resolution(self):
        """Test that the solver detects and resolves overlapping (not just equal) time slots."""
        # Clean allocations
        self.cursor.execute("DELETE FROM Allocations;")
        self.conn.commit()

        # Let's insert two overlapping exams:
        # Exam 1: CIE (CSE), 09:00-11:00 on 2026-10-10
        # Exam 2: CIE (CSE), 10:30-12:30 on 2026-10-10
        self.cursor.execute("""
            INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) 
            VALUES ('CIE', 'CSE', '3', '2026-10-10', '09:00', '11:00', 30);
        """)
        exam1_id = self.cursor.lastrowid
        self.cursor.execute("""
            INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) 
            VALUES ('CIE', 'CSE', '3', '2026-10-10', '10:30', '12:30', 30);
        """)
        exam2_id = self.cursor.lastrowid

        # Insert room 101 and room 102
        self.cursor.execute("SELECT id FROM Rooms WHERE room_number = 'LH-101';")
        lh101_id = self.cursor.fetchone()[0]
        self.cursor.execute("SELECT id FROM Rooms WHERE room_number = 'LH-102';")
        lh102_id = self.cursor.fetchone()[0]

        # Insert faculty
        self.cursor.execute("SELECT id FROM Faculty WHERE name = 'Ada Lovelace';")
        ada_id = self.cursor.fetchone()[0]
        self.cursor.execute("SELECT id FROM Faculty WHERE name = 'Grace Hopper';")
        grace_id = self.cursor.fetchone()[0]

        # Create double booking overlap:
        # Both assigned to room 101, both assigned to Ada Lovelace (which overlaps!)
        self.cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({exam1_id}, {lh101_id}, {ada_id});")
        self.cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({exam2_id}, {lh101_id}, {ada_id});")
        
        # Make faculty eligible by setting department to General and availability to NULL
        self.cursor.execute("UPDATE Faculty SET department = 'General', availability = NULL;")
        self.conn.commit()

        # Run solver
        solver = CSPSolver()
        success_count, failed_exams = solver.solve()

        # We expect all 4 exams to be successfully scheduled without overlap
        self.assertEqual(success_count, 4)
        self.assertEqual(len(failed_exams), 0)

        # Check DB to ensure they got different rooms and/or faculty for the CIE exams
        self.cursor.execute("""
            SELECT room_id, faculty_id FROM Allocations a
            JOIN Exams e ON a.exam_id = e.id
            WHERE e.subject = 'CIE';
        """)
        cie_allocs = self.cursor.fetchall()
        self.assertEqual(len(cie_allocs), 2)
        
        # Verify they are not assigned to the same room or same faculty
        c1, c2 = cie_allocs[0], cie_allocs[1]
        self.assertTrue(c1[0] != c2[0] or c1[1] != c2[1])

    def test_migrate_exams_to_one_to_one(self):
        """Test that the migration splits merged exams correctly."""
        # 1. Create a merged exam: 2 allocations pointing to the same exam
        self.cursor.execute("SELECT id FROM Exams LIMIT 1;")
        exam_id = self.cursor.fetchone()[0]
        
        self.cursor.execute("SELECT id FROM Rooms WHERE room_number = 'LH-101';")
        lh101 = self.cursor.fetchone()[0]
        self.cursor.execute("SELECT id FROM Rooms WHERE room_number = 'LH-102';")
        lh102 = self.cursor.fetchone()[0]
        
        # Insert 2 allocations for the same exam
        self.cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({exam_id}, {lh101}, NULL);")
        self.cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({exam_id}, {lh102}, NULL);")
        self.conn.commit()
        
        # Verify both point to same exam_id
        self.cursor.execute(f"SELECT COUNT(*) FROM Allocations WHERE exam_id = {exam_id};")
        self.assertEqual(self.cursor.fetchone()[0], 2)
        
        # Run migration
        from db_init import migrate_exams_to_one_to_one
        migrate_exams_to_one_to_one(DB_FILE)
        
        # Verify they now point to different exam_ids
        self.cursor.execute(f"SELECT exam_id FROM Allocations WHERE room_id IN ({lh101}, {lh102});")
        exam_ids = [r[0] for r in self.cursor.fetchall()]
        self.assertEqual(len(exam_ids), 2)
        self.assertNotEqual(exam_ids[0], exam_ids[1])

if __name__ == "__main__":
    unittest.main()
