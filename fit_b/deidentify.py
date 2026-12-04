"""Conservative local text minimization for the single authorized hosted pilot.

A controlled fit vocabulary prevents arbitrary names, addresses, dates, handles,
IDs and biographical prose from being released. This is de-identification and
minimization, not a formal anonymity guarantee or semantic correctness check.
"""
import re
from .common import digest

# Deliberately excludes places, names, events, occupations and biographical nouns.
VOCABULARY = frozenset('''a an the this that these those i me my myself it its is was were am are be been being have has had do did does not no never neither nor very too so really quite slightly little bit much more most less enough just almost rather overall otherwise but and or because although though if than as for to of on in at with without from by up down out around across over under through into about all both each other one two same different only also still even usually normally true size sizes sized sizing selected rented wore wear wearing worn ordered order usual normal runs run ran fit fits fitted fitting small smaller smallest tight tighter snug snugly loose looser large larger largest big bigger roomy room roomier perfect perfectly well good great comfortable comfortably uncomfortable discomfort flattering unflattering stretch stretchy stretched stretching fabric material lining lined zipper zip zipped zipping unzipped button buttons closure close closed closes closing pull pulling pulls gap gaping gaps baggy bunch bunching bunched seam seams dress dresses garment bust chest waist waistband hip hips shoulder shoulders arm arms armhole armholes sleeve sleeves upper lower middle bodice torso stomach back front neck neckline length long longer short shorter tall petite height weight inch inches pound pounds cm kg bra cup cups strap straps hem floor knee knees ankle ankles leg legs thigh thighs curves curvy curve body top bottom support supported supporting supportive supported movement move moving walk walking sit sitting seated stand standing lift lifting bend bending breathe breathing felt feel feels looked look looks would could should will can cannot might need needed needs want wanted wants recommend recommended recommending suggest suggested suggests go going went take taking taken get getting got sized-up sized-down size-up size-down smaller-size larger-size fit-related redacted number missing unclear limited mixed true-to-size true-to-fit off cut cuts cutout cutouts narrow wide wider close-fitting form-fitting formfitting flowy flow flows hung hang hangs heavy light thick thin soft stiff structured fittedness issue issues problem problems excellent lovely nice beautiful love loved liked like dislike disliked disappointed able unable difficult easily easy impossible barely fully completely especially particularly however except excepting returned return returning again probably definitely absolutely extremely super somewhat a-little petite athletic hourglass pear apple straight narrow full'''.split())
# Initial capitals allowed only for impersonal sentence starters / pronoun I.
CAPITAL_STARTERS = frozenset('i it its this that the a an overall not no very too my fit fits fitted fitting dress garment runs ran size sizing true but and however otherwise although comfortable tight loose small large perfect perfectly love loved wore wearing rented ordered would could should usually normally'.split())
TOKEN = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*|\d+(?:[./-]\d+)*|[^A-Za-z\d]+")


def minimize_text(source):
    source = str(source or '')
    # Remove entire direct-identifier tokens before word-level processing.
    source = re.sub(r'https?://\S+|www\.\S+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\w)@\w+', '[REDACTED]', source)
    removed, retained = 0, 0
    parts = []
    for match in TOKEN.finditer(source):
        token = match.group()
        if re.fullmatch(r'[A-Za-z]+(?:[-\'][A-Za-z]+)*', token):
            lower = token.lower()
            # Uncommon capitalized tokens are masked even if their lowercase is a word.
            if lower in VOCABULARY and (not token[0].isupper() or lower in CAPITAL_STARTERS):
                parts.append('I' if lower == 'i' else lower)
                retained += 1
            else:
                parts.append('[REDACTED]')
                removed += 1
        elif any(c.isdigit() for c in token):
            parts.append('[NUMBER]')
            removed += 1
        else:
            # Keep only ordinary punctuation/whitespace; omit Unicode identifiers/emojis.
            parts.append(''.join(c if c in ' .,;:!?()[]\n\t\"\'-/' else ' ' for c in token))
    text = ''.join(parts)
    text = re.sub(r'(?:\[\s*)?\[REDACTED\](?:\s*\])?', '[REDACTED]', text)
    text = re.sub(r'(?:\[REDACTED\][ \t]*){2,}', '[REDACTED] ', text)
    text = re.sub(r'[ \t]+', ' ', text).strip()
    return text, {'source_characters':len(source), 'released_characters':len(text), 'masked_tokens':removed, 'retained_fit_tokens':retained}


def release_text_bundle(bundle):
    from copy import deepcopy
    out = deepcopy(bundle)
    audit = []
    for record in out['records']:
        for field in ('review_text','review_summary'):
            text, check = minimize_text(record[field])
            record[field] = text
            audit.append({'review_ref':record['review_ref'],'field':field,**check})
    out['redaction_policy'] = 'controlled-fit-vocabulary-v1; direct identifiers, unknown words, unusual capitals and all numerals masked; not an anonymity guarantee'
    out['bundle_ref'] = 'text_' + digest({k:v for k,v in out.items() if k!='bundle_ref'})[:24]
    return out, audit


def text_release_errors(bundle):
    errors = []
    for record in bundle['records']:
        for field in ('review_text','review_summary'):
            text = record[field]
            cleaned = text.replace('[REDACTED]','').replace('[NUMBER]','')
            if re.search(r'\d|@|https?://|www\.', cleaned):
                errors.append('Direct identifier pattern remains')
            if any(w.lower() not in VOCABULARY for w in re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", cleaned)):
                errors.append('Unapproved lexical token remains')
    return errors
