"""Repaired decision syntax only; shared baseline A/SYSTEM remain exact."""
from experiments.count_first.prompts import SYSTEM,CATALOG_TASK
from experiments.bounded_revision.prompts import MAPPING_TASK as _TASK
_OLD='Return a short catalog_decision with action, retain_id, remove_id,\nadded_responsibility, merged_responsibility and reason. KEEP uses null IDs\nand empty replacement responsibilities. ADD_ONE uses null IDs and a nonempty\nadded_responsibility only. MERGE_TWO uses two distinct original IDs and a\nnonempty merged_responsibility only. The reason is a brief design summary,\nnot hidden reasoning, a deployment certificate or a confidence score.'
_NEW='Return exactly one action-specific catalog_decision, with no other fields:\nKEEP: {"action":"KEEP","reason":"brief reason"}.\nADD_ONE: {"action":"ADD_ONE","responsibility":"new charter","reason":"brief reason"}.\nMERGE_TWO: {"action":"MERGE_TWO","retain_id":"original ID","remove_id":"different original ID","responsibility":"combined charter","reason":"brief reason"}.\nResponsibility is nonblank and at most 240 characters; reason is nonblank and\nat most 320 characters. Do not include inactive fields or null placeholders.\nThe reason is a brief design summary, not hidden reasoning, a deployment\ncertificate or confidence score.'
assert _OLD in _TASK
MAPPING_TASK=_TASK.replace(_OLD,_NEW).replace('KEEP_ONLY','KEEP_FIXED').replace('MODE FLEX','MODE FLEX_FIXED')
CORRECTION_TASK='''ONE MECHANICAL CONTRACT CORRECTION
The complete diagnostic record is retained by the host. This bounded view
prioritizes one witness per error category and reports omitted counts.
{{STRUCTURED_FEEDBACK}}

PREVIOUS_RESPONSE_BEGIN
{{RAW_PREVIOUS_RESPONSE}}
PREVIOUS_RESPONSE_END
Return one COMPLETE replacement object under the same immutable A, selected
observations, mode and bounds. Correct mechanical defects across the whole
response, including repeated instances omitted from the bounded view. Do not
return a patch, suffix or partial map. An invalid action can change only within
the allowed actions. There is no metric/semantic resampling or host fallback.
No further correction is available after this one.'''
