"""GraphRAG 그래프의 Neo4j(AuraDB) 동기화. (Day018~019 Neo4j, Day036~037 GraphRAG)

NEO4J_URI·NEO4J_USERNAME·NEO4J_PASSWORD 가 있고 연결되면 인메모리 지식 그래프를 Neo4j 에 싣는다.
엔티티는 타입별 라벨 노드(Company·Product·Facility·Sector), 관계는 근거 청크 id(evidence)를 속성으로 단 관계다.

검색은 언제나 인메모리 그래프로 한다 — Neo4j 는 '같은 그래프가 실제 그래프 DB 에 어떻게 들어가는가'를 보는
실습용 거울이다. Neo4j Browser(또는 AuraDB 콘솔)에서 MATCH (n)-[r]->(m) RETURN n, r, m 으로
엔티티·관계·근거를 직접 탐색할 수 있다. 연결할 수 없으면 그래프는 인메모리만으로 그대로 동작한다.
"""
from __future__ import annotations

import json
import logging

log = logging.getLogger("stockpick")

META_LABEL = "_StockpickMeta"


def connect_neo4j(uri: str, user: str, password: str, timeout: float = 4.0):
    """드라이버를 만들어 연결을 확인한다. 실패하면 None — 그래프는 파생물이라 인메모리만으로 안전하다."""
    if not uri:
        return None
    driver = None
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(uri, auth=(user or "neo4j", password or ""), connection_timeout=timeout)
        driver.verify_connectivity()
        return driver
    except Exception as e:
        log.warning(json.dumps({"event": "neo4j_fallback", "reason": type(e).__name__}, ensure_ascii=False))
        if driver is not None:
            driver.close()
        return None


def sync_graph(driver, graph, fp: str) -> str:
    """지문이 다르면 그래프 전체를 한 트랜잭션으로 교체한다. 반환: 'current' | 'synced'."""
    with driver.session() as s:
        cur = s.run(f"MATCH (m:{META_LABEL} {{key: 'graph'}}) RETURN m.fp AS fp").single()
        if cur and cur["fp"] == fp:
            return "current"

        def work(tx):
            tx.run("MATCH (n) DETACH DELETE n")
            by_label: dict[str, list] = {}
            for name, typ in sorted(graph.entities.items()):
                by_label.setdefault(typ, []).append({"key": name})
            for label, rows in sorted(by_label.items()):
                tx.run(f"UNWIND $rows AS row CREATE (n:{label} {{key: row.key}})", rows=rows)
            # 관계는 (출발 타입, 관계, 도착 타입) 모양별로 묶어 UNWIND — 라벨·관계명은 스키마 고정값이라 문자열로 둬도 안전하다
            by_shape: dict[tuple, list] = {}
            for r in graph.relations:
                sl, dl = graph.entities.get(r.source, "Entity"), graph.entities.get(r.target, "Entity")
                by_shape.setdefault((sl, r.type, dl), []).append({"sk": r.source, "dk": r.target, "ev": r.evidence})
            for (sl, t, dl), rows in sorted(by_shape.items()):
                tx.run(f"UNWIND $rows AS row MATCH (a:{sl} {{key: row.sk}}), (b:{dl} {{key: row.dk}}) "
                       f"CREATE (a)-[:{t} {{evidence: row.ev}}]->(b)", rows=rows)
            tx.run(f"CREATE (m:{META_LABEL} {{key: 'graph', fp: $fp}})", fp=fp)

        s.execute_write(work)
    log.info(json.dumps({"event": "neo4j_synced", "entities": len(graph.entities), "relations": len(graph.relations)},
                        ensure_ascii=False))
    return "synced"
