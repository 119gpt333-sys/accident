from __future__ import annotations

from datetime import datetime
from pathlib import Path
import html
import json
import os
import re
import shutil
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
IS_VERCEL = bool(os.environ.get("VERCEL"))
TEMPLATE = ROOT / "templates" / "source_accident_original.hwpx"
OUTPUT = Path("/tmp/accident-report-html-output") if IS_VERCEL else ROOT / "output"

HP_T_RE = re.compile(r"<hp:t>(.*?)</hp:t>", re.S)


def _v(data: dict, key: str, default: str = "") -> str:
    value = data.get(key, default)
    if value is None:
        return ""
    return str(value).strip()


def _line(label: str, value: str) -> list[str]:
    value = (value or "").strip()
    return [f"{label} : {value}"] if value else []


def build_report_lines(data: dict) -> list[str]:
    accident = _v(data, "accidentType", "화재")
    title = _v(data, "title", "사고상황보고서")
    report_no = _v(data, "reportNo")
    full_title = f"{report_no}. {title}" if report_no else title

    time_parts = []
    for label, key in [
        ("지령", "cmdTime"), ("출동", "dispatchTime"), ("도착", "arrivalTime"),
        ("초진/처치", "firstControlTime"), ("완진/종료", "endTime"), ("귀소", "returnTime"),
    ]:
        if _v(data, key):
            time_parts.append(f"{label} {_v(data, key)}")

    person_parts = []
    for label, key in [("소방", "firePeople"), ("경찰", "policePeople"), ("구청", "districtPeople"), ("도시가스", "gasPeople"), ("보건소", "healthPeople")]:
        if _v(data, key):
            person_parts.append(f"{label} {_v(data, key)}")

    equip_parts = []
    for label, key in [("지휘", "commandCar"), ("펌프", "pumpCar"), ("탱크", "tankCar"), ("구조", "rescueCar"), ("구급", "ambulance")]:
        if _v(data, key):
            equip_parts.append(f"{label} {_v(data, key)}")
    if _v(data, "otherEquipment"):
        equip_parts.append(_v(data, "otherEquipment"))

    lines: list[str] = []
    lines.extend([
        "■ 소방기본법 시행규칙 [별지 제1호서식] <개정 2016.1.27.>",
        f"({accident}, 구조, 구급, 기타) 사고상황보고서",
        f"{_v(data, 'fireStation', '○○소방서')} 상황실"
        + (f" ☏ {_v(data, 'contact')}" if _v(data, 'contact') else "")
        + (f", 행정전화 {_v(data, 'adminPhone')}" if _v(data, 'adminPhone') else ""),
    ])
    lines += _line("수신", _v(data, "receiver"))
    lines += _line("참조", _v(data, "reference"))
    lines += _line("발신", _v(data, "sender"))
    lines += _line("보 고 일 시", _v(data, "reportDateTime"))
    lines += _line("작 성 자", _v(data, "writer"))
    lines += _line("보고책임자", _v(data, "manager"))
    lines += _line("발신지", _v(data, "origin"))
    lines += _line("관할소방서", _v(data, "fireStation"))
    lines += _line("접수시간", _v(data, "receivedAt"))
    lines += ["", f"제 목 : {full_title}", "", "1. 발생개요"]
    lines += _line("가. 일 시", _v(data, "occurredAt"))
    if time_parts:
        lines.append("- " + ", ".join(time_parts))
    if _v(data, "localDistance") or _v(data, "stationDistance"):
        lines.append("- " + ", ".join([x for x in [_v(data, "localDistance"), _v(data, "stationDistance")] if x]))
    lines += _line("나. 장 소", _v(data, "location"))
    target = _v(data, "target")
    if _v(data, "approvalDate"):
        target += f" ※사용승인: {_v(data, 'approvalDate')}"
    lines += _line("다. 대 상", target)
    lines += _line("라. 구 조", " ".join([x for x in [_v(data, "structure"), _v(data, "area")] if x]))
    lines += _line("마. 원 인", _v(data, "cause"))
    lines += _line("바. 개 요", _v(data, "summary"))
    lines += _line("사. 소방시설 및 소방용수", _v(data, "fireFacilities"))

    lines += ["", "2. 피해상황"]
    lines += _line("가. 인명피해", _v(data, "casualties"))
    human = []
    if _v(data, "rescued"):
        human.append(f"구조 {_v(data, 'rescued')}")
    if _v(data, "evacuated"):
        human.append(f"자력대피 {_v(data, 'evacuated')}")
    if _v(data, "treated"):
        human.append(f"현장처치 {_v(data, 'treated')}")
    if _v(data, "transported"):
        human.append(_v(data, "transported"))
    if human:
        lines.append("- " + " / ".join(human))
    if _v(data, "displaced"):
        lines.append(f"- 이재민 {_v(data, 'displaced')}")
    prop = []
    if _v(data, "propertyTotal"):
        prop.append(_v(data, "propertyTotal"))
    if _v(data, "realEstateDamage"):
        prop.append(f"부동산 {_v(data, 'realEstateDamage')}")
    if _v(data, "movableDamage"):
        prop.append(f"동산 {_v(data, 'movableDamage')}")
    lines += _line("나. 재산피해", " / ".join(prop))
    if _v(data, "otherDamage"):
        lines.append("- " + _v(data, "otherDamage"))

    lines += ["", "3. 동원상황"]
    lines += _line("가. 인 원", ", ".join([x for x in [_v(data, "totalPeople"), *person_parts] if x]))
    lines += _line("나. 장 비", ", ".join([x for x in [_v(data, "totalEquipment"), *equip_parts] if x]))

    lines += ["", "4. 유관기관 현장활동 상황"]
    agencies = [a for a in data.get("agencies", []) if any(str(a.get(k, "")).strip() for k in ["name", "people", "activity", "note"])]
    if agencies:
        for a in agencies:
            lines.append(f"- {_v(a, 'name')} {_v(a, 'people')} : {_v(a, 'activity')}" + (f" ({_v(a, 'note')})" if _v(a, 'note') else ""))
    else:
        lines.append("- 해당사항 없음")

    lines += ["", "5. 시간대별 조치사항"]
    timeline = [t for t in data.get("timeline", []) if _v(t, "time") or _v(t, "action")]
    if timeline:
        for t in timeline:
            lines.append(f"{_v(t, 'time')}  {_v(t, 'action')}")
    else:
        lines.append("- 입력사항 없음")

    lines += ["", "붙임. 관련자료"]
    attachments = [a for a in data.get("attachments", []) if a.get("include", True) is not False and any(str(a.get(k, "")).strip() for k in ["type", "name", "desc", "fileName"])]
    if attachments:
        for idx, a in enumerate(attachments, 1):
            parts = [f"붙임 {idx}", _v(a, "type"), _v(a, "name")]
            line = " ".join([p for p in parts if p])
            if _v(a, "fileName"):
                line += f" [{_v(a, 'fileName')}]"
            if _v(a, "desc"):
                line += f" - {_v(a, 'desc')}"
            lines.append(line)
    else:
        lines.append("- 입력사항 없음")
    return lines


