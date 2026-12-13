"""Shared cohort exclusion across asset-linked research engines."""
def linked_suites(db,asset):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='linker_dependency'").fetchone():
        return set()
    return {r[0] for r in db.execute("SELECT t.suite FROM linker_trial t JOIN linker_dependency d ON d.trial=t.id WHERE d.asset=?",(asset,))}
