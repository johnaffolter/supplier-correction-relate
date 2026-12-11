"""A local correction replay backed by the embedded Relate database."""
import argparse
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path

import relate

SOURCE = "https://s21.q4cdn.com/307563939/files/doc_financials/2025/q4/b4a3a88d-24f7-49d1-af85-08506368f8d6.pdf#page=5"
EDGES = (
    ("concentration", "sensitivity"),
    ("demand-shock", "sensitivity"),
    ("sensitivity", "supplier-report"),
    ("currency", "currency-note"),
    ("currency-note", "metadata-report"),
)
INPUTS = {
    "demand-shock": {"apple_sales_shock_percent": "-10"},
    "currency": {"currency": "USD"},
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def fact(concentration, state):
    return {
        "supplier": "Cirrus Logic",
        "customer": "Apple",
        "period": "FY2025",
        "share_percent": concentration,
        "evidence": SOURCE,
        "locator": "Form 10-K, Item 1, Customers",
        "state": state,
    }


def sensitivity(inputs):
    share = Decimal(inputs["concentration"]["share_percent"])
    shock = Decimal(inputs["demand-shock"]["apple_sales_shock_percent"])
    return {"supplier_sales_change_percent": str(share * shock / Decimal("100"))}


def supplier_report(inputs):
    return {
        **inputs["sensitivity"],
        "assumption": "Apple-derived sales change by -10%; all other sales held fixed.",
        "kind": "Illustrative sensitivity",
    }


def currency_note(inputs):
    return {"display_currency": inputs["currency"]["currency"]}


def metadata_report(inputs):
    return {"report_currency": inputs["currency-note"]["display_currency"]}


# Strategies are local, deterministic functions. Graph relationships supply their inputs.
OPERATORS = {
    "sensitivity": sensitivity,
    "supplier-report": supplier_report,
    "currency-note": currency_note,
    "metadata-report": metadata_report,
}


def query(db, cypher, **params):
    return db.execute(cypher, params).fetchall()


def seed_graph(db):
    for name in sorted({name for edge in EDGES for name in edge}):
        db.execute("MERGE (:Step {id:$id})", {"id": name})
    for parent, child in EDGES:
        db.execute(
            "MATCH (a:Step {id:$parent}), (b:Step {id:$child}) MERGE (a)-[:FEEDS]->(b)",
            {"parent": parent, "child": child},
        )


def execute_work(db, state, pending):
    state = dict(state)
    pending = set(pending)
    executed = []
    while pending:
        ready = False
        for step in sorted(pending):
            parents = query(db, """
                MATCH (p:Step)-[:FEEDS]->(:Step {id:$id})
                RETURN p.id AS id ORDER BY id
            """, id=step)
            inputs = [parent["id"] for parent in parents]
            if any(key in pending or key not in state for key in inputs):
                continue
            state[step] = OPERATORS[step]({key: state[key] for key in inputs})
            executed.append(step)
            pending.remove(step)
            ready = True
        if not ready:
            raise ValueError(f"Cycle or missing input for {sorted(pending)}")
    return state, executed


def pin(db, state):
    refs = {step: digest(value) for step, value in sorted(state.items())}
    revision = digest(refs)
    db.execute("MERGE (:Checkpoint {id:$id})", {"id": revision})
    for step, artifact in refs.items():
        db.execute(
            "MERGE (a:Artifact {id:$id, step:$step}) ON CREATE SET a.payload=$payload",
            {"id": artifact, "step": step, "payload": canonical(state[step])},
        )
        db.execute("""
            MATCH (c:Checkpoint {id:$revision}), (a:Artifact {id:$artifact, step:$step})
            MERGE (c)-[:PINS]->(a)
        """, {"revision": revision, "artifact": artifact, "step": step})
    return revision


def reopen(db, revision):
    rows = query(db, """
        MATCH (:Checkpoint {id:$id})-[:PINS]->(a:Artifact)
        RETURN a.step AS step, a.id AS id, a.payload AS payload ORDER BY step
    """, id=revision)
    state = {row["step"]: json.loads(row["payload"]) for row in rows}
    if not rows or len(state) != len(rows):
        raise ValueError("Missing checkpoint or ambiguous pins")
    if any(digest(state[row["step"]]) != row["id"] for row in rows):
        raise ValueError("Artifact digest mismatch")
    if digest({row["step"]: row["id"] for row in rows}) != revision:
        raise ValueError("Checkpoint digest mismatch")
    return state


def run(path):
    with relate.connect(str(path)) as db:
        seed_graph(db)
        original, _ = execute_work(
            db, {**INPUTS, "concentration": fact("87", "seeded fiscal-year error")}, OPERATORS
        )
        old = pin(db, original)
        affected = [
            row["id"] for row in query(db, """
                MATCH (:Step {id:$id})-[:FEEDS*1..]->(d:Step)
                RETURN DISTINCT d.id AS id ORDER BY id
            """, id="concentration")
        ]
        corrected_input = {**INPUTS, "concentration": fact("89", "matched FY2025 filing")}
        revised, executed = execute_work(db, {**original, **corrected_input}, affected)
        new = pin(db, revised)
        oracle, full = execute_work(db, corrected_input, OPERATORS)
        if revised != oracle:
            raise ValueError("Selective results disagree with full recomputation")
        db.commit()

    with relate.connect(str(path), read_only=True) as db:
        before = reopen(db, old)
        after = reopen(db, new)
        trace = query(db, """
            MATCH p=(:Step {id:'concentration'})-[:FEEDS*1..]->(:Step {id:'supplier-report'})
            RETURN [step IN nodes(p) | step.id] AS steps
        """)
    return {
        "relate_version": version("relate-db"),
        "before": {"checkpoint": old, "fact": before["concentration"], "report": before["supplier-report"]},
        "after": {"checkpoint": new, "fact": after["concentration"], "report": after["supplier-report"]},
        "trace": trace,
        "reran": executed,
        "reused": [step for step in full if step not in executed],
        "full_recompute": full,
        "full_parity": revised == oracle,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, nargs="?", default=Path("supplier-correction.rl"))
    parser.add_argument("--reopen", metavar="SHA256", help="Read a pinned revision without running any operators")
    args = parser.parse_args()
    if args.reopen:
        with relate.connect(str(args.database), read_only=True) as db:
            result = reopen(db, args.reopen)
    else:
        result = run(args.database)
    print(json.dumps(result, indent=2))
