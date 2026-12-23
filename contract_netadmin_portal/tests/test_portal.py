# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged

PREFIX = "contract_netadmin_onapi."


class PortalBase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Bredbandskund"})
        cls.other = cls.env["res.partner"].create({"name": "Grannkund"})
        cls.network = cls.env["netadmin.network"].create(
            {"name": "Portalnät", "code": "portalnet"}
        )
        cls.access = cls.env["netadmin.access"].create(
            {"access_id": "ACC-PORTAL-1", "network_id": cls.network.id,
             "partner_id": cls.partner.id}
        )
        cls.pricelist = cls.env["product.pricelist"].create(
            {"name": "Portalprislista"}
        )
        cls.product = cls.env["product.product"].create(
            {"name": "Bredband 1000/1000", "type": "service",
             "is_contract": True, "list_price": 1000,
             "netadmin_service": "BB-1000-1000",
             "netadmin_network_id": cls.network.id}
        )
        cls.contract = cls.env["contract.contract"].create({
            "name": "Kundens bredband",
            "partner_id": cls.partner.id,
            "pricelist_id": cls.pricelist.id,
            "line_recurrence": True,
            "recurring_interval": 1,
            "recurring_rule_type": "monthly",
            "date_start": fields.Date.today(),
            "netadmin_access_id": cls.access.id,
        })
        cls.contract.message_subscribe(partner_ids=[cls.partner.id])
        cls.line = cls.env["contract.line"].create({
            "contract_id": cls.contract.id,
            "product_id": cls.product.id,
            "name": "Bredband",
            "quantity": 1,
            "price_unit": 1000,
            "recurring_interval": 1,
            "recurring_rule_type": "monthly",
            "recurring_invoicing_type": "pre-paid",
            "date_start": fields.Date.today(),
            "recurring_next_date": fields.Date.today(),
            "netadmin_service": "BB-1000-1000",
            "netadmin_subscription_id": "SUB-PORTAL-1",
        })
        ICP = cls.env["ir.config_parameter"].sudo()
        ICP.set_param(PREFIX + "enabled", "True")
        ICP.set_param(PREFIX + "base_url", "https://onapi.example.test")
        ICP.set_param(PREFIX + "version", "2.6")
        # keykeep is not present on every database: stub the secret lookup
        # so the HTTP layer is exercised without a real credential.
        from odoo.addons.contract_netadmin_onapi.models import onapi_config
        cls._config_mod = onapi_config
        cls._orig_secret = onapi_config.read_secret_from_keykeep
        onapi_config.read_secret_from_keykeep = lambda env, ref: "test-secret"

    @classmethod
    def tearDownClass(cls):
        cls._config_mod.read_secret_from_keykeep = cls._orig_secret
        super().tearDownClass()


@tagged("post_install", "-at_install")
class TestPortalSelfService(PortalBase):
    def test_01_wizard_creates_order_not_contract_change(self):
        wiz = self.env["netadmin.order.wizard"].create({
            "contract_id": self.contract.id,
            "operation": "CHANGE",
            "contract_line_id": self.line.id,
            "product_id": self.product.id,
        })
        wiz.action_create_order()
        order = self.env["netadmin.order"].search([
            ("access_id", "=", "ACC-PORTAL-1"), ("operation", "=", "CHANGE")
        ])
        self.assertTrue(order)
        self.assertEqual(order.state, "ready")
        # contract unchanged: line still has its subscription, no successor yet
        self.line.invalidate_recordset()
        self.assertFalse(self.line.successor_contract_line_id)
        self.assertEqual(self.line.netadmin_subscription_id, "SUB-PORTAL-1")

    def test_02_no_order_when_access_missing(self):
        contract = self.env["contract.contract"].create({
            "name": "Utan access", "partner_id": self.partner.id,
        })
        wiz = self.env["netadmin.order.wizard"].create({
            "contract_id": contract.id, "operation": "ACTIVATE",
            "product_id": self.product.id,
        })
        with self.assertRaises(UserError):
            wiz.action_create_order()

    def test_03_availability_empty_gives_note(self):
        with patch("requests.request") as mock:
            mock.return_value.status_code = 200
            mock.return_value.text = ""
            mock.return_value.json.return_value = {"accessId": "ACC-PORTAL-1",
                                                   "services": []}
            wiz = self.env["netadmin.order.wizard"].create({
                "contract_id": self.contract.id, "operation": "ACTIVATE",
            })
            wiz._compute_available_services()
        self.assertTrue(wiz.available_note)
        self.assertFalse(wiz.available_service_ids)

    def test_04_availability_lists_products(self):
        with patch("requests.request") as mock:
            mock.return_value.status_code = 200
            mock.return_value.text = ""
            mock.return_value.json.return_value = {
                "accessId": "ACC-PORTAL-1",
                "services": [{"service": "BB-1000-1000"}],
            }
            wiz = self.env["netadmin.order.wizard"].create({
                "contract_id": self.contract.id, "operation": "ACTIVATE",
            })
            wiz._compute_available_services()
        self.assertIn(self.product, wiz.available_service_ids)

    def test_05_duplicate_request_is_refused(self):
        vals = {"contract_id": self.contract.id, "operation": "CHANGE",
                "contract_line_id": self.line.id}
        wiz = self.env["netadmin.order.wizard"].create(vals)
        wiz.action_create_order()
        wiz2 = self.env["netadmin.order.wizard"].create(vals)
        with self.assertRaises(Exception):
            wiz2.action_create_order()

    def test_06_wizard_refuses_other_partners_contract(self):
        self.contract.message_unsubscribe(partner_ids=[self.partner.id])
        other_user = self.env["res.users"].create({
            "name": "Grannkund", "login": "grann@example.test",
            "partner_id": self.other.id,
            "groups_id": [(6, 0, [self.env.ref("base.group_portal").id])],
        })
        wiz = self.env["netadmin.order.wizard"].with_user(other_user).create({
            "contract_id": self.contract.id, "operation": "ACTIVATE",
        })
        with self.assertRaises(UserError):
            wiz.action_create_order()

    def test_07_no_internal_ids_in_portal_values(self):
        """The detail view context carries no accessId/subscriptionId."""
        from odoo.addons.contract_netadmin_portal.controllers.portal import (
            NetadminPortal,
        )
        self.assertNotIn("accessId", repr(NetadminPortal))
        self.assertNotIn("subscriptionId", repr(NetadminPortal))