def ensure_template() -> None:
    TEMPLATE.parent.mkdir(parents=True, exist_ok=True)
    if TEMPLATE.exists():
        return
    fallback = Path("/mnt/c/coding/accident-report-html/templates/source_accident_original.hwpx")
    if fallback.exists() and fallback != TEMPLATE:
        shutil.copy2(fallback, TEMPLATE)
        return
    legacy_hwp = Path("/mnt/c/Users/USER/Downloads/81. 강서구 내발산동 신세계아파트3차 503호 화재(최종).hwp")
    if legacy_hwp.exists():
        raise FileNotFoundError(
            "원본 HWP가 있지만 HWPX 템플릿이 없습니다. convert_original_to_hwpx.ps1로 원본 HWP를 HWPX로 먼저 변환해야 합니다."
        )
    raise FileNotFoundError("HWPX 템플릿을 찾을 수 없습니다. templates/source_accident_original.hwpx가 필요합니다.")


def _build_report_section_xml(template_xml: str, lines: list[str]) -> str:
    """Build a clean paragraph-only HWPX section for the accident report.

    The previous implementation poured report text into every existing text node of
    an unrelated table template. Hancom could open it, but the original table/cell
    geometry made the generated report look badly misaligned. This function keeps
    the package/header/style resources from the HWPX template, preserves only the
    section property block (page size/margins), and replaces the body with simple
    sequential paragraphs. That gives stable left alignment when the HWPX is opened.
    """
    root_match = re.match(r'(<\?xml[^>]+\?>\s*<hs:sec\b[^>]*>)', template_xml, re.S)
    if not root_match:
        raise ValueError("HWPX section root를 찾을 수 없습니다.")
    root_open = root_match.group(1)

    secpr_match = re.search(r'(<hp:secPr\b.*?</hp:secPr>)', template_xml, re.S)
    if not secpr_match:
        raise ValueError("HWPX section property를 찾을 수 없습니다.")
    secpr = secpr_match.group(1)

    def para(text: str, idx: int, kind: str = "body") -> str:
        text = text or ""
        escaped = html.escape(text, quote=False)
        # Existing template style/char IDs are reused so Hancom has valid references.
        # paraPrIDRef 23 is centered in the source; 24/25 are normal body-like rows.
        if kind == "title":
            para_pr, char_pr = "23", "41"
        elif kind == "heading":
            para_pr, char_pr = "24", "31"
        else:
            para_pr, char_pr = "25", "0"
        return (
            f'<hp:p id="{idx}" paraPrIDRef="{para_pr}" styleIDRef="0" '
            f'pageBreak="0" columnBreak="0" merged="0">'
            f'<hp:run charPrIDRef="{char_pr}"><hp:t>{escaped}</hp:t></hp:run>'
            f'</hp:p>'
        )

    expanded: list[tuple[str, str]] = []
    for line in lines:
        if line == "":
            expanded.append(("", "body"))
            continue
        kind = "body"
        if "사고상황보고서" in line or line.startswith("제 목"):
            kind = "title"
        elif re.match(r"^\d+\.\s", line) or line.startswith("붙임"):
            kind = "heading"
        for part in str(line).splitlines() or [""]:
            expanded.append((part, kind))

    body = []
    # First paragraph carries section properties, as required by HWPX.
    body.append(
        '<hp:p id="0" paraPrIDRef="29" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
        f'<hp:run charPrIDRef="37">{secpr}</hp:run></hp:p>'
    )
    for idx, (text, kind) in enumerate(expanded, 1):
        body.append(para(text, idx, kind))
    return root_open + "".join(body) + "</hs:sec>"


