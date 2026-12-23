"""
Automated Tests for Task 5: Payment & Subscription Hardening (Prototype Flow)
-----------------------------------------------------------------------------
Verifies:
1. Pay button successfully activates the selected valid plan.
2. Repeated Pay requests do not corrupt subscription state (idempotency).
3. Invalid plan names are rejected safely with HTTP 400.
4. Missing required payment fields and malformed inputs are handled safely.
5. Unauthenticated payment requests are rejected according to session auth rules.
6. Existing subscription data remains compatible.
7. Payment endpoint errors do not expose secrets or API credentials.
8. Authenticated session user identity is strictly enforced (cannot spoof email).
"""

import base64
import hashlib
import hmac
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import db
import dashboard.app as dashboard_module
from dashboard.app import app, limiter, SUBSCRIPTIONS_FILE, CASHFREE_SECRET, _activate_subscription


class TestPaymentHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = True

    def setUp(self):
        limiter.reset()
        self.client = app.test_client()
        # Payment webhook contract tests use a deterministic Cashfree test
        # gateway response; no external network call is made.
        self._cashfree_patches = [
            patch.object(dashboard_module, "CASHFREE_APP_ID", "test-app-id"),
            patch.object(
                dashboard_module,
                "CASHFREE_SECRET",
                CASHFREE_SECRET or "test_secret_key_123",
            ),
            patch.object(
                dashboard_module._requests,
                "get",
                side_effect=self._mock_cashfree_order,
            ),
        ]
        for active_patch in self._cashfree_patches:
            active_patch.start()
        # Backup subscriptions file if present
        self._backup_subs = None
        if SUBSCRIPTIONS_FILE.exists():
            try:
                self._backup_subs = SUBSCRIPTIONS_FILE.read_text(encoding="utf-8")
            except Exception:
                pass

    def tearDown(self):
        for active_patch in reversed(getattr(self, "_cashfree_patches", [])):
            active_patch.stop()
        limiter.reset()
        if self._backup_subs is not None:
            try:
                SUBSCRIPTIONS_FILE.write_text(self._backup_subs, encoding="utf-8")
            except Exception:
                pass


    def _mock_cashfree_order(self, url, **kwargs):
        order_id = str(url).rstrip("/").split("/")[-1]
        order = db.get_order(order_id)
        if not order:
            response_data = {}
        else:
            response_data = {
                "order_status": "PAID",
                "order_currency": "INR",
                "order_amount": float(order.get("expected_amount", 75.0)),
                "customer_details": {
                    "customer_id": f"a_jent_{order.get('user_id', '')}"
                },
                "order_payment_details": {},
            }
        response = MagicMock()
        response.raise_for_status.return_value = None
        response.json.return_value = response_data
        return response

    def _get_csrf_token(self, client):
        res = client.get("/api/csrf-token")
        data = json.loads(res.data.decode("utf-8"))
        return data["csrf_token"]

    def _register_and_login(self, client, email, password="Password123!", name="Test User"):
        # Remove any leftover test user from previous runs to ensure test isolation
        users = db.load_users()
        if email in users:
            users.pop(email, None)
            try:
                with open(db.USERS_FILE, "w", encoding="utf-8") as f:
                    json.dump(users, f, indent=2, ensure_ascii=False)
            except Exception:
                pass

        token = self._get_csrf_token(client)
        res = client.post(
            "/api/auth/register",
            data=json.dumps({"name": name, "email": email, "password": password}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res.status_code, 200)
        return json.loads(res.data.decode("utf-8"))

    def test_pay_button_successfully_activates_selected_valid_plan(self):
        """Clicking Pay (POST /api/create-order) activates the selected valid plan for the prototype."""
        email = "pay_valid@example.com"
        self._register_and_login(self.client, email)

        # Initially on trial
        res_initial = self.client.get("/api/subscription-status")
        initial_data = json.loads(res_initial.data.decode("utf-8"))
        self.assertEqual(initial_data.get("plan"), "trial")

        # Click Pay button (/api/create-order)
        token = self._get_csrf_token(self.client)
        res_order = self.client.post(
            "/api/create-order",
            data=json.dumps({"plan": "monthly", "simulate": True}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res_order.status_code, 200)
        data = json.loads(res_order.data.decode("utf-8"))
        self.assertTrue(data.get("success"))
        self.assertTrue(data.get("simulated"))
        self.assertEqual(data.get("plan"), "monthly")

        # Verify active subscription status
        res_status = self.client.get("/api/subscription-status")
        status_data = json.loads(res_status.data.decode("utf-8"))
        self.assertTrue(status_data.get("active"))
        self.assertEqual(status_data.get("status"), "active")
        self.assertEqual(status_data.get("plan"), "monthly")
        self.assertGreaterEqual(status_data.get("days_left", 0), 30)

    def test_repeated_pay_requests_do_not_corrupt_subscription_state(self):
        """Repeated calls to Pay button or activation update state idempotently without duplicate records."""
        email = "idempotent_sub@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        # 1st Pay request
        res1 = self.client.post(
            "/api/create-order",
            data=json.dumps({"plan": "monthly", "simulate": True}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res1.status_code, 200)

        # 2nd Pay request
        res2 = self.client.post(
            "/api/create-order",
            data=json.dumps({"plan": "monthly", "simulate": True}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res2.status_code, 200)

        # 3rd Pay request
        res3 = self.client.post(
            "/api/create-order",
            data=json.dumps({"plan": "monthly", "simulate": True}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res3.status_code, 200)

        # Check subscriptions.json: exactly 1 active record for this email
        with open(SUBSCRIPTIONS_FILE, "r", encoding="utf-8") as f:
            subs = json.load(f)
        active_for_user = [
            s for s in subs.get("subscribers", [])
            if s.get("email") == email and s.get("status") == "active"
        ]
        self.assertEqual(len(active_for_user), 1)

        # Check user document in DB
        users = db.load_users()
        self.assertEqual(users[email]["subscription_status"], "active")
        self.assertEqual(users[email]["plan"], "monthly")

    def test_invalid_plan_is_rejected_safely(self):
        """Requesting an invalid plan returns HTTP 400 and preserves existing subscription."""
        email = "invalid_plan_user@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        # Attempt to order invalid plan
        res = self.client.post(
            "/api/create-order",
            data=json.dumps({"plan": "vip_unlimited_free"}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res.status_code, 400)
        data = json.loads(res.data.decode("utf-8"))
        self.assertIn("error", data)
        self.assertIn("Invalid plan requested", data["error"])

        # User's plan should still be trial, not activated
        res_status = self.client.get("/api/subscription-status")
        status_data = json.loads(res_status.data.decode("utf-8"))
        self.assertEqual(status_data.get("plan"), "trial")

    def test_missing_required_payment_fields_handled_safely(self):
        """Missing or malformed fields return HTTP 400 safely without crashing."""
        email = "fields_test@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        # 1. Missing order_id in /api/verify-payment
        res_missing = self.client.post(
            "/api/verify-payment",
            data=json.dumps({}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res_missing.status_code, 400)
        self.assertIn("order_id required", json.loads(res_missing.data.decode("utf-8"))["error"])

        # 2. Malformed order_id with path traversal / special characters
        res_malformed = self.client.post(
            "/api/verify-payment",
            data=json.dumps({"order_id": "../../etc/passwd"}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res_malformed.status_code, 400)
        self.assertIn("Invalid order_id format", json.loads(res_malformed.data.decode("utf-8"))["error"])

        # 3. Webhook with missing signature rejected with HTTP 400 safely
        res_webhook = self.client.post(
            "/api/payment-webhook",
            data=json.dumps({"data": {}}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(res_webhook.status_code, 400)
        self.assertIn("Webhook signature verification failed", json.loads(res_webhook.data.decode("utf-8"))["message"])

    def test_unauthenticated_payment_requests_rejected(self):
        """Unauthenticated clients cannot access or trigger payment endpoints."""
        token = self._get_csrf_token(self.client)

        # /api/create-order
        res_create = self.client.post(
            "/api/create-order",
            data=json.dumps({"plan": "monthly", "simulate": True}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res_create.status_code, 401)

        # /api/verify-payment
        res_verify = self.client.post(
            "/api/verify-payment",
            data=json.dumps({"order_id": "test_order"}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res_verify.status_code, 401)

        # /api/subscription-status
        res_status = self.client.get("/api/subscription-status")
        self.assertEqual(res_status.status_code, 401)

    def test_existing_subscription_data_remains_compatible(self):
        """Existing subscribers in subscriptions.json remain fully compatible."""
        existing_email = "existing_subscriber@example.com"
        db.create_user(existing_email, "Password123!", name="Existing Sub")

        # Activate directly simulating an existing record
        _activate_subscription(
            email=existing_email,
            name="Existing Sub",
            order_id="order_legacy_001",
            payment_id="pay_legacy_001",
            amount=75,
            plan="monthly",
        )

        # Log in and check subscription status
        client = app.test_client()
        token = self._get_csrf_token(client)
        client.post(
            "/api/auth/login",
            data=json.dumps({"email": existing_email, "password": "Password123!"}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )

        res_status = client.get("/api/subscription-status")
        self.assertEqual(res_status.status_code, 200)
        status_data = json.loads(res_status.data.decode("utf-8"))
        self.assertTrue(status_data.get("active"))
        self.assertEqual(status_data.get("plan"), "monthly")

    def test_payment_endpoint_errors_do_not_expose_secrets(self):
        """Cashfree communication failures return sanitized 502 without leaking secrets."""
        email = "leak_check@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        secret_marker = "SUPER_SECRET_LEAK_TOKEN_XYZ987"

        with patch("dashboard.app.CASHFREE_APP_ID", "CF_TEST_APP_ID"), \
             patch("dashboard.app.CASHFREE_SECRET", secret_marker), \
             patch("dashboard.app._requests.post", side_effect=Exception(f"Network error with key {secret_marker}")):

            res = self.client.post(
                "/api/create-order",
                data=json.dumps({"plan": "monthly"}),
                headers={"Content-Type": "application/json", "X-CSRFToken": token},
            )
            self.assertEqual(res.status_code, 502)
            raw_body = res.data.decode("utf-8")
            self.assertNotIn(secret_marker, raw_body)
            self.assertIn("Payment order creation failed", raw_body)

    def _generate_webhook_signature(self, raw_body_bytes: bytes, secret: str = None, timestamp: str = None) -> tuple[str, str]:
        if secret is None:
            secret = CASHFREE_SECRET or "test_secret_key_123"
        if timestamp is None:
            timestamp = str(int(time.time()))
        signed_payload = f"{timestamp}{raw_body_bytes.decode('utf-8')}"
        digest = hmac.new(secret.encode("utf-8"), signed_payload.encode("utf-8"), hashlib.sha256).digest()
        sig = base64.b64encode(digest).decode("utf-8")
        return timestamp, sig

    def test_verify_payment_enforces_authenticated_session_user_identity(self):
        """POST /api/verify-payment binds to authenticated session user and cannot activate arbitrary other emails."""
        user_a = "user_a_legit@example.com"
        user_b = "user_b_victim@example.com"

        self._register_and_login(self.client, user_a)
        users = db.load_users()
        if user_b in users:
            users.pop(user_b, None)
            with open(db.USERS_FILE, "w", encoding="utf-8") as f:
                json.dump(users, f, indent=2, ensure_ascii=False)
        db.create_user(user_b, "Password123!", name="User B")

        token = self._get_csrf_token(self.client)

        # User A creates a valid order first
        res_create = self.client.post(
            "/api/create-order",
            data=json.dumps({"plan": "monthly", "simulate": True}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res_create.status_code, 200)
        order_id = json.loads(res_create.data.decode("utf-8"))["order_id"]

        # User A tries to pass User B's email in verify request
        res = self.client.post(
            "/api/verify-payment",
            data=json.dumps({"order_id": order_id, "email": user_b}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res.status_code, 200)

        # Check DB: User A is activated, User B is untouched (still trial)
        users = db.load_users()
        self.assertEqual(users[user_a]["subscription_status"], "active")
        self.assertEqual(users[user_b]["subscription_status"], "trial")

    def test_verify_payment_wrong_order_ownership_rejected(self):
        """A user cannot verify or activate an order that belongs to another user."""
        user_a = "owner_a@example.com"
        user_b = "attacker_b@example.com"

        # User A creates an order
        self._register_and_login(self.client, user_a)
        token_a = self._get_csrf_token(self.client)
        res_create = self.client.post(
            "/api/create-order",
            data=json.dumps({"plan": "monthly", "simulate": True}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token_a},
        )
        self.assertEqual(res_create.status_code, 200)
        order_id_a = json.loads(res_create.data.decode("utf-8"))["order_id"]

        # User B logs in
        client_b = app.test_client()
        self._register_and_login(client_b, user_b)
        token_b = self._get_csrf_token(client_b)

        # User B attempts to verify User A's order
        res_attack = client_b.post(
            "/api/verify-payment",
            data=json.dumps({"order_id": order_id_a}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token_b},
        )
        self.assertEqual(res_attack.status_code, 403)
        self.assertIn("ownership mismatch", json.loads(res_attack.data.decode("utf-8"))["error"].lower())

    def test_cashfree_webhook_valid_signature_activates_subscription(self):
        """Cashfree webhook with valid HMAC-SHA256 signature successfully activates subscription."""
        email = "webhook_valid@example.com"
        self._register_and_login(self.client, email)
        order_id = "order_webhook_valid_01"
        order_doc = {
            "order_id": order_id,
            "user_id": db.load_users()[email]["user_id"],
            "email": email,
            "name": "Webhook User",
            "expected_amount": 75.0,
            "currency": "INR",
            "plan": "monthly",
            "status": "ACTIVE",
            "is_simulated": False,
        }
        db.save_order(order_doc)

        payload = {
            "data": {
                "order": {"order_id": order_id, "order_amount": 75.0, "order_currency": "INR"},
                "payment": {
                    "cf_payment_id": "cf_pay_valid_123",
                    "payment_status": "SUCCESS",
                    "payment_amount": 75.0,
                    "payment_currency": "INR",
                },
                "customer_details": {"customer_email": email, "customer_name": "Webhook User"},
            }
        }
        raw_body = json.dumps(payload).encode("utf-8")
        ts, sig = self._generate_webhook_signature(raw_body, secret=CASHFREE_SECRET)

        res_webhook = self.client.post(
            "/api/payment-webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "x-webhook-timestamp": ts,
                "x-webhook-signature": sig,
            },
        )
        self.assertEqual(res_webhook.status_code, 200)
        self.assertEqual(json.loads(res_webhook.data.decode("utf-8"))["status"], "ok")

        users = db.load_users()
        self.assertEqual(users[email]["subscription_status"], "active")
        self.assertEqual(users[email]["plan"], "monthly")

    def test_cashfree_webhook_invalid_signature_rejected(self):
        """Cashfree webhook with invalid HMAC signature is rejected with HTTP 400."""
        email = "webhook_invalid@example.com"
        self._register_and_login(self.client, email)

        payload = {
            "data": {
                "order": {"order_id": "order_fake_99", "order_amount": 75.0},
                "payment": {"payment_status": "SUCCESS", "payment_amount": 75.0, "payment_currency": "INR"},
                "customer_details": {"customer_email": email},
            }
        }
        raw_body = json.dumps(payload).encode("utf-8")
        ts = str(int(time.time()))

        res_webhook = self.client.post(
            "/api/payment-webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "x-webhook-timestamp": ts,
                "x-webhook-signature": "completely_invalid_signature_base64==",
            },
        )
        self.assertEqual(res_webhook.status_code, 400)
        data = json.loads(res_webhook.data.decode("utf-8"))
        self.assertEqual(data["status"], "error")
        self.assertIn("signature verification failed", data["message"].lower())

    def test_cashfree_webhook_missing_or_malformed_headers_rejected(self):
        """Cashfree webhook with missing or malformed signature/timestamp headers is rejected."""
        payload = json.dumps({"data": {}}).encode("utf-8")

        # 1. Missing timestamp
        res1 = self.client.post(
            "/api/payment-webhook",
            data=payload,
            headers={"Content-Type": "application/json", "x-webhook-signature": "some_sig"},
        )
        self.assertEqual(res1.status_code, 400)

        # 2. Missing signature
        res2 = self.client.post(
            "/api/payment-webhook",
            data=payload,
            headers={"Content-Type": "application/json", "x-webhook-timestamp": str(int(time.time()))},
        )
        self.assertEqual(res2.status_code, 400)

        # 3. Malformed timestamp
        res3 = self.client.post(
            "/api/payment-webhook",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-webhook-timestamp": "not-a-timestamp",
                "x-webhook-signature": "some_sig",
            },
        )
        self.assertEqual(res3.status_code, 400)

    def test_cashfree_webhook_expired_timestamp_replay_rejected(self):
        """Cashfree webhook with timestamp outside 300s tolerance window is rejected."""
        raw_body = json.dumps({"data": {}}).encode("utf-8")
        expired_ts = str(int(time.time()) - 600)  # 10 minutes old
        _, sig = self._generate_webhook_signature(raw_body, secret=CASHFREE_SECRET, timestamp=expired_ts)

        res = self.client.post(
            "/api/payment-webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "x-webhook-timestamp": expired_ts,
                "x-webhook-signature": sig,
            },
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("expired", json.loads(res.data.decode("utf-8"))["message"].lower())

    def test_webhook_unsupported_currency_rejected(self):
        """Webhook with currency other than INR is rejected and does not activate subscription."""
        email = "currency_check@example.com"
        self._register_and_login(self.client, email)
        order_id = "order_webhook_currency_01"
        order_doc = {
            "order_id": order_id,
            "user_id": db.load_users()[email]["user_id"],
            "email": email,
            "name": "Currency User",
            "expected_amount": 75.0,
            "currency": "INR",
            "plan": "monthly",
            "status": "ACTIVE",
            "is_simulated": False,
        }
        db.save_order(order_doc)

        payload = {
            "data": {
                "order": {"order_id": order_id, "order_amount": 75.0},
                "payment": {
                    "cf_payment_id": "cf_pay_usd",
                    "payment_status": "SUCCESS",
                    "payment_amount": 75.0,
                    "payment_currency": "USD",  # Unsupported currency
                },
                "customer_details": {"customer_email": email},
            }
        }
        raw_body = json.dumps(payload).encode("utf-8")
        ts, sig = self._generate_webhook_signature(raw_body, secret=CASHFREE_SECRET)

        res = self.client.post(
            "/api/payment-webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "x-webhook-timestamp": ts,
                "x-webhook-signature": sig,
            },
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("unsupported currency", json.loads(res.data.decode("utf-8"))["message"].lower())

        users = db.load_users()
        self.assertEqual(users[email]["subscription_status"], "trial")

    def test_webhook_incorrect_amount_rejected(self):
        """Webhook with mismatched payment amount is rejected and does not activate subscription."""
        email = "amount_check@example.com"
        self._register_and_login(self.client, email)
        order_id = "order_webhook_amount_01"
        order_doc = {
            "order_id": order_id,
            "user_id": db.load_users()[email]["user_id"],
            "email": email,
            "name": "Amount User",
            "expected_amount": 75.0,
            "currency": "INR",
            "plan": "monthly",
            "status": "ACTIVE",
            "is_simulated": False,
        }
        db.save_order(order_doc)

        payload = {
            "data": {
                "order": {"order_id": order_id, "order_amount": 75.0},
                "payment": {
                    "cf_payment_id": "cf_pay_cheap",
                    "payment_status": "SUCCESS",
                    "payment_amount": 5.0,  # Mismatched amount
                    "payment_currency": "INR",
                },
                "customer_details": {"customer_email": email},
            }
        }
        raw_body = json.dumps(payload).encode("utf-8")
        ts, sig = self._generate_webhook_signature(raw_body, secret=CASHFREE_SECRET)

        res = self.client.post(
            "/api/payment-webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "x-webhook-timestamp": ts,
                "x-webhook-signature": sig,
            },
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("mismatch", json.loads(res.data.decode("utf-8"))["message"].lower())

        users = db.load_users()
        self.assertEqual(users[email]["subscription_status"], "trial")

    def test_webhook_duplicate_idempotency(self):
        """Duplicate webhook events do not extend expiry date or duplicate subscription records."""
        email = "idempotent_webhook@example.com"
        self._register_and_login(self.client, email)
        order_id = "order_webhook_idem_01"
        order_doc = {
            "order_id": order_id,
            "user_id": db.load_users()[email]["user_id"],
            "email": email,
            "name": "Idempotent User",
            "expected_amount": 75.0,
            "currency": "INR",
            "plan": "monthly",
            "status": "ACTIVE",
            "is_simulated": False,
        }
        db.save_order(order_doc)

        payload = {
            "data": {
                "order": {"order_id": order_id, "order_amount": 75.0, "order_currency": "INR"},
                "payment": {
                    "cf_payment_id": "cf_pay_idem_1",
                    "payment_status": "SUCCESS",
                    "payment_amount": 75.0,
                    "payment_currency": "INR",
                },
                "customer_details": {"customer_email": email},
            }
        }
        raw_body = json.dumps(payload).encode("utf-8")
        ts, sig = self._generate_webhook_signature(raw_body, secret=CASHFREE_SECRET)

        # 1st Webhook delivery
        res1 = self.client.post(
            "/api/payment-webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "x-webhook-timestamp": ts,
                "x-webhook-signature": sig,
            },
        )
        self.assertEqual(res1.status_code, 200)

        users_first = db.load_users()
        initial_expires_at = users_first[email]["subscription_expires_at"]
        initial_subscribed_at = users_first[email]["subscribed_at"]

        # 2nd Duplicate Webhook delivery
        res2 = self.client.post(
            "/api/payment-webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "x-webhook-timestamp": ts,
                "x-webhook-signature": sig,
            },
        )
        self.assertEqual(res2.status_code, 200)

        users_second = db.load_users()
        self.assertEqual(users_second[email]["subscription_expires_at"], initial_expires_at)
        self.assertEqual(users_second[email]["subscribed_at"], initial_subscribed_at)

    def test_simulated_payment_blocked_in_production_mode(self):
        """Simulated payment order creation and verification are strictly forbidden in production."""
        email = "prod_sim_check@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        with patch("dashboard.app.IS_PRODUCTION", True):
            # 1. Attempt simulated order creation in production
            res_create = self.client.post(
                "/api/create-order",
                data=json.dumps({"plan": "monthly", "simulate": True}),
                headers={"Content-Type": "application/json", "X-CSRFToken": token},
            )
            self.assertEqual(res_create.status_code, 403)
            self.assertIn("not permitted in production", json.loads(res_create.data.decode("utf-8"))["error"].lower())

            # 2. Attempt simulated verification of pre-existing simulated order in production
            sim_order = {
                "order_id": "sim_prod_order_123",
                "user_id": db.load_users()[email]["user_id"],
                "email": email,
                "expected_amount": 75,
                "currency": "INR",
                "plan": "monthly",
                "is_simulated": True,
            }
            db.save_order(sim_order)

            res_verify = self.client.post(
                "/api/verify-payment",
                data=json.dumps({"order_id": "sim_prod_order_123"}),
                headers={"Content-Type": "application/json", "X-CSRFToken": token},
            )
            self.assertEqual(res_verify.status_code, 403)
            self.assertIn("not permitted in production", json.loads(res_verify.data.decode("utf-8"))["error"].lower())


if __name__ == "__main__":
    unittest.main()

