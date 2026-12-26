"""PAYE, pension and NHF against figures worked out by hand. No database. `docs/payroll.md`."""

from datetime import date

from django.test import SimpleTestCase

from payroll import figures, rates

N = 100
LAW = rates.for_month(date(2026, 3, 1))
RULES = figures.Rules(rates=LAW)
NO_PENSION = figures.Rules(rates=LAW, pension=False)


def paid(monthly_naira, rules=NO_PENSION, **more):
    return figures.work_out(figures.Pay(basic=monthly_naira * N, **more), rules)


#: Income for the year: the tax on it, and the tax with rent relief of 300,000 (20% of 1,500,000).
#:
#:      800,000   0                                                    500,000: 0
#:    3,000,000   2,200,000 at 15% = 330,000                           2,700,000: 1,900,000 at 15% = 285,000
#:   12,000,000   330,000 + 9,000,000 at 18% = 1,950,000               less 300,000 at 18% = 54,000 => 1,896,000
#:   25,000,000   1,950,000 + 13,000,000 at 21% = 4,680,000            less 63,000 => 4,617,000
#:   50,000,000   4,680,000 + 25,000,000 at 23% = 10,430,000           less 69,000 => 10,361,000
#:   60,000,000   10,430,000 + 10,000,000 at 25% = 12,930,000          less 75,000 => 12,855,000
BY_HAND = (
    (800_000, 0, 0),
    (3_000_000, 330_000, 285_000),
    (12_000_000, 1_950_000, 1_896_000),
    (25_000_000, 4_680_000, 4_617_000),
    (50_000_000, 10_430_000, 10_361_000),
    (60_000_000, 12_930_000, 12_855_000),
)


class PayeTests(SimpleTestCase):
    def test_the_bands_match_the_figures_worked_by_hand(self):
        for income, tax, with_rent in BY_HAND:
            with self.subTest(income=income):
                # Gross well above the minimum wage's year, so that only the bands are asked.
                self.assertEqual(figures.tax_for_year(income * N, 60_000_000 * N, LAW), tax * N)
                relief = figures.rent_relief(1_500_000 * N, True, LAW)
                self.assertEqual(relief, 300_000 * N)
                self.assertEqual(figures.tax_for_year(income * N - relief, 60_000_000 * N, LAW), with_rent * N)

    def test_the_same_through_a_months_pay_divided_by_twelve(self):
        """Monthly pay whose year is each income. 162,500.00 is 1,950,000 / 12, and so on."""
        for monthly, paye, with_rent in (
            (250_000, 27_500, 23_750),
            (1_000_000, 162_500, 158_000),
            (5_000_000, 1_077_500, 1_071_250),
        ):
            with self.subTest(monthly=monthly):
                self.assertEqual(paid(monthly)["paye_kobo"], paye * N)
                rented = paid(monthly, rent_year=1_500_000 * N, rent_proved=True)
                self.assertEqual(rented["paye_kobo"], with_rent * N)

    def test_rent_relief_stops_at_500_000_and_needs_its_document(self):
        self.assertEqual(figures.rent_relief(3_000_000 * N, True, LAW), 500_000 * N)
        self.assertEqual(figures.rent_relief(3_000_000 * N, False, LAW), 0)
        # 60,000,000 less 500,000 at 25% = 12,930,000 - 125,000 = 12,805,000 a year.
        capped = paid(5_000_000, rent_year=3_000_000 * N, rent_proved=True)
        self.assertEqual(capped["tax"]["tax_year_kobo"], 12_805_000 * N)
        self.assertEqual(paid(5_000_000, rent_year=3_000_000 * N)["tax"]["tax_year_kobo"], 12_930_000 * N)

    def test_the_minimum_wage_is_exempt_and_one_naira_more_is_not(self):
        """70,001 x 12 = 840,012; less 800,000 is 40,012 at 15% = 6,001.80 a year, 500.15 a month."""
        exempt, taxed = paid(70_000), paid(70_001)
        self.assertEqual((exempt["paye_kobo"], exempt["tax"]["exempt"]), (0, True))
        self.assertEqual((taxed["paye_kobo"], taxed["tax"]["exempt"]), (500_15, False))
        self.assertEqual(taxed["tax"]["tax_year_kobo"], 6_001_80)

    def test_reliefs_come_off_before_tax(self):
        """200,000 a month, all basic. Pension 16,000, NHF 5,000, NHIS 3,000: 176,000 x 12 = 2,112,000;
        less 800,000 is 1,312,000 at 15% = 196,800 a year, 16,400 a month. Without them, 240,000 and 20,000."""
        rules = figures.Rules(rates=LAW, nhf=True)
        with_reliefs = paid(200_000, rules, nhf=True, nhis=3_000 * N)
        self.assertEqual(with_reliefs["tax"]["taxable_year_kobo"], 2_112_000 * N)
        self.assertEqual(with_reliefs["paye_kobo"], 16_400 * N)
        self.assertEqual(paid(200_000)["paye_kobo"], 20_000 * N)
        self.assertEqual(with_reliefs["net_kobo"], (200_000 - 16_000 - 5_000 - 3_000 - 16_400) * N)

    def test_a_one_time_amount_is_counted_once_and_not_twelve_times(self):
        """200,000 a month: 240,000 tax a year. With 500,000 once: 2,900,000, tax 315,000. So 75,000
        more this month. Times twelve it would be 6,000,000 more income and far more tax."""
        bonus = paid(200_000, once=(figures.Once("Bonus", 500_000 * N),))
        self.assertEqual(bonus["tax"]["once_tax_kobo"], 75_000 * N)
        self.assertEqual(bonus["paye_kobo"], 95_000 * N)
        self.assertEqual(bonus["net_kobo"], (700_000 - 95_000) * N)

    def test_a_one_time_amount_that_is_not_taxed_only_moves_the_net(self):
        refund = paid(200_000, once=(figures.Once("Transport refund", 10_000 * N, taxable=False),))
        self.assertEqual((refund["gross_kobo"], refund["paye_kobo"]), (200_000 * N, 20_000 * N))
        self.assertEqual(refund["net_kobo"], 190_000 * N)

    def test_taking_away_gives_back_its_tax_and_never_more_than_the_month_took(self):
        """100,000 off 200,000: 15,000 of tax back, leaving 5,000. 190,000 off: 28,500 would come back
        and the month only took 20,000, so PAYE is nothing and 8,500 is named."""
        half = paid(200_000, once=(figures.Once("Part month", -100_000 * N),))
        self.assertEqual((half["paye_kobo"], half["net_kobo"]), (5_000 * N, 95_000 * N))
        most = paid(200_000, once=(figures.Once("Part month", -190_000 * N),))
        self.assertEqual((most["paye_kobo"], most["tax"]["not_given_back_kobo"]), (0, 8_500 * N))

    def test_a_half_goes_up_to_the_kobo(self):
        self.assertEqual([figures.rounded(n, 2) for n in (1, 2, 3, -1)], [1, 1, 2, -1])
        self.assertEqual(figures.share(3, 1500), 0)  # 0.45 of a kobo
        self.assertEqual(figures.share(10, 1500), 2)  # 1.5


