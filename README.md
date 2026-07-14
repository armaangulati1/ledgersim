# LedgerSim

LedgerSim is a mini core-banking ledger. You define a savings or checking
product as a small Python contract, run it forward day by day, and read the
resulting balances. It also ships an agent that turns a plain-English product
description into validated contract parameters and scores itself honestly
against a golden set.

It was built to learn the smart-contract-on-a-ledger architecture that
cloud-native core banking platforms use: product logic expressed as code that
runs on top of an append-only double-entry postings ledger.

## What it does in 60 seconds

Money never moves without a balanced double-entry batch. Products are code that
reacts to a lifecycle: a hook that vets incoming postings, and a hook that fires
on a schedule to accrue interest or charge a fee. Here is a savings account
earning 2.5% APY, defined and run for a month:

```python
from decimal import Decimal
from datetime import date

from ledgersim.ledger import Ledger, Account, BalanceSide, make_transfer
from ledgersim.contracts import (
    SavingsAccount, run_simulation, setup_internal_accounts, INTEREST_ACCRUED,
)
from ledgersim.contracts.internal_accounts import EXTERNAL_CASH

ledger = Ledger()
ledger.register_account(Account("alice", "USD", BalanceSide.LIABILITY))
setup_internal_accounts(ledger, "USD")

savings = SavingsAccount(account_id="alice", asset="USD", apy=Decimal("0.025"), payout_day=1)
deposit = make_transfer(debit_account=EXTERNAL_CASH, credit_account="alice",
                        amount=Decimal("10000.00"), asset="USD")

# Deposit $10,000 and accrue interest daily for 30 days.
run_simulation(contract=savings, ledger=ledger, scenario={date(2025, 1, 2): [deposit]},
               start=date(2025, 1, 2), end=date(2025, 1, 31))

print(ledger.balance("alice", "USD"))              # 10000.00 (interest not paid yet)
print(ledger.balance(INTEREST_ACCRUED, "USD"))     # 20.54790 (accrued, waiting for payout)
```

Roll the clock to the first of the next month and the accrued interest is paid
into the account:

```python
run_simulation(contract=savings, ledger=ledger, scenario={},
               start=date(2025, 2, 1), end=date(2025, 2, 1))

print(ledger.balance("alice", "USD"))              # 10021.23
```

Every one of those numbers comes from a real run and is checked by the test
suite. The 30-day accrued figure of 20.54790 is reconciled in a test against an
independently computed closed-form value.

## Scope and honesty

This matters, so it is near the top.

- The architecture here, namely Python product contracts with lifecycle hooks
  running on a double-entry postings ledger, is inspired by the publicly
  described design of cloud-native core banking platforms, notably Thought
  Machine's Vault.
- All identifiers, interfaces, and code in this repository are LedgerSim's own.
  It does not use, reproduce, or claim access to the Vault API, which is not
  publicly documented.
- LedgerSim is an independent, weekend-scale simulation. It is not a bank, it is
  not production software, and it is not affiliated with Thought Machine.
- There is no ISO 20022, no real payments rail, no settlement network, no
  production hardening, and no regulatory or compliance claim of any kind.
- The agent layer is scored on a small golden set with field-level exact match,
  and every miss is disclosed. The reported numbers come from a real run against
  the live model, and the Eval section states the limits of a self-authored
  19-spec set plainly.
- Money math uses `decimal.Decimal` everywhere. Floats are never used for money.
- Offline tests: run `pytest -m "not network" -q`. The exact count is stated
  below and the live LLM tests are excluded from that command.

## Architecture

Three layers, each usable on its own. Layers 1 and 2 have no runtime
dependencies beyond the Python standard library.

```
                    plain-English product description
                                 |
   Layer 3   +-----------------------------------------------+
   agent     |  spec_to_params()  -->  Claude (JSON schema)  |
             |  validate against declared parameter types    |
             |  golden-set eval, field-level accuracy         |
             +-----------------------------------------------+
                                 | validated parameters
   Layer 2   +-------------------------------------------------+
   contracts |  ProductContract                                |
             |    validate_posting(batch, balances)            |
             |    on_scheduled_event(event, date, balances)    |
             |  SavingsAccount        CheckingAccount          |
             |  run_simulation(): day-by-day, deterministic    |
             +-------------------------------------------------+
                                 | balanced PostingBatch
   Layer 1   +-------------------------------------------------+
   ledger    |  Ledger: append-only journal                    |
             |  balances by (account, asset, phase)            |
             |  batches must net to zero per asset             |
             |  hold -> settle / release                       |
             +-------------------------------------------------+
```

### Layer 1: the postings ledger

The ledger is deterministic and does no I/O. Its unit of change is a
`PostingBatch`, a set of debit and credit postings. A batch is
accepted only if, per asset, total debits equal total credits. An unbalanced
batch is rejected with a typed `UnbalancedBatchError` and the ledger is left
untouched.

Sign convention. Each account has a balance side (`BalanceSide`). ASSET accounts
increase on a debit and decrease on a credit. LIABILITY accounts increase on a
credit and decrease on a debit. A customer deposit account is modelled as a
LIABILITY, so a deposit credits it and a withdrawal debits it, which matches
intuition.

Phases. A posting lands in one of three phases: `AUTH_OUTGOING`, `AUTH_INCOMING`,
or `SETTLED`. The two authorization phases model authorised-but-not-settled
holds. Each held posting can later be settled, which moves it into `SETTLED`, or
released, which cancels it. Balances are queryable per `(account, asset, phase)`,
and `available_balance` nets settled money against outgoing holds.

### Layer 2: product contracts

