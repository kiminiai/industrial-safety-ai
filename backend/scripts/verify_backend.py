"""Portable test entry point. Pass --mysql to require, not silently skip, live MySQL."""
from pathlib import Path
import argparse
import os
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mysql',action='store_true')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    if args.mysql and not os.environ.get('TEST_MYSQL_URL'):
        parser.error('TEST_MYSQL_URL is required for --mysql; no simulated pass is allowed.')
    cmd=[sys.executable,'-m','pytest','-q','--tb=short']
    if not args.mysql:cmd+=['-m','not mysql']
    return subprocess.call(cmd,cwd=root)


if __name__=='__main__':raise SystemExit(main())
