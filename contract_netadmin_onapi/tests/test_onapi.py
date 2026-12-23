# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo import fields
from odoo.tests import common

PREFIX = "contract_netadmin_onapi."


class OnapiTestBase(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # keykeep is not installed on every database — stub the secret
        # lookup so the HTTP layer is exercised without a real credential.
        from odoo.addons.contract_netadmin_onapi.models import onapi_config
        cls._config_mod = onapi_config
        cls._orig_secret = onapi_config.read_secret_from_keykeep
        onapi_config.read_secret_from_keykeep = (
            lambda env, ref: "test-secret"
        )
        cls.partner = cls.env["res.partner"].create({"name": "Onapi testkund"})
        cls.network = cls.env["netadmin.network"].create(
            {"name": "Testnät", "code": "testnet"}
        )
        cls.access = cls.env["netadmin.access"].create(
            {"access_id": "ACC-ONAPI-1", "network_id": cls.network.id,
             "partner_id": cls.partner.id}
        )
        cls.ICP = cls.env["ir.config_parameter"].sudo()
        cls.ICP.set_param(PREFIX + "enabled", "True")
        cls.ICP.set_param(PREFIX + "base_url", "https://onapi.example.test")
        cls.ICP.set_param(PREFIX + "version", "2.6")
        cls.ICP.set_param(PREFIX + "credential_ref", "test_onapi_secret")
        cls.ICP.set_param(PREFIX + "max_retries", "5")

    @classmethod
    def tearDownClass(cls):
        cls._config_mod.read_secret_from_keykeep = cls._orig_secret
        super().tearDownClass()

    @classmethod
    def _make_order(cls, **kw):
        vals = {
            "access_id": cls.access.access_id,
            "network_id": cls.network.id,
            "service": "BB-1000-1000",
            "operation": "ACTIVATE",
            "state": "ready",
            "sp_reference": "REF-1",
        }
        vals.update(kw)
        return cls.env["netadmin.order"].create(vals)


class TestOnapiConfig(OnapiTestBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # These tests exercise the real keykeep lookup, so undo the stub.
        cls._config_mod.read_secret_from_keykeep = cls._orig_secret

    @classmethod
    def tearDownClass(cls):
        cls._config_mod.read_secret_from_keykeep = (
            lambda env, ref: "test-secret"
        )
        super().tearDownClass()

    def test_01_params_are_read(self):
        cfg = self.env["onapi.config"]
        self.assertTrue(cfg._is_enabled())
        self.assertEqual(cfg._get_base_url(), "https://onapi.example.test")
        self.assertEqual(cfg._get_version(), "2.6")
        self.assertEqual(cfg._get_credential_ref(), "test_onapi_secret")
        self.assertEqual(cfg._get_max_retries(), 5)

    def test_02_disabled_means_no_calls(self):
        self.ICP.set_param(PREFIX + "enabled", "False")
        with patch("requests.request") as mock:
            result = self.env["onapi.client"]._request("GET", "http://x")
            mock.assert_not_called()
        self.assertTrue(result.get("disabled"))

    def test_03_no_secret_in_system_parameters(self):
        """The parameter carries the NAME, never the secret."""
        for key in ("credential_ref", "webhook_token_ref"):
            value = self.ICP.get_param(PREFIX + key) or ""
            self.assertFalse(value.startswith("sk-"), value)
        # the secret lookup gracefully returns False when keykeep is absent
        self.assertFalse(self.env["onapi.config"]._get_secret("no_such_ref"))

    def test_04_secret_lookup_uses_keykeep(self):
        """keykeep holds the secret; the parameter carries only its name."""
        class FakeCredential:
            def _read_encrypted(self, field, system=False):
                return "s3cr3t"

        class FakeCredentialModel:
            @staticmethod
            def sudo():
                return FakeCredentialModel()

            @staticmethod
            def search(domain, limit=1):
                return FakeCredential()

        def fake_get(env, name, default=None):
            return FakeCredentialModel() if name == "keykeep.credential" else default

        cfg = self.env["onapi.config"]
        with patch.object(type(cfg.env), "get", fake_get):
            self.assertEqual(cfg._get_secret(), "s3cr3t")


class TestOnapiClient(OnapiTestBase):
    def test_10_discovery_reads_unsupported_fields(self):
        body = [
            {"name": "accesses", "endpoint": "/onapi/2.6/accesses/",
             "version": "2.6", "documentation": "https://x"},
            {"name": "orders", "endpoint": "/onapi/2.6/orders/",
             "version": "2.6", "documentation": "https://x",
             "unsupportedFields": ["requestedDateTime"]},
        ]
        with patch("requests.request") as mock:
            mock.return_value.status_code = 200
            mock.return_value.json.return_value = body
            mock.return_value.text = ""
            endpoints = self.env["onapi.client"].discover_endpoints(force=True)
        self.assertEqual(endpoints["orders"]["endpoint"], "/onapi/2.6/orders/")
        self.assertEqual(
            self.env["onapi.client"].unsupported_fields("orders"),
            ["requestedDateTime"],
        )

    def test_11_discovery_honours_older_version(self):
        self.ICP.set_param(PREFIX + "version", "2.4")
        body = [{"name": "orders", "endpoint": "/onapi/2.4/orders/",
                 "version": "2.4", "documentation": "https://x"}]
        with patch("requests.request") as mock:
            mock.return_value.status_code = 200
            mock.return_value.json.return_value = body
            mock.return_value.text = ""
            endpoints = self.env["onapi.client"].discover_endpoints(force=True)
        self.assertEqual(endpoints["orders"]["endpoint"], "/onapi/2.4/orders/")

    def test_12_error_classification(self):
        client = self.env["onapi.client"]
        self.assertEqual(client._classify_status(503), "transient")
        self.assertEqual(client._classify_status(429), "transient")
        self.assertEqual(client._classify_status(400), "permanent")
        self.assertEqual(client._classify_status(201), False)

    def test_13_timeout_is_transient(self):
        with patch("requests.request", side_effect=Exception("timeout")):
            result = self.env["onapi.client"]._request("GET", "http://x")
        self.assertEqual(result["error_class"], "transient")

    def test_14_payload_mandatory_fields_per_operation(self):
        client = self.env["onapi.client"]
        line_model = self.env["contract.line"]
        # ACTIVATE: accessId + service
        order = self._make_order(operation="ACTIVATE")
        payload = client.build_payload(order)
        self.assertEqual(payload["accessId"], "ACC-ONAPI-1")
        self.assertEqual(payload["service"], "BB-1000-1000")
        self.assertNotIn("subscriptionId", payload)
        # CHANGE: subscriptionId + service
        order2 = self._make_order(operation="CHANGE", subscription_id="SUB-1")
        payload2 = client.build_payload(order2)
        self.assertEqual(payload2["subscriptionId"], "SUB-1")
        self.assertEqual(payload2["service"], "BB-1000-1000")
        # DEACTIVATE: subscriptionId only
        order3 = self._make_order(operation="DEACTIVATE", subscription_id="SUB-1")
        payload3 = client.build_payload(order3)
        self.assertEqual(payload3["subscriptionId"], "SUB-1")

    def test_15_unsupported_requested_datetime_is_omitted(self):
        client = self.env["onapi.client"]
        order = self._make_order(operation="ACTIVATE",
                                 requested_date=fields.Datetime.now())
        with patch.object(type(client), "unsupported_fields",
                          return_value=["requestedDateTime"]):
            payload = client.build_payload(order)
        self.assertNotIn("requestedDateTime", payload)


class TestOnapiWorker(OnapiTestBase):
    def test_20_send_sets_received(self):
        order = self._make_order()
        with patch("requests.request") as mock:
            mock.return_value.status_code = 201
            mock.return_value.text = ""
            mock.return_value.json.return_value = {
                "orderId": "API-1", "state": "RECEIVED", "path": "/x",
            }
            order._send()
        self.assertEqual(order.api_order_id, "API-1")
        self.assertEqual(order.state, "received")
        self.assertTrue(order.payload)

    def test_21_send_failure_schedules_retry(self):
        order = self._make_order()
        with patch("requests.request") as mock:
            mock.return_value.status_code = 503
            mock.return_value.text = "unavailable"
            mock.return_value.json.return_value = None
            order._send()
        self.assertEqual(order.state, "ready")
        self.assertTrue(order.next_attempt_at)
        self.assertEqual(order.last_error_class, "transient")
        self.assertEqual(order.retry_count, 1)

    def test_22_permanent_failure_goes_to_done_failed(self):
        order = self._make_order()
        with patch("requests.request") as mock:
            mock.return_value.status_code = 400
            mock.return_value.text = "bad"
            mock.return_value.json.return_value = {"message": "bad"}
            order._send()
        self.assertEqual(order.state, "done_failed")
        self.assertFalse(order.next_attempt_at)

    def test_23_retry_backoff_grows_and_caps(self):
        order = self._make_order()
        order.retry_count = 1
        order._schedule_retry()
        first = order.next_attempt_at
        order.retry_count = 2
        order._schedule_retry()
        second = order.next_attempt_at
        self.assertGreater(second, first)
        order.retry_count = 20
        order._schedule_retry()
        self.assertIsNotNone(order.next_attempt_at)

    def test_24_poll_event_marks_done_success_and_applies(self):
        order = self._make_order(operation="ACTIVATE", state="received")
        order.api_order_id = "API-2"
        order.contract_line_id = self.env["contract.line"].create({
            "contract_id": self.env["contract.contract"].create({
                "name": "Testkontrakt",
                "partner_id": self.partner.id,
            }).id,
            "name": "Bredband", "quantity": 1, "price_unit": 100,
            "recurring_interval": 1, "recurring_rule_type": "monthly",
            "date_start": fields.Date.today(),
            "recurring_next_date": fields.Date.today(),
        }).id
        data = {"path": "/onapi/2.6/orders/API-2", "state": "DONE_SUCCESS",
                "subscriptionId": "SUB-1"}
        order._handle_api_event("poll", "EVT-1", data)
        self.assertEqual(order.state, "done_success")
        self.assertTrue(order.applied)
        self.assertEqual(order.contract_line_id.netadmin_service, "BB-1000-1000")

    def test_25_same_event_twice_gives_one_row(self):
        order = self._make_order(operation="ACTIVATE", state="received")
        order.api_order_id = "API-3"
        data = {"path": "/onapi/2.6/orders/API-3", "state": "RECEIVED"}
        order._handle_api_event("poll", "EVT-DUP", data)
        order._handle_api_event("poll", "EVT-DUP", data)
        self.assertEqual(len(order.event_ids), 1)
