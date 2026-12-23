# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class NetadminNetwork(models.Model):
    _name = "netadmin.network"
    _description = "Netadmin network (a network operator's instance)"
    _order = "name"

    name = fields.Char(required=True)
    code = fields.Char(
        help="Short technical code for the network (e.g. own, utsikt).",
    )
    owner_partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Network operator",
        help="The party that runs the Netadmin instance (often a city network).",
    )
    is_own_network = fields.Boolean(
        string="Own network",
        help="Set when DJ Data runs this network itself.",
    )
    api_base_url = fields.Char(
        string="API base URL",
        help="Informational copy. The client reads the value it uses from "
        "the system parameters (contract_netadmin_onapi.*).",
    )
    note = fields.Text()

    _sql_constraints = [
        (
            "netadmin_network_code_uniq",
            "unique(code)",
            "The network code must be unique.",
        ),
    ]