def _split_text(text: str, max_len: int, parts: int) -> list[str]:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return [""] * parts
    chunks: list[str] = []
    rest = text
    for _ in range(parts - 1):
        if len(rest) <= max_len:
            chunks.append(rest)
            rest = ""
            break
        cut = rest.rfind(" ", 0, max_len)
        if cut < max_len // 2:
            cut = max_len
        chunks.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    chunks.append(rest)
    return (chunks + [""] * parts)[:parts]


def _replace_text_nodes_by_index(xml: str, replacements: dict[int, str]) -> str:
    idx = -1

    def repl(match: re.Match) -> str:
        nonlocal idx
        idx += 1
        if idx not in replacements:
            return match.group(0)
        return f"<hp:t>{html.escape(replacements[idx] or '', quote=False)}</hp:t>"

    return HP_T_RE.sub(repl, xml)


def _build_agency_lines(data: dict) -> tuple[str, str, str]:
    agencies = [a for a in data.get("agencies", []) if any(str(a.get(k, "")).strip() for k in ["name", "people", "activity", "note"])]
    if not agencies:
        return "가. 해당사항 없음", "", ""
    people_total = 0
    for a in agencies:
        m = re.search(r"\d+", _v(a, "people"))
        if m:
            people_total += int(m.group())
    header = f"가. {len(agencies)}개 기관" + (f" {people_total}명" if people_total else "")
    items = []
    for a in agencies:
        item = " ".join([x for x in [_v(a, "name"), _v(a, "people")] if x])
        if _v(a, "activity"):
            item += f"({ _v(a, 'activity') })"
        items.append(item)
    line1, line2 = _split_text(", ".join(items), 56, 2)
    return header, line1, line2


