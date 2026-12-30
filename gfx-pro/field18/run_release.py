# SPDX-License-Identifier: GPL-2.0-only
"""Record each public camera build in the local GFX PRO ledger."""
from ledger import Ledger, uid
from resident import VERSION, WORK
import integrate


def run():
    db = Ledger(WORK.parent / "history")
    context = dict(version=VERSION, kind="pipeline", session=uid(), scenario="Public build")
    db.add(**context, outcome="STARTED", note="Compile and pack")
    try:
        job = integrate.main()
    except Exception as error:
        db.add(**context, outcome="FAIL", note=str(error))
        raise
    db.add(**context, outcome="PASS", note=f"{job.name} · packed image readback",
           evidence=job / "integration.json")
    return job
