# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class NetadminOrderWizard(models.TransientModel):
    _name = "netadmin.order.wizard"
    _description = "Order or change a broadband service from Mina sidor"

    contract_id = fields.Many2one(
        comodel_name="contract.contract", required=True, ondelete="cascade",
    )
    contract_line_id = fields.Many2one(
        comodel_name="contract.line", string="Current service",
        domain="[('contract_id', '=', contract_id)]",
    )
    operation = fields.Selection(
        [
            ("ACTIVATE", "Order a new service"),
            ("CHANGE", "Change service (upgrade/downgrade)"),
            ("DEACTIVATE", "Terminate"),
        ],
        required=True, default="ACTIVATE",
    )
    product_id = fields.Many2one(
        comodel_name="product.product", string="New service",
        domain="[('is_contract', '=', True)]",
    )
    available_service_ids = fields.Many2many(
        "product.product", string="Available services",
        compute="_compute_available_services",
    )
    available_note = fields.Char(compute="_compute_available_services")
    requested_date = fields.Datetime(string="Requested date")

    @api.depends("contract_id")
    def _compute_available_services(self):
        for wiz in self:
            wiz.available_service_ids = False
            wiz.available_note = False
            if not wiz.contract_id.netadmin_access_id:
                wiz.available_note = _(
                    "No fibre access is registered for this contract yet."
                )
                continue
            access_id = wiz.contract_id.netadmin_access_id.access_id
            try:
                result = self.env["onapi.client"].get_services(access_id)
            except Exception as exc:  # noqa: BLE001 - never break the portal
                _logger.info("ON-API availability lookup failed: %s", exc)
                wiz.available_note = _(
                    "The network operator could not be reached right now. "
                    "Please try again later."
                )
                continue
            body = result.get("body") or {}
            services = body.get("services") or []
            codes = [s.get("service") for s in services if s.get("service")]
            if not codes:
                wiz.available_note = _(
                    "No service can be delivered at this address right now."
                )
                continue
            products = self.env["product.product"].search([
                ("netadmin_service", "in", codes),
                ("is_contract", "=", True),
            ])
            wiz.available_service_ids = products
            if not products:
                wiz.available_note = _(
                    "This address can receive services, but none are available "
                    "to order here."
                )

    def action_create_order(self):
        """Create the netadmin.order. Never touches the contract."""
        self.ensure_one()
        contract = self.contract_id
        # Ownership check: the contract must belong to the portal user. Internal
        # (billing) users may order on behalf of the customer.
        partner = self.env.user.partner_id
        is_staff = self.env.user.has_group("account.group_account_invoice") or \
            self.env.user.has_group("account.group_account_manager")
        is_customer = (
            partner
            and (contract.partner_id.id == partner.id
                 or partner.id in contract.message_partner_ids.ids)
        )
        if not is_staff and not is_customer:
            raise UserError(_("You may not order services on this contract."))
        if not contract.netadmin_access_id:
            raise UserError(_(
                "This contract has no fibre access registered yet."
            ))
        service = self.product_id.netadmin_service or (
            self.contract_line_id.netadmin_service
        )
        if not service:
            raise UserError(_("Choose a service first."))
        if self.operation == "CHANGE" and not self.contract_line_id:
            raise UserError(_("Choose which service to change."))
        vals = {
            "access_id": contract.netadmin_access_id.access_id,
            "network_id": contract.netadmin_access_id.network_id.id,
            "service": service,
            "operation": self.operation,
            "state": "ready",
            "product_id": self.product_id.id or False,
            "subscription_id": self.contract_line_id.netadmin_subscription_id
            or False,
            "sp_reference": contract.partner_id.ref or str(contract.partner_id.id),
            "requested_date": self.requested_date or False,
        }
        if self.contract_line_id:
            vals["contract_line_id"] = self.contract_line_id.id
        order = self.env["netadmin.order"].create(vals)
        return {
            "type": "ir.actions.act_window",
            "name": _("Order sent"),
            "res_model": "netadmin.order",
            "res_id": order.id,
            "view_mode": "form",
            "target": "current",
        }
