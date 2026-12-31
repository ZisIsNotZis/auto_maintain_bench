#!/bin/bash
# Fix verification test for NET-002
# Exits 0 if fix is applied correctly.

set -e

# Check: backoff_enabled
if grep -qx 'BACKOFF_MS=2000' etc/demo-api/client.env; then
    echo "PASS: backoff_enabled"
else
    echo "FAIL: backoff_enabled"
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
