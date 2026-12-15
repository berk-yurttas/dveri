"""Unit test for the option-count wording of report tests. No DB.

Dropdown queries are paged without a COUNT: with more options than one page, only
"at least" is known.

Run with: python -m unittest test_report_test_option_count -v
"""
import unittest

from app.services.report_test_service import _option_count_summary


class OptionCountSummaryTest(unittest.TestCase):
    def test_exact_when_everything_fit_on_the_page(self):
        self.assertEqual(_option_count_summary(7, has_more=False), ("7 option(s)", {"option_count": 7}))

    def test_lower_bound_when_there_is_more(self):
        self.assertEqual(_option_count_summary(21, has_more=True),
                         ("21+ option(s)", {"option_count": 21, "option_count_is_lower_bound": True}))


if __name__ == "__main__":
    unittest.main()
