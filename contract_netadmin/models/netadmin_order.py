# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import hashlib
import json
import logging

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

OPERATIONS = [
    ("ACTIVATE", "Activate"),
    ("DEACTIVATE", "Deactivate"),
    ("SUSPEND", "Suspend"),
    ("RESUME", "Resume"),
    ("MODIFY", "Modify"),
    ("CHANGE", "Change service"),
]

OPEN_STATES = ("draft", "ready", "sent", "received", "in_progress", "unknown")


class NetadminOrder(models.Model):
    _name = "netadmin.order"
    _description = "Netadmin service order (one requested operation)"
    _order = "create_date desc, id desc"
    _inherit = ["mail.thread"]

    name = fields.Char(
        string="Reference", compute="_compute_name", store=False,
    )
    contract_line_id = fields.Many2one(
        comodel_name="contract.line", string="Contract line", index=True,
        ondelete="set null",
        help="The line the order concerns. Empty for a first ACTIVATE "
        "before the line exists.",
    )
    contract_id = fields.Many2one(
        comodel_name="contract.contract", string="Contract",
        related="contract_line_id.contract_id", store=True, index=True,
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner", string="Customer",
        related="contract_line_id.contract_id.partner_id", store=True,
    )
    access_id = fields.Char(
        string="Access ID", required=True, index=True,
        help="The Netadmin accessId the order is placed on.",
    )
    network_id = fields.Many2one(
        comodel_name="netadmin.network", string="Network", index=True,
    )
    service = fields.Char(
        string="Service code", required=True,
        help="The Netadmin service code (e.g. BB-1000-1000).",
    )
    product_id = fields.Many2one(
        comodel_name="product.product", string="Product",
        help="The product to put on the contract when the order succeeds.",
    )
    operation = fields.Selection(OPERATIONS, required=True)
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("ready", "Ready"),
            ("sent", "Sent"),
            ("received", "Received"),
            ("in_progress", "In progress"),
            ("done_success", "Done (success)"),
            ("done_failed", "Done (failed)"),
            ("cancelled", "Cancelled"),
            ("unknown", "Unknown"),
        ],
        string="State", default="draft", required=True, tracking=True, index=True,
    )
    idempotency_key = fields.Char(
        string="Idempotency key", required=True, index=True, copy=False,
    )
    payload = fields.Json(
        string="Payload",
        help="The exact request body sent (and to be sent) to ON-API. "
        "Never rewritten once the order is sent.",
    )
    api_order_id = fields.Char(string="API order ID", readonly=True, copy=False)
    subscription_id = fields.Char(
        string="Subscription ID", readonly=True, copy=False,
        help="The CO's subscriptionId from ON-API.",
    )
    sp_subscription_id = fields.Char(
        string="SP subscription ID", copy=False,
        help="Our own reference for the subscription (spSubscriptionId).",
    )
    sp_reference = fields.Char(
        string="SP reference", copy=False,
        help="Our end-customer reference (spReference, mandatory in ON-API).",
    )
    retry_count = fields.Integer(
        string="Attempts", default=0, readonly=True, copy=False,
    )
    next_attempt_at = fields.Datetime(
        string="Next attempt", readonly=True, copy=False,
    )
    last_error = fields.Text(string="Last error", readonly=True, copy=False)
    last_error_class = fields.Selection(
        [("transient", "Transient"), ("permanent", "Permanent")],
        string="Error class", readonly=True, copy=False,
    )
    requested_date = fields.Datetime(string="Requested date")
    delivered_date = fields.Date(
        string="Delivery date", copy=False,
        help="The date the operation takes effect, from the acknowledgement.",
    )
    api_state = fields.Char(
        string="API state", readonly=True, copy=False,
        help="The state as reported by ON-API (RECEIVED, IN_PROGRESS, ...).",
    )
    api_message = fields.Text(string="API message", readonly=True, copy=False)
    applied = fields.Boolean(
        string="Applied to contract", default=False, readonly=True, copy=False,
        help="Set once the contract change has been written (idempotency guard).",
    )
    event_ids = fields.One2many(
        comodel_name="netadmin.order.event", inverse_name="order_id",
        string="Events", readonly=True,
    )
    max_retries = fields.Integer(
        default=lambda self: int(
            self.env["ir.config_parameter"].sudo().get_param(
                "contract_netadmin_onapi.max_retries", 8
            )
        ),
        string="Max attempts",
    )

    _sql_constraints = [
        (
            "netadmin_order_idempotency_uniq",
            "unique(idempotency_key)",
            "An order with this idempotency key already exists.",
        ),
    ]

    @api.depends("access_id", "operation", "service")
    def _compute_name(self):
        for rec in self:
            rec.name = "%s %s (%s)" % (
                rec.operation or "", rec.service or "", rec.access_id or "",
            )

    # ------------------------------------------------------------------
    # Key and state helpers
    # ------------------------------------------------------------------
    @api.model
    def _make_idempotency_key(self, access_id, operation, service, line_id=False,
                              on_date=None):
        """Stable key for a request: the same request gives the same key."""
        seed = "|".join(
            [
                str(access_id or ""),
                str(operation or ""),
                str(service or ""),
                str(line_id or 0),
                str(on_date or fields.Date.context_today(self)),
            ]
        )
        return hashlib.sha256(seed.encode("utf-8")).hexdigest()

    @api.constrains("delivered_date", "operation", "contract_line_id")
    def _check_notice_period(self):
        """The effective date must respect the line's notice period.

        Termination notice lives on the line (termination_notice_rule_type /
        termination_notice_interval, monthly=1 by default from
        contract_line_successor). A DEACTIVATE may not take effect earlier
        than that.
        """
        for order in self:
            line = order.contract_line_id
            if not line or not order.delivered_date:
                continue
            if order.operation != "DEACTIVATE":
                continue
            notice = line.termination_notice_interval or 0
            rule = line.termination_notice_rule_type or "monthly"
            if not notice:
                continue
            latest_allowed = fields.Date.context_today(order) + line.get_relative_delta(
                rule, notice
            )
            if order.delivered_date < latest_allowed:
                raise ValidationError(_(
                    "The termination notice period is %s %s. The earliest "
                    "effective date is %s — %s is too early."
                ) % (notice, rule, latest_allowed, order.delivered_date))

    @api.model
    def _check_open_order(self, contract_line_id, operation):
        """One open order per line and operation (and only one open ACTIVATE
        of the same service on the same access)."""
        domain = [
            ("state", "in", list(OPEN_STATES)),
            ("operation", "=", operation),
        ]
        if contract_line_id:
            domain.append(("contract_line_id", "=", contract_line_id))
        return self.search(domain, limit=1)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("idempotency_key"):
                vals["idempotency_key"] = self._make_idempotency_key(
                    vals.get("access_id"), vals.get("operation"),
                    vals.get("service"), vals.get("contract_line_id"),
                )
            if vals.get("state", "draft") in OPEN_STATES:
                line_id = vals.get("contract_line_id")
                if line_id and self._check_open_order(line_id, vals.get("operation")):
                    raise ValidationError(_(
                        "A request for this service is already in progress. "
                        "Wait for the current order to finish."
                    ))
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Event log (append only)
    # ------------------------------------------------------------------
    def _add_event(self, source, state=False, raw=None, error_code=False,
                   error_text=False, event_ref=False):
        """The only way to write an order event."""
        self.ensure_one()
        return self.env["netadmin.order.event"]._add(
            self, source=source, state=state, raw=raw, event_ref=event_ref,
            error_code=error_code, error_text=error_text,
        )

    def _set_state(self, state, source, raw=None, **kw):
        self.ensure_one()
        if self.state == state and source != "manual":
            self._add_event(source=source, state=state, raw=raw, **kw)
            return
        self.write({"state": state})
        self._add_event(source=source, state=state, raw=raw, **kw)

    # ------------------------------------------------------------------
    # The single place that changes the contract
    # ------------------------------------------------------------------
    def _apply(self):
        """Apply a successfully acknowledged order to the contract.

        Idempotent: the `applied` flag guards against running twice. Called
        only when the order reaches `done_success`.
        """
        self.ensure_one()
        if self.applied:
            return True
        if self.state != "done_success":
            raise ValidationError(
                _("Only a successfully acknowledged order can be applied.")
            )
        fn = getattr(self, "_apply_%s" % self.operation.lower(), None)
        if fn is None:
            raise ValidationError(
                _("No contract handler for operation %s.") % self.operation
            )
        fn()
        self.write({"applied": True})
        return True

    def _delivery_date(self):
        self.ensure_one()
        return self.delivered_date or fields.Date.context_today(self)

    def _apply_activate(self):
        self.ensure_one()
        if not self.contract_line_id:
            raise ValidationError(
                _("An ACTIVATE order needs a contract line to attach the "
                  "service to.")
            )
        self._write_service_on_line(self.contract_line_id)

    def _write_service_on_line(self, line):
        self.ensure_one()
        vals = {
            "netadmin_service": self.service,
            "netadmin_subscription_id": self.subscription_id,
            "netadmin_sp_reference": self.sp_reference,
        }
        if self.sp_subscription_id:
            vals["netadmin_sp_subscription_id"] = self.sp_subscription_id
        if self.delivered_date:
            vals["date_start"] = self.delivered_date
        line.write(vals)

    def _apply_change(self):
        """Stop the old line and plan a successor with the new service."""
        self.ensure_one()
        old = self.contract_line_id
        if not old:
            raise ValidationError(_("A CHANGE order needs a contract line."))
        change_date = self._delivery_date()
        if old.date_start and change_date < old.date_start:
            raise ValidationError(
                _("The change date is before the line's start date.")
            )
        # The predecessor must END before the successor STARTS (OCA constraint
        # _check_overlap_predecessor: date_start <= date_end is an overlap).
        old_end = change_date - relativedelta(days=1)
        old.stop(old_end, manual_renew_needed=True, post_message=False)
        successor = old.plan_successor(
            change_date, False, is_auto_renew=False, post_message=False,
        )
        successor.write({
            "netadmin_service": self.service,
            "netadmin_subscription_id": self.subscription_id
            or old.netadmin_subscription_id,
            "netadmin_sp_reference": self.sp_reference
            or old.netadmin_sp_reference,
            "netadmin_sp_subscription_id": self.sp_subscription_id
            or old.netadmin_sp_subscription_id,
        })
        if self.product_id:
            successor.write({"product_id": self.product_id.id})
        self.write({"contract_line_id": successor.id})

    def _apply_deactivate(self):
        self.ensure_one()
        line = self.contract_line_id
        if not line:
            raise ValidationError(_("A DEACTIVATE order needs a contract line."))
        line.stop(self._delivery_date(), manual_renew_needed=True,
                  post_message=False)

    def _apply_suspend(self):
        self.ensure_one()
        self.contract_line_id.write({"netadmin_is_suspended": True})

    def _apply_resume(self):
        self.ensure_one()
        self.contract_line_id.write({"netadmin_is_suspended": False})

    def _apply_modify(self):
        """Update references/characteristics without touching the period."""
        self.ensure_one()
        line = self.contract_line_id
        vals = {}
        if self.subscription_id:
            vals["netadmin_subscription_id"] = self.subscription_id
        if self.sp_reference:
            vals["netadmin_sp_reference"] = self.sp_reference
        if self.sp_subscription_id:
            vals["netadmin_sp_subscription_id"] = self.sp_subscription_id
        if vals:
            line.write(vals)

    # ------------------------------------------------------------------
    # Queue menu
    # ------------------------------------------------------------------
    def action_queue_ready(self):
        self.filtered(lambda o: o.state == "draft").write({"state": "ready"})
        return True

    def action_cancel(self):
        self.filtered(lambda o: o.state in OPEN_STATES).write(
            {"state": "cancelled"}
        )
        return True
