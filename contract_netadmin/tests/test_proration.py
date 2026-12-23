# Copyright 2026 Vertel Sverige AB (<https://vertel.se>)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tests import common

from .test_netadmin import TestNetadminBase


class TestProration(TestNetadminBase):
    def _line_for_month(self, start):
        return self._make_line(start=start)

    def _march_line(self):
        return self._make_line(start=fields.Date.from_string("2026-03-01"))

    def test_30_proration_ratio_mid_period(self):
        """A line stopped mid-period bills only the days it covers."""
        line = self._line_for_month(fields.Date.today())
        first = fields.Date.from_string("2026-03-01")
        last = fields.Date.from_string("2026-03-14")   # stopped the 15th
        ratio = line._netadmin_proration_ratio(first, last, first)
        self.assertAlmostEqual(ratio, 14.0 / 31.0, places=4)

    def test_31_full_period_is_not_prorated(self):
        line = self._line_for_month(fields.Date.today())
        qty = line._get_quantity_to_invoice(
            fields.Date.from_string("2026-03-01"),
            fields.Date.from_string("2026-03-31"),
            fields.Date.from_string("2026-03-01"),
        )
        self.assertEqual(qty, line.quantity)

    def test_32_half_period_halves_the_quantity(self):
        line = self._march_line()
        line.write({"date_end": fields.Date.from_string("2026-03-15")})
        qty = line._get_quantity_to_invoice(
            fields.Date.from_string("2026-03-01"),
            fields.Date.from_string("2026-03-15"),
            fields.Date.from_string("2026-03-01"),
        )
        self.assertAlmostEqual(qty, line.quantity * 15.0 / 31.0, places=4)

    def test_33_non_netadmin_line_is_untouched(self):
        line = self._march_line()
        line.write({"netadmin_service": False,
                    "date_end": fields.Date.from_string("2026-03-15")})
        qty = line._get_quantity_to_invoice(
            fields.Date.from_string("2026-03-01"),
            fields.Date.from_string("2026-03-15"),
            fields.Date.from_string("2026-03-01"),
        )
        self.assertEqual(qty, line.quantity)
