"""GraphRAG: 제약 스키마 엔티티·관계 추출, 그래프 저장, 검색 결합. (Day036~038, Day031 vector+BM25+graph)

- 엔티티·관계는 스키마(허용 타입과 관계 방향) 안에서만 만든다. 스키마 밖은 버리고 이유를 기록한다.
- 관계는 반드시 근거 청크 id(evidence)를 단다. 벡터 인덱스와 같은 chunk_id 를 쓰므로
  그래프 경로에서 원문으로 바로 이동할 수 있다(공유 ID).
- 검색 결합: 질문에 등장하는 엔티티의 이웃 관계가 가리키는 근거 청크를
  BM25·벡터와 함께 RRF 로 융합하는 세 번째 채널로 쓴다.
- 모의 모드의 추출기는 규칙 기반이다. 실제 LLM 추출로 바꿀 때도 스키마 검증 층은 그대로 재사용한다.
  (운영에서는 Neo4j 같은 그래프 DB 에 넣지만, 인터페이스가 같아 인메모리로도 전체 흐름을 검증할 수 있다)
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ValidationError, field_validator

from .companies import COMPANIES

EntityType = Literal["Company", "Product", "Facility", "Sector"]
RelType = Literal["MAKES", "DEVELOPS", "OPERATES", "INVESTS_IN", "BELONGS_TO"]

# 허용 관계: (관계, 시작 타입, 끝 타입) — 방향까지 스키마로 제약한다
ALLOWED = {
    ("MAKES", "Company", "Product"),
    ("DEVELOPS", "Company", "Product"),
    ("OPERATES", "Company", "Facility"),
    ("INVESTS_IN", "Company", "Facility"),
    ("BELONGS_TO", "Product", "Sector"),
}

# 표면형 → (정규 이름, 타입). 같은 대상의 다른 표기를 하나로 묶는다(엔티티 해소)
SURFACES = {
    "고대역폭 메모리": ("HBM", "Product"), "HBM": ("HBM", "Product"),
    "D램": ("D램", "Product"),
    "LFP 배터리": ("LFP배터리", "Product"), "LFP배터리": ("LFP배터리", "Product"), "LFP": ("LFP배터리", "Product"),
    "LFP(리튬인산철) 배터리": ("LFP배터리", "Product"), "LFP(리튬인산철)배터리": ("LFP배터리", "Product"),
    "SB-201": ("SB-201", "Product"),
    "청주 3공장": ("청주3공장", "Facility"), "청주3공장": ("청주3공장", "Facility"),
    "청주 1·2공장": ("청주1·2공장", "Facility"), "청주1·2공장": ("청주1·2공장", "Facility"),
    "우시 공장": ("우시공장", "Facility"), "우시공장": ("우시공장", "Facility"),
    "헝가리 공장": ("헝가리공장", "Facility"), "헝가리공장": ("헝가리공장", "Facility"),
    "반도체 업종": ("반도체", "Sector"), "반도체": ("반도체", "Sector"),
    "2차전지 업종": ("2차전지", "Sector"), "2차전지": ("2차전지", "Sector"),
    "바이오": ("바이오", "Sector"),
}


def canon_entities() -> dict[str, tuple[str, str]]:
    """종목 마스터의 회사까지 포함한 표면형 사전. 회사는 추출이 아니라 마스터에서 온다(실무의 종목 마스터와 같다)."""
    out = dict(SURFACES)
    for _code, (name, aliases) in COMPANIES.items():
        for a in aliases + [name]:
            out[a] = (name, "Company")
    return out


class Entity(BaseModel):
    name: str
    type: EntityType


class Relation(BaseModel):
    type: RelType
    source: str
    target: str
    evidence: str  # 근거 청크 id — GraphRAG 답변의 출처가 된다

    @field_validator("source", "target")
    @classmethod
    def no_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("빈 엔티티")
        return re.sub(r"\s+", "", v) if len(v) <= 6 else v


class Extraction(BaseModel):
    entities: list[Entity]
    relations: list[Relation]


# 관계 추출 규칙: (패턴, 관계, 목표 그룹). 출발점은 청크의 주인공 회사다.
# 패턴은 실제 코퍼스 문장에 맞춰져 있다 — LLM 추출로 바꾸면 이 규칙이 프롬프트·검증으로 대체된다.
PRODUCE_RE = re.compile(r"(HBM|D램|LFP ?배터리|LFP\(리튬인산철\) ?배터리)(을|를)?\s*(생산|양산|제조|라인)")
INVEST_RE = re.compile(r"(청주\s*3공장)[^.\n]*(투자|증설)")
OPERATE_RE = re.compile(r"(청주\s*1·2공장|청주\s*3공장|우시\s*공장|헝가리\s*공장)(에서|의)")
DEVELOP_RE = re.compile(r"(SB-\d+)[^.\n]*(임상|개발)")
SECTOR_HINTS = [("HBM", "반도체"), ("D램", "반도체"), ("LFP배터리", "2차전지"), ("SB-201", "바이오")]


def mock_llm_extract(chunk_id: str, context: str, company: str | None) -> dict:
    """LLM 추출을 흉내 내는 규칙 추출기. context 는 '제목 소제목 본문' 전체다."""
    surf = canon_entities()
    found: dict[str, str] = {}
    for surface, (name, typ) in sorted(surf.items(), key=lambda kv: -len(kv[0])):
        if surface in context:
            found[name] = typ
    ents = [{"name": n, "type": t} for n, t in found.items()]
    rels = []
    if company:
        for m in PRODUCE_RE.finditer(context):
            prod = canon_surface(m.group(1))
            if prod and found.get(prod[0]) == "Product":
                rels.append({"type": "MAKES", "source": company, "target": prod[0], "evidence": chunk_id})
        for m in INVEST_RE.finditer(context):
            rels.append({"type": "INVESTS_IN", "source": company, "target": "청주3공장", "evidence": chunk_id})
        for m in OPERATE_RE.finditer(context):
            fac = re.sub(r"\s+", "", m.group(1))
            rels.append({"type": "OPERATES", "source": company, "target": fac, "evidence": chunk_id})
        for m in DEVELOP_RE.finditer(context):
            rels.append({"type": "DEVELOPS", "source": company, "target": m.group(1), "evidence": chunk_id})
    for prod, sector in SECTOR_HINTS:
        if prod in found and sector in found:
            rels.append({"type": "BELONGS_TO", "source": prod, "target": sector, "evidence": chunk_id})
    # 스키마 밖 항목을 일부러 섞는다 — 검증 층이 걸러내는지 시연하기 위함 (커리큘럼 Day036 과 같은 장치)
    if "담당" in context or "작성" in context:
        ents.append({"name": "리서치센터", "type": "Department"})
    return {"entities": ents, "relations": rels}


def canon_surface(surface: str) -> tuple[str, str] | None:
    surf = canon_entities()
    if surface in surf:
        return surf[surface]
    compact = re.sub(r"\s+", "", surface)
    for s, v in surf.items():
        if re.sub(r"\s+", "", s) == compact:
            return v
    return None


def validate(raw: dict) -> tuple[Extraction, list[str]]:
    """스키마 밖 엔티티·관계는 버리고 이유를 기록한다. 관계 방향(타입 쌍)도 검사한다."""
    errors, ents, rels = [], [], []
    for e in raw.get("entities", []):
        try:
            ents.append(Entity(**e))
        except ValidationError:
            errors.append(f"엔티티 거부: {e}")
    types = {e.name: e.type for e in ents}
    for r in raw.get("relations", []):
        try:
            rel = Relation(**r)
        except ValidationError:
            errors.append(f"관계 거부(타입): {r}")
            continue
        key = (rel.type, types.get(rel.source), types.get(rel.target))
        if key not in ALLOWED:
            errors.append(f"관계 거부(방향): {r}")
            continue
        rels.append(rel)
    uniq = {(e.name, e.type): e for e in ents}
    return Extraction(entities=list(uniq.values()), relations=rels), errors


class KnowledgeGraph:
    """인메모리 그래프 저장소. 관계 → 근거 청크 id(공유 ID)와 엔티티 색인을 가진다."""

    def __init__(self) -> None:
        self.relations: list[Relation] = []
        self.entities: dict[str, str] = {}  # name → type
        self.errors: list[str] = []

    def add(self, ex: Extraction, errors: list[str]) -> None:
        for e in ex.entities:
            self.entities[e.name] = e.type
        seen = {(r.type, r.source, r.target, r.evidence) for r in self.relations}
        for r in ex.relations:
            if (r.type, r.source, r.target, r.evidence) not in seen:
                self.relations.append(r)
        self.errors.extend(errors)

    def neighbors(self, entity: str, hops: int = 1) -> list[Relation]:
        """엔티티에 닿는 관계를 홉 수만큼 넓혀 모은다."""
        frontier, out, visited = {entity}, [], set()
        for _ in range(hops):
            nxt = set()
            for r in self.relations:
                if r.source in frontier or r.target in frontier:
                    key = (r.type, r.source, r.target, r.evidence)
                    if key not in visited:
                        visited.add(key)
                        out.append(r)
                        nxt.update({r.source, r.target})
            frontier = nxt - {entity}
        return out

    def find_entities_in(self, text: str) -> list[str]:
        surf = canon_entities()
        found = set()
        for surface, (name, _t) in sorted(surf.items(), key=lambda kv: -len(kv[0])):
            if surface in text:
                found.add(name)
        return sorted(found)

    def to_dict(self) -> dict:
        return {"entities": [{"name": n, "type": t} for n, t in sorted(self.entities.items())],
                "relations": [{"type": r.type, "source": r.source, "target": r.target, "evidence": r.evidence}
                              for r in self.relations],
                "rejected": self.errors}


def build_graph(chunks: list) -> KnowledgeGraph:
    """청크 목록에서 그래프를 만든다. 각 청크의 주인공 회사는 종목 마스터로 정한다."""
    from .companies import name_of

    g = KnowledgeGraph()
    for c in chunks:
        company = name_of(c.tickers[0]) if len(c.tickers) == 1 else None
        context = f"{c.title} {c.heading} {c.text}"
        ex, errs = validate(mock_llm_extract(c.chunk_id, context, company))
        g.add(ex, errs)
    return g
