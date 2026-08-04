import os
os.environ["DB_FILE"] = "test_database.db"
import unittest
import sqlite3
import io
import openpyxl
from db_init import initialize_database, DB_FILE
from app import app

class ReportsAndAuditTestCase(unittest.TestCase):
    def setUp(self):
        # Reset DB
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        initialize_database()

        # Seed test data
        self.conn = sqlite3.connect(DB_FILE)
        self.cursor = self.conn.cursor()
        
        # Room
        self.cursor.execute("INSERT INTO Rooms (room_number, capacity, building, floor, is_available) VALUES ('LH-201', 60, 'Science Block', 2, 1);")
        self.room_id = self.cursor.lastrowid
        
        # Faculty
        self.cursor.execute("INSERT INTO Faculty (name, department, email, max_duties, availability, assigned_duties) VALUES ('Ada Lovelace', 'Maths', 'ada@univ.edu', 3, '2026-08-06', 0);")
        self.fac_id = self.cursor.lastrowid
        
        # Exam
        self.cursor.execute("INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES ('Calculus', 'Maths', '1', '2026-08-06', '14:00', '17:00', 45);")
        self.exam_id = self.cursor.lastrowid
        
        # Allocation
        self.cursor.execute("INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES (?, ?, ?);", (self.exam_id, self.room_id, self.fac_id))
        self.alloc_id = self.cursor.lastrowid
        
        # Seed audit log entries
        self.cursor.execute("INSERT INTO Audit_Log (action, details, user_id) VALUES ('TEST_ACTION', 'Test log entry description', 1);")
        self.cursor.execute("""
            INSERT INTO Audit_Log (action, details, user_id)
            VALUES ('MANUAL_OVERRIDE', 'Modified Allocation ID 1. Room ID: 1, Faculty ID: 1. Reason: Adjusting schedule | Conflicts Overridden: Selected classroom is already allocated to exam Calculus', 1);
        """)
        
        self.conn.commit()

        app.config["TESTING"] = True
        self.client = app.test_client()

    def tearDown(self):
        self.conn.close()

    def test_anonymous_access_blocked(self):
        """Verify that anonymous users are blocked from exports and audit log."""
        # PDF export block
        res_pdf = self.client.get("/reports/export/pdf")
        self.assertEqual(res_pdf.status_code, 302)
        self.assertIn("/login", res_pdf.headers["Location"])

        # Excel export block
        res_excel = self.client.get("/reports/export/excel")
        self.assertEqual(res_excel.status_code, 302)
        self.assertIn("/login", res_excel.headers["Location"])

        # Audit log block
        res_audit = self.client.get("/audit-log")
        self.assertEqual(res_audit.status_code, 302)
        self.assertIn("/login", res_audit.headers["Location"])

    def test_pdf_export_authenticated(self):
        """Verify that authenticated users can download PDF reports."""
        with self.client:
            # Login
            self.client.post("/login", data={
                "username": "admin",
                "password": "admin123"
            })
            
            res = self.client.get("/reports/export/pdf")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.mimetype, "application/pdf")
            self.assertTrue(len(res.data) > 0)
            # PDF header signature check (%PDF-...)
            self.assertTrue(res.data.startswith(b"%PDF"))

    def test_excel_export_authenticated(self):
        """Verify that authenticated users can download Excel spreadsheets."""
        with self.client:
            # Login
            self.client.post("/login", data={
                "username": "admin",
                "password": "admin123"
            })
            
            res = self.client.get("/reports/export/excel")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.mimetype, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            
            # Load workbook bytes to verify it's a valid openpyxl readable file
            wb = openpyxl.load_workbook(io.BytesIO(res.data))
            self.assertIn("Duty Allocations", wb.sheetnames)
            self.assertIn("Faculty Workload", wb.sheetnames)
            self.assertIn("Room Utilization", wb.sheetnames)
            self.assertIn("Manual Overrides & Conflicts", wb.sheetnames)
            
            # Verify some seeded content in sheet
            sheet = wb["Duty Allocations"]
            self.assertEqual(sheet["A2"].value, "Calculus")
            self.assertEqual(sheet["E2"].value, "LH-201")
            self.assertEqual(sheet["G2"].value, "Ada Lovelace")

            sheet_overrides = wb["Manual Overrides & Conflicts"]
            self.assertEqual(sheet_overrides["B2"].value, "Manual Override (Sam)")  # Action type mapped to human-readable string
            self.assertIn("Conflicts Overridden", sheet_overrides["C2"].value)

    def test_audit_log_authenticated(self):
        """Verify that authenticated users can access the audit log visualizer page."""
        with self.client:
            # Login
            self.client.post("/login", data={
                "username": "admin",
                "password": "admin123"
            })
            
            res = self.client.get("/audit-log")
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"AUDIT EVENT LOG", res.data)
            self.assertIn(b"Test log entry description", res.data)
            self.assertIn(b"TEST_ACTION", res.data)
            self.assertIn(b'id="audit-search"', res.data)
            self.assertIn(b'id="action-filter"', res.data)

if __name__ == "__main__":
    unittest.main()
