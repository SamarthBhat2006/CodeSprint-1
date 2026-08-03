import os
os.environ["DB_FILE"] = "test_database.db"
import unittest
from app import app, DB_FILE
from db_init import initialize_database
import os

class FlaskAuthTestCase(unittest.TestCase):
    def setUp(self):
        # Always re-initialize database to ensure clean state
        if os.path.exists(DB_FILE):
            os.remove(DB_FILE)
        initialize_database()
        
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        self.client = app.test_client()

    def test_anonymous_redirect(self):
        """Test that unauthenticated requests redirect to login."""
        response = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_login_success(self):
        """Test logging in with seeded credentials."""
        response = self.client.post("/login", data={
            "username": "admin",
            "password": "admin123"
        }, follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        # Should redirect to dashboard
        self.assertIn("/dashboard", response.headers["Location"])

    def test_login_failure(self):
        """Test logging in with incorrect credentials."""
        response = self.client.post("/login", data={
            "username": "admin",
            "password": "wrongpassword"
        }, follow_redirects=True)
        # Should remain on login page and display error
        self.assertIn(b"Invalid username or password", response.data)

    def test_logout(self):
        """Test logging out clears the session."""
        # Log in first
        with self.client:
            self.client.post("/login", data={
                "username": "admin",
                "password": "admin123"
            })
            # Check session
            from flask import session
            self.assertEqual(session.get("username"), "admin")
            
            # Log out
            self.client.get("/logout")
            self.assertNotIn("username", session)

    def test_api_stats(self):
        """Test that api stats endpoint returns correct database counts."""
        with self.client:
            self.client.post("/login", data={
                "username": "admin",
                "password": "admin123"
            })
            
            response = self.client.get("/api/stats")
            self.assertEqual(response.status_code, 200)
            data = response.get_json()
            self.assertIn("faculty_count", data)
            self.assertIn("rooms_count", data)
            self.assertIn("exams_count", data)
            self.assertIn("allocations_count", data)

if __name__ == "__main__":
    unittest.main()
