"""Integration checks for competing requests, time boundaries, and reminders."""

import os
import secrets
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend import app as mawid


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.object(mawid, "DB", Path(folder) / "schedule.sqlite3"))
        stack.enter_context(patch.object(mawid, "_attempts", {}))
        stack.enter_context(patch.object(mawid, "SECURE", False))
        stack.enter_context(
            patch.dict(
                os.environ,
                {
                    "MAWID_SEED_DEMO": "1",
                    "MAWID_ADMIN_EMAIL": "admin@example.com",
                    "MAWID_ADMIN_PASSWORD": secrets.token_urlsafe(24),
                    "MAWID_ORIGIN": "http://testserver",
                    "SMTP_HOST": "",
                },
            )
        )
        # Run one application lifespan, with a separate cookie jar for each customer.
        self.server = stack.enter_context(TestClient(mawid.app))
        self.clients = []
        for i in range(2):
            client = TestClient(mawid.app)
            stack.callback(client.close)
            response = client.post(
                "/api/auth/register",
                json={
                    "name": f"Customer {i}",
                    "email": f"customer-{i}@example.com",
                    "password": secrets.token_urlsafe(24),
                },
            )
            self.assertEqual(response.status_code, 200)
            self.clients.append(client)

        catalog = self.server.get("/api/catalog").json()
        config = catalog["settings"]
        self.service = next(s for s in catalog["services"] if s["duration"] == 45)
        self.staff_id = next(
            a["staff_id"] for a in catalog["assignments"] if a["service_id"] == self.service["id"]
        )
        date = datetime.now(ZoneInfo(config["timezone"])).date() + timedelta(days=2)
        while str(date.weekday()) not in config["days"].split(","):
            date += timedelta(days=1)
        self.details = {"service_id": self.service["id"], "staff_id": self.staff_id}
        self.slots = self.server.get(
            "/api/slots", params={**self.details, "day": date.isoformat()}
        ).json()["slots"]
        self.assertGreaterEqual(len(self.slots), 4)

    def book(self, client, index):
        return client.post(
            "/api/appointments",
            json={**self.details, "start_at": self.slots[index]["start_at"]},
        )

    def test_concurrent_requests_and_adjacent_slot(self):
        gate = threading.Barrier(2, timeout=10)

        def compete(client):
            gate.wait()
            return self.book(client, 0).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(compete, self.clients))
        self.assertCountEqual(codes, [201, 409])
        second = self.clients[codes.index(409)]
        # Starting 30 minutes into a 45-minute appointment overlaps it.
        self.assertEqual(self.book(second, 2).status_code, 409)
        # Starting at the exact end of that appointment is allowed.
        self.assertEqual(self.book(second, 3).status_code, 201)

    def test_repeated_reminder_scan(self):
        customer = self.clients[0]
        booking = self.book(customer, 0)
        self.assertEqual(booking.status_code, 201)
        with mawid.db(write=True) as db:
            db.execute("UPDATE settings SET reminder_hours = 168 WHERE id = 1")
        mawid.reminders()
        mawid.reminders()
        notifications = customer.get("/api/notifications").json()
        reminders = [n for n in notifications if n["kind"] == "reminder"]
        self.assertEqual([n["appointment_id"] for n in reminders], [booking.json()["id"]])
