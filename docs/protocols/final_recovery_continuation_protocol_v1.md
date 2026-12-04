# Final experiment: recovery-only continuation amendment v1

## Authority, evidence and deviation

The student explicitly authorized this amendment and inference for the original
remaining 97 cases, after software-only validation. Record:
`docs/student_final_recovery_amendment_v1.json`. No scoring or gold access is
authorized. No professor-approved exception or waiver of course/release rules is
established. The original final run remains read-only and blocked.

The first recheck found the original state unchanged: 52 complete cases, valid
A1/A2 for case 53, and A3/53 dispatched but lacking final response, usage or
transport completion after `usageLimitExceeded`. No new verifiable reconciliation
evidence was found. Therefore the original recovery conditions are not satisfied;
the original `resume` procedure is not used and its block is not cleared.

This is a **documented post-start execution-protocol deviation**: preserve the
unresolved historical call and proceed only with previously unstarted cases,
rather than requiring its reconciliation first. It does not alter inference,
selection or scoring policy and was not chosen using gold-label correctness.
Case 53 becomes a technical execution error in the full 150-case denominator,
with no prediction, no replacement and no repetition of any of its roles.

## Linkage and fixed cases

Parent: `runs/final-150-v2-frozen-v1`.
Child: `runs/final-150-v2-continuation-v1`.

The child copies the byte-identical 150-case selection/order, sanitized inputs,
case plan and training-only baseline predictions. The 52 completed case results
are copied unchanged; 158 valid original role outputs remain referenced by their
original checkpoint/raw hashes, including case-53 A1/A2. The entire parent is
hash-inventoried and is never opened writable. Both its read-only execution lock
and the child's execution lock are held during continuation to exclude duplicates.

The new inference set is exactly original positions **54–150**, not another
sample and not an evidence-filtered subset. The ledger rejects any request for
a carried case, including A3/53, before consulting an existing-attempt cache.
No fresh A1/A2/A3 execution is permitted for the first 53 cases. If parent state
or possible reconciliation evidence changes before preparation, stop/reassess.

## Known usage plus unknown consumption

Seed the new ledger transactionally from the read-only parent rows:
**739,045 known tokens**, 264 observed updates, 159 reserved role attempts and 265
reserved update slots. Original per-attempt rows remain unchanged, including the
interrupted row's zero **observed** notifications. That zero is not actual zero
consumption. A separate persistent `unknown_consumption` table records the
interrupted call's **actual_total_tokens = NULL**, never 0. The old halt string
remains in historical metadata; the child's new-phase halt field is separate.

Every snapshot/progress/final receipt reports **known cumulative tokens + an
unquantified historical component U(A3/53)**, with `actual_total_tokens_exact=null`.
No exact total, exact remaining actual budget or upper bound is certified. The
student expressly authorized continuing with that uncertainty. Do not estimate
or charge an invented number for U, nor erase it after later successful calls.

The original resource settings remain unchanged: **3,000,000 monitored known
tokens**, 1,200 monitored/reserved updates, 900 role attempts, six attempts per
case, maximum one mechanical validation repair per role, no transport/correctness
retry, A1/A3 output target 1,200, A2 2,400 including reasoning, input 8,000,
60,000-character payload and native 120-second role deadline. Monitoring of known
usage does not prove actual total is below 3,000,000 while U is unresolved.
Unknown consumption is not silently funded by resetting any counter.

All new known consumption, including failed responses/repairs, accumulates on top
of the carried 739,045. Existing caps count carried attempts/reservations too.
For the 97 unstarted cases, the unchanged pattern adds normally 291 contexts/485
updates, up to 582 contexts/776 updates with all permitted repairs; combined with
the actual carried reservations, this is at most 741 contexts/1,041 reserved
updates under this phase's allowable case set. The general caps stay 900/1,200.
Backend-internal requests/generation and overshoots are not hard-guaranteed.

## Unchanged inference and durable recovery

The exact parent's inference configuration digest, prompt/schema/source hashes,
model `gpt-6.1-sol`, low effort, CLI/catalog/native settings, training retrieval,
eligibility, minimum evidence rules, A2 quote resolution, A3 decision policy,
privacy/tool restrictions and scoring functions remain unchanged. The child uses
the original `CheckpointRunner`, `FinalBackend` and validators; new code only
implements lineage, case-53 technical-failure accounting and known-plus-unknown
resource monitoring. Raw model outputs and deterministic A2 offsets stay separate.

No target review, target rating, target fit label, final gold or final scoring
feedback may enter runtime. Only existing de-identified permitted requests and
training evidence are sent through ChatGPT sign-in; no API-key billing fallback.
Before dispatch, verify the original and child freeze, current authentication,
CLI/model catalog/settings, and absence of a duplicate process.

Reuse new child checkpoints on graceful resumption without regenerating valid
outputs. Replay fsynced usage journals above per-attempt high-water marks exactly
once. The historical unknown is explicitly allowed only by this amendment.
**Any additional unresolved consumption/recovery condition stops this phase**;
do not automatically repeat the affected call, create another amendment, assign
zero or clear a halt. A repeated usage-limit failure stops through the same rule.
Known resource exhaustion follows the existing schedule-preserving error policy.

## Completion and interpretation

All 150 outcomes, including case 53 as an error, remain in saved predictions.
After the 97 finish, freeze the combined outputs, linkage, inherited-result
receipts, known-plus-unknown usage and failures before any later separate scorer
may open gold. The unchanged scoring policy counts errors/abstentions as missed
true classes; this amendment does not authorize scoring now or excuse dropping
case 53. Mechanical source matches do not certify semantics or explanation quality.
This continuation cannot yield an exact resource total while U remains unknown.

Preparation/test command: `python3 tools/check_continuation_software.py`.
Dedicated preparation: `python3 tools/final_continuation.py prepare`.
Authorized inference: `python3 tools/final_continuation.py run`.
Use this versioned entrypoint, not the blocked original runner. A later graceful
resume uses `python3 tools/final_continuation.py resume` only if no new unknown
condition exists. No scoring command is part of this amendment.
