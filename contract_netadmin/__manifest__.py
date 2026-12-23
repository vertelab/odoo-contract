# -*- coding: utf-8 -*-
##############################################################################
#
#    Copyright (C) 2026- Vertel Sverige AB (<https://vertel.se>).
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU Affero General Public License as
#    published by the Free Software Foundation, either version 3 of the
#    License, or (at your option) any later version.
#
##############################################################################
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

{
    'name': 'Contract: Netadmin',
    'version': '18.0.1.0.0',
    'summary': 'Contract lines tied to a NETadmin access and service, with an '
               'order queue for ON-API service operations.',
    'description': '''
Contract Netadmin
=================

    Binds a contract to a Netadmin access (accessId) and lifts the Netadmin
    service code onto the contract line. Holds the order queue
    (netadmin.order) and its append-only event log (netadmin.order.event).

    No HTTP: the ON-API client lives in contract_netadmin_onapi.
    ''',
    'category': 'Sales',
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-contract/contract_netadmin',
    'license': 'AGPL-3',
    'maintainer': 'Vertel Sverige AB',
    'repository': 'https://github.com/vertelab/odoo-contract',
    'application': False,
    'auto-install': False,
    'installable': True,
    'depends': [
        'contract',
        'contract_line_successor',
        'contract_termination',
        'product_contract',
    ],
    'data': [
        'security/ir.model.access.csv',
        'security/netadmin_security.xml',
        'views/netadmin_network_view.xml',
        'views/netadmin_access_view.xml',
        'views/netadmin_order_view.xml',
        'views/contract_view.xml',
        'views/product_view.xml',
    ],
}
