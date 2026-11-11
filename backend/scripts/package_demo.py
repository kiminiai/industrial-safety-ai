"""Package the screenshots and downloads from one completed synthetic browser run."""
import argparse
import csv
import hashlib
import html
import io
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

SCREENSHOTS = {
    "01-search.png": "작업조건으로 비슷한 사례 찾기",
    "02-review.png": "초안을 검토하고 현재 조치 작성하기",
    "05-revision-history.png": "수정 전후 비교하기",
    "06-original-citation.png": "원래 초안이 인용한 자료 읽기",
    "07-observation.png": "합성 관찰 기록 저장하기",
    "04-tbm.png": "저장본에서 작업 전 교육자료 만들기",
}
REQUIRED_CHECKS = (
    "actual_frontend", "actual_e5", "actual_mysql", "actual_local_llm",
    "revision_comparison", "persisted_draft_sources", "paired_observation_saved", "tbm_pptx",
)


def read_run_file(folder, name):
    path = folder / name
    if path.is_symlink() or path.resolve().parent != folder or not path.is_file():
        raise ValueError(f"Missing or invalid demonstration file: {name}")
    if not 0 < path.stat().st_size <= 16 * 1024 * 1024:
        raise ValueError(f"Invalid demonstration file size: {name}")
    return path.read_bytes()


def csv_rows(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))


def check_office_archive(archive):
    if sum(entry.file_size for entry in archive.infolist()) > 64 * 1024 * 1024:
        raise ValueError("Oversized Office document.")
    if archive.testzip() is not None:
        raise ValueError("Office file checksum failed.")


def check_workbook(data, aid, version, title):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        check_office_archive(archive)
        worksheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    expected = {"B1": title, "B3": aid, "D3": version}
    for address, value in expected.items():
        cell = worksheet.find(f".//{{*}}c[@r='{address}']")
        if cell is None or "".join(cell.itertext()) != value:
            raise ValueError("Workbook belongs to a different assessment or version.")


def check_slide_notes(data, aid, version):
    expected = f"assessment:{aid}:v{version}"
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        check_office_archive(archive)
        for name in archive.namelist():
            if not re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", name):
                continue
            notes = ElementTree.fromstring(archive.read(name))
            for text in notes.itertext():
                if text.startswith("출처 ID: ") and expected in text.removeprefix("출처 ID: ").split(" / "):
                    return
    raise ValueError("TBM slides do not cite the chosen assessment version.")


def make_guide(title, version, downloads):
    result = ['''<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SafeMate 시연 기록</title><style>
body{max-width:850px;margin:2rem auto;padding:1rem;color:#193451;font:16px/1.6 system-ui,sans-serif}
img{max-width:100%;border:1px solid #ccd8e8}a{color:#174fa2}section{margin:2rem 0}
</style></head><body><main><h1>SafeMate 시연 기록</h1>
<p>합성 사례 한 건을 실제 E5, Qwen, MySQL, Chrome에서 실행한 기록입니다. 관찰 CSV의 수치는 기능 시험 입력값입니다.</p>''',
        f"<p>{html.escape(title)} · 저장 버전 {version}</p><ul>"]
    for name, label in downloads.items():
        result.append(f'<li><a href="{name}">{label}</a></li>')
    result.append("""</ul><details><summary>작업조건이 평가표와 교육자료로 이어지는 과정</summary><ol>
<li>작성자가 작업을 입력하면 E5가 비슷한 문서를 찾아 위험요인별로 묶습니다.</li>
<li>작성자가 근거를 고르면 Qwen이 그 자료를 인용해 초안을 만듭니다.</li>
<li>작성자가 현재 안전조치와 위험성 수준을 확인해 저장하면 MySQL이 해당 버전을 보관합니다.</li>
<li>Excel·CSV는 저장본의 값을 출력합니다. TBM은 선택한 버전과 당일 입력으로 교육용 PPTX를 구성합니다.</li>
</ol></details>""")
    for number, (name, label) in enumerate(SCREENSHOTS.items(), 1):
        result.append(f'<section><h2>{number}. {label}</h2><a href="{name}">'
                      f'<img loading="lazy" src="{name}" alt="{label}"></a></section>')
    result.append("</main></body></html>")
    return "\n".join(result).encode("utf-8")


def build(folder, output):
    folder = folder.resolve(strict=True)
    report = json.loads(read_run_file(folder, "report.json"))
    if (report.get("status") != "passed" or report.get("source") != "synthetic"
            or not all(report.get(check) is True for check in REQUIRED_CHECKS)):
        raise ValueError("Use a completed synthetic field-review browser run.")

    match = re.fullmatch(r"/assessments/(assessment_[a-zA-Z0-9_-]+)/reviews/([1-9]\d*)",
                         report.get("reviewed_revision_path", ""))
    if not match or int(match[2]) != report.get("server_version"):
        raise ValueError("Missing or inconsistent saved revision identity.")
    aid, version = match.groups()
    title = report["saved_title"]
    csv_name = f"risk-assessment-v{version}.csv"
    xlsx_name = f"risk-assessment-v{version}.xlsx"
    pptx_name = report["tbm_file"]
    if not re.fullmatch(r"tbm-education-v[1-9]\d*\.pptx", pptx_name):
        raise ValueError("Unexpected TBM export name.")

    downloads = {xlsx_name: "저장 평가표 Excel", csv_name: "저장 평가표 CSV",
                 pptx_name: "작업 전 교육자료 PPTX", "synthetic-observations.csv": "관찰 기능 시험 CSV"}
    files = {name: read_run_file(folder, name) for name in (*downloads, *SCREENSHOTS)}
    for name, data in files.items():
        if hashlib.sha256(data).hexdigest() != report.get("demo_file_sha256", {}).get(name):
            raise ValueError(f"File does not match the browser run: {name}")
        if name in SCREENSHOTS and not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"Invalid screenshot: {name}")

    rows = csv_rows(files[csv_name])
    if not rows or any((r["문서 ID"], r["버전"], r["제목"]) != (aid, version, title) for r in rows):
        raise ValueError("CSV belongs to a different assessment or version.")
    observations = csv_rows(files["synthetic-observations.csv"])
    if not observations or any((r["평가표 ID"], r["평가표 버전"]) != (aid, version) for r in observations):
        raise ValueError("Observation CSV belongs to a different saved assessment.")
    check_workbook(files[xlsx_name], aid, version, title)
    check_slide_notes(files[pptx_name], aid, version)

    files["index.html"] = make_guide(title, version, downloads)
    checksums = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    manifest = {"dataset": "synthetic", "assessment_id": aid, "version": int(version),
                "search_engine": "e5", "sha256": checksums}
    files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        package = Path(scratch) / "demo.zip"
        with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        with zipfile.ZipFile(package) as archive:
            if archive.testzip() or any(archive.read(name) != data for name, data in files.items()):
                raise ValueError("Packaged file verification failed.")
        os.replace(package, output)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.run_dir, args.output)
    print("Verified the case, its revision, Office files, CSV and package checksums.")
