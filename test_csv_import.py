import os
os.environ["DB_FILE"] = "test_database.db"
import unittest
from app import app, DB_FILE
from db_init import initialize_database
import os
import sqlite3
import io

class CSVImportTestCase(unittest.TestCase):
    def setUp(self):
        # Reset DB (without seeding) for isolated unit tests
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        initialize_database(seed_csv=False)
        
        app.config["TESTING"] = True
        self.client = app.test_client()
        
        # Authenticate
        with self.client:
            self.client.post("/login", data={
                "username": "admin",
                "password": "admin123"
            })

    def test_sam_user_login(self):
        """Test that the newly seeded user Sam can log in successfully."""
        client = app.test_client()
        res = client.post("/login", data={
            "username": "Sam",
            "password": "Sam123"
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"DASHBOARD WORKSPACE", res.data)

    def test_database_seeding_on_init(self):
        """Test that initialize_database(seed_csv=True) successfully seeds sample data."""
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        initialize_database(seed_csv=True)
        
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        
        # Count allocated records
        cursor.execute("SELECT COUNT(*) FROM Allocations;")
        alloc_count = cursor.fetchone()[0]
        self.assertGreater(alloc_count, 0)
        
        cursor.execute("SELECT COUNT(*) FROM Faculty;")
        fac_count = cursor.fetchone()[0]
        self.assertGreater(fac_count, 0)
        
        cursor.execute("SELECT COUNT(*) FROM Rooms;")
        room_count = cursor.fetchone()[0]
        self.assertGreater(room_count, 0)
        
        conn.close()

    def test_import_valid_schedule_csv(self):
        """Test importing a valid full schedule CSV (sampledatanoconflict)."""
        # Read the file
        csv_path = os.path.join("DataSet", "sampledatanoconflict - Sheet1.csv")
        with open(csv_path, "rb") as f:
            csv_data = f.read()

        file_stream = io.BytesIO(csv_data)
        
        res = self.client.post("/exams/import", data={
            "excel_file": (file_stream, "sampledatanoconflict.csv")
        }, content_type="multipart/form-data", follow_redirects=True)
        
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Successfully imported", res.data)
        self.assertIn(b"allocations from CSV schedule", res.data)

        # Verify database is populated
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM Allocations;")
        alloc_count = cursor.fetchone()[0]
        self.assertEqual(alloc_count, 45) # sampledatanoconflict has 45 rows
        conn.close()

    def test_import_conflicting_schedule_csv_succeeds(self):
        """Test importing a conflicting schedule CSV is successfully imported and allowed."""
        # Read the file
        csv_path = os.path.join("DataSet", "sampuldataconflict.csv - Sheet1.csv")
        with open(csv_path, "rb") as f:
            csv_data = f.read()

        file_stream = io.BytesIO(csv_data)
        
        res = self.client.post("/exams/import", data={
            "excel_file": (file_stream, "sampuldataconflict.csv")
        }, content_type="multipart/form-data", follow_redirects=True)
        
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Successfully imported", res.data)

        # Verify all allocations were imported
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM Allocations;")
        alloc_count = cursor.fetchone()[0]
        self.assertEqual(alloc_count, 45)
        conn.close()

    def test_import_standard_exams_csv(self):
        """Test importing a standard exam CSV list (appending style)."""
        csv_content = (
            "Subject,Department,Semester,Date,Start Time,End Time,Students\n"
            "Systems Programming,CSE,5,2026-10-15,09:00,12:00,45\n"
            "Embedded Systems,ECE,7,2026-10-16,14:00,17:00,35\n"
        )
        file_stream = io.BytesIO(csv_content.encode("utf-8"))
        
        res = self.client.post("/exams/import", data={
            "excel_file": (file_stream, "exams.csv")
        }, content_type="multipart/form-data", follow_redirects=True)
        
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Successfully imported 2 exam schedules", res.data)

        # Verify DB
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM Exams WHERE subject IN ('Systems Programming', 'Embedded Systems');")
        exam_count = cursor.fetchone()[0]
        self.assertEqual(exam_count, 2)
        conn.close()

    def test_import_full_schedule_xlsx(self):
        """Test importing a Full Schedule Excel file."""
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        
        # Write header
        ws.append(["", "Exam Type", "Date", "Time Slot", "Faculty Name", "Room Number", "Status"])
        
        # Write rows
        ws.append(["1", "CIE", "2026-10-10", "09:00 AM - 11:00 AM", "Dr.Sadhana Rai", "101", "Assigned"])
        ws.append(["2", "CIE", "2026-10-10", "09:00 AM - 11:00 AM", "Dr.Sadhana Rai", "102", "Assigned"])
        
        file_stream = io.BytesIO()
        wb.save(file_stream)
        file_stream.seek(0)
        
        res = self.client.post("/exams/import", data={
            "excel_file": (file_stream, "schedule.xlsx")
        }, content_type="multipart/form-data", follow_redirects=True)
        
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Successfully imported", res.data)
        self.assertIn(b"allocations from Excel schedule", res.data)

        # Verify DB
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM Allocations;")
        alloc_count = cursor.fetchone()[0]
        self.assertEqual(alloc_count, 2)
        conn.close()

if __name__ == "__main__":
    unittest.main()
