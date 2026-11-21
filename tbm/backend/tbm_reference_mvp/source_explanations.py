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
    stacking = "물품적재보관시한쪽으로기울어편하중이발생하지않도록하고적재물은무너지지않을만큼안전한높이로적재한다(되도록이면2m이상높게적재금지)"
    floor = "작업장바닥은수시로청소및정리정돈을실시하여작업자안전통로를확보한다"
    if normalized == stacking:
        return {"condition":"적재물이 한쪽으로 기울거나 안전한 높이로 적재되지 않으면", "consequence":"적재물이 무너질 위험이 있습니다.", "check":"물품의 편하중 여부와 안전한 적재 높이를 확인합니다.", "target":"물품의 편하중 여부와 적재 높이", "scope":"편하중과 적재 높이에 따른 무너짐 위험만 설명합니다. 원문의 높이 권고를 법정 의무나 현장 측정값으로 바꾸지 말고, 랙·차량·특정 장비·재질·중량·부상·조치 완료를 추측하지 마세요."}
    if normalized == floor:
        return {"condition":"바닥 청소와 정리정돈으로 작업자 안전통로를 확보하지 않으면", "consequence":"작업자 안전통로를 확보하기 어렵습니다.", "check":"바닥 청소·정리정돈과 작업자 안전통로 확보 여부를 확인합니다.", "target":"바닥 정리정돈과 작업자 안전통로 확보 여부", "scope":"원문은 바닥 청소·정리정돈과 안전통로 확보 수칙입니다. 실제 청소 완료·물기 제거 완료를 확정하지 말고, 특정 장비·물질·계단·부상이나 새 사고 메커니즘을 추가하지 마세요."}
    if normalized == "무게중심을고려하여화물을고르게적재한다":
        return {
            "condition":"화물의 무게 중심과 고른 적재 여부가 확인되지 않은 경우",
            "consequence":"무게 중심을 고려하여 고르게 적재했는지 확인할 수 없습니다.",
            "check":"화물의 무게 중심과 고른 적재 여부를 확인합니다.",
            "target":"화물의 무게 중심과 고른 적재 여부",
            "scope":"원문은 무게 중심을 고려해 화물을 고르게 적재하는 수칙입니다. 확인되지 않은 조건에서 원문 준수 여부를 확인할 수 없다는 범위만 설명하세요. 예방행동 자체가 위험하다는 뜻으로 뒤집거나, 파손·전복·부상·추락·날씨·실제 중량·이미 완료된 조치를 추가하지 마세요.",
            "strict_scenario":True,
        }
    return None
