# FarmGate Glossary

The FarmGate codebase mixes Vietnamese and English. This maps the domain terms,
abbreviations, and codes that show up in field names, status values, and comments so every
agent reads them the same way. Functional meaning is given; where a Vietnamese expansion
is not certain it is described by role, not guessed.

## Flow & documents

| Term | Meaning |
|---|---|
| **SO** | Sale Order |
| **PO** | Purchase Order |
| **GD** | Goods Delivery — outbound delivery to a buyer (`move_type = xuat`) |
| **GR** | Goods Receipt — inbound receipt from a supplier (`move_type = nhap`) |
| **Bill** | Vendor bill (payable side) |
| **Claim** | Claimed amount against a bill/PO (reduces payable) |
| **B/L** | Bill of Lading (shipping document, a logistics gate before handover) |
| **xuat / nhap** | Outbound / inbound (delivery direction) |

## Money & accounting

| Term | Meaning |
|---|---|
| **VPM** | Cash payment record (the cash side of a payment/receipt) |
| **offset** | Debt netting — reallocating credit between POs/SOs instead of moving cash |
| **allocation** | Mapping money (cash allocation) or goods (goods allocation) from a source to a target |
| **deposit** | Advance / escrow paid up front; drawn down later (don't double-count the drawdown) |
| **settlement** | Final reckoning of a delivery at `done` — revenue/COGS/fee/VAT/FX frozen |
| **COGS** | Cost of Goods Sold |
| **GP** | Gross Profit — basis for the credit snapshot shown in approval |
| **LNCS** | Profit-share fee charged over a term (e.g. 2.5% / 3% over 30 days); fields `fee_lncs*` |
| **VAT** | Value-Added Tax |
| **PIT** | Personal Income Tax (applied in the profit formula) |
| **AR / AP** | Accounts Receivable / Accounts Payable |
| **FX** | Foreign-exchange rate; captured at edge create, never recomputed |

## Approval (OA)

| Term | Meaning |
|---|---|
| **OA** | Order Approval — the submit→approve/return state machine on `crm.lead` |
| **lane** | Risk tier: `xanh` (green) < `vàng` (yellow) < `cam` (orange) < `đỏ` (red) |
| **seat** | An approval slot held by a role; primary = parallel, backup = fallback-only |
| **ladder** | The configured sequence of seats an order climbs |
| **maker / checker** | The requester / the reviewer of an approval |
| **Refuse (ex-Veto)** | credit_ops action that escalates + bumps the lane (does NOT hard-block) |
| **freeze / unlock** | Classification frozen at submit, unlocked at return-to-maker |
| **SLA forfeit** | A dropped/unanswered checker seat passes after 48h (intended recovery) |

## Partners & credit

| Term | Meaning |
|---|---|
| **KYP** | Know-Your-Partner assessment → `kyp_score`; drives payment-term *suggestions* only |
| **tc_tier** | Buyer tier from tc-services: `b100`, `vip_plus`, `vip`, `pro`, `standard`, `starter` |
| **supplier tiers** | `a100`, `vip_manufacturing` — displayable, never settable from FarmGate |
| **credit_limit** | Approval threshold; set manually, NOT auto-derived from KYP |
| **guarantor** | Partner backing credit; a `partner_credit` role |
| **canhan / congty** | Individual / company (`partner_type` hard gate) |
| **hoptacxa / tohoptac / hokinhdoanh** | Cooperative / coop group / household business (`organize_type`) |

## Product, farming & trade

| Term | Meaning |
|---|---|
| **lot** | A traceable batch of product |
| **HS code** | Harmonized System code — customs classification on a product |
| **season** | A farming cycle (crop + activities + harvest) |
| **harvest** | Output of a season, in `harvest_line` rows |
| **plot** | A parcel of land tied to a partner/member |
| **crop / variety** | Crop type and its variety (`farmdigital_base.crop` / `crop_variety`) |

## Roles & ops

| Term | Meaning |
|---|---|
| **RBAC** | Role-Based Access Control (`farmdigital_rbac`) |
| **AM** | Account Manager (`group_farmgate_am`: CRM approve + SO/PO read-all) |
| **credit_ops / biz_ops / fin_ops** | Operations seats in the approval flow |
| **Risk & Compliance** | Role that sets tier / blacklist / credit |
| **ROLE_KEYS** | The single source for role labels (card/log/Slack/badge all read it) |

> Uncertain expansion? Describe the role, don't invent the Vietnamese. Correct a term here
> once and every agent inherits it.