def _build_preserved_original_section_xml(template_xml: str, data: dict) -> str:
    """Fill the converted original accident-report HWPX without changing tables/frames.

    This uses the user-provided HWP converted by Hancom Office to HWPX as the
    template. We replace only selected <hp:t> text nodes by their original indices,
    leaving every table, cell, picture, caption, paragraph style, and layout control
    intact.
    """
    title = _v(data, "title", "사고상황보고서")
    if _v(data, "reportNo") and not title.startswith(_v(data, "reportNo") + "."):
        title = f"{_v(data, 'reportNo')}. {title}"

    occurred = _v(data, "occurredAt")
    time_map = {
        31: f"지령 {_v(data, 'cmdTime')}," if _v(data, "cmdTime") else "",
        32: ", ".join([x for x in [f"출동 {_v(data, 'dispatchTime')}" if _v(data, "dispatchTime") else "", f"도착 {_v(data, 'arrivalTime')}" if _v(data, "arrivalTime") else ""] if x]) + ("," if _v(data, "dispatchTime") or _v(data, "arrivalTime") else ""),
        33: f"초진 {_v(data, 'firstControlTime')}," if _v(data, "firstControlTime") else "",
        34: f"완진 {_v(data, 'endTime')}" if _v(data, "endTime") else "",
        35: f", 귀소 {_v(data, 'returnTime')}" if _v(data, "returnTime") else "",
    }
    distance = ", ".join([x for x in [_v(data, "localDistance"), _v(data, "stationDistance")] if x])
    target = _v(data, "target")
    approval = f"※사용승인: {_v(data, 'approvalDate')}" if _v(data, "approvalDate") else ""
    structure_line, area_line = _split_text(" ".join([x for x in [_v(data, "structure"), _v(data, "area")] if x]), 58, 2)
    cause_main, cause_note = _split_text(_v(data, "cause"), 38, 2)
    if "※" in _v(data, "cause"):
        before, after = _v(data, "cause").split("※", 1)
        cause_main = before.strip()
        cause_note = "※ " + after.strip()
    summary_parts = _split_text(_v(data, "summary"), 44, 4)

    human_line = " / ".join([x for x in [
        f"구조 {_v(data, 'rescued')}" if _v(data, "rescued") else "",
        f"자력대피 {_v(data, 'evacuated')}" if _v(data, "evacuated") else "",
        f"현장처치 {_v(data, 'treated')}" if _v(data, "treated") else "",
        _v(data, "transported"),
    ] if x])
    displaced = _v(data, "displaced")
    prop_total = _v(data, "propertyTotal")
    prop_detail = ", ".join([x for x in [f"부동산 {_v(data, 'realEstateDamage')}" if _v(data, "realEstateDamage") else "", f"동산 {_v(data, 'movableDamage')}" if _v(data, "movableDamage") else ""] if x])
    property_line = prop_total + (f"({prop_detail})" if prop_detail else "")
    real_line = f"- 부동산 : {_v(data, 'realEstateDamage')}" if _v(data, "realEstateDamage") else ""
    movable_parts = _split_text(f"- 동  산 : {_v(data, 'movableDamage') or _v(data, 'otherDamage')}", 34, 2)

    person_detail = ", ".join([x for x in [
        f"소방 {_v(data, 'firePeople')}" if _v(data, "firePeople") else "",
        f"경찰 {_v(data, 'policePeople')}" if _v(data, "policePeople") else "",
        f"구청 {_v(data, 'districtPeople')}" if _v(data, "districtPeople") else "",
        f"도시가스 {_v(data, 'gasPeople')}" if _v(data, "gasPeople") else "",
        f"보건소 {_v(data, 'healthPeople')}" if _v(data, "healthPeople") else "",
    ] if x])
    equip_detail = ", ".join([x for x in [
        f"지휘 {_v(data, 'commandCar')}" if _v(data, "commandCar") else "",
        f"펌프 {_v(data, 'pumpCar')}" if _v(data, "pumpCar") else "",
        f"탱크 {_v(data, 'tankCar')}" if _v(data, "tankCar") else "",
        f"구조 {_v(data, 'rescueCar')}" if _v(data, "rescueCar") else "",
        f"구급 {_v(data, 'ambulance')}" if _v(data, "ambulance") else "",
        _v(data, "otherEquipment"),
    ] if x])
    agency_header, agency_line1, agency_line2 = _build_agency_lines(data)

    replacements: dict[int, str] = {
        3: _v(data, "accidentType", "화재"),
        7: f"{_v(data, 'fireStation', '○○소방서')} 상황실" + (f" ☏ {_v(data, 'contact')}" if _v(data, "contact") else "") + (f", 행정전화 {_v(data, 'adminPhone')}" if _v(data, "adminPhone") else ""),
        8: f"수신 : {_v(data, 'receiver')}",
        9: f"참조 : {_v(data, 'reference')}",
        10: f"발신 : {_v(data, 'sender')}",
        12: f": {_v(data, 'reportDateTime')}",
        14: _v(data, "writer"),
        15: f"보고책임자 : {_v(data, 'manager')}",
        17: _v(data, "origin"),
        19: _v(data, "fireStation"),
        21: _v(data, "receivedAt"),
        24: title,
        27: f"가. 일  시 : {occurred}",
        31: time_map[31], 32: time_map[32], 33: time_map[33], 34: time_map[34], 35: time_map[35],
        37: f"- {distance}" if distance else "",
        40: _v(data, "location"),
        41: f"다. 대  상 : {target}",
        42: approval,
        43: f"라. 구  조 : {structure_line}",
        44: area_line,
        45: f"마.원  인 : {cause_main}",
        46: cause_note,
        49: summary_parts[0], 51: summary_parts[1], 53: summary_parts[2], 54: summary_parts[3],
        55: f"사.소방시설 및 소방용수 : {_v(data, 'fireFacilities')}",
        58: f"가. 인명피해 : {_v(data, 'casualties')}",
        59: f"- {human_line}" if human_line else "",
        60: f"- 이재민 {displaced}" if displaced else "",
        61: f"나. 재산피해 : {property_line}",
        62: real_line,
        63: movable_parts[0],
        64: movable_parts[1],
        67: f"가. 인  원 : {_v(data, 'totalPeople')}",
        68: f"({person_detail})" if person_detail else "",
        69: f"나. 장  비 : {_v(data, 'totalEquipment')}",
        70: f"({equip_detail})" if equip_detail else "",
        72: agency_header,
        74: agency_line1,
        75: agency_line2,
    }

    # Timeline table: keep the original table rows and fill each row in place.
    # The original 02:38 row has three text nodes for one action cell (106,107,108),
    # so long/multi-line actions must be split into continuation nodes instead of
    # being blanked. Extra items beyond the original row count are appended into the
    # last action cell so content is not silently lost while the table shape stays intact.
    time_nodes = [81, 83, 85, 87, 89, 91, 93, 95, 97, 99, 101, 103, 105, 109, 111, 113, 115]
    action_slots = [[82], [84], [86], [88], [90], [92], [94], [96], [98], [100], [102], [104], [106, 107, 108], [110], [112], [114], [116]]
    timeline = [t for t in data.get("timeline", []) if _v(t, "time") or _v(t, "action")]
    overflow: list[str] = []
    for i, node in enumerate(time_nodes):
        replacements[node] = _v(timeline[i], "time") if i < len(timeline) else ""
    for i, slot in enumerate(action_slots):
        action = _v(timeline[i], "action") if i < len(timeline) else ""
        if len(slot) == 1:
            replacements[slot[0]] = action
        else:
            parts = _split_text(action, 34, len(slot))
            for node, part in zip(slot, parts):
                replacements[node] = part
    if len(timeline) > len(time_nodes):
        for t in timeline[len(time_nodes):]:
            overflow.append(" ".join([x for x in [_v(t, "time"), _v(t, "action")] if x]))
        replacements[116] = (replacements.get(116, "") + " / " + " / ".join(overflow)).strip(" / ")

    # Related-material captions: preserve original attachment/photo frame count.
    attachments = [a for a in data.get("attachments", []) if a.get("include", True) is not False and any(str(a.get(k, "")).strip() for k in ["type", "name", "desc", "fileName"])]
    replacements[119] = "붙임 1"
    replacements[120] = _v(attachments[0], "name") or _v(attachments[0], "type") if len(attachments) > 0 else "위치도"
    replacements[122] = "붙임 2"
    replacements[123] = _v(attachments[1], "name") or _v(attachments[1], "type") if len(attachments) > 1 else "평면도"
    replacements[125] = "붙임 3"
    replacements[126] = "현장 사진"
    photo_nodes = [127, 128, 129, 130, 131, 132, 133, 134]
    photos = [a for a in attachments if (_v(a, "type") == "현장사진" or "사진" in _v(a, "type") or "사진" in _v(a, "name"))]

    def attachment_caption(a: dict, fallback: str) -> str:
        name = _v(a, "name")
        desc = _v(a, "desc")
        # The original form has one caption/description line below each photo.
        # Put the user's 설명란 content in that exact caption position. If both
        # 자료명 and 설명 are present, keep both instead of dropping 설명.
        if name and desc and desc not in name:
            return f"{name} - {desc}"
        return name or desc or fallback

    for i, node in enumerate(photo_nodes):
        if i < len(photos):
            replacements[node] = attachment_caption(photos[i], f"현장사진 {i+1}")
        elif i < len(attachments) - 2:
            a = attachments[i + 2]
            replacements[node] = attachment_caption(a, "")
        else:
            replacements[node] = ""

    return _replace_text_nodes_by_index(template_xml, replacements)


