# Changelog

## Unreleased

* Add `diagnose` to explain bounded recovery conflicts and find minimal
  combinations of measured provider guarantees.
* Compare recovery-time and settled audits for outstanding HTTP writes.

## 0.2.0 — local release candidate

* Explore bounded recovery trees and target repeated checkpoint occurrences.
* Save versioned failures and verify replay on fresh state.
* Minimize schedules under an execution budget, with repeated probes.
* Add structured invariants, optional setup and recovery, pytest adapter,
  offline reports and a two-crash regression.
* Legacy positional CLI and sweep remain available. Prefer explicit subcommands
  for artifacts. Infrastructure errors now exit 3 and divergence exits 5.

## 0.1.0 — prototype

Single-crash enumeration, SQLite payment policies and a demonstration report.
