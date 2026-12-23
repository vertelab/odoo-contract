# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    netadmin_service = fields.Char(
        string="Netadmin service code", index=True,
        help="The service code at the network operator (e.g. BB-1000-1000). "
        "Requires the product to be a contract product.",
    )
    netadmin_network_id = fields.Many2one(
        comodel_name="netadmin.network", string="Netadmin network",
        help="The network the service is sold on. The same service code in "
        "two networks are two products.",
    )
