# -*- coding: utf-8 -*-
# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

{
    'name': 'Contract: Netadmin portal (Mina sidor)',
    'version': '18.0.1.0.0',
    'summary': 'Broadband customer self service: order, upgrade, downgrade '
               'and terminate the service from the Odoo portal.',
    'description': '''
Netadmin portal
===============

    "Mina sidor" for the broadband customer: lists their contracts with
    services and status, checks availability on the address through the
    network operator, and creates a netadmin.order. It never changes the
    contract — that happens when the network operator acknowledges.
    ''',
    'category': 'Sales',
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-contract/contract_netadmin_portal',
    'license': 'AGPL-3',
    'maintainer': 'Vertel Sverige AB',
    'repository': 'https://github.com/vertelab/odoo-contract',
    'application': False,
    'auto-install': False,
    'installable': True,
    'depends': [
        'contract_netadmin',
        'contract_netadmin_onapi',
        'portal',
    ],
    'data': [
        'views/portal_templates.xml',
        'views/netadmin_order_wizard_view.xml',
        'security/ir.model.access.csv',
    ],
}
