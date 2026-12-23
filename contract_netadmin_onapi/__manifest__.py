# -*- coding: utf-8 -*-
# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

{
    'name': 'Contract: Netadmin ON-API client',
    'version': '18.0.1.0.0',
    'summary': 'Sends netadmin.order to the network operator via ON-API, '
               'polls orderevents and applies the acknowledged orders.',
    'description': '''
Netadmin ON-API client
======================

    The HTTP side of contract_netadmin: endpoint discovery, error
    classification, the send worker, the orderevents poller and a webhook
    receiver. Settings are system parameters (ir.config_parameter), the
    secret itself lives in keykeep.
    ''',
    'category': 'Sales',
    'author': 'Vertel Sverige AB',
    'website': 'https://vertel.se/apps/odoo-contract/contract_netadmin_onapi',
    'license': 'AGPL-3',
    'maintainer': 'Vertel Sverige AB',
    'repository': 'https://github.com/vertelab/odoo-contract',
    'application': False,
    'auto-install': False,
    'installable': True,
    'external_dependencies': {'python': ['requests']},
    'depends': [
        'contract_netadmin',
        'cron_tick',
    ],
    'data': [
        'data/cron_task.xml',
    ],
}
