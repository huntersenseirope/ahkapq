"""SEC adapter tests use synthetic fixtures only; no live service or user data."""
import io
import json
import os
import ssl
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch, MagicMock

import research_data as r

CONTACT = 'maintainer@example.test'
CIK = '0000123456'
ACCESSION = '0000123456-26-000020'
OLD_ACCESSION = '0000123456-26-000010'
TICKERS = {'0': {'cik_str': 123456, 'ticker': 'DEMO', 'title': 'Demo Corporation'},
           '1': {'cik_str': 999, 'ticker': 'BRK-B', 'title': 'Class B Example'}}


def submissions():
    return {'name': 'Demo Corporation', 'filings': {'recent': {
        'form': ['8-K', '10-Q', '10-Q', '4'],
        'filingDate': ['2026-08-03', '2026-08-01', '2026-05-01', '2026-08-04'],
        'reportDate': ['2026-08-03', '2026-06-30', '2026-03-31', '2026-08-04'],
        'accessionNumber': ['0000123456-26-000021', ACCESSION, OLD_ACCESSION, '0000123456-26-000022'],
        'primaryDocument': ['current.htm', 'quarter.htm', 'old.htm', 'form4.xml'],
        'items': ['2.02,7.01,9.01', '', '', ''],
    }}}


def fact(value, start='2026-04-01', end='2026-06-30', accession=ACCESSION, form='10-Q'):
    entry = {'val': value, 'end': end, 'accn': accession, 'form': form, 'filed': '2026-08-01'}
    if start is not None:
        entry['start'] = start
    return entry


def facts():
    return {'facts': {'us-gaap': {
        'RevenueFromContractWithCustomerExcludingAssessedTax': {'units': {'USD': [
            fact(210), fact(390, '2026-01-01'), fact(180, '2026-01-01', '2026-03-31', OLD_ACCESSION),
            fact(999, accession=OLD_ACCESSION), fact(888, end='2025-06-30'),
        ]}},
        'NetIncomeLoss': {'units': {'USD': [fact(0), fact(11, '2026-01-01')]}},
        'EarningsPerShareDiluted': {'units': {'USD/shares': [fact(0.25), fact(0.45, '2026-01-01')]}},
        'NetCashProvidedByUsedInOperatingActivities': {'units': {'USD': [fact(70, '2026-01-01')]}},
        'CashAndCashEquivalentsAtCarryingValue': {'units': {'USD': [fact(120, None)]}},
        'Assets': {'units': {'USD': [fact(800, None), fact(750, None, '2026-03-31', OLD_ACCESSION)]}},
        'LongTermDebtNoncurrent': {'units': {'USD': [fact(99, None)]}},
        'LongTermDebtCurrent': {'units': {'USD': [fact(10, None)]}},
    }}}


def report():
    return r._filings(submissions(), CIK)[1]


