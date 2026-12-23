# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tests import common

from .test_netadmin import TestNetadminBase


class TestInvoicingChain(TestNetadminBase):
    """Contract → contract.invoice.stub → account.move with a change mid-month."""

    def test_40_stub_chain_runs_after_a_change(self):
        today = fields.Date.today()
        start = today.replace(day=1)
        line = self._make_line(start=start, service="BB-100-100")
        change_date = start + relativedelta(days=14)
        order = self._make_order(
            "CHANGE", line=line, service="BB-1000-1000", state="done_success",
            delivered_date=change_date, subscription_id="SUB-1",
        )
        order._apply()
        successor = line.successor_contract_line_id
        self.assertTrue(successor)
        # both lines are invoiceable in the period; the old one ends before
        # the new one starts
        self.assertLess(line.date_end, successor.date_start)
        # build the invoice stubs for the contract (contract_invoicingplan)
        self.contract.compute_contract()
        stubs = self.contract.invoice_stub_ids
        self.assertTrue(stubs, "the contract must produce invoice stubs")
        self.assertTrue(all(stub.amount >= 0 for stub in stubs))

    def test_41_cron_creates_move_for_due_stub(self):
        today = fields.Date.today()
        contract = self.env["contract.contract"].create({
            "name": "Kedjetest",
            "partner_id": self.partner.id,
            "pricelist_id": self.pricelist.id,
            "line_recurrence": True,
            "recurring_interval": 1,
            "recurring_rule_type": "monthly",
            "date_start": today,
            "netadmin_access_id": self.access.id,
        })
        self.env["contract.line"].create({
            "contract_id": contract.id,
            "product_id": self.product.id,
            "name": "Bredband",
            "quantity": 1,
            "price_unit": 1000,
            "recurring_interval": 1,
            "recurring_rule_type": "monthly",
            "recurring_invoicing_type": "pre-paid",
            "date_start": today,
            "recurring_next_date": today,
            "netadmin_service": "BB-1000-1000",
        })
        stub = self.env["contract.invoice.stub"].create({
            "contract_id": contract.id,
            "date": today,
            "period_date_end": today + relativedelta(months=1, days=-1),
            "amount": 1000,
        })
        self.env["contract.invoice.stub"]._cron_action_create_move()
        stub.invalidate_recordset()
        move = stub.account_move_id
        self.assertTrue(move, "the stub cron must create an account.move")
        self.assertEqual(move.state, "draft")
