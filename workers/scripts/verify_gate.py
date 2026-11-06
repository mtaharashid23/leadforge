"""Phase 2 gate: run the DNS-mode verifier on the golden corpus against real DNS and report agreement.

Usage (inside the worker container): python scripts/verify_gate.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from leadforge.verify import dns, syntax
from leadforge.verify.verdict import decide


def main() -> int:
    corpus = json.loads((Path(__file__).parent.parent / "tests/fixtures/verify/golden.json").read_text())["cases"]
    resolver = dns.DnsPythonResolver()
    agree, rows = 0, []
    for case in corpus:
        norm, reason = syntax.check(case["email"])
        prof = None
        if norm:
            try:
                prof = dns.profile(norm.rsplit("@", 1)[1], resolver)
            except dns.LookupFailed as exc:
                prof = None
                reason_dns = str(exc)
        v = decide(norm or case["email"], syntax_reason=reason, profile=prof, origin=case["origin"],
                   business_domain=case["business_domain"])
        ok = v.verdict == case["expect"]
        agree += ok
        rows.append((ok, case["email"], case["expect"], v.verdict, v.detail.get("reason")))
    for ok, email, exp, got, why in rows:
        print(f"{'OK ' if ok else 'XX '} {email:38} expect={exp:13} got={got:13} ({why})")
    pct = 100 * agree / len(corpus)
    print(f"\nagreement {agree}/{len(corpus)} = {pct:.1f}% (gate >= 95%)")
    return 0 if pct >= 95 else 1


if __name__ == "__main__":
    sys.exit(main())
