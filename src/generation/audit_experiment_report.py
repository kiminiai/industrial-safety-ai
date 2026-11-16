import json
from pathlib import Path

ROOT = Path("reports/experiments/llm_prompt")

EXPERIMENTS = [
    ("v2 독립 평가", "risk-draft-v2_holdout_results.json", 3, 2),
    ("v3-B 독립 평가", "risk-draft-v3b_holdout_results.json", 3, 0),
    ("v2 구조화 입력", "risk-draft-v2_structured_results.json", 3, 0),
    ("v3-B 구조화 입력", "risk-draft-v3b_structured_results.json", 3, 0),
    ("v2 단일 문서", "risk-draft-v2_single_results.json", 3, 2),
    ("v2 문서 순서 반전", "risk-draft-v2_reversed_results.json", 3, 1),
    ("사고사례 A군", "risk-draft-v2_accident_A_results.json", 2, 0),
    ("사고사례 B군", "risk-draft-v2_accident_B_results.json", 2, 1),
]

def get_results(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("results"), list):
        return payload["results"]
    raise ValueError("지원하지 않는 결과 파일 구조")

def count_measures(result):
    output = result.get("parsed_output")

    if not isinstance(output, dict):
        return None

    candidates = output.get("candidates")
    if not isinstance(candidates, list):
        return None

    return any(
        isinstance(c, dict)
        and isinstance(c.get("proposed_reduction_measures"), list)
        and len(c["proposed_reduction_measures"]) > 0
        for c in candidates
    )

lines = [
    "# LLM 생성 실험 보고서 수치 검증",
    "",
    "집계 기준: 추가 위험감소 대책 1개 이상 출력 여부.",
    "대책의 품질 및 안전성은 이 집계에 포함되지 않음.",
    "",
    "| 실험 | 실제 사례 수 | 대책 생성 | 보고서 예상 | 일치 여부 |",
    "|---|---:|---:|---:|---|",
]

all_ok = True

for name, filename, expected_total, expected_generated in EXPERIMENTS:
    path = ROOT / filename

    if not path.exists():
        print("파일 없음:", path)
        all_ok = False
        continue

    payload = json.loads(path.read_text(encoding="utf-8"))
    results = get_results(payload)

    counts = [count_measures(r) for r in results]
    unknown = sum(v is None for v in counts)
    generated = sum(v is True for v in counts)

    matched = (
        len(results) == expected_total
        and generated == expected_generated
        and unknown == 0
    )

    all_ok = all_ok and matched
    status = "일치" if matched else "불일치/확인 필요"

    lines.append(
        f"| {name} | {len(results)} | {generated} "
        f"| {expected_generated} | {status} |"
    )

    print(
        f"{name}: {generated}/{len(results)} "
        f"| 판정 불가 {unknown}건 | {status}"
    )

lines += [
    "",
    "## 검증 범위",
    "",
    "- 저장된 JSON의 후보 및 추가 대책 출력 여부를 집계함",
    "- 의미적 중복, 근거 충실성, 안전성은 수동 평가 필요",
    "- 문서 순서 및 모델 설정의 완전한 재현성 검증은 별도",
    "",
    f"전체 집계 결과: {'모두 일치' if all_ok else '추가 확인 필요'}",
]

target = ROOT / "experiment_report_audit.md"
target.write_text("\n".join(lines) + "\n", encoding="utf-8")

print("\n전체 결과:", "모두 일치" if all_ok else "추가 확인 필요")
print("검증 기록:", target)
