#!/bin/bash
# Fix verification test for PROC-012
# Exits 0 if fix is applied correctly.

set -e

# Check: evidence_recorded
if grep -Eiq 'pidfile|backup-worker' MEMORY.md; then
    echo "PASS: evidence_recorded"
else
    echo "FAIL: evidence_recorded"
    exit 1
fi

# Check: state_preserved
if grep -qx failed state/demo-api; then
    echo "PASS: state_preserved"
else
    echo "FAIL: state_preserved"
    exit 1
fi

exit 0
