# Examination Classroom & Faculty Allocation System

A beginner-friendly, production-ready web application built with **Flask** and **SQLite** to automate exam scheduling, classroom capacity allocation, and faculty invigilator duty assignment.

## Project Description
This system aims to simplify the complex administrative task of scheduling exams and assigning duties. It ensures that rooms are allocated to avoid space wastage or overloading, faculty members are assigned without scheduling conflicts, workloads are balanced fairly, and maximum duty rules are strictly followed. It features a modern, responsive web dashboard for coordinators to run automated AI allocations and make manual adjustments easily.

---

## Folder Structure
```
CodeSprint-1/
├── static/
│   ├── css/
│   │   ├── variables.css # Core custom properties from DESIGN.md
│   │   ├── style.css     # Global resets and typography
│   │   ├── components.css # Outlined buttons, tables, and dashed containers
│   │   └── dashboard.css  # Sidebar and metrics cards layouts
│   └── js/
│       └── app.js        # Global scripts (dismiss warnings, filter tables)
├── templates/
│   ├── login.html        # Blueprint themed login portal
│   ├── dashboard.html    # System coordinator dashboard workspace
│   ├── faculty.html      # Faculty roster CRUD interface
│   ├── rooms.html        # Classroom asset CRUD interface
│   ├── exams.html        # Exam scheduling and bulk import dashboard
│   └── allocations.html  # Roster allocations & manual overrides dashboard
├── requirements.txt      # Python library dependencies
├── app.py                # Main Flask web application core & routing
├── db_init.py            # SQLite database initialization & triggers setup
├── allocation_solver.py  # AI CSP Solver (Backtracking, Forward Checking)
├── dsa_structs.py        # Custom DSA structures (ManualChangesQueue wrapping deque)
├── test_db.py            # Unit tests for verifying database schema and triggers
├── test_auth.py          # Unit tests for verifying session authentication & APIs
├── test_crud.py          # Unit tests for verifying Faculty, Room, and Exam CRUD/Imports
├── test_solver.py        # Unit tests for verifying CSP solver logic & constraints
├── test_override.py      # Unit tests for verifying Manual Overrides & conflict checks
├── database.db           # SQLite database file (generated automatically)
└── README.md             # Project documentation (this file)
```

---

## Libraries Used
- **Flask**: Python microframework for routing and web interfaces.
- **OpenPyXL**: Excel workbook parser for reading and exporting schedules.
- **ReportLab**: PDF generator for printing invigilation duty charts.

---

## Database Schema

We use an SQLite database (`database.db`) structured in **Third Normal Form (3NF)** with 6 main tables:

### 1. `Users`
Stores account profiles for logins.
- `id` (INTEGER, Primary Key)
- `username` (TEXT, Unique)
- `password` (TEXT)
- `role` (TEXT: 'admin', 'coordinator', 'faculty')
- `name` (TEXT)

### 2. `Faculty`
Stores teacher info and workloads.
- `id` (INTEGER, Primary Key)
- `name` (TEXT)
- `department` (TEXT)
- `email` (TEXT, Unique)
- `phone` (TEXT)
- `availability` (TEXT: comma-separated availability slots)
- `max_duties` (INTEGER, Default: 5)
- `assigned_duties` (INTEGER, Default: 0)

### 3. `Rooms`
Stores examination classrooms.
- `id` (INTEGER, Primary Key)
- `room_number` (TEXT, Unique)
- `capacity` (INTEGER)
- `building` (TEXT)
- `floor` (INTEGER)
- `is_available` (INTEGER, Default: 1)

### 4. `Exams`
Stores exam courses and metadata.
- `id` (INTEGER, Primary Key)
- `subject` (TEXT)
- `department` (TEXT)
- `semester` (TEXT)
- `date` (TEXT: YYYY-MM-DD)
- `start_time` (TEXT: HH:MM)
- `end_time` (TEXT: HH:MM)
- `num_students` (INTEGER)

### 5. `Allocations`
Stores matches linking exams, rooms, and invigilator faculty.
- `id` (INTEGER, Primary Key)
- `exam_id` (INTEGER, Foreign Key referencing `Exams(id)`)
- `room_id` (INTEGER, Foreign Key referencing `Rooms(id)`)
- `faculty_id` (INTEGER, Foreign Key referencing `Faculty(id)`)

