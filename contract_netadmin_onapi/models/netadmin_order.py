# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

RETRY_BASE_MINUTES = 5
RETRY_MAX_MINUTES = 360


class NetadminOrder(models.Model):
    _inherit = "netadmin.order"

    # ------------------------------------------------------------------
    # Send worker
    # ------------------------------------------------------------------
    @api.model
    def _cron_send_orders(self):
        """Send orders in state ready (and retry orders whose backoff is up).

        Called from a cron.task row (cadence min). A @api.model method: it
        searches its own records.
        """
        now = fields.Datetime.now()
        orders = self.search([
            ("state", "in", ["ready", "sent"]),
            "|",
            ("next_attempt_at", "=", False),
            ("next_attempt_at", "<=", now),
        ], order="id")
        for order in orders:
            if not self.env["onapi.config"]._is_enabled():
                break
            order._send()
        return True

    def _send(self):
        self.ensure_one()
        client = self.env["onapi.client"]
        payload = self.payload or client.build_payload(self)
        if not self.payload:
            self.write({"payload": payload})
        result = client.post_order(payload)
        if result.get("disabled"):
            return
        self.retry_count += 1
        body = result.get("body") or {}
        self.write({"api_order_id": body.get("orderId") or self.api_order_id,
                    "api_state": body.get("state") or self.api_state})

        if not result.get("error_class") and result.get("status") in (200, 201, 202):
            api_state = (body.get("state") or "").upper()
            new_state = {
                "RECEIVED": "received",
                "IN_PROGRESS": "in_progress",
                "DONE_SUCCESS": "done_success",
                "DONE_FAILED": "done_failed",
            }.get(api_state, "sent")
            self._set_state(new_state, "response", raw=body)
            self.write({"last_error": False, "last_error_class": False,
                        "next_attempt_at": False})
            if new_state == "done_success":
                self._apply()
            elif new_state == "done_failed":
                self.write({"api_message": body.get("message")})
            return

        # failure — classify and schedule the retry
        err_class = result.get("error_class") or "permanent"
        text = result.get("error_text") or (result.get("raw") or "")[:2000]
        self.write({"last_error": text, "last_error_class": err_class})
        self._add_event("response", state=self.state, raw=body,
                        error_code=str(result.get("status")), error_text=text)
        if err_class == "transient" and self.retry_count < self.max_retries:
            self._schedule_retry()
        else:
            self._set_state("unknown" if err_class == "transient" else "done_failed",
                            "response", raw=body, error_text=text)

    def _schedule_retry(self):
        self.ensure_one()
        minutes = min(RETRY_BASE_MINUTES * (2 ** max(self.retry_count - 1, 0)),
                      RETRY_MAX_MINUTES)
        self.write({
            "next_attempt_at": fields.Datetime.now() + timedelta(minutes=minutes),
            "state": "ready",
        })

    # ------------------------------------------------------------------
    # Polling orderevents
    # ------------------------------------------------------------------
    @api.model
    def _cron_poll_order_events(self):
        cfg = self.env["onapi.config"]
        if not cfg._is_enabled():
            return True
        ICP = self.env["ir.config_parameter"].sudo()
        since = ICP.get_param("contract_netadmin_onapi.events_since") or None
        result = self.env["onapi.client"].get_order_events(since=since)
        if result.get("error_class") or result.get("status") not in (200, 304):
            return True
        events = result.get("body") or []
        last_event = since
        for event in events:
            event_ref = event.get("event")
            order_data = event.get("order") or {}
            path = order_data.get("path") or ""
            api_order_id = path.rstrip("/").split("/")[-1] if path else False
            order = self.search([("api_order_id", "=", api_order_id)], limit=1) \
                if api_order_id else self.browse()
            if not order:
                _logger.info("ON-API event %s for unknown order %s",
                             event_ref, api_order_id)
                last_event = event_ref or last_event
                continue
            order._handle_api_event("poll", event_ref, order_data)
            last_event = event_ref or last_event
        if last_event:
            ICP.set_param("contract_netadmin_onapi.events_since", last_event)
        return True

    def _handle_api_event(self, source, event_ref, data):
        self.ensure_one()
        state = (data.get("state") or "").upper()
        new_state = {
            "RECEIVED": "received",
            "IN_PROGRESS": "in_progress",
            "DONE_SUCCESS": "done_success",
            "DONE_FAILED": "done_failed",
        }.get(state)
        if not new_state:
            return
        self._add_event(source=source, state=new_state, raw=data,
                        event_ref=event_ref)
        if self.state == new_state:
            return
        self.write({"api_state": state, "api_message": data.get("message")})
        if new_state == "done_success":
            self.write({"delivered_date": fields.Date.context_today(self)})
            self._set_state(new_state, source, raw=data, event_ref=event_ref)
            self._apply()
        elif new_state == "done_failed":
            self._set_state(new_state, source, raw=data, event_ref=event_ref)
        else:
            self._set_state(new_state, source, raw=data, event_ref=event_ref)
