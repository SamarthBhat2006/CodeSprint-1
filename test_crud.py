import os
os.environ["DB_FILE"] = "test_database.db"
import unittest
from app import app, DB_FILE
from db_init import initialize_database
import os
import sqlite3
import openpyxl
import io

class FlaskCrudTestCase(unittest.TestCase):
    def setUp(self):
        # Reset database for tests
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        initialize_database()
        
        app.config["TESTING"] = True
        self.client = app.test_client()
        
        # Authenticate
        with self.client:
            self.client.post("/login", data={
                "username": "admin",
                "password": "admin123"
            })

    def test_faculty_crud_pipeline(self):
        """Test the full lifecycle of adding, reading, updating, and deleting faculty."""
        # 1. Create (Add Faculty)
        res_create = self.client.post("/faculty", data={
            "name": "Dr. Ada Lovelace",
            "department": "CSE",
            "email": "ada@univ.edu",
            "phone": "9998887776",
            "max_duties": 4,
            "availability": "2026-08-05"
        }, follow_redirects=True)
        self.assertEqual(res_create.status_code, 200)
        self.assertIn(b"Dr. Ada Lovelace", res_create.data)

        # Retrieve ID from DB to edit
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM Faculty WHERE email = 'ada@univ.edu';")
        faculty_id = cursor.fetchone()[0]
        conn.close()

        # 2. Update (Edit Faculty)
        res_edit = self.client.post(f"/faculty/edit/{faculty_id}", data={
            "name": "Ada Lovelace (Modified)",
            "department": "IT",
            "email": "ada@univ.edu",
            "phone": "1112223334",
            "max_duties": 6,
            "availability": "2026-08-05, 2026-08-06"
        }, follow_redirects=True)
        self.assertEqual(res_edit.status_code, 200)
        self.assertIn(b"Ada Lovelace (Modified)", res_edit.data)
        self.assertNotIn(b"Dr. Ada Lovelace", res_edit.data)

        # 3. Delete Faculty
        res_delete = self.client.get(f"/faculty/delete/{faculty_id}", follow_redirects=True)
        self.assertEqual(res_delete.status_code, 200)
        self.assertNotIn(b"Ada Lovelace (Modified)", res_delete.data)

    def test_rooms_crud_pipeline(self):
        """Test the full lifecycle of adding, reading, updating, and deleting classrooms."""
        # 1. Create (Add Room)
        res_create = self.client.post("/rooms", data={
            "room_number": "Auditorium-A",
            "capacity": 120,
            "building": "Science Block",
            "floor": 2,
            "is_available": 1
        }, follow_redirects=True)
        self.assertEqual(res_create.status_code, 200)
        self.assertIn(b"Auditorium-A", res_create.data)

        # Retrieve ID from DB
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM Rooms WHERE room_number = 'Auditorium-A';")
        room_id = cursor.fetchone()[0]
        conn.close()

        # 2. Update (Edit Room)
        res_edit = self.client.post(f"/rooms/edit/{room_id}", data={
            "room_number": "Auditorium-A-Modified",
            "capacity": 100,
            "building": "Science Block",
            "floor": 2,
            "is_available": 0
        }, follow_redirects=True)
        self.assertEqual(res_edit.status_code, 200)
        self.assertIn(b"Auditorium-A-Modified", res_edit.data)

        # 3. Delete Room
        res_delete = self.client.get(f"/rooms/delete/{room_id}", follow_redirects=True)
        self.assertEqual(res_delete.status_code, 200)
        self.assertNotIn(b"Auditorium-A-Modified", res_delete.data)

    def test_exams_crud_and_import(self):
        """Test adding, editing, and bulk importing exam schedules using openpyxl."""
        # 1. Create manual Exam entry
        res_create = self.client.post("/exams", data={
            "subject": "Data Structures",
            "department": "CSE",
            "semester": "3",
            "date": "2026-08-05",
            "start_time": "09:00",
            "end_time": "12:00",
            "num_students": 45
        }, follow_redirects=True)
        self.assertEqual(res_create.status_code, 200)
        self.assertIn(b"Data Structures", res_create.data)

        # Get ID
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM Exams WHERE subject = 'Data Structures';")
        exam_id = cursor.fetchone()[0]
        conn.close()

        # 2. Update Exam
        res_edit = self.client.post(f"/exams/edit/{exam_id}", data={
            "subject": "Data Structures (Modified)",
            "department": "CSE",
            "semester": "3",
            "date": "2026-08-05",
            "start_time": "09:00",
            "end_time": "12:00",
            "num_students": 50
        }, follow_redirects=True)
        self.assertEqual(res_edit.status_code, 200)
        self.assertIn(b"Data Structures (Modified)", res_edit.data)

        # 3. Test Bulk Excel Import
        wb = openpyxl.Workbook()
        ws = wb.active
        # Append headers
        ws.append(["Subject", "Department", "Semester", "Date", "Start Time", "End Time", "Students"])
        # Append mock exam rows
        ws.append(["Compiler Design", "CSE", "6", "2026-08-10", "14:00", "17:00", 55])
        ws.append(["Computer Networks", "CSE", "6", "2026-08-11", "09:00", "12:00", 60])
        
        file_stream = io.BytesIO()
        wb.save(file_stream)
        file_stream.seek(0)

        # Post mock Excel sheet
        res_import = self.client.post("/exams/import", data={
            "excel_file": (file_stream, "test_exams.xlsx")
        }, content_type="multipart/form-data", follow_redirects=True)

        self.assertEqual(res_import.status_code, 200)
        self.assertIn(b"Successfully imported 2 exam schedules", res_import.data)
        self.assertIn(b"Compiler Design", res_import.data)
        self.assertIn(b"Computer Networks", res_import.data)

        # 4. Clean up / Delete Exam
        res_delete = self.client.get(f"/exams/delete/{exam_id}", follow_redirects=True)
        self.assertEqual(res_delete.status_code, 200)
        self.assertNotIn(b"Data Structures (Modified)", res_delete.data)

    def test_dashboard_reset(self):
        """Test that the dashboard reset route clears all allocations, exams, faculty, rooms, and audit logs."""
        # 1. Populate some data first
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("INSERT INTO Faculty (name, department, email) VALUES ('Temp Fac', 'CSE', 'temp@univ.edu');")
        cursor.execute("INSERT INTO Rooms (room_number, capacity, building, floor) VALUES ('LH-TEST', 30, 'B1', 1);")
        conn.commit()
        
        # Verify it exists
        cursor.execute("SELECT COUNT(*) FROM Faculty;")
        self.assertGreater(cursor.fetchone()[0], 0)
        conn.close()
        
        # 2. Trigger reset via post
        res = self.client.post("/dashboard/reset", follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"System reset complete", res.data)
        
        # 3. Verify database tables are completely empty (except for Users which is preserved)
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM Faculty;")
        self.assertEqual(cursor.fetchone()[0], 0)
        cursor.execute("SELECT COUNT(*) FROM Rooms;")
        self.assertEqual(cursor.fetchone()[0], 0)
        # Note: A single Audit Log entry for the reset action will be present
        cursor.execute("SELECT COUNT(*) FROM Audit_Log;")
        self.assertEqual(cursor.fetchone()[0], 1)
        conn.close()

if __name__ == "__main__":
    unittest.main()
