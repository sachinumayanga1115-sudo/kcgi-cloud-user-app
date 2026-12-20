"""
test_app.py
Local verification tests for the Dockerized Flask + SQLite web app (Lecture 11).
"""

import unittest
from app import app


class TestCloudUserApp(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_01_health_endpoint(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "UP")
        self.assertEqual(data["database"], "SQLite")

    def test_02_homepage_renders(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"KCGI Cloud User Service", res.data)

    def test_03_crud_users(self):
        r1 = self.client.post("/api/users", json={"username": "azure_test_u", "full_name": "Azure Test", "role": "user"})
        self.assertEqual(r1.status_code, 201)
        uid = r1.get_json()["user"]["id"]

        r2 = self.client.get("/api/users")
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(any(u["id"] == uid for u in r2.get_json()["users"]))

        r3 = self.client.delete(f"/api/users/{uid}")
        self.assertEqual(r3.status_code, 200)

    def test_04_404_handler(self):
        res = self.client.get("/nonexistent-path")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.get_json()["error"], "Not found")


if __name__ == "__main__":
    unittest.main(verbosity=2)