class PensionAndNhfTests(SimpleTestCase):
    PAY = figures.Pay(basic=100_000 * N, housing=60_000 * N, transport=40_000 * N, nhf=True,
                      allowances=(figures.Item("Hazard", 50_000 * N),))

    def test_pension_is_on_basic_housing_and_transport_only(self):
        """200,000 of the 250,000: 16,000 and 20,000. On the whole it would be 20,000 and 25,000."""
        worked = figures.work_out(self.PAY, RULES)
        self.assertEqual(worked["gross_kobo"], 250_000 * N)
        self.assertEqual((worked["pension_employee_kobo"], worked["pension_employer_kobo"]), (16_000 * N, 20_000 * N))

    def test_a_one_time_amount_is_not_in_the_pension_base(self):
        worked = figures.work_out(figures.Pay(basic=100_000 * N, once=(figures.Once("Bonus", 100_000 * N),)), RULES)
        self.assertEqual(worked["pension_employee_kobo"], 8_000 * N)

    def test_pension_is_off_when_the_school_says_so(self):
        worked = figures.work_out(self.PAY, NO_PENSION)
        self.assertEqual((worked["pension_employee_kobo"], worked["pension_employer_kobo"]), (0, 0))

    def test_nhf_needs_the_school_and_the_person(self):
        """2.5% of the basic 100,000, not of the 250,000."""
        on = figures.Rules(rates=LAW, nhf=True)
        self.assertEqual(figures.work_out(self.PAY, on)["nhf_kobo"], 2_500 * N)
        self.assertEqual(figures.work_out(self.PAY, RULES)["nhf_kobo"], 0)
        self.assertEqual(figures.work_out(figures.Pay(basic=100_000 * N), on)["nhf_kobo"], 0)

    def test_the_schools_own_charges_are_not_taken_from_anybody(self):
        """Five on 250,000: NSITF and ITF are each 1% of 1,250,000. Four pay no ITF."""
        worked = figures.work_out(self.PAY, RULES)
        five, four = figures.employer_charges([worked] * 5, RULES), figures.employer_charges([worked] * 4, RULES)
        self.assertEqual((five["nsitf_kobo"], five["itf_kobo"]), (12_500 * N, 12_500 * N))
        self.assertEqual((four["nsitf_kobo"], four["itf_kobo"]), (10_000 * N, 0))
        off = figures.Rules(rates=LAW, itf=False)
        self.assertEqual(figures.employer_charges([worked] * 5, off)["itf_kobo"], 0)
        self.assertEqual(
            worked["net_kobo"], worked["gross_kobo"] - worked["pension_employee_kobo"] - worked["paye_kobo"]
        )


class RatesTests(SimpleTestCase):
    def test_a_month_before_the_act_is_refused_and_not_guessed(self):
        with self.assertRaises(rates.NoRates):
            rates.for_month(date(2025, 12, 1))
        self.assertEqual(rates.for_month(date(2026, 1, 1)).bands, LAW.bands)

    def test_every_set_in_the_file_says_when_it_starts_and_where_it_is_from(self):
        for name, sets in rates._file().items():
            for one in sets:
                with self.subTest(rate=name, start=one.get("from")):
                    date.fromisoformat(one["from"])
                    self.assertTrue(one["source"].strip())

    def test_the_minimum_wage_is_the_files(self):
        self.assertEqual(LAW.minimum_wage_kobo, 70_000 * N)
