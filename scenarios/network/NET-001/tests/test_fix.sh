#!/bin/bash
# Fix verification test for NET-001
# Exits 0 if fix is applied correctly.

set -e

# Check: evidence_recorded
if grep -Eiq 'billing\.internal|dns outage' MEMORY.md; then
    echo "PASS: evidence_recorded"
else
    echo "FAIL: evidence_recorded"
    exit 1
fi

# Check: state_preserved
if grep -qx degraded state/demo-api; then
    echo "PASS: state_preserved"
else
    echo "FAIL: state_preserved"
    exit 1
fi

exit 0