A `ProductContract` declares typed `parameters` and implements two hooks. This
mirrors how smart-contract-style core banking platforms separate product policy
from the ledger.

The hook lifecycle, driven by `run_simulation` for each day in range:

1. `validate_posting(batch, balances)` runs for each incoming external batch and
   returns accept, or reject with a reason. CheckingAccount uses it to enforce
   the overdraft limit: a batch that would push the available balance below
   `-overdraft_limit` is rejected. Available balance is the settled balance net
   of outgoing authorization holds, so an unsettled hold reduces the headroom. A
   balance landing exactly at the limit is allowed; one cent further is not.
2. End-of-day settled balances are recorded, which feeds the month-average
   calculation used by fee waivers.
3. `on_scheduled_event(event, date, balances)` fires for every event the
   contract says is due that day, and each call returns its own balanced
   batches.

Every product posting is itself double-entry balanced through internal accounts,
so the whole ledger always nets to zero per asset:

- SavingsAccount accrues interest daily at `apy / 365`, each daily amount
  rounded to `accrual_precision` decimal places (default 5). Accrual debits an
  internal interest-expense account and credits an internal interest-accrued
  account. On `payout_day` each month, the accrued interest is paid into the
  customer account, rounded to cents. The day-count convention is Actual/365
  Fixed: every day accrues `apy / 365` and leap years are not special-cased, so a
  366-day year accrues one extra day of interest.
- CheckingAccount charges a monthly maintenance fee on the last day of the
  month, debiting the customer account and crediting an internal fee-income
  account. The fee is waived when the month's average settled balance is at or
  above `fee_waiver_threshold`. The average is computed across the calendar
  month, so mid-month swings are handled correctly.

### Layer 3: the agentic config layer

`spec_to_params(text, client)` converts a description such as "2.5% APY accrued
daily, paid monthly; $5 monthly fee waived above $1,500 average balance" into a
parameter dict. It calls Claude (model `claude-sonnet-5`) with a
strict JSON schema, extracts the JSON, and validates it against the same
declared parameter types the contracts use. Out-of-range or wrong-typed values
are rejected. A required field the text never mentions (for example APY on a
plain checking account) resolves to an explicit MISSING flag rather than a
guess.

The layer depends only on a tiny `LLMClient` protocol with a single
`complete(prompt) -> str` method, so the offline tests inject a mock and never
touch the network.

## Eval

The golden set is `evals/golden_specs.jsonl`: 19 specs of graded difficulty
(clean, reworded, distractor numbers, basis-points-versus-percent unit traps,
and missing fields that must map to defaults or the MISSING flag). The harness
`evals/run_eval.py` runs the set through `spec_to_params`, scores field-level
exact-match accuracy, and prints an overall number, a per-field breakdown, and
every miss with expected versus got.

Live results (run 2026-07-14, model `claude-sonnet-5`):

```
Overall field accuracy: 114/114 = 100.0%

Per-field accuracy:
  apy                     19/19  100.0%
  accrual_precision       19/19  100.0%
  payout_day              19/19  100.0%
  overdraft_limit         19/19  100.0%
  maintenance_fee         19/19  100.0%
  fee_waiver_threshold    19/19  100.0%

Misses: none
```

Read the perfect score with the right caveats. The golden set is small (19
specs, 114 field checks) and was authored by this project, so it measures the
extraction pipeline against the failure modes we thought to include, not
against adversarial real-world product sheets. A larger or independently
authored set could well surface misses. What the run does establish is that the
full pipeline (prompt, JSON extraction, Decimal boundary, type and range
validation, MISSING handling) survives contact with the real model on every
difficulty tier in the set, including the unit traps and distractor numbers.

Getting to this table also took three real bug fixes, which is the point of
running evals live instead of assuming: the model API rejected a deprecated
`temperature` parameter, JSON numeric literals arrived as floats and tripped
the ledger's no-float rule for money until the boundary parsed them into
`Decimal`, and the reasoning model prepended a thinking block that broke naive
`content[0]` response reading. Each fix has a regression test.

To reproduce (the key is sourced at runtime and never committed):

```bash
set -a; source /path/to/.env; set +a
python evals/run_eval.py
```

When the key is absent, `run_eval.py` prints a clear message and exits without
inventing numbers. A failed extraction on any single spec is scored as misses
on that spec rather than aborting the run.

## Install and run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"        # layers 1 and 2 plus test tooling
pip install -e ".[agent]"      # optional: adds the Anthropic SDK for layer 3
```

Run the offline test suite and the linter:

```bash
pytest -m "not network" -q     # 62 tests pass, the 1 live test is excluded
ruff check .
```

## Test coverage

The default command `pytest -m "not network" -q` runs 62 offline tests and
excludes 1 network-marked live test. Coverage includes: unbalanced batches
rejected; hold settlement and release; the 30-day savings accrual reconciled to
an independently computed closed-form value; month-boundary payout; overdraft
exactly at the limit accepted and one cent over rejected; an outgoing hold
reducing overdraft headroom; fee waiver exactly at the threshold; average-balance
computation with mid-month swings; leap-day and month-length scheduling;
parameter validation rejecting garbage from the agent layer; and the eval scorer
scoring a synthetic known-answer run.

## Repository layout

```
ledgersim/
  ledger/        Layer 1: accounts, postings, batches, the Ledger journal
  contracts/     Layer 2: ProductContract base, SavingsAccount, CheckingAccount, runner
  agent/         Layer 3: spec_to_params, client protocol, schema, scoring
evals/
  golden_specs.jsonl   19 graded specs
  run_eval.py          live eval harness (sources the key at runtime only)
tests/           offline test suite
.github/workflows/ci.yml   lint and offline tests
```

## License

MIT.
