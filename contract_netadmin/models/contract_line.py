# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ContractLine(models.Model):
    _inherit = "contract.line"

    netadmin_service = fields.Char(
        string="Netadmin service", index=True,
        help="The Netadmin service code (e.g. BB-1000-1000).",
    )
    netadmin_subscription_id = fields.Char(
        string="Subscription ID", copy=False, index=True,
        help="The CO's subscriptionId from ON-API.",
    )
    netadmin_sp_subscription_id = fields.Char(
        string="SP subscription ID", copy=False,
        help="Our own reference for the subscription (spSubscriptionId).",
    )
    netadmin_sp_reference = fields.Char(
        string="SP reference", copy=False,
        help="Our end-customer reference (spReference).",
    )
    netadmin_characteristics = fields.Json(
        string="Characteristics",
        help="fixedIp / ipAddress / SLA as sent to ON-API.",
    )
    netadmin_equipment = fields.Json(
        string="Equipment",
        help="vendorId / macAddress as sent to ON-API.",
    )
    netadmin_is_suspended = fields.Boolean(
        string="Suspended", default=False, copy=False,
        help="Set when the CO acknowledged a SUSPEND. Billing continues.",
    )
    netadmin_order_ids = fields.One2many(
        comodel_name="netadmin.order", inverse_name="contract_line_id",
        string="Netadmin orders", readonly=True,
    )

    def _is_netadmin_line(self):
        self.ensure_one()
        return bool(self.netadmin_service)

    # ------------------------------------------------------------------
    # Proration for a service change/termination mid-period
    # ------------------------------------------------------------------
    def _netadmin_is_partial_period(self, period_first_date, period_last_date):
        """True when the period is cut short by a stop or change."""
        self.ensure_one()
        if not period_first_date or not period_last_date:
            return False
        if self.date_end and period_last_date >= self.date_end:
            return True
        return False

    def _netadmin_proration_ratio(self, period_first_date, period_last_date,
                                  invoice_date=False):
        """How much of the theoretical period the line actually covers.

        Uses contract_variable_qty_prorated.compute_prorated when that
        module is installed (the OCA reference implementation). Otherwise
        computes the ratio itself from the recurrence rule.
        """
        self.ensure_one()
        if hasattr(self, "compute_prorated"):
            return self.compute_prorated(
                period_first_date, period_last_date, invoice_date
            )
        full = self.get_relative_delta(
            self.recurring_rule_type, self.recurring_interval
        )
        import datetime as _dt
        base = _dt.date(2000, 1, 1)
        last = base + full - _dt.timedelta(days=1)
        theoretical_days = (last - base).days + 1
        covered_days = (period_last_date - period_first_date).days + 1
        if theoretical_days <= 0 or covered_days <= 0:
            return 1.0
        return min(covered_days / float(theoretical_days), 1.0)

    def _get_quantity_to_invoice(self, period_first_date, period_last_date,
                                 invoice_date):
        quantity = super()._get_quantity_to_invoice(
            period_first_date, period_last_date, invoice_date
        )
        if not self.netadmin_service or getattr(self, "qty_type", False) == "variable":
            return quantity
        if not self._netadmin_is_partial_period(period_first_date, period_last_date):
            return quantity
        ratio = self._netadmin_proration_ratio(
            period_first_date, period_last_date, invoice_date
        )
        return quantity * ratio
