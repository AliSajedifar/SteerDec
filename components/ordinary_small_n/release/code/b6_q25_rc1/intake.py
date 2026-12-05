"""Literal narrow response-envelope reader; never edits or selects memberships."""
import json,re,math
from .binding import raw,sha
VERSION='VA_LITERAL_JSON_ENVELOPE_24B_V1'
MAX_BYTES=131072
MAX_DEPTH=64
class IntakeError(ValueError):pass
def fail(message):raise IntakeError(message)
def pairs(rows):
    result={}
    for k,v in rows:
        if k in result:fail('DUPLICATE_JSON_KEY')
        result[k]=v
    return result
def decode(text):
    depth=0;quoted=False;escape=False
    for c in text:
        if quoted:
            if escape:escape=False
            elif c=='\\':escape=True
            elif c=='"':quoted=False
        elif c=='"':quoted=True
        elif c in '[{':
            depth+=1
            if depth>MAX_DEPTH:fail('JSON_NESTING_LIMIT')
        elif c in ']}':
            depth-=1
            if depth<0:fail('UNBALANCED_JSON')
    def number(text):
        n=float(text)
        if not math.isfinite(n):fail('NONFINITE_JSON_NUMBER')
        return n
    value=json.loads(text,object_pairs_hook=pairs,parse_float=number,parse_constant=lambda _:fail('NONFINITE_JSON_NUMBER'))
    pending=[value]
    while pending:
        item=pending.pop()
        if isinstance(item,str):item.encode('utf-8',errors='strict')
        elif isinstance(item,dict):pending.extend(item);pending.extend(item.values())
        elif isinstance(item,list):pending.extend(item)
    return value
def intake(text,*,complete=True):
    receipt=dict(version=VERSION,complete=complete,accepted=False,parsed=False,rule=None,
        raw_response_sha256=None,raw_bytes=None,json_start_byte=None,json_end_byte=None,
        extracted_sha256=None,extracted_bytes=None,error=None)
    body=None
    try:
        if type(text) is not str:fail('RESPONSE_TEXT_UNAVAILABLE')
        b=text.encode('utf-8',errors='strict')
        receipt.update(raw_response_sha256=sha(b),raw_bytes=len(b))
        if not complete:fail('INCOMPLETE_GENERATION_NOT_PARSED')
        if len(b)>MAX_BYTES:fail('RESPONSE_BYTE_LIMIT')
        start=len(text)-len(text.lstrip(' \t\r\n'));end=len(text.rstrip(' \t\r\n'))
        if start==end:fail('EMPTY_RESPONSE')
        if text[start] in '[{':
            receipt['rule']='WHOLE_JSON'
        else:
            lines=text.splitlines(keepends=True);markers=[];pos=0
            for line in lines:
                stripped=line.strip(' \t\r\n')
                if stripped.startswith(('```','~~~')):
                    markers.append((pos,pos+len(line),stripped))
                pos+=len(line)
            if len(markers)!=2:fail('MISSING_OR_AMBIGUOUS_FENCES')
            opening,closing=markers
            if re.fullmatch(r'```(?:json)?[ \t]*',opening[2],re.I) is None or closing[2]!='```':
                fail('INCONSISTENT_OR_UNSUPPORTED_FENCES')
            outside=text[:opening[0]]+text[closing[1]:]
            # Conservative envelope boundary: another object/array or fence outside
            # the sole answer is ambiguous even if it is not a valid partition.
            if any(c in outside for c in '{}[]') or '```' in outside or '~~~' in outside:
                fail('ALTERNATIVE_OR_MALFORMED_OUTER_ANSWER')
            if re.search(r'\b(example|examples|illustration|sample|demonstration)\b|\be\.g\.',outside,re.I):
                fail('EXAMPLE_ENVELOPE_NOT_FINAL')
            start,end=opening[1],closing[0]
            # Preserve the entire literal fenced body, including its JSON whitespace.
            receipt['rule']='UNIQUE_LITERAL_FENCE'
        body=text[start:end]
        a=len(text[:start].encode('utf-8'));z=len(text[:end].encode('utf-8'))
        literal=b[a:z]
        receipt.update(json_start_byte=a,json_end_byte=z,extracted_sha256=sha(literal),extracted_bytes=len(literal))
        value=decode(body)
        receipt['parsed']=True
        if type(value) is not dict:fail('ANSWER_MUST_BE_OBJECT')
        receipt['accepted']=True
        return value,receipt,literal
    except (ValueError,TypeError,UnicodeError,RecursionError) as exc:
        receipt['error']=str(exc)
        return None,receipt,None if body is None else body.encode('utf-8',errors='strict')
