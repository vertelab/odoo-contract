# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from odoo import _, api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

TRANSIENT_STATUS = (408, 425, 429, 500, 502, 503, 504)


class OnapiClient(models.AbstractModel):
    """The ON-API 2.x HTTP client.

    Nothing here decides *what* to order — that is netadmin.order. This model
    only discovers endpoints, calls them, and classifies the outcome.
    """

    _name = "onapi.client"
    _description = "ON-API HTTP client"

    # ------------------------------------------------------------------
    # Error classification
    # ------------------------------------------------------------------
    @api.model
    def _classify_status(self, status_code):
        if status_code in TRANSIENT_STATUS or status_code >= 500:
            return "transient"
        if 400 <= status_code < 500:
            return "permanent"
        return False

    @api.model
    def _classify_exception(self, exc):
        return "transient"  # timeouts, connection errors are retryable

    # ------------------------------------------------------------------
    # Endpoint discovery
    # ------------------------------------------------------------------
    @api.model
    def _discovery_cache_key(self, base_url, version):
        return "onapi.discovery.%s.%s" % (base_url, version)

    @api.model
    def discover_endpoints(self, force=False):
        """GET /onapi/<version>/ → {name: {endpoint, version, ...}}.

        Cached in ir.config_parameter, invalidated when base_url/version
        change (the key contains both).
        """
        cfg = self.env["onapi.config"]
        base_url = cfg._get_base_url()
        version = cfg._get_version()
        if not base_url:
            raise UserError(_("ON-API base URL is not configured."))
        key = self._discovery_cache_key(base_url, version)
        ICP = self.env["ir.config_parameter"].sudo()
        if not force:
            cached = ICP.get_param(key)
            if cached:
                try:
                    import json
                    return json.loads(cached)
                except ValueError:
                    pass
        result = self._request("GET", "%s/onapi/%s/" % (base_url, version))
        if result.get("error_class"):
            return {}
        endpoints = {}
        body = result.get("body")
        if not isinstance(body, list):
            body = []
        for item in body:
            if isinstance(item, dict) and item.get("name"):
                endpoints[item["name"]] = item
        import json
        ICP.set_param(key, json.dumps(endpoints))
        return endpoints

    @api.model
    def endpoint_path(self, name, default=None):
        """Resolve an endpoint path from discovery, falling back to the
        documented shape."""
        endpoints = self.discover_endpoints() or {}
        spec = endpoints.get(name) or {}
        path = spec.get("endpoint")
        if path:
            return path
        return default

    @api.model
    def unsupported_fields(self, name):
        endpoints = self.discover_endpoints() or {}
        return (endpoints.get(name) or {}).get("unsupportedFields") or []

    # ------------------------------------------------------------------
    # Low level HTTP
    # ------------------------------------------------------------------
    @api.model
    def _request(self, method, url, payload=None, headers=None, params=None):
        """One HTTP call. Never raises for HTTP errors — returns a dict:

            {"status": int, "body": any, "error_class": str|False, "raw": str}
        """
        cfg = self.env["onapi.config"]
        if not cfg._is_enabled():
            return {"status": 0, "body": None, "error_class": False,
                    "disabled": True, "raw": ""}
        if requests is None:
            raise UserError(_("Python `requests` is not installed."))
        secret = cfg._require_secret()
        hdrs = {"Accept": "application/json", "Content-Type": "application/json"}
        hdrs["Authorization"] = "Bearer %s" % secret
        if headers:
            hdrs.update(headers)
        try:
            response = requests.request(
                method, url, json=payload, headers=hdrs, params=params,
                timeout=cfg._get_timeout(),
            )
        except Exception as exc:  # noqa: BLE001
            _logger.warning("ON-API %s %s failed: %s", method, url, exc)
            return {"status": 0, "body": None,
                    "error_class": self._classify_exception(exc),
                    "error_text": str(exc), "raw": ""}
        body = None
        try:
            body = response.json()
        except ValueError:
            body = None
        return {
            "status": response.status_code,
            "body": body,
            "raw": response.text,
            "error_class": self._classify_status(response.status_code) or False,
            "headers": dict(response.headers or {}),
        }

    # ------------------------------------------------------------------
    # Endpoint calls
    # ------------------------------------------------------------------
    @api.model
    def _url(self, name, suffix="", default_path=None):
        base = self.env["onapi.config"]._get_base_url()
        path = self.endpoint_path(name, default=default_path)
        if not path:
            raise UserError(_("ON-API endpoint %s is not available.") % name)
        return "%s%s%s" % (base, path, suffix)

    @api.model
    def get_accesses(self, access_id=None):
        suffix = access_id or ""
        return self._request("GET", self._url(
            "accesses", suffix,
            default_path="/onapi/%s/accesses/" % self.env["onapi.config"]._get_version(),
        ))

    @api.model
    def get_services(self, access_id):
        return self._request("GET", self._url(
            "services", access_id,
            default_path="/onapi/%s/services/%s" % (
                self.env["onapi.config"]._get_version(), access_id),
        ))

    @api.model
    def get_subscriptions(self, access_id):
        return self._request("GET", self._url(
            "subscriptions", access_id,
            default_path="/onapi/%s/subscriptions/%s" % (
                self.env["onapi.config"]._get_version(), access_id),
        ))

    @api.model
    def post_order(self, payload):
        return self._request("POST", self._url(
            "orders", "",
            default_path="/onapi/%s/orders/" % self.env["onapi.config"]._get_version(),
        ), payload=payload)

    @api.model
    def get_orders(self, **params):
        return self._request("GET", self._url(
            "orders", "",
            default_path="/onapi/%s/orders/" % self.env["onapi.config"]._get_version(),
        ), params=params or None)

    @api.model
    def get_order_events(self, since=None):
        params = {"since": since} if since else None
        return self._request("GET", self._url(
            "orderevents", "",
            default_path="/onapi/%s/orderevents/" % self.env["onapi.config"]._get_version(),
        ), params=params)

    @api.model
    def get_events(self, if_modified_since=None):
        headers = {}
        if if_modified_since:
            headers["If-Modified-Since"] = if_modified_since
        return self._request("GET", self._url(
            "events", "",
            default_path="/onapi/%s/events/" % self.env["onapi.config"]._get_version(),
        ), headers=headers)

    # ------------------------------------------------------------------
    # Payload builder (the mandatory fields per operation)
    # ------------------------------------------------------------------
    @api.model
    def build_payload(self, order):
        """Build the order body for the given netadmin.order.

        Mandatory per spec/orders.md §operation:
          ACTIVATE:              accessId + service
          DEACTIVATE/SUSPEND/RESUME/MODIFY: subscriptionId
          CHANGE:                subscriptionId + service
        Always: spReference. Plus spSubscriptionId, requestedDateTime,
        characteristics, equipment and forcedTakeover when present.
        """
        payload = {
            "accessId": order.access_id,
            "service": order.service,
            "operation": order.operation,
        }
        if order.operation == "ACTIVATE":
            pass  # accessId + service are already set
        else:
            if order.subscription_id:
                payload["subscriptionId"] = order.subscription_id
            elif order.contract_line_id and order.contract_line_id.netadmin_subscription_id:
                payload["subscriptionId"] = order.contract_line_id.netadmin_subscription_id
        if order.sp_reference:
            payload["spReference"] = order.sp_reference
        if order.sp_subscription_id:
            payload["spSubscriptionId"] = order.sp_subscription_id
        if order.requested_date and "requestedDateTime" not in self.unsupported_fields("orders"):
            payload["requestedDateTime"] = order.requested_date.strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
        line = order.contract_line_id
        if line:
            if line.netadmin_characteristics:
                payload["characteristics"] = line.netadmin_characteristics
            if line.netadmin_equipment:
                payload["equipment"] = line.netadmin_equipment
        return payload
