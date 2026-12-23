# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import _, http
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal


class NetadminPortal(CustomerPortal):
    """Mina sidor: the customer's broadband contracts and orders."""

    @http.route(["/my/bredband", "/my/bredband/page/<int:page>"],
                type="http", auth="user", website=True)
    def portal_bredband(self, page=1, **kw):
        partner = request.env.user.partner_id
        closed = request.env.ref(
            "base.group_portal", raise_if_not_found=False
        )
        contract_obj = request.env["contract.contract"].sudo()
        contracts = contract_obj.search([
            ("message_partner_ids", "in", [partner.id]),
        ], order="id desc")
        orders = request.env["netadmin.order"].sudo().search([
            ("partner_id", "=", partner.id),
            ("state", "in", ["draft", "ready", "sent", "received",
                             "in_progress", "unknown"]),
        ], order="create_date desc")
        values = {
            "page_name": "bredband",
            "contracts": contracts,
            "orders": orders,
            "default_url": "/my/bredband",
        }
        return request.render("contract_netadmin_portal.portal_bredband", values)

    @http.route(["/my/bredband/<int:contract_id>"], type="http",
                auth="user", website=True)
    def portal_bredband_detail(self, contract_id, **kw):
        partner = request.env.user.partner_id
        contract = request.env["contract.contract"].sudo().browse(contract_id)
        if not contract.exists() or partner.id not in \
                contract.message_partner_ids.ids:
            if contract.partner_id.id != partner.id:
                return request.redirect("/my/bredband")
        values = {
            "page_name": "bredband",
            "contract": contract,
            "lines": contract.contract_line_ids,
            "orders": contract.netadmin_order_ids,
            "default_url": "/my/bredband",
        }
        return request.render("contract_netadmin_portal.portal_bredband_detail",
                              values)

    @http.route(["/my/bredband/order/<int:contract_id>"], type="http",
                auth="user", website=True, methods=["GET", "POST"], csrf=True)
    def portal_bredband_order(self, contract_id, **kw):
        partner = request.env.user.partner_id
        contract = request.env["contract.contract"].sudo().browse(contract_id)
        if not contract.exists() or (
                partner.id not in contract.message_partner_ids.ids
                and contract.partner_id.id != partner.id):
            return request.redirect("/my/bredband")
        values = {
            "page_name": "bredband",
            "contract": contract,
            "error": False,
        }
        if kw.get("operation"):
            try:
                wiz = request.env["netadmin.order.wizard"].create({
                    "contract_id": contract.id,
                    "operation": kw.get("operation"),
                    "product_id": int(kw["product_id"])
                    if kw.get("product_id") else False,
                })
                wiz.action_create_order()
                return request.redirect("/my/bredband")
            except Exception as exc:  # noqa: BLE001
                values["error"] = str(exc)
        return request.render(
            "contract_netadmin_portal.portal_bredband_order", values
        )
