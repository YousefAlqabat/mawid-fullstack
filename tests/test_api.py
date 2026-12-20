import os, tempfile, unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from backend import app as m


class SystemTests(unittest.TestCase):
    def test_booking_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            m.DB = Path(tmp) / "test.sqlite3"
            os.environ["MAWID_ADMIN_PASSWORD"] = "Test-Admin-Password-123"
            os.environ["MAWID_SEED_DEMO"] = "1"
            with (
                TestClient(m.app) as admin,
                TestClient(m.app) as customer,
                TestClient(m.app) as other,
                TestClient(m.app) as employee,
            ):
                self.assertEqual(admin.get("/api/health").json()["database"], "sqlite")
                self.assertEqual(admin.get("/api/appointments").status_code, 401)
                self.assertEqual(
                    admin.post(
                        "/api/auth/login",
                        json={"email": "admin@mawid.local", "password": "Test-Admin-Password-123"},
                    ).status_code,
                    200,
                )
                for client, email in [
                    (customer, "customer@example.com"),
                    (other, "other@example.com"),
                ]:
                    self.assertEqual(
                        client.post(
                            "/api/auth/register",
                            json={
                                "name": "Test customer",
                                "email": email,
                                "password": "Test-Customer-123",
                                "phone": "123",
                            },
                        ).status_code,
                        200,
                    )
                self.assertEqual(customer.get("/api/customers").status_code, 403)
                self.assertEqual(
                    customer.post(
                        "/api/services",
                        json={
                            "name": "Test",
                            "category": "Test",
                            "description": "Test",
                            "duration": 30,
                            "price": 100,
                        },
                    ).status_code,
                    403,
                )
                cat = admin.get("/api/catalog").json()
                sid = cat["services"][0]["id"]
                st = cat["staff"][0]["id"]
                st2 = cat["staff"][1]["id"]
                day = datetime.now(timezone.utc).date() + timedelta(days=1)
                while str(day.weekday()) not in cat["settings"]["days"].split(","):
                    day += timedelta(days=1)
                slot = customer.get(
                    "/api/slots", params={"service_id": sid, "staff_id": st, "day": str(day)}
                ).json()["slots"][0]["start_at"]
                data = {"service_id": sid, "staff_id": st, "start_at": slot, "notes": "Test"}
                r = customer.post("/api/appointments", json=data)
                self.assertEqual(r.status_code, 201, r.text)
                aid = r.json()["id"]
                self.assertEqual(other.post("/api/appointments", json=data).status_code, 409)
                self.assertEqual(
                    customer.post("/api/appointments", json={**data, "staff_id": st2}).status_code,
                    409,
                )
                self.assertEqual(other.get("/api/appointments").json(), [])
                self.assertEqual(
                    other.patch(
                        f"/api/appointments/{aid}/status", json={"status": "cancelled"}
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    customer.patch(
                        f"/api/appointments/{aid}/status", json={"status": "confirmed"}
                    ).status_code,
                    422,
                )
                self.assertEqual(
                    admin.patch(
                        f"/api/appointments/{aid}/status", json={"status": "confirmed"}
                    ).status_code,
                    200,
                )
                self.assertEqual(customer.get("/api/appointments").json()[0]["status"], "confirmed")
                self.assertGreaterEqual(len(customer.get("/api/notifications").json()), 2)
                self.assertEqual(customer.post("/api/notifications/read").status_code, 200)
                self.assertTrue(
                    all(x["is_read"] for x in customer.get("/api/notifications").json())
                )
                staff = admin.get("/api/staff").json()[0]
                staff["password"] = "Test-Employee-123"
                self.assertEqual(admin.put(f"/api/staff/{st}", json=staff).status_code, 200)
                self.assertEqual(
                    employee.post(
                        "/api/auth/login",
                        json={"email": staff["email"], "password": staff["password"]},
                    ).status_code,
                    200,
                )
                self.assertEqual(employee.get("/api/appointments").json()[0]["id"], aid)
                self.assertEqual(employee.get("/api/staff").status_code, 403)
                slot2 = customer.get(
                    "/api/slots", params={"service_id": sid, "staff_id": st, "day": str(day)}
                ).json()["slots"][-1]["start_at"]
                self.assertEqual(
                    customer.put(
                        f"/api/appointments/{aid}", json={**data, "start_at": slot2}
                    ).status_code,
                    200,
                )
                self.assertEqual(customer.get("/api/appointments").json()[0]["status"], "pending")
                self.assertEqual(
                    customer.patch(
                        f"/api/appointments/{aid}/status", json={"status": "cancelled"}
                    ).status_code,
                    200,
                )
                self.assertEqual(other.post("/api/appointments", json=data).status_code, 201)
                self.assertEqual(admin.get("/api/admin/audit").status_code, 200)
                self.assertEqual(customer.post("/api/auth/logout").status_code, 200)
                self.assertEqual(customer.get("/api/auth/me").status_code, 401)
            with m.db() as c:
                self.assertEqual(c.execute("SELECT count(*) FROM appointments").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
