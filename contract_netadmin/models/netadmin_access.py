# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class NetadminAccess(models.Model):
    _name = "netadmin.access"
    _description = "Netadmin access (the network operator's accessId)"
    _order = "access_id"

    access_id = fields.Char(
        string="Access ID", required=True, index=True,
        help="The netadmin accessId (the fibre access at an address).",
    )
    network_id = fields.Many2one(
        comodel_name="netadmin.network", string="Network",
        required=True, index=True,
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner", string="Customer",
        help="The customer the access is used by, when known.",
    )
    street = fields.Char(string="Street")
    street2 = fields.Char(string="Street (cont.)")
    zip = fields.Char(string="Zip")
    city = fields.Char(string="City")
    active = fields.Boolean(default=True)
    note = fields.Text()

    _sql_constraints = [
        (
            "netadmin_access_uniq",
            "unique(access_id, network_id)",
            "The accessId is unique per network.",
        ),
    ]