class FakeResponse(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.client = r.Client(Path(self.tmp.name) / 'cache')
        self.responses = {
            r.TICKERS_URL: TICKERS,
            f'https://data.sec.gov/submissions/CIK{CIK}.json': submissions(),
            f'https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json': facts(),
            'https://www.sec.gov/Archives/edgar/data/123456/000012345626000021/current.htm':
                '<html><head><title>Hidden title</title></head><body><script>SECRET SCRIPT</script>'
                '<style>SECRET CSS</style><ix:header><ix:hidden>SECRET XBRL</ix:hidden></ix:header>'
                '<div hidden>HIDDEN ATTRIBUTE</div><div style="display: none">HIDDEN STYLE</div>'
                '<p>Item 2.02. Results of operations.</p><p>The release is in Exhibit 99.1.</p></body></html>',
        }
        self.calls = []
        self.wait = patch.object(r, '_wait_for_request')
        self.wait.start()
        self.addCleanup(self.wait.stop)
        self.open_patch = patch.object(self.client._opener, 'open', side_effect=self.open)
        self.open_patch.start()
        self.addCleanup(self.open_patch.stop)

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        value = self.responses.get(request.full_url)
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise AssertionError('Unexpected fixture URL: ' + request.full_url)
        data = value.encode() if isinstance(value, str) else json.dumps(value).encode()
        return FakeResponse(data, request.full_url)

    def snapshot(self):
        return self.client.snapshot('DEMO', CONTACT)

    def test_end_to_end_current_accession_periods_and_sources(self):
        result = self.snapshot()
        self.assertEqual(result['company_name'], 'Demo Corporation')
        self.assertEqual(result['cik'], CIK)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['latest_report']['accession'], ACCESSION)
        self.assertEqual(len(result['filings']), 3)
        self.assertEqual(result['filings'][0]['items'], ['2.02', '7.01', '9.01'])
        self.assertIn('Results of operations', result['filings'][0]['title'])
        revenue = [item for item in result['metrics'] if item['key'] == 'revenue']
        self.assertEqual({(item['value'], item['period_type']) for item in revenue}, {(210, 'quarter'), (390, 'year_to_date')})
        self.assertTrue(all(item['accession'] == ACCESSION and item['period_end'] == '2026-06-30' for item in result['metrics']))
        self.assertTrue(all(item['source_url'] == result['latest_report']['url'] for item in result['metrics']))
        self.assertEqual(len(self.calls), 4)
        self.assertTrue(all(0 < timeout <= r.REQUEST_TIMEOUT for _, timeout in self.calls))

    def test_zero_preserved_but_missing_metrics_not_fabricated(self):
        result = self.snapshot()
        income = [item for item in result['metrics'] if item['key'] == 'net_income' and item['period_type'] == 'quarter'][0]
        self.assertEqual(income['value'], 0)
        self.assertNotIn('liabilities', [item['key'] for item in result['metrics']])
        debt = [item for item in result['metrics'] if item['key'] == 'long_term_debt'][0]
        self.assertEqual(debt['label'], 'Long-term debt, non-current portion')
        self.assertEqual(debt['value'], 99)  # Never silently sums current and non-current tags.

    def test_primary_document_excerpt_strips_hidden_content_and_warns_about_exhibits(self):
        result = self.snapshot()
        excerpt = result['filings'][0]['excerpt']
        for hidden in ['SECRET', 'HIDDEN', 'Hidden title']:
            self.assertNotIn(hidden, excerpt)
        self.assertIn('Results of operations', excerpt)
        self.assertIn('Exhibit 99.1', excerpt)
        self.assertFalse(result['filings'][0]['excerpt_truncated'])
        self.assertTrue(any('only the primary document' in item for item in result['warnings']))

    def test_excerpt_is_bounded_and_marked_truncated(self):
        url = 'https://www.sec.gov/Archives/edgar/data/123456/000012345626000021/current.htm'
        self.responses[url] = '<p>' + 'Visible text. ' * 5000 + '</p>'
        result = self.snapshot()
        self.assertEqual(len(result['filings'][0]['excerpt']), r.MAX_EXCERPT_CHARS)
        self.assertTrue(result['filings'][0]['excerpt_truncated'])

    def test_source_failure_preserves_metadata_without_raw_exception_or_contact(self):
        url = f'https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json'
        self.responses[url] = urllib.error.URLError('Bad private detail ' + CONTACT)
        result = self.snapshot()
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['latest_report']['accession'], ACCESSION)
        self.assertEqual(result['metrics'], [])
        self.assertEqual(len(result['filings']), 3)
        self.assertNotIn(CONTACT, json.dumps(result))
        self.assertNotIn('Bad private detail', json.dumps(result))

    def test_document_failure_keeps_filing_link(self):
        url = 'https://www.sec.gov/Archives/edgar/data/123456/000012345626000021/current.htm'
        self.responses[url] = urllib.error.HTTPError(url, 403, 'Denied', {}, None)
        result = self.snapshot()
        self.assertEqual(result['filings'][0]['url'], url)
        self.assertNotIn('excerpt', result['filings'][0])
        self.assertTrue(any('refused' in warning for warning in result['warnings']))

    def test_success_cache_reused_and_never_persists_contact(self):
        first = self.snapshot()
        second = self.snapshot()
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(first, second)
        request = self.calls[0][0]
        self.assertIn(CONTACT, request.get_header('User-agent'))
        self.assertNotIn(CONTACT, json.dumps(first))
        for path in self.client.cache_dir.glob('*'):
            self.assertNotIn(CONTACT, path.name)
            self.assertNotIn(CONTACT, path.read_text())

    def test_stale_cache_is_not_returned_as_current_on_failure(self):
        self.snapshot()
        for path in self.client.cache_dir.glob('*.json'):
            entry = json.loads(path.read_text())
            entry['fetched_at'] = time.time() - 2 * r.TICKER_TTL
            path.write_text(json.dumps(entry))
        self.responses[r.TICKERS_URL] = urllib.error.URLError('offline')
        result = self.snapshot()
        self.assertEqual(result['status'], 'unavailable')
        self.assertIsNone(result['fetched_at'])
        self.assertIsNone(result['latest_report'])
        self.assertEqual(result['metrics'], [])

    def test_empty_invalid_contact_and_invalid_symbol_make_no_requests(self):
        for contact, symbol, status in [('', 'DEMO', 'not_configured'), ('bad', 'DEMO', 'unavailable'),
                                         ('good@example.test\nInjected: x', 'DEMO', 'unavailable'),
                                         (CONTACT, '../DEMO', 'unavailable')]:
            with self.subTest(contact=contact, symbol=symbol):
                result = self.client.snapshot(symbol, contact)
                self.assertEqual(result['status'], status)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.client.cache_dir.exists())

    def test_dot_shareclass_and_unknown_symbol(self):
        self.assertEqual(r.normalize_symbol('brk.b'), 'BRK-B')
        self.responses['https://data.sec.gov/submissions/CIK0000000999.json'] = {'filings': {'recent': {'form': []}}}
        result = self.client.snapshot('BRK.B', CONTACT)
        self.assertEqual(result['cik'], '0000000999')
        self.assertEqual(result['status'], 'unsupported')
        missing = self.client.snapshot('UNKNOWN', CONTACT)
        self.assertEqual(missing['status'], 'unsupported')
        self.assertEqual(missing['metrics'], [])

    def test_cancelled_request_makes_no_network_calls(self):
        event = threading.Event()
        event.set()
        result = self.client.snapshot('DEMO', CONTACT, event)
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('cancelled', result['warnings'][0])
        self.assertEqual(self.calls, [])

    def test_annual_report_and_amendment_never_substitute_original_facts(self):
        original = report()
        annual = dict(original, form='10-K', report_date='2026-06-30')
        data = {'facts': {'us-gaap': {'Revenues': {'units': {'USD': [
            fact(1000, '2025-07-01', form='10-K'), fact(250, form='10-K')
        ]}}}}}
        values = r._metrics(data, annual)
        self.assertEqual([(item['value'], item['period_type']) for item in values], [(1000, 'annual')])
        amended = dict(annual, form='10-K/A', accession='0000123456-26-000023')
        self.assertEqual(r._metrics(data, amended), [])

    def test_latest_period_wins_over_recent_amendment_to_older_period(self):
        data = submissions()
        recent = data['filings']['recent']
        for key, value in {'form': '10-Q/A', 'filingDate': '2026-08-05', 'reportDate': '2026-03-31',
                           'accessionNumber': '0000123456-26-000030', 'primaryDocument': 'amendment.htm', 'items': ''}.items():
            recent[key].insert(0, value)
        self.responses[f'https://data.sec.gov/submissions/CIK{CIK}.json'] = data
        self.assertEqual(self.snapshot()['latest_report']['accession'], ACCESSION)

    def test_missing_new_report_period_never_silently_selects_older_report(self):
        data = submissions()
        recent = data['filings']['recent']
        for key, value in {'form': '10-Q/A', 'filingDate': '2026-08-05', 'reportDate': '',
                           'accessionNumber': '0000123456-26-000030', 'primaryDocument': 'amendment.htm', 'items': ''}.items():
            recent[key].insert(0, value)
        self.responses[f'https://data.sec.gov/submissions/CIK{CIK}.json'] = data
        result = self.snapshot()
        self.assertEqual(result['latest_report']['accession'], '0000123456-26-000030')
        self.assertIsNone(result['latest_report']['report_date'])
        self.assertEqual(result['metrics'], [])
        self.assertTrue(any('no usable reporting date' in item for item in result['warnings']))

    def test_new_transition_or_foreign_report_does_not_fall_back_to_old_domestic_facts(self):
        for form in ('10-KT', '10-QT/A', '20-F', '40-F/A'):
            with self.subTest(form=form):
                data = submissions()
                recent = data['filings']['recent']
                for key, value in {'form': form, 'filingDate': '2026-08-05', 'reportDate': '2026-07-31',
                                   'accessionNumber': '0000123456-26-000030', 'primaryDocument': 'newreport.htm', 'items': ''}.items():
                    recent[key].insert(0, value)
                with patch.object(self.client, '_cached', return_value=None):
                    self.responses[f'https://data.sec.gov/submissions/CIK{CIK}.json'] = data
                    self.calls.clear()
                    result = self.snapshot()
                self.assertEqual(result['latest_report']['form'], form)
                self.assertEqual(result['latest_report']['report_date'], '2026-07-31')
                self.assertEqual(result['status'], 'unsupported')
                self.assertEqual(result['metrics'], [])
                self.assertTrue(any('older domestic-report metrics were not substituted' in item for item in result['warnings']))
                self.assertFalse(any('companyfacts' in request.full_url for request, _ in self.calls))

    def test_tls_failure_has_actionable_fixed_message_without_private_exception(self):
        self.responses[r.TICKERS_URL] = urllib.error.URLError(ssl.SSLCertVerificationError(1, CONTACT))
        result = self.snapshot()
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('certificate configuration', result['warnings'][0])
        self.assertNotIn(CONTACT, json.dumps(result))

    def test_current_period_amendment_is_explicit_and_missing_facts_stay_missing(self):
        data = submissions()
        recent = data['filings']['recent']
        for key, value in {'form': '10-Q/A', 'filingDate': '2026-08-05', 'reportDate': '2026-06-30',
                           'accessionNumber': '0000123456-26-000030', 'primaryDocument': 'amendment.htm', 'items': ''}.items():
            recent[key].insert(0, value)
        self.responses[f'https://data.sec.gov/submissions/CIK{CIK}.json'] = data
        result = self.snapshot()
        self.assertEqual(result['latest_report']['form'], '10-Q/A')
        self.assertEqual(result['metrics'], [])
        self.assertTrue(any('amendment' in item for item in result['warnings']))

    def test_nonfinite_ambiguous_or_wrong_unit_values_are_omitted(self):
        data = facts()
        data['facts']['us-gaap']['NetIncomeLoss']['units']['USD'] = [fact(True), fact(float('inf')), fact(float('nan'))]
        data['facts']['us-gaap']['Assets']['units']['USD'].append(fact(999, None))
        data['facts']['us-gaap']['EarningsPerShareDiluted']['units'] = {'USD': [fact(5)]}
        values = r._metrics(data, report())
        self.assertNotIn('net_income', [item['key'] for item in values])
        self.assertNotIn('assets', [item['key'] for item in values])
        self.assertNotIn('diluted_eps', [item['key'] for item in values])

    def test_no_us_gaap_or_empty_facts_preserves_report(self):
        self.responses[f'https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json'] = {'facts': {'ifrs-full': {}}}
        result = self.snapshot()
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['metrics'], [])
        self.assertEqual(result['latest_report']['accession'], ACCESSION)

    def test_no_more_than_five_filings_and_one_document_fetch(self):
        data = submissions()
        recent = data['filings']['recent']
        for n in range(40, 50):
            for key, value in {'form': '8-K', 'filingDate': '2026-08-06', 'reportDate': '2026-08-06',
                               'accessionNumber': f'0000123456-26-0000{n}', 'primaryDocument': f'current{n}.htm', 'items': '8.01'}.items():
                recent[key].insert(0, value)
        self.responses[f'https://data.sec.gov/submissions/CIK{CIK}.json'] = data
        self.responses['https://www.sec.gov/Archives/edgar/data/123456/000012345626000049/current49.htm'] = '<p>Current report</p>'
        result = self.snapshot()
        self.assertEqual(len(result['filings']), 5)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(len([item for item in result['filings'] if 'excerpt' in item]), 1)

    def test_trickling_response_obeys_aggregate_deadline(self):
        clock = [100.0]
        class TricklingResponse(FakeResponse):
            def read1(self, size):
                clock[0] += 6
                return super().read(1)
            def read(self, size):
                raise AssertionError('Use read1 so the overall deadline is checked between network reads')
        response = TricklingResponse(json.dumps(TICKERS).encode(), r.TICKERS_URL)
        with patch.object(self.client._opener, 'open', return_value=response), patch.object(r.time, 'monotonic', side_effect=lambda: clock[0]):
            result = self.snapshot()
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('timed out', result['warnings'][0])
        self.assertLessEqual(clock[0], 100 + r.SNAPSHOT_TIMEOUT + r.REQUEST_TIMEOUT)

    def test_oversized_json_and_document_are_bounded(self):
        with patch.object(r, 'MAX_JSON_BYTES', 8):
            result = self.snapshot()
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('size limit', result['warnings'][0])
        self.calls.clear()
        with patch.object(r, 'MAX_DOCUMENT_BYTES', 40):
            result = self.snapshot()
        self.assertTrue(result['filings'][0]['excerpt_truncated'])


