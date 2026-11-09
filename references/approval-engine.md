# Shared Approval Engine reference

Context for the cross-system "shared approval engine" effort as it touches
FarmGate. Read `references/farmgate.md` first; this file adds only what is
specific to generalizing order approval. For money/compute reasoning, apply
`references/farmgate.md` → Money/compute axioms.

## What exists today (the FarmGate baseline)

FarmGate's approval framework is the **Order-Approval (OA) engine**, and it is the
only approval engine on `main`. It lives in `farmdigital_crm`:

- `models/order_approval.py` — the engine (~115 KB). Seat routing, checker flow,
  SLA, return-to-maker, incumbent resolution.
- `models/order_approval_evaluation.py`, `models/order_approval_event.py` — lane
  evaluation and the event log.
- `models/crm.py` — the order-side glue: `action_submit_for_approval`, and the
  scoring seam via `order_risk_client` + `order_risk_simulation`.

Seats and delegations are RBAC models, **owned by Odoo**:

- `rbac.approval.level`, `rbac.approval.level.holder`
- `rbac.seat.delegation`

The scoring core on the Go side is `tc-services internal/orderrisk/application`,
with a FarmGate policy package at `internal/orderrisk/application/farmgate/`
(`policy.go`, `provider.go`, `model.go`).

## Order-specific invariants that do NOT generalize

A deeper spike concluded the OA vocabulary (role_key / lane / checker / scoring)
is **order-specific** and a full swap of other documents onto
`order_approval_request` was rejected (Plane FARMGATE-489, chi.le 2026-10-23;
ticket Cancelled 2026-10-30). Any "shared engine" claim of behaviour-preservation
must be checked against these, which an order-agnostic engine tends to miss:

- **Freeze-at-submit / unlock-at-return.** The risk classification is frozen when
  the order is submitted and unlocked on return-to-maker; re-submit re-freezes.
  Scoring is **PULL, not push** — tc-services scores, FarmGate pulls and freezes.
- **Seat / incumbent routing.** `_live_seat_level` / `_live_incumbent` resolve the
  current office-holder; delegation is additive/parallel, not replace-when-absent.
- **Checker SLA forfeit is intended recovery**, not a defect: a dropped/unanswered
  checker seat passes after the SLA (`_checker_sla_hours`,
  `_cron_forfeit_overdue_checkers`). No auto-cover.
- **Refuse escalates, it does not hard-block**; return-to-maker is the reject path.

## The shared-engine proposal (what to compare against)

A plan ("Shared approval engine for FarmNet and FarmGate", branch
`feat/shared-approval-engine`) proposes a new `tc-services internal/approval`
gRPC service (`approval.v1`): a Classifier (facts + policy → Lane) lifted from
`orderrisk/domain` into `internal/shared/classify`, and a Router/workflow (Lane →
frozen Chain of Stages/Steps; the Chain freezes rungs, not people). It would move
approver appointments and delegations into tc-services, with the home Odoo system
recording decisions synchronously. FarmGate is sequenced **last**, behind a flag,
after the in-flight OA phase PRs merge.

Related, unmerged prior art: an `ApprovalDocumentMixin` draft (PR #4231,
FARMGATE-489) that generalized the engine inside Odoo — still open, ticket
cancelled; `approval_document_mixin` is not on `main`. The earlier
`farmdigital_contract` stack (PRs #4212–#4227) is closed; contract is being
rebuilt in PR #5008 with approval/signing out of scope.

## The three questions this effort keeps hitting

1. **Ownership.** Moving `rbac.approval.level` / `rbac.seat.delegation` into
   tc-services collides with active FarmGate OA work and with the principle that
   cross-domain workflow belongs in the caller, not tc-services.
2. **Behaviour-preservation vs the order-specific invariants above** — especially
   freeze semantics and checker SLA forfeit, over a large existing OA test suite.
3. **Prove-it-where.** A credit-limit (Hạn Mức Công Nợ) flow with no legacy
   behaviour is a lower-risk place to prove the engine than rewiring live order
   approval.
