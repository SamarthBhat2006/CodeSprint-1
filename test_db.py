import os
os.environ["DB_FILE"] = "test_database.db"
import sqlite3
import sys
from db_init import initialize_database, DB_FILE

def test_database_and_triggers():
    print("--- STARTING DATABASE AND TRIGGER TESTS ---")
    
    # 1. Initialize the database
    if os.path.exists(DB_FILE):
        os.remove(DB_FILE)
    initialize_database()

    # Connect to test the tables and triggers
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")

    # 2. Insert test data
    print("\nInserting test records...")
    cursor.execute("INSERT INTO Faculty (name, department, email, max_duties) VALUES ('Dr. Alan Turing', 'CSE', 'turing@univ.edu', 2);")
    faculty_id = cursor.lastrowid

    cursor.execute("INSERT INTO Rooms (room_number, capacity, building, floor) VALUES ('LH-101', 50, 'Main Block', 1);")
    room_id = cursor.lastrowid

    cursor.execute("INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES ('Algorithms', 'CSE', '5', '2026-08-05', '09:00', '12:00', 40);")
    exam_id_1 = cursor.lastrowid

    cursor.execute("INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES ('Databases', 'CSE', '5', '2026-08-06', '09:00', '12:00', 40);")
    exam_id_2 = cursor.lastrowid

    cursor.execute("INSERT INTO Exams (subject, department, semester, date, start_time, end_time, num_students) VALUES ('Networks', 'CSE', '5', '2026-08-07', '09:00', '12:00', 40);")
    exam_id_3 = cursor.lastrowid

    conn.commit()

    # 3. Test Trigger 1: increase_assigned_duties on INSERT
    print("Testing Trigger 1 (Increase duties on INSERT)...")
    cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({exam_id_1}, {room_id}, {faculty_id});")
    conn.commit()

    cursor.execute(f"SELECT assigned_duties FROM Faculty WHERE id = {faculty_id};")
    duties = cursor.fetchone()[0]
    print(f" -> Assigned duties for Turing after 1st allocation: {duties} (Expected: 1)")
    assert duties == 1, f"Trigger 1 failed. Duties count is {duties} instead of 1."

    # 4. Insert 2nd allocation (reaches max_duties limit of 2)
    cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({exam_id_2}, {room_id}, {faculty_id});")
    conn.commit()
    cursor.execute(f"SELECT assigned_duties FROM Faculty WHERE id = {faculty_id};")
    duties = cursor.fetchone()[0]
    print(f" -> Assigned duties for Turing after 2nd allocation: {duties} (Expected: 2)")
    assert duties == 2, f"Trigger 1 failed on second insert."

    # 5. Test Trigger 4: Prevent exceeding max_duties (limit is 2)
    print("Testing Trigger 4 (Block exceeding max duties limit)...")
    try:
        cursor.execute(f"INSERT INTO Allocations (exam_id, room_id, faculty_id) VALUES ({exam_id_3}, {room_id}, {faculty_id});")
        conn.commit()
        print(" -> ERROR: Was able to insert allocation exceeding max duties. Trigger 4 failed!")
        sys.exit(1)
    except sqlite3.IntegrityError as e:
        print(f" -> SUCCESS: Trigger blocked the insertion. Error message: {e}")

    # 6. Test Trigger 2: decrease_assigned_duties on DELETE
    print("Testing Trigger 2 (Decrease duties on DELETE)...")
    # Delete one allocation
    cursor.execute(f"DELETE FROM Allocations WHERE exam_id = {exam_id_1};")
    conn.commit()

    cursor.execute(f"SELECT assigned_duties FROM Faculty WHERE id = {faculty_id};")
    duties = cursor.fetchone()[0]
    print(f" -> Assigned duties for Turing after 1 delete: {duties} (Expected: 1)")
    assert duties == 1, f"Trigger 2 failed. Duties count is {duties} instead of 1."

    # Close connection
    conn.close()
    print("\n--- ALL DATABASE TRIGGER TESTS PASSED SUCCESSFULLY! ---")

if __name__ == "__main__":
    test_database_and_triggers()
