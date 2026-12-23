# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import common


class TestNetadminBase(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "DJ Data testkund"})
        cls.network = cls.env["netadmin.network"].create(
            {"name": "Utsikt/Vökby", "code": "utsikt"}
        )
        cls.access = cls.env["netadmin.access"].create(
            {
                "access_id": "ACC-TEST-1",
                "network_id": cls.network.id,
                "partner_id": cls.partner.id,
            }
        )
        cls.pricelist = cls.env["product.pricelist"].create(
            {"name": "Bredband prislista"}
        )
        cls.product = cls._make_product("Bredband 1000/1000", "BB-1000-1000", 1000)
        cls.contract = cls.env["contract.contract"].create(
            {
                "name": "DJ Data bredband",
                "partner_id": cls.partner.id,
                "pricelist_id": cls.pricelist.id,
                "line_recurrence": True,
                "recurring_interval": 1,
                "recurring_rule_type": "monthly",
                "date_start": fields.Date.today(),
                "netadmin_access_id": cls.access.id,
            }
        )

    @classmethod
    def _make_product(cls, name, service, price):
        product = cls.env["product.product"].create(
            {
                "name": name,
                "type": "service",
                "is_contract": True,
                "list_price": price,
                "netadmin_service": service,
                "netadmin_network_id": cls.network.id,
            }
        )
        cls.env["product.pricelist.item"].create(
            {
                "pricelist_id": cls.pricelist.id,
                "product_id": product.id,
                "compute_price": "fixed",
                "fixed_price": price,
            }
        )
        return product

    @classmethod
    def _make_line(cls, start=False, service="BB-1000-1000", product=None):
        start = start or fields.Date.today()
        return cls.env["contract.line"].create(
            {
                "contract_id": cls.contract.id,
                "product_id": (product or cls.product).id,
                "name": "Bredband",
                "quantity": 1,
                "uom_id": (product or cls.product).uom_id.id,
                "recurring_interval": 1,
                "recurring_rule_type": "monthly",
                "recurring_invoicing_type": "pre-paid",
                "date_start": start,
                "recurring_next_date": start,
                "netadmin_service": service,
            }
        )

    @classmethod
    def _make_order(cls, operation="ACTIVATE", line=None, service="BB-1000-1000",
                    **kw):
        vals = {
            "access_id": cls.access.access_id,
            "network_id": cls.network.id,
            "service": service,
            "operation": operation,
            "state": "ready",
            "contract_line_id": line.id if line else False,
            "product_id": cls.product.id,
        }
        vals.update(kw)
        return cls.env["netadmin.order"].create(vals)


class TestNetadminModels(TestNetadminBase):
    def test_01_order_fields(self):
        """Design D3: the order carries every queue field."""
        order = self._make_order()
        self.assertEqual(order.access_id, "ACC-TEST-1")
        self.assertEqual(order.service, "BB-1000-1000")
        self.assertEqual(order.operation, "ACTIVATE")
        self.assertEqual(order.state, "ready")
        self.assertTrue(order.idempotency_key)
        self.assertEqual(order.retry_count, 0)
        self.assertFalse(order.api_order_id)
        order.write({"retry_count": 3, "last_error": "timeout",
                     "next_attempt_at": fields.Datetime.now()})
        self.assertEqual(order.retry_count, 3)
        self.assertEqual(order.last_error, "timeout")

    def test_02_event_append_only(self):
        order = self._make_order()
        event = order._add_event("response", state="RECEIVED",
                                 raw={"orderId": "abc"})
        self.assertTrue(event.id)
        with self.assertRaises(UserError):
            event.write({"state": "DONE_SUCCESS"})
        with self.assertRaises(UserError):
            event.unlink()

    def test_03_idempotency_key_unique(self):
        self._make_order()
        key = self.env["netadmin.order"].search([], limit=1).idempotency_key
        with self.assertRaises(Exception):
            self.env["netadmin.order"].create(
                {
                    "access_id": "ACC-TEST-1",
                    "service": "BB-1000-1000",
                    "operation": "ACTIVATE",
                    "state": "draft",
                    "idempotency_key": key,
                }
            )

    def test_04_one_open_order_per_line_and_operation(self):
        line = self._make_line()
        self._make_order("CHANGE", line=line, service="BB-1000-1000")
        with self.assertRaises(ValidationError):
            self._make_order("CHANGE", line=line, service="BB-1000-1000")

    def test_05_contract_fields(self):
        self.assertEqual(self.contract.netadmin_access_id, self.access)
        self.assertEqual(self.contract.netadmin_network_id, self.network)
        self.assertTrue(self.contract.netadmin_order_count == 0)
        order = self._make_order(line=self._make_line())
        self.contract.invalidate_recordset()
        self.assertEqual(self.contract.netadmin_order_count, 1)
        action = self.contract.action_show_netadmin_orders()
        self.assertEqual(action["domain"], [("contract_id", "=", self.contract.id)])

    def test_06_product_fields(self):
        self.assertEqual(self.product.netadmin_service, "BB-1000-1000")
        self.assertEqual(self.product.netadmin_network_id, self.network)
        self.assertTrue(self.product.is_contract)


