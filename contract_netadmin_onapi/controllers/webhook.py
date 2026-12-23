# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import json
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class OnapiWebhook(http.Controller):
    """Receives an order event from a network operator that offers a webhook.

    ON-API 2.6 has no webhook for order status — polling orderevents is the
    guaranteed path. This route is the faster path where the operator
    provides one. Token comes from keykeep via the system parameter
    webhook_token_ref.
    """

    @http.route("/netadmin/onapi/event", type="http", auth="public",
                methods=["POST"], csrf=False)
    def receive_event(self, **kw):
        cfg = request.env["onapi.config"]
        token = request.httprequest.headers.get("X-Onapi-Token") or \
            request.httprequest.args.get("token")
        expected = cfg._get_secret(cfg._get_webhook_token_ref())
        if not expected or not token or token != expected:
            return request.make_json_response({"error": "forbidden"}, status=403)
        try:
            data = json.loads(request.httprequest.get_data() or b"{}")
        except ValueError:
            return request.make_json_response({"error": "invalid json"},
                                              status=400)
        event_ref = data.get("event") or data.get("eventId")
        order_data = data.get("order") or data
        path = order_data.get("path") or ""
        api_order_id = path.rstrip("/").split("/")[-1] if path else None
        Order = request.env["netadmin.order"].sudo()
        order = Order.search([("api_order_id", "=", api_order_id)], limit=1) \
            if api_order_id else Order.browse()
        if not order:
            _logger.info("ON-API webhook for unknown order %s", api_order_id)
            return request.make_json_response({"status": "ignored"}, status=200)
        order._handle_api_event("webhook", event_ref, order_data)
        return request.make_json_response({"status": "ok"}, status=200)
