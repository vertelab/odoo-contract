# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class NetadminOrderEvent(models.Model):
    _name = "netadmin.order.event"
    _description = "Netadmin order event (append-only log)"
    _order = "occurred_at desc, id desc"

    order_id = fields.Many2one(
        comodel_name="netadmin.order", string="Order", required=True,
        index=True, ondelete="restrict",
    )
    occurred_at = fields.Datetime(
        string="Occurred at", required=True,
        default=fields.Datetime.now,
    )
    source = fields.Selection(
        [
            ("response", "API response"),
            ("webhook", "Webhook"),
            ("poll", "Polling"),
            ("manual", "Manual"),
        ],
        string="Source", required=True,
    )
    state = fields.Char(string="Order state")
    event_ref = fields.Char(
        string="Event reference", index=True,
        help="The event id from ON-API (orderevents)`or the webhook. Unique "
        "so the same event never produces two rows.",
    )
    raw = fields.Json(
        string="Raw payload",
        help="The untouched body of the event or response.",
    )
    error_code = fields.Char(string="Error code")
    error_text = fields.Text(string="Error text")

    _sql_constraints = [
        (
            "netadmin_order_event_ref_uniq",
            "unique(event_ref)",
            "The same API event can only be recorded once.",
        ),
    ]

    @api.model
    def _add(self, order, source, state=False, raw=None, event_ref=False,
             error_code=False, error_text=False):
        """The only way to write an event. Append-only by construction."""
        if event_ref:
            existing = self.sudo().search(
                [("event_ref", "=", event_ref)], limit=1
            )
            if existing:
                return existing
        return self.sudo().create({
            "order_id": order.id,
            "source": source,
            "state": state or False,
            "raw": raw or False,
            "event_ref": event_ref or False,
            "error_code": error_code or False,
            "error_text": error_text or False,
        })

    def write(self, vals):
        raise UserError(_(
            "Order events are append-only and cannot be changed."
        ))

    def unlink(self):
        raise UserError(_(
            "Order events are append-only and cannot be deleted."
        ))
