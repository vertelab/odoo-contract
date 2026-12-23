# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ContractContract(models.Model):
    _inherit = "contract.contract"

    netadmin_access_id = fields.Many2one(
        comodel_name="netadmin.access", string="Netadmin access", index=True,
        help="The fibre access (accessId) the contract's services sit on.",
    )
    netadmin_network_id = fields.Many2one(
        comodel_name="netadmin.network", string="Netadmin network",
        related="netadmin_access_id.network_id", store=True, readonly=True,
    )
    netadmin_order_ids = fields.One2many(
        comodel_name="netadmin.order", inverse_name="contract_id",
        string="Netadmin orders", readonly=True,
    )
    netadmin_order_count = fields.Integer(
        compute="_compute_netadmin_order_count",
    )

    def _compute_netadmin_order_count(self):
        for rec in self:
            rec.netadmin_order_count = len(rec.netadmin_order_ids)

    def action_show_netadmin_orders(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Netadmin orders",
            "res_model": "netadmin.order",
            "view_mode": "list,form",
            "domain": [("contract_id", "=", self.id)],
        }
