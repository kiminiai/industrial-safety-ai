"""Offline calculator; no network, no production database required."""
import argparse
import json
from pathlib import Path

from app.kpi_measurement import MeasurementPacket, calculate, csv_report


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('input',type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--csv',type=Path)
    args=parser.parse_args()
    report=calculate(MeasurementPacket.model_validate_json(args.input.read_text(encoding='utf-8-sig')))
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if args.csv:args.csv.write_text(csv_report(report),encoding='utf-8')
    print('Calculated 17 KPIs. Missing observations remain unmeasured.')


if __name__=='__main__':main()