class SourceSecurityTests(unittest.TestCase):
    def test_empty_default_ca_store_uses_verified_system_bundle(self):
        context = MagicMock()
        context.get_ca_certs.return_value = []
        with patch.dict(os.environ, {}, clear=True), patch.object(r.ssl, 'create_default_context', return_value=context), patch.object(r.Path, 'is_file', return_value=True):
            self.assertIs(r._tls_context(), context)
        context.load_verify_locations.assert_called_once_with(cafile='/etc/ssl/cert.pem')
        self.assertNotIn('verify_mode', context.__dict__)
        self.assertNotIn('check_hostname', context.__dict__)

    def test_configured_or_populated_ca_store_is_not_overridden(self):
        for explicit in ({'SSL_CERT_FILE': '/user/ca.pem'}, {'SSL_CERT_DIR': '/user/certs'}, {}):
            context = MagicMock()
            context.get_ca_certs.return_value = [] if explicit else [{'subject': 'Example CA'}]
            with self.subTest(explicit=explicit), patch.dict(os.environ, explicit, clear=True), patch.object(r.ssl, 'create_default_context', return_value=context), patch.object(r.Path, 'is_file', return_value=True):
                self.assertIs(r._tls_context(), context)
            context.load_verify_locations.assert_not_called()

    def test_only_exact_sec_host_and_supported_paths_allowed(self):
        accepted = [r.TICKERS_URL, 'https://data.sec.gov/submissions/CIK0000123456.json',
                    'https://data.sec.gov/api/xbrl/companyfacts/CIK0000123456.json',
                    'https://www.sec.gov/Archives/edgar/data/123456/000012345626000021/current.htm']
        for url in accepted:
            self.assertEqual(r._safe_url(url), url)
        for url in ['http://www.sec.gov/files/company_tickers.json',
                    'https://data.sec.gov.evil.test/submissions/CIK0000123456.json',
                    'https://user:pass@data.sec.gov/submissions/CIK0000123456.json',
                    'https://data.sec.gov:444/submissions/CIK0000123456.json',
                    'https://data.sec.gov/submissions/CIK0000123456.json?secret=a',
                    'https://data.sec.gov/submissions/CIK0000123456.json#fragment',
                    'https://www.sec.gov/Archives/edgar/data/123456/000012345626000021/../secret',
                    'https://www.sec.gov/Archives/edgar/data/123456/000012345626000021/%2e%2e',
                    'https://127.0.0.1/submissions/CIK0000123456.json', 'file:///tmp/data.json']:
            with self.subTest(url=url), self.assertRaises(r.ResearchDataError):
                r._safe_url(url)

    def test_redirect_is_rejected_before_forwarding_headers(self):
        handler = r._NoRedirects()
        request = urllib.request.Request(r.TICKERS_URL, headers={'User-Agent': CONTACT})
        with self.assertRaises(r.ResearchDataError):
            handler.redirect_request(request, None, 302, '', {}, 'https://evil.test/collect')
        with self.assertRaises(r.ResearchDataError):
            handler.redirect_request(request, None, 302, '', {}, 'https://www.sec.gov/new-path')

    def test_deadline_and_cancellation_apply_even_before_cache_use(self):
        with self.assertRaisesRegex(r.ResearchDataError, 'timed out'):
            r._check(time.monotonic() - 1, None)
        event = threading.Event()
        event.set()
        with self.assertRaisesRegex(r.ResearchDataError, 'cancelled'):
            r._check(time.monotonic() + 10, event)

    def test_request_start_throttle_is_shared_and_spaced(self):
        clock = [10.0]
        with patch.object(r, '_LAST_REQUEST', 9.9), patch.object(r.time, 'monotonic', side_effect=lambda: clock[0]), patch.object(r.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0] + max(seconds, 1e-8))):
            r._wait_for_request(12, None)
            first = r._LAST_REQUEST
            r._wait_for_request(12, None)
            second = r._LAST_REQUEST
        self.assertGreaterEqual(first, 10.16)
        self.assertGreaterEqual(second - first, 0.26)


if __name__ == '__main__':
    unittest.main()
