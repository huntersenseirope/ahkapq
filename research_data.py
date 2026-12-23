# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Bounded, read-only SEC EDGAR research context; no credentials or trading actions.

Only current-accession, current-period US-GAAP facts are presented. A company
filing's prose is untrusted source material, not an instruction to an analyst.
"""
import hashlib
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import ssl
import threading
import time
from datetime import date, datetime, timezone
import urllib.error
import urllib.parse
import urllib.request

TICKERS_URL = 'https://www.sec.gov/files/company_tickers.json'
DATA_TTL = 15 * 60
TICKER_TTL = 24 * 60 * 60
SNAPSHOT_TIMEOUT = 20.0
REQUEST_TIMEOUT = 6.0
MAX_JSON_BYTES = 25 * 1024 * 1024
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
MAX_EXCERPT_CHARS = 7000
_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST = 0.0


class ResearchDataError(Exception):
    """Public, fixed-text error. Never include a request header or raw exception."""


def validate_contact_email(value):
    """Validate the user-declared SEC contact. Empty means not configured."""
    if not isinstance(value, str):
        raise ValueError('Enter a valid contact email for SEC data requests.')
    value = value.strip()
    if not value:
        return ''
    if (len(value) > 254 or not re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+",
            value) or '..' in value.split('@', 1)[0]
            or value.startswith('.') or value.split('@', 1)[0].endswith('.')):
        raise ValueError('Enter a valid contact email for SEC data requests.')
    return value


def normalize_symbol(value):
    if not isinstance(value, str):
        raise ValueError('Invalid stock symbol for SEC research.')
    symbol = value.strip().upper().replace('.', '-')
    if not re.fullmatch(r'[A-Z][A-Z0-9]{0,9}(?:-[A-Z0-9]{1,3})?', symbol):
        raise ValueError('Invalid stock symbol for SEC research.')
    return symbol


def _now_iso(timestamp=None):
    return datetime.fromtimestamp(time.time() if timestamp is None else timestamp,
                                  timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _valid_date(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _cancelled(cancel):
    return bool(cancel and (cancel.is_set() if hasattr(cancel, 'is_set') else cancel()))


def _check(deadline, cancel):
    if _cancelled(cancel):
        raise ResearchDataError('SEC data request was cancelled.')
    if time.monotonic() >= deadline:
        raise ResearchDataError('SEC data request timed out.')


def _safe_url(url):
    if not isinstance(url, str) or len(url) > 700 or any(ord(c) < 33 or ord(c) > 126 for c in url):
        raise ResearchDataError('Invalid SEC source URL.')
    try:
        parsed = urllib.parse.urlsplit(url)
        port = parsed.port
    except ValueError:
        raise ResearchDataError('Invalid SEC source URL.') from None
    if (parsed.scheme != 'https' or parsed.hostname not in ('data.sec.gov', 'www.sec.gov')
            or parsed.username or parsed.password or port not in (None, 443)
            or parsed.query or parsed.fragment or '%' in parsed.netloc
            or '..' in parsed.path or '\\' in parsed.path or '%' in parsed.path):
        raise ResearchDataError('Only approved HTTPS SEC source URLs are allowed.')
    allowed = ((parsed.hostname == 'www.sec.gov' and parsed.path == '/files/company_tickers.json')
               or (parsed.hostname == 'data.sec.gov' and re.fullmatch(
                   r'/(?:submissions|api/xbrl/companyfacts)/CIK\d{10}\.json', parsed.path))
               or (parsed.hostname == 'www.sec.gov' and re.fullmatch(
                   r'/Archives/edgar/data/\d{1,10}/\d{18}/[A-Za-z0-9][A-Za-z0-9._-]{0,199}', parsed.path)))
    if not allowed:
        raise ResearchDataError('Unapproved SEC source path.')
    return url


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ResearchDataError('SEC redirect refused; the source is temporarily unavailable.')


def _wait_for_request(deadline, cancel):
    global _LAST_REQUEST
    # Shared across all clients and symbols, including concurrent research scans.
    while True:
        _check(deadline, cancel)
        with _REQUEST_LOCK:
            delay = 0.26 - (time.monotonic() - _LAST_REQUEST)
            if delay <= 0:
                _LAST_REQUEST = time.monotonic()
                return
        if cancel and hasattr(cancel, 'wait'):
            cancel.wait(min(0.05, delay))
        else:
            time.sleep(min(0.05, delay))


_ITEM_NAMES = {
    '1.01': 'Material agreement', '1.02': 'Agreement termination', '1.03': 'Bankruptcy',
    '1.05': 'Material cybersecurity incident', '2.01': 'Acquisition or disposal',
    '2.02': 'Results of operations', '2.03': 'Financial obligation',
    '2.04': 'Obligation trigger', '2.05': 'Exit or disposal costs', '2.06': 'Impairments',
    '3.01': 'Listing notice', '3.02': 'Unregistered equity sale', '3.03': 'Security holder rights',
    '4.01': 'Auditor change', '4.02': 'Non-reliance on financial statements',
    '5.01': 'Change in control', '5.02': 'Directors or officers', '5.03': 'Charter or bylaws',
    '5.07': 'Shareholder vote', '7.01': 'Regulation FD disclosure',
    '8.01': 'Other events', '9.01': 'Financial statements and exhibits',
}
_SUPPORTED_PERIODIC_FORMS = {'10-K', '10-K/A', '10-Q', '10-Q/A'}
# Keep newer reports outside our extraction coverage visible. Ignoring these
# would incorrectly label an older domestic report as the latest financials.
_UNSUPPORTED_PERIODIC_FORMS = {'10-KT', '10-KT/A', '10-QT', '10-QT/A',
                               '20-F', '20-F/A', '40-F', '40-F/A'}
_PERIODIC_FORMS = _SUPPORTED_PERIODIC_FORMS | _UNSUPPORTED_PERIODIC_FORMS
_FILING_FORMS = _PERIODIC_FORMS | {'8-K', '8-K/A'}


def _filings(submissions, cik):
    recent = submissions.get('filings', {}).get('recent', {})
    if not isinstance(recent, dict) or not isinstance(recent.get('form'), list):
        return []
    def field(name, index):
        values = recent.get(name, [])
        return values[index] if isinstance(values, list) and index < len(values) else ''
    result = []
    for index, form in enumerate(recent['form'][:2000]):
        if form not in _FILING_FORMS:
            continue
        accession = field('accessionNumber', index)
        filed, report_date = field('filingDate', index), field('reportDate', index)
        document = field('primaryDocument', index)
        if (not isinstance(accession, str) or not re.fullmatch(r'\d{10}-\d{2}-\d{6}', accession)
                or not _valid_date(filed) or not isinstance(document, str)
                or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,199}', document)):
            continue
        url = f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace("-", "")}/{document}'
        raw_items = field('items', index)
        items = list(dict.fromkeys(re.findall(r'(?<!\d)[1-9]\.\d{2}(?!\d)', raw_items))) if isinstance(raw_items, str) else []
        base = form.replace('/A', '')
        title = {'10-K': 'Annual report', '10-Q': 'Quarterly report', '8-K': 'Current report',
                 '10-KT': 'Annual transition report', '10-QT': 'Quarterly transition report',
                 '20-F': 'Foreign-issuer annual report', '40-F': 'Canadian-issuer annual report'}[base]
        if '/A' in form:
            title += ' (amendment)'
        if base == '8-K' and items:
            title += ': ' + '; '.join(f'Item {item} — {_ITEM_NAMES.get(item, "Disclosure")}' for item in items[:3])
        result.append({'form': form, 'filed': filed,
                       'report_date': report_date if _valid_date(report_date) else None,
                       'accession': accession, 'title': title, 'url': _safe_url(url), 'items': items})
    return sorted(result, key=lambda item: (item['filed'], item['accession']), reverse=True)


# Each fallback is used independently, never summed with another taxonomy tag.
# The chosen tag is also exposed so readers can inspect the precise definition.
_METRICS = (
    ('revenue', 'Revenue', 'USD', ('RevenueFromContractWithCustomerExcludingAssessedTax',
                                'RevenueFromContractWithCustomerIncludingAssessedTax', 'Revenues', 'SalesRevenueNet')),
    ('net_income', 'Net income', 'USD', ('NetIncomeLoss',)),
    ('operating_income', 'Operating income', 'USD', ('OperatingIncomeLoss',)),
    ('diluted_eps', 'Diluted earnings per share', 'USD/shares', ('EarningsPerShareDiluted',)),
    ('operating_cash_flow', 'Net cash from operating activities', 'USD', ('NetCashProvidedByUsedInOperatingActivities',)),
    ('capital_expenditure', 'Cash paid for property, plant and equipment', 'USD', ('PaymentsToAcquirePropertyPlantAndEquipment',)),
    ('cash', 'Cash and cash equivalents', 'USD', ('CashAndCashEquivalentsAtCarryingValue',)),
    ('assets', 'Total assets', 'USD', ('Assets',)),
    ('liabilities', 'Total liabilities', 'USD', ('Liabilities',)),
    ('long_term_debt', 'Long-term debt (as reported)', 'USD', ('LongTermDebt', 'LongTermDebtNoncurrent')),
)
_INSTANT = {'cash', 'assets', 'liabilities', 'long_term_debt'}


def _metrics(companyfacts, report):
    """Select facts reported in this exact filing, with explicit period semantics."""
    gaap = companyfacts.get('facts', {}).get('us-gaap', {})
    if not isinstance(gaap, dict) or not report.get('report_date'):
        return []
    end = _valid_date(report['report_date'])
    result = []
    for key, label, unit, tags in _METRICS:
        for tag in tags:
            fact = gaap.get(tag, {})
            units = fact.get('units', {}) if isinstance(fact, dict) else {}
            entries = units.get(unit, []) if isinstance(units, dict) else []
            candidates = {}
            for item in entries if isinstance(entries, list) else []:
                if not isinstance(item, dict):
                    continue
                value = item.get('val')
                form = item.get('form')
                if (not isinstance(form, str) or item.get('accn') != report['accession'] or item.get('end') != report['report_date']
                        or form.replace('/A', '') != report['form'].replace('/A', '')
                        or not _valid_date(item.get('filed'))
                        or isinstance(value, bool) or not isinstance(value, (int, float))
                        or (isinstance(value, float) and not math.isfinite(value))):
                    continue
                start = _valid_date(item.get('start'))
                if key in _INSTANT:
                    if item.get('start'):
                        continue
                    period_type, duration = 'instant', 0
                else:
                    if not start or start > end:
                        continue
                    duration = (end - start).days + 1
                    if report['form'].startswith('10-K') and 300 <= duration <= 400:
                        period_type = 'annual'
                    elif report['form'].startswith('10-Q') and 60 <= duration <= 120:
                        period_type = 'quarter'
                    elif report['form'].startswith('10-Q') and 121 <= duration <= 310:
                        period_type = 'year_to_date'
                    else:
                        continue
                # Duplicate dimensional/custom values are not combined. Reject
                # ambiguous standard facts sharing a period but different values.
                bucket = candidates.setdefault(period_type, [])
                bucket.append((duration, item))
            chosen = []
            for period_type, candidates_for_period in candidates.items():
                longest = max(duration for duration, _ in candidates_for_period)
                matching = [item for duration, item in candidates_for_period if duration == longest]
                if len({(item.get('start'), item['val']) for item in matching}) != 1:
                    continue
                item = max(matching, key=lambda row: row['filed'])
                actual_label = ('Long-term debt, non-current portion'
                                if tag == 'LongTermDebtNoncurrent' else label)
                chosen.append({'key': key, 'label': actual_label, 'value': item['val'], 'unit': unit,
                               'period_start': item.get('start') if period_type != 'instant' else None,
                               'period_end': item['end'], 'period_type': period_type,
                               'filed': item['filed'], 'form': item['form'], 'accession': item['accn'],
                               'source_url': report['url'], 'tag': tag})
            if chosen:
                result.extend(sorted(chosen, key=lambda item: item['period_type']))
                break
    return result


class _PrimaryText(HTMLParser):
    """Extract visible primary-document text; never interpret scripts or links."""
    _hidden = {'script', 'style', 'noscript', 'head', 'ix:hidden', 'ix:header', 'ix:references',
               'ix:resources', 'xbrli:context', 'xbrli:unit', 'template'}
    _void = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}
    _blocks = {'p', 'div', 'br', 'tr', 'td', 'th', 'li', 'h1', 'h2', 'h3', 'h4', 'section', 'table'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.parts = []
        self.length = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        style = re.sub(r'\s+', '', attrs.get('style', '').lower())
        hidden = bool(self.stack and self.stack[-1][1]) or tag in self._hidden or 'hidden' in attrs or attrs.get('aria-hidden', '').lower() == 'true' or 'display:none' in style or 'visibility:hidden' in style
        if tag not in self._void:
            self.stack.append((tag, hidden))
        if not hidden and tag in self._blocks:
            self.handle_data('\n')

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self._void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break
        if tag in self._blocks:
            self.handle_data('\n')

    def handle_data(self, data):
        if self.length >= MAX_EXCERPT_CHARS * 4 or (self.stack and self.stack[-1][1]):
            return
        self.parts.append(data[:MAX_EXCERPT_CHARS * 4 - self.length])
        self.length += len(self.parts[-1])

    def text(self):
        return re.sub(r'\s+', ' ', ' '.join(self.parts)).strip()


def _tls_context():
    context = ssl.create_default_context()
    # Some python.org macOS installations have no bundled CA certificates. Use
    # the operating system's public trust bundle, without weakening verification
    # or overriding a user-supplied SSL_CERT_FILE / SSL_CERT_DIR configuration.
    explicit_store = 'SSL_CERT_FILE' in os.environ or 'SSL_CERT_DIR' in os.environ
    system_bundle = Path('/etc/ssl/cert.pem')
    if not explicit_store and not context.get_ca_certs() and system_bundle.is_file():
        context.load_verify_locations(cafile=str(system_bundle))
    return context


class Client:
    def __init__(self, cache_dir):
        self.cache_dir = Path(cache_dir)
        self._cache_lock = threading.Lock()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=_tls_context()), _NoRedirects())

    def _cached(self, url, ttl, max_bytes):
        path = self.cache_dir / (hashlib.sha256(url.encode()).hexdigest() + '.json')
        try:
            if path.stat().st_size > max_bytes * 2 + 1024:
                return None
            entry = json.loads(path.read_text(encoding='utf-8'))
            fetched_at = entry['fetched_at']
            if (entry.get('url') == url and isinstance(fetched_at, (int, float))
                    and 0 <= time.time() - fetched_at < ttl and 'payload' in entry):
                return entry
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def _save_cache(self, url, entry):
        # No request headers, User-Agent or contact address enter this file.
        path = self.cache_dir / (hashlib.sha256(url.encode()).hexdigest() + '.json')
        try:
            with self._cache_lock:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix('.tmp')
                temporary.write_text(json.dumps(entry, ensure_ascii=False), encoding='utf-8')
                temporary.replace(path)
        except OSError:
            pass  # Cache failure must not discard valid source data.

    def _fetch(self, url, contact, ttl, deadline, cancel, *, document=False):
        url = _safe_url(url)
        _check(deadline, cancel)
        max_bytes = MAX_DOCUMENT_BYTES if document else MAX_JSON_BYTES
        cached = self._cached(url, ttl, max_bytes)
        if cached:
            return cached['payload'], cached['fetched_at'], bool(cached.get('truncated'))
        _wait_for_request(deadline, cancel)
        request = urllib.request.Request(url, headers={
            'User-Agent': f'SignalDesk research application {contact}',
            'Accept': 'text/html,text/plain' if document else 'application/json',
            'Accept-Encoding': 'identity',
        })
        try:
            with self._opener.open(request, timeout=max(0.1, min(REQUEST_TIMEOUT, deadline - time.monotonic()))) as response:
                if response.geturl() != url:
                    raise ResearchDataError('SEC redirect refused; the source is temporarily unavailable.')
                chunks, size = [], 0
                while size <= max_bytes:
                    _check(deadline, cancel)
                    # Update a standard urllib HTTPS socket's timeout as the total
                    # budget shrinks; other response objects need no private API.
                    sock = getattr(getattr(getattr(response, 'fp', None), 'raw', None), '_sock', None)
                    if sock is not None:
                        sock.settimeout(max(0.1, min(REQUEST_TIMEOUT, deadline - time.monotonic())))
                    # read1 returns after one underlying read, so a trickling
                    # response cannot hide inside read(n) past our total deadline.
                    read = getattr(response, 'read1', response.read)
                    chunk = read(min(64 * 1024, max_bytes + 1 - size))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                truncated = size > max_bytes
                if truncated and not document:
                    raise ResearchDataError('SEC response exceeded the research data size limit.')
                raw = b''.join(chunks)[:max_bytes]
                _check(deadline, cancel)
                if document:
                    payload = raw.decode('utf-8', errors='replace')
                else:
                    payload = json.loads(raw)
                    if not isinstance(payload, dict):
                        raise ResearchDataError('SEC returned an unsupported data format.')
        except ResearchDataError:
            raise
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            exc.close()
            if code == 429:
                raise ResearchDataError('SEC rate limit reached; try again later.') from None
            if code == 403:
                raise ResearchDataError('SEC access was refused; verify the contact email and retry later.') from None
            if code == 404:
                raise ResearchDataError('The requested SEC source was not found.') from None
            raise ResearchDataError('SEC data is temporarily unavailable.') from None
        except ssl.SSLCertVerificationError:
            raise ResearchDataError('SEC TLS certificate verification failed; check the Python or system certificate configuration.') from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise ResearchDataError('SEC TLS certificate verification failed; check the Python or system certificate configuration.') from None
            raise ResearchDataError('SEC could not be reached within the request time limit.') from None
        except (TimeoutError, OSError):
            raise ResearchDataError('SEC could not be reached within the request time limit.') from None
        except (ValueError, TypeError, UnicodeError):
            raise ResearchDataError('SEC returned unreadable research data.') from None
        fetched_at = time.time()
        self._save_cache(url, {'url': url, 'fetched_at': fetched_at, 'payload': payload, 'truncated': truncated})
        return payload, fetched_at, truncated

    def snapshot(self, symbol, contact_email, cancel=None):
        result = {'symbol': str(symbol)[:24], 'status': 'unavailable', 'company_name': '', 'cik': None,
                  'fetched_at': None, 'latest_report': None, 'metrics': [], 'filings': [], 'warnings': []}
        try:
            canonical = normalize_symbol(symbol)
            result['symbol'] = canonical
            contact = validate_contact_email(contact_email)
        except ValueError as exc:
            result['warnings'].append(str(exc))
            return result
        if not contact:
            result.update(status='not_configured', warnings=['Set a contact email to enable official SEC filing data.'])
            return result
        deadline = time.monotonic() + SNAPSHOT_TIMEOUT
        times = []
        try:
            tickers, _, _ = self._fetch(TICKERS_URL, contact, TICKER_TTL, deadline, cancel)
            company = None
            for row in tickers.values():
                if not isinstance(row, dict):
                    continue
                try:
                    matched = normalize_symbol(row.get('ticker')) == canonical
                except ValueError:
                    continue
                if matched:
                    company = row
                    break
            cik = company.get('cik_str') if company else None
            if isinstance(cik, bool) or not re.fullmatch(r'\d{1,10}', str(cik or '')) or int(cik) <= 0:
                result.update(status='unsupported', warnings=['No SEC company identifier was found for this symbol.'])
                return result
            cik = str(int(cik)).zfill(10)
            result.update(cik=cik, company_name=str(company.get('title', ''))[:200])
            submissions, fetched, _ = self._fetch(f'https://data.sec.gov/submissions/CIK{cik}.json', contact, DATA_TTL, deadline, cancel)
            times.append(fetched)
            if isinstance(submissions.get('name'), str):
                result['company_name'] = submissions['name'][:200]
            all_filings = _filings(submissions, cik)
            result['filings'] = all_filings[:5]
            reports = [item for item in all_filings if item['form'] in _PERIODIC_FORMS]
            if not reports:
                result.update(status='unsupported', warnings=['No recent 10-Q or 10-K was found. Foreign-issuer and fund financial statements are not supported in this version.'])
            else:
                report = max(reports, key=lambda item: (item.get('report_date') or '', item['filed'], item['accession']))
                unknown_period = [item for item in reports if not item.get('report_date') and item['filed'] >= report['filed']]
                if unknown_period:
                    report = max(unknown_period, key=lambda item: (item['filed'], item['accession']))
                    result['warnings'].append('The newest periodic filing has no usable reporting date; current-period metrics cannot be selected reliably.')
                result['latest_report'] = {key: report[key] for key in ('form', 'filed', 'report_date', 'accession', 'url')}
                result['status'] = 'ok'
                if '/A' in report['form']:
                    result['warnings'].append('The latest report for this period is an amendment; only facts tagged to that accession are shown.')
                if report['form'] not in _SUPPORTED_PERIODIC_FORMS:
                    result['status'] = 'unsupported'
                    result['warnings'].append(f"The latest report is a {report['form']}. Metrics for transition and foreign-issuer reports are not supported; older domestic-report metrics were not substituted.")
                else:
                    try:
                        companyfacts, fetched, _ = self._fetch(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json', contact, DATA_TTL, deadline, cancel)
                        times.append(fetched)
                        result['metrics'] = _metrics(companyfacts, report)
                        if not result['metrics']:
                            result['status'] = 'partial'
                            result['warnings'].append('No supported US-GAAP facts matched the latest report accession and period. Older-period facts were not substituted.')
                        elif len({item['key'] for item in result['metrics']}) < len(_METRICS):
                            result['status'] = 'partial'
                            result['warnings'].append('Some standardized metrics are absent from the latest filing; missing values are not estimated.')
                    except ResearchDataError as exc:
                        result['status'] = 'partial'
                        result['warnings'].append(str(exc))
            current = next((item for item in result['filings'] if item['form'].startswith('8-K')), None)
            if current:
                try:
                    document, fetched, truncated = self._fetch(current['url'], contact, DATA_TTL, deadline, cancel, document=True)
                    times.append(fetched)
                    parser = _PrimaryText()
                    parser.feed(document)
                    text = parser.text()
                    current['excerpt'] = text[:MAX_EXCERPT_CHARS]
                    current['excerpt_truncated'] = bool(truncated or len(text) > MAX_EXCERPT_CHARS or parser.length >= MAX_EXCERPT_CHARS * 4)
                    result['warnings'].append('The 8-K excerpt covers only the primary document. Exhibits, press releases and earnings guidance may be omitted; follow the source link to review attachments.')
                    if not text:
                        if result['status'] == 'ok':
                            result['status'] = 'partial'
                        result['warnings'].append('The 8-K primary document contained no extractable visible text.')
                except (ResearchDataError, ValueError) as exc:
                    if result['status'] == 'ok':
                        result['status'] = 'partial'
                    result['warnings'].append(str(exc) if isinstance(exc, ResearchDataError) else 'The 8-K primary document could not be read.')
        except ResearchDataError as exc:
            result['warnings'].append(str(exc))
        except (TypeError, KeyError, AttributeError):
            result['status'] = 'partial' if result['latest_report'] or result['filings'] else 'unavailable'
            result['warnings'].append('SEC returned incomplete research data.')
        if times:
            result['fetched_at'] = _now_iso(min(times))
        return result