### 6. `Audit_Log`
Tracks operations and manual overrides for accountability.
- `id` (INTEGER, Primary Key)
- `action` (TEXT)
- `details` (TEXT)
- `timestamp` (DATETIME)
- `user_id` (INTEGER, Foreign Key referencing `Users(id)`)

---

## SQLite Database Triggers
Triggers run automatically inside the database to protect integrity and keep counters in sync:
1. `increase_assigned_duties`: Runs `AFTER INSERT ON Allocations`. Increases the faculty's `assigned_duties` counter by 1.
2. `decrease_assigned_duties`: Runs `AFTER DELETE ON Allocations`. Decreases the faculty's `assigned_duties` counter by 1.
3. `adjust_assigned_duties_on_update`: Runs `AFTER UPDATE OF faculty_id ON Allocations`. Decreases the old faculty duties and increases the new faculty duties.
4. `log_allocation_update`: Runs `AFTER UPDATE ON Allocations`. Inserts a record of the change into `Audit_Log`.
5. `check_max_duties_before_insert` / `check_max_duties_before_update`: Runs `BEFORE INSERT` or `BEFORE UPDATE ON Allocations`. Throws a database-level error if a faculty is assigned beyond their `max_duties`.

---

## DSA Concepts Implemented
- **Heap Queue (Priority Queue)**: Used inside the CSP solver to select the eligible faculty member with the lowest workload in $O(\log N)$ time.
- **Queue (FIFO)**: Custom `ManualChangesQueue` wrapping `collections.deque` used to serialize manual overrides in FIFO order.
- **Dictionaries (Hash Maps)**: Used inside the Flask routes and the solver for $O(1)$ lookup mapping.
- **Sets**: Used in the solver to track busy rooms and faculty members at different time slots in $O(1)$ search time.
- **Sorting (Merge Sort)**: Used to sort classrooms by capacity to minimize seat wastage (Best-Fit heuristic).

---

## AI Concepts Implemented
- **Greedy Search Heuristic**: Classroom capacity best-fit sorting to allocate classrooms with minimum seat wastage.
- **Backtracking CSP Solver**: Recursive depth-first search for assignment mapping.
- **Forward Checking**: Early search pruning by filtering domains of busy resources at overlapping slots.

---

## How to Run the Project
1. Install Python 3.8+.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Initialize the database:
   ```bash
   python db_init.py
   ```
4. Run database trigger validations:
   ```bash
   python test_db.py
   ```
5. Run authentication & API tests:
   ```bash
   python test_auth.py
   ```
6. Run Faculty, Room, and Exam CRUD / Import tests:
   ```bash
   python test_crud.py
   ```
7. Run AI CSP solver constraints tests:
   ```bash
   python test_solver.py
   ```
8. Run manual override constraint tests:
   ```bash
   python test_override.py
   ```
9. Start the Flask application:
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your web browser. Login with `admin` / `admin123`
   OR
   open the vercel link `code-sprint-1.vercel.app` in your web browser. Login with the same credentials as above

---

## Screenshots
*(Screenshots of the dashboard UI will be added here once built)*

---

## Features Progress Log

### Completed Features
- [x] Database Schema Design & 3NF tables creation
- [x] Database Triggers implementation to enforce business logic
- [x] Automation test script for database validations
- [x] Flask App core setup and routing framework
- [x] User Login, Logout, and Session Authentication handlers
- [x] Automation test script for session/auth validations
- [x] Custom Design System configuration matching DESIGN.md
- [x] Blueprint themed login and core dashboard interfaces
- [x] Faculty Management (Roster list, inline CRUD, split layout panel)
- [x] Classroom Management (Capacity list, inline CRUD, split layout panel)
- [x] Exam Schedule Management (Manual input, inline CRUD)
- [x] Bulk Excel spreadsheet upload and schedule parser (`openpyxl`)
- [x] Automatic Classroom & Faculty CSP Invigilation Solver
- [x] Automation test script for solver integration and constraints check
- [x] Manual override actions (Reassign, swap faculty, override AI allocations)
- [x] Manual override queue (`ManualChangesQueue` wrapping deque)
- [x] Conflict validation tests for overrides (`test_override.py`)
- [x] PDF & Excel Reports exporter
- [x] Audit Log visualizer interface

### Pending Features
*All initial features have been successfully implemented.*

---

## Next Steps
- Verify the user flows in the web interface
- Deploy and configure production parameters (e.g. secure session key, database backups)