class TestNetadminApply(TestNetadminBase):
    def test_10_activate_sets_line_reference(self):
        line = self._make_line(service="")
        order = self._make_order(
            line=line, state="done_success",
            subscription_id="SUB-1",
            sp_subscription_id="OUR-1",
            sp_reference="REF-1",
        )
        order._apply()
        self.assertEqual(line.netadmin_service, "BB-1000-1000")
        self.assertEqual(line.netadmin_subscription_id, "SUB-1")
        self.assertEqual(line.netadmin_sp_subscription_id, "OUR-1")
        self.assertEqual(line.netadmin_sp_reference, "REF-1")

    def test_11_apply_is_idempotent(self):
        line = self._make_line(service="")
        order = self._make_order(line=line, state="done_success",
                                 subscription_id="SUB-1")
        order._apply()
        self.assertTrue(order.applied)
        before = len(self.contract.contract_line_ids)
        order._apply()  # second time must do nothing
        self.assertEqual(len(self.contract.contract_line_ids), before)

    def test_12_change_stops_old_and_plans_successor(self):
        today = fields.Date.today()
        old = self._make_line(start=today, service="BB-100-100",
                              product=self._make_product("Bredband 100", "BB-100-100", 100))
        old.write({"netadmin_subscription_id": "SUB-9"})
        new_product = self._make_product("Bredband 1000", "BB-1000-1000", 1000)
        change_date = today + relativedelta(days=10)
        order = self._make_order(
            "CHANGE", line=old, service="BB-1000-1000",
            state="done_success", delivered_date=change_date,
            subscription_id="SUB-9", product_id=new_product.id,
        )
        order._apply()
        old.invalidate_recordset()
        self.assertTrue(old.successor_contract_line_id)
        new = old.successor_contract_line_id
        self.assertEqual(new.netadmin_service, "BB-1000-1000")
        self.assertEqual(new.netadmin_subscription_id, "SUB-9")
        self.assertEqual(new.date_start, change_date)
        self.assertEqual(old.date_end, change_date - relativedelta(days=1))
        self.assertEqual(new.predecessor_contract_line_id, old)
        self.assertEqual(new.product_id, new_product)

    def test_13_deactivate_stops_line(self):
        today = fields.Date.today()
        line = self._make_line(start=today - relativedelta(days=5))
        stop_date = today + relativedelta(days=45)
        order = self._make_order("DEACTIVATE", line=line,
                                 state="done_success", delivered_date=stop_date)
        order._apply()
        line.invalidate_recordset()
        self.assertEqual(line.date_end, stop_date)

    def test_14_suspend_and_resume(self):
        line = self._make_line()
        order = self._make_order("SUSPEND", line=line, state="done_success")
        order._apply()
        self.assertTrue(line.netadmin_is_suspended)
        # billing untouched: the line is still invoiceable
        self.assertTrue(line._can_be_invoiced(fields.Date.today()))
        resume = self._make_order("RESUME", line=line, state="done_success")
        resume._apply()
        self.assertFalse(line.netadmin_is_suspended)

    def test_15_modify_does_not_touch_period(self):
        line = self._make_line()
        start = line.date_start
        end = line.date_end
        order = self._make_order("MODIFY", line=line, state="done_success",
                                 subscription_id="SUB-NEW",
                                 sp_reference="REF-NEW")
        order._apply()
        self.assertEqual(line.netadmin_subscription_id, "SUB-NEW")
        self.assertEqual(line.netadmin_sp_reference, "REF-NEW")
        self.assertEqual(line.date_start, start)
        self.assertEqual(line.date_end, end)

    def test_16_apply_requires_done_success(self):
        line = self._make_line()
        order = self._make_order("CHANGE", line=line, state="received")
        with self.assertRaises(ValidationError):
            order._apply()

    def test_17_termination_notice_is_computed(self):
        today = fields.Date.today()
        line = self._make_line(start=today)
        self.assertEqual(line.termination_notice_rule_type, "monthly")
        self.assertEqual(line.termination_notice_interval, 1)
        line.write({"date_end": today + relativedelta(days=60)})
        line.invalidate_recordset()
        expected = line.date_end - relativedelta(months=1)
        self.assertEqual(line.termination_notice_date, expected)

    def test_18_deactivate_earlier_than_notice_period_is_refused(self):
        """A DEACTIVATE may not take effect earlier than the notice period."""
        today = fields.Date.today()
        line = self._make_line(start=today)
        with self.assertRaises(ValidationError):
            self._make_order("DEACTIVATE", line=line, state="done_success",
                             delivered_date=today + relativedelta(days=3))
