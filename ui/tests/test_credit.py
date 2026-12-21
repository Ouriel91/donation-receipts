"""Offline boundary checks using synthetic donation records only."""
from decimal import Decimal
import unittest
from web_ui import approved_credit, credit_details, reporting_text

class CreditTests(unittest.TestCase):
    def test_years(self):
        limits = [(190,9322000),(190,9294000),(190,9517000),(200,10019808),
                  (207,10354816),(207,10354816),(207,10354816)]
        for year,(threshold,limit) in enumerate(limits,2020):
            with self.subTest(year=year):
                self.assertEqual(approved_credit(year,Decimal(threshold)),0)
                self.assertEqual(approved_credit(year,Decimal(threshold+1)),float(Decimal(threshold+1)*Decimal('.35')))
                self.assertEqual(approved_credit(year,Decimal(limit+100)),float(Decimal(limit)*Decimal('.35')))
        for year in (2019,2027):
            self.assertIsNone(approved_credit(year,Decimal(900)))

    def test_eligibility_and_reporting_are_distinct(self):
        rows=[dict(id=n,tax=t,eligible=ok,money=320) for n,t,ok in [
            (1,'',True),(2,'0000',True),(3,'bad',True),(4,'123456',True),(5,'123456',True),
            (6,'446699',False),(7,'998877',True),(8,'332211',True),(8,'332212',True)]]
        self.assertEqual(credit_details(2025,rows)['estimate'],672)
        self.assertEqual(credit_details(2026,rows)['estimate'],672)
        self.assertTrue(rows[0]['eligible'])
        self.assertEqual(rows[0]['digital'],'missing')
        self.assertEqual(rows[3]['digital'],'check')
        self.assertEqual(rows[5]['digital'],'indicator')
        self.assertFalse(rows[5]['eligible'])

    def test_excel_numbers_and_collisions(self):
        self.assertEqual(reporting_text('001234'), '001234')
        self.assertEqual(reporting_text(1234.0), '1234')
        self.assertEqual(reporting_text('1234.0'), '1234.0')
        rows=[dict(id=i, tax=reporting_text(t),eligible=i!=1,money=300)
              for i,t in enumerate(['001234',1234.0,1.1,10**16,2345.0])]
        info=credit_details(2026,rows)
        self.assertEqual((info['year'],info['withoutIndicator'],info['estimate']), (2026,3,420))
        rows[-1]['money']=200
        self.assertEqual(credit_details(2026,rows)['estimate'],385)
