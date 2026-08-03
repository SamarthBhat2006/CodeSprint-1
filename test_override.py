import os
os.environ["DB_FILE"] = "test_database.db"
import unittest
import sqlite3
from db_init import initialize_database, DB_FILE
from app import app

class ManualOverrideTestCase(unittest.TestCase):
    def setUp(self):
        # Reset DB
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        initialize_database()

        # Seed data specifically for manual override tests
        self.conn = sqlite3.connect(DB_FILE)
        self.cursor = self.conn.cursor()
        
        # Rooms
        self.cursor.execute("INSERT INTO Rooms (room_number, capacity, building, floor, is_available) VALUES ('LH-101', 50, 'Main Block', 1, 1);")
        self.room_id_1 = self.cursor.lastrowid
        
        self.cursor.execute("INSERT INTO Rooms (room_number, capacity, building, floor, is_available) VALUES ('LH-102', 30, 'Main Block', 1, 1);")
        self.room_id_2 = self.cursor.lastrowid

        self.cursor.execute("INSERT INTO Rooms (room_number, capacity, building, floor, is_available) VALUES ('LH-103', 45, 'Main Block', 1, 1);")
        self.room_id_3 = self.cursor.lastrowid

        # Faculty
        # Turing: max_duties=1
        self.cursor.execute("INSERT INTO Faculty (name, department, email, max_duties, availability, assigned_duties) VALUES ('Alan Turing', 'CSE', 'turing@univ.edu', 1, '2026-08-05', 0);")
        self.fac_id_1 = self.cursor.lastrowid
        # Grace Hopper: max_duties=5
        self.cursor.execute("INSERT INTO Faculty (name, department, email, max_duties, availability, assigned_duties) VALUES ('Grace Hopper', 'ECE', 'grace@univ.edu', 5, '2026-08-05', 0);")
        self.fac_id_2 = self.cursor.lastrowid

        # Exams
        self.cursor.execute("INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES ('Algorithms', 'CSE', '5', '2026-08-05', '09:00', '12:00', 40);")
        self.exam_id_1 = self.cursor.lastrowid
        self.cursor.execute("INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES ('Databases', 'CSE', '5', '2026-08-05', '09:00', '12:00', 25);")
        self.exam_id_2 = self.cursor.lastrowid

        # Initial Allocation (Algorithms in LH-101 by Hopper)
        self.cursor.execute("INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES (?, ?, ?);", (self.exam_id_1, self.room_id_1, self.fac_id_2))
        self.alloc_id_1 = self.cursor.lastrowid

        # Initial Allocation (Databases in LH-102, no invigilator)
        self.cursor.execute("INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES (?, ?, ?);", (self.exam_id_2, self.room_id_2, None))
        self.alloc_id_2 = self.cursor.lastrowid

        self.conn.commit()

        app.config["TESTING"] = True
        self.client = app.test_client()

        # Login
        with self.client:
            self.client.post("/login", data={
                "username": "admin",
                "password": "admin123"
            })

    def tearDown(self):
        self.conn.close()

    def test_successful_override(self):
        """Test that manual override updates allocations and registers in the Audit Log."""
        res = self.client.post("/allocations/override", data={
            "allocation_id": self.alloc_id_1,
            "room_id": self.room_id_3,  # Move Algorithms to LH-103 (empty room)
            "faculty_id": self.fac_id_1, # Reassign invigilator to Turing
            "override_reason": "Room adjustment requested by CS Dept"
        }, follow_redirects=True)

        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Manual override successfully validated", res.data)

        # Check DB updates
        self.cursor.execute("SELECT room_id, faculty_id FROM Allocations WHERE id = ?;", (self.alloc_id_1,))
        row = self.cursor.fetchone()
        self.assertEqual(row[0], self.room_id_3)
        self.assertEqual(row[1], self.fac_id_1)

        # Verify Audit Log row
        self.cursor.execute("SELECT action, details FROM Audit_Log WHERE action = 'MANUAL_OVERRIDE';")
        log = self.cursor.fetchone()
        self.assertIsNotNone(log)
        self.assertIn("Room ID: " + str(self.room_id_3), log[1])
        self.assertIn("CS Dept", log[1])

    def test_conflict_prevention_on_override(self):
        """Test that overlapping times slots allow override but return a warning flash."""
        # Try to assign Grace Hopper to BOTH exams at the same time:
        # Both exam 1 and exam 2 run at '2026-08-05 09:00-12:00'.
        # Hopper is already assigned to exam 1. Try override exam 2 to assign Hopper.
        res = self.client.post("/allocations/override", data={
            "allocation_id": self.alloc_id_2,
            "room_id": self.room_id_2,
            "faculty_id": self.fac_id_2, # Grace Hopper (already busy!)
            "override_reason": "Attempting invalid double-booking"
        }, follow_redirects=True)

        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Manual override saved with warning", res.data)
        self.assertIn(b"Selected instructor is already assigned", res.data)

        # Assure that database WAS updated despite the conflict
        self.cursor.execute("SELECT faculty_id FROM Allocations WHERE id = ?;", (self.alloc_id_2,))
        self.assertEqual(self.cursor.fetchone()[0], self.fac_id_2)

if __name__ == "__main__":
    unittest.main()
