"""PHASE-09 基线探针：真实回放库里，可映射谓词的 claim 为什么建不出关系。"""
import sqlite3
import sys


def main(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    print("== 实体表 ==")
    rows = c.execute("SELECT entity_id, entity_type, canonical_name FROM entities").fetchall()
    for r in rows:
        print("  %-14s %-10s %s" % (r["entity_id"][:14], r["entity_type"], r["canonical_name"]))
    print("  合计 %d" % len(rows))

    print("\n== 可映射谓词的 claim ==")
    MAP = {"APPOINTMENT", "TRANSFER", "CONTRACT", "DISCIPLINE", "INJURY",
           "REFEREEING", "REPRESENT"}
    n = 0
    for r in c.execute("SELECT claim_id, claim_text, predicate, subject_key, claim_status FROM claims"):
        if (r["predicate"] or "").upper() not in MAP:
            continue
        n += 1
        print("  %s [%s] %s" % (r["claim_id"][:16], r["predicate"], r["claim_text"][:78]))
        print("      subject_key=%s status=%s" % (r["subject_key"], r["claim_status"]))
    print("  合计 %d" % n)

    print("\n== 每类谓词分布 ==")
    for r in c.execute("SELECT predicate, COUNT(*) n FROM claims GROUP BY predicate ORDER BY n DESC"):
        print("  %-14s %d" % (r["predicate"] or "(空)", r["n"]))
    c.close()


if __name__ == "__main__":
    main(sys.argv[1])