def extract_text(hwpx_path: Path) -> str:
    texts: list[str] = []
    with zipfile.ZipFile(hwpx_path) as z:
        for name in sorted(n for n in z.namelist() if n.startswith("Contents/section") and n.endswith(".xml")):
            raw = z.read(name).decode("utf-8", errors="replace")
            for t in HP_T_RE.findall(raw):
                clean = re.sub(r"<[^>]+>", "", t)
                clean = html.unescape(clean).strip()
                if clean:
                    texts.append(clean)
    return "\n".join(texts)


def validate_hwpx(path: Path, must_contain: list[str] | None = None) -> None:
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        if bad:
            raise ValueError(f"HWPX ZIP 손상: {bad}")
        for name in z.namelist():
            if name.startswith("Contents/section") and name.endswith(".xml"):
                ET.fromstring(z.read(name))
    if must_contain:
        text = extract_text(path)
        missing = [s for s in must_contain if s and s not in text]
        if missing:
            raise ValueError("생성 HWPX 필수 문구 누락: " + ", ".join(missing[:5]))


def generate_hwpx(data: dict) -> Path:
    ensure_template()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    lines = build_report_lines(data)
    safe_title = re.sub(r"[^0-9A-Za-z가-힣._-]+", "_", _v(data, "title", "사고상황보고서"))[:80] or "사고상황보고서"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = OUTPUT / f"사고상황보고서_{safe_title}_{stamp}.hwpx"
    preview_text = "\n".join(lines)

    with zipfile.ZipFile(TEMPLATE, "r") as zin, zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data_bytes = zin.read(item.filename)
            if item.filename.startswith("Contents/section") and item.filename.endswith(".xml"):
                xml = data_bytes.decode("utf-8", errors="replace")
                data_bytes = _build_preserved_original_section_xml(xml, data).encode("utf-8")
            elif item.filename == "Preview/PrvText.txt":
                data_bytes = preview_text.encode("utf-8")
            zout.writestr(item, data_bytes)

    validate_hwpx(out, must_contain=[_v(data, "title", "사고상황보고서"), _v(data, "location"), _v(data, "summary")[:20]])
    return out


if __name__ == "__main__":
    sample = json.loads((ROOT / "sample.json").read_text("utf-8")) if (ROOT / "sample.json").exists() else {"title": "테스트 사고", "location": "서울", "summary": "테스트 개요"}
    print(generate_hwpx(sample))
