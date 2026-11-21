"""Reviewed explanatory limits for narrow source instructions; never an audit verdict.

Match the complete instruction, ignoring spaces and list punctuation only. An
unreviewed source receives no bounds. These explanations are not source quotes
or assertions that a condition exists at the site.
"""
import re


def explanation_bounds(action):
    normalized = re.sub(r"[\s,·ㆍ]", "", action).rstrip(".")
    maintenance = "사용전에손수레의각부를점검하여차체차륜의회전등의이상유무를점검하여이상이발견된때에는수리교체하여사용하여야한다"
    strength = "작업자의체력을고려하여작업자를배치하여야한다"
    if normalized == maintenance:
        return {
            "condition": "차체나 차륜에 이상이 발견되었는데 수리하거나 교체하지 않으면",
            "consequence": "발견된 이상이 조치되어 안전하게 사용할 수 있는지 확인할 수 없습니다.",
            "check": "차체와 차륜의 이상 유무 및 발견된 이상의 수리·교체 여부를 확인합니다.",
            "target": "발견된 차체·차륜 이상의 수리·교체 여부",
            "alternate_targets": ["차체와 바퀴의 이상 유무"],
            "scope": "이상이 발견된 때의 수리·교체 의무를 다루는 수칙입니다. 이상 발견과 미조치를 함께 가정하고, 조치 후 안전한 사용 여부를 확인할 수 없다는 범위만 설명하세요. 이상이 없다는 경우로 바꾸거나 새 파손 원인·사고·부상을 만들지 마세요.",
        }
    if normalized == strength:
        return {
            "condition": "작업자의 체력을 고려하지 않고 작업자를 배치하는 경우",
            "consequence": "배치된 작업이 작업자의 체력에 적합한지 확인할 수 없습니다.",
            "check": "작업자의 체력을 고려한 작업 배치 여부를 확인합니다.",
            "target": "작업자의 체력을 고려한 작업 배치 여부",
            "scope": "체력을 고려한 작업자 배치 수칙입니다. 체력을 고려하지 않고 배치했을 때 작업 적합성을 확인할 수 없다는 범위만 설명하세요. 피로·실수·사고·부상이나 실제 체력 상태를 추측하지 마세요.",
        }
    return None
