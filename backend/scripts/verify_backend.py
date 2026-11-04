"""Run tests; --mysql additionally requires successful real-engine JUnit cases."""
from pathlib import Path
import argparse
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def mysql_report_passed(path):
    try:
        root = ET.parse(path).getroot()
        cases = [c for c in root.iter('testcase')
                 if c.get('classname', '').split('.')[-1] == 'test_mysql_live']
        names = {c.get('name') for c in cases}
        return (len(cases) >= 8 and len(names) == len(cases)
                and all(not any(c.find(tag) is not None for tag in ('failure', 'error', 'skipped')) for c in cases))
    except (OSError, ET.ParseError):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mysql', action='store_true')
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    if args.mysql and not os.environ.get('TEST_MYSQL_URL'):
        parser.error('TEST_MYSQL_URL is required for --mysql; no simulated pass is allowed.')
    if args.mysql and os.environ.get('MYSQL_TEST_ALLOW_RESET') != 'disposable_test_only':
        parser.error('Set MYSQL_TEST_ALLOW_RESET=disposable_test_only only for a disposable risk_test_* database.')
    command = [sys.executable, '-m', 'pytest', '-q', '--tb=short', '-p', 'no:cacheprovider']
    if not args.mysql:
        return subprocess.call(command + ['-m', 'not mysql'], cwd=root)
    with tempfile.TemporaryDirectory(prefix='backend-test-report-') as tmp:
        report = Path(tmp) / 'junit.xml'
        status = subprocess.call(command + ['--junitxml', str(report)], cwd=root)
        if status != 0:
            return status
        if not mysql_report_passed(report):
            print('MySQL verification NOT PASSED: fewer than eight completed engine tests or a skipped/failed case.')
            return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
