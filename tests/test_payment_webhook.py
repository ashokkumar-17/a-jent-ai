"""Focused tests for verified Cashfree webhook processing."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import dashboard.app as dashboard_module


def _payload(order_id="order_123"):
    return {
        "type": "PAYMENT_SUCCESS_WEBHOOK",
        "data": {
            "order": {"order_id": order_id},
            "payment": {"cf_payment_id": "payment_123", "payment_status": "SUCCESS"},
        },
    }


def test_webhook_rejects_invalid_signature(monkeypatch):
    client = dashboard_module.app.test_client()
    monkeypatch.setattr(
        dashboard_module, "verify_cashfree_signature",
        lambda *args: (False, "signature mismatch"),
    )
    response = client.post(
        "/api/payment-webhook",
        data=json.dumps(_payload()),
        content_type="application/json",
    )
    assert response.status_code == 400


def test_webhook_acknowledges_signed_non_payment_event(monkeypatch):
    client = dashboard_module.app.test_client()
    monkeypatch.setattr(
        dashboard_module, "verify_cashfree_signature",
        lambda *args: (True, "valid"),
    )
    response = client.post(
        "/api/payment-webhook",
        data=json.dumps({"data": {}}),
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_webhook_verifies_gateway_order_before_activation(monkeypatch):
    client = dashboard_module.app.test_client()
    order = {
        "order_id": "order_123",
        "user_id": "user_1",
        "email": "user@example.com",
        "name": "User",
        "plan": "monthly",
        "expected_amount": 75,
        "status": "ACTIVE",
    }
    gateway_data = {
        "order_status": "PAID",
        "order_currency": "INR",
        "order_amount": 75,
        "customer_details": {"customer_id": "a_jent_user_1"},
        "order_payment_details": {"payment_id": "payment_123"},
    }
    gateway_response = SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: gateway_data,
    )
    activate = Mock()
    saved = Mock()

    monkeypatch.setattr(
        dashboard_module, "verify_cashfree_signature",
        lambda *args: (True, "valid"),
    )
    monkeypatch.setattr(dashboard_module, "CASHFREE_APP_ID", "test-app")
    monkeypatch.setattr(dashboard_module, "CASHFREE_SECRET", "test-secret")
    monkeypatch.setattr(dashboard_module.db, "get_order", lambda order_id: order)
    monkeypatch.setattr(dashboard_module.db, "save_order", saved)
    monkeypatch.setattr(dashboard_module, "_activate_subscription", activate)
    monkeypatch.setattr(
        dashboard_module._requests, "get",
        lambda *args, **kwargs: gateway_response,
    )

    response = client.post(
        "/api/payment-webhook",
        data=json.dumps(_payload()),
        content_type="application/json",
    )
    assert response.status_code == 200
    activate.assert_called_once_with(
        email="user@example.com",
        name="User",
        order_id="order_123",
        payment_id="payment_123",
        amount=75.0,
        user_id="user_1",
        plan="monthly",
    )
    assert order["status"] == "PAID"
    assert order["processed_payment_ids"] == ["payment_123"]
    saved.assert_called_once_with(order)


def test_webhook_duplicate_paid_order_is_idempotently_acknowledged(monkeypatch):
    client = dashboard_module.app.test_client()
    order = {"order_id": "order_123", "status": "PAID"}
    gateway_call = Mock()
    monkeypatch.setattr(
        dashboard_module, "verify_cashfree_signature",
        lambda *args: (True, "valid"),
    )
    monkeypatch.setattr(dashboard_module.db, "get_order", lambda order_id: order)
    monkeypatch.setattr(dashboard_module._requests, "get", gateway_call)

    response = client.post(
        "/api/payment-webhook",
        data=json.dumps(_payload()),
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.get_json()["duplicate"] is True
    gateway_call.assert_not_called()
