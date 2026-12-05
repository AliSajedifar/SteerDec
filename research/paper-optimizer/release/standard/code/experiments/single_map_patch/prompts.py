"""Versioned capability A/B instructions; unchanged DELTA/FULL correction semantics."""
from experiments.capability_evidence_v2.prompts import SYSTEM,CATALOG_TASK,B_TASK
DELTA_TASK='''Correct the listed mechanical assignment violations with ONE set of ownership
updates. The complete base map below is the baseline for this correction only;
its current violations are not an acceptable final design.

Return only {"reassign": {<changed component key>: <new existing service ID>, ...}}.
An omitted key keeps its previous owner. State each updated key at most once.
Do not repeat unchanged entries. All original component keys and accepted service
IDs remain available; only you choose which components move and where.

The host applies all updates simultaneously and validates the whole partition.
Satisfy original occupancy, nonempty, atomicity and explicit constraints, including
effects on donating and receiving services. Choose using responsibilities/evidence.
Prefer avoiding needless changes, but there is no three- or five-edit limit.
The lower bound describes excess removal only, not a prescription, minimum under
all constraints or feasibility certificate. It selects no component or destination.
This is initializer correction, not an R2 operation or future R2 movement debit.
Do not create, rename, drop or change services or count. Do not copy hashes or
previous-owner assertions. An empty/no-effect patch fails while defects remain.
No further correction call follows this one.
'''
FULL_TASK='''ONE FULL STRUCTURAL CORRECTION
The original response cannot supply a trustworthy complete assignment baseline.
Return one COMPLETE replacement assignment under the same catalog and original
constraints, not a delta, partial map or metric-driven redesign. Correct all
mechanical defects, including omitted repeated error instances. No further
correction is available. Full diagnostics and the original raw response are retained.
'''
