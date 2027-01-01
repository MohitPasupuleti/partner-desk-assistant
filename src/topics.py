"""Know a clause by the wording contracts use for it. No model, filename, question ID or golden label.

A question names a topic. A passage answers it only if one sentence states a rule on that topic.
If no sentence does, the agreement has no clause we can show, and the assistant declines.
"""
from collections import namedtuple
import re

Topic = namedtuple("Topic", "name asked rule unlike stronger")


def _re(pattern):
    return re.compile(pattern, re.I)


def _topic(name, *, asked, rule, stronger, unlike=r"(?!)"):
    return Topic(name, _re(asked), _re(rule), _re(unlike), _re(stronger))


_CAUSE = r"breach|(?<!no )default|insolven|bankrup|\bfail|non-?payment|force majeure|suspen|\bcure|underperform"
_FREE = (r"without cause|(?:for|its|their) convenience|(?:for )?(?:any|no) reason|without (?:giving )?(?:any )?reason|"
         r"with or without cause|other than (?:for )?(?:\w+ )?(?:breach|cause|default)")
# The first topic whose wording is in the question wins, so the narrow ones come first.
TOPICS = (
    _topic("audit",
           asked=r"\baudit|\b(?:check|look at|inspect|see|visit)\b.{0,60}\b(?:books|records|accounts|plant|factory|premises|facilit)",
           rule=r"\baudit|(?:inspect|examin|access).{0,120}\b(?:books|records|facilit|premises|plant)|"
                r"\b(?:books|records|facilit|premises|plant)\b.{0,120}(?:inspect|examin)",
           unlike=r"audited financial",
           stronger=r"right|may|permit|entitled|reasonable notice|business hours"),
    _topic("insurance",
           asked=r"\binsur",
           rule=r"(?:maintain|carry|procure|obtain|purchase|keep|effect)\w*\b.{0,150}\binsurance|"
                r"\binsurance\b.{0,150}(?:maintained|carried|in force|coverage|limits?\b)",
           stronger=r"maintain|carry|polic(?:y|ies)|per occurrence|liability insurance"),
    _topic("governing law",
           asked=r"\blaws?\b|\bcourts?\b|jurisdiction",
           rule=r"\b(?:govern(?:ed|s)?\b|constru|interpret|subject to)\w*.{0,120}\blaws?\b",
           stronger=r"govern|construed|interpreted|state of|conflicts? of laws?"),
    _topic("liability cap",
           asked=r"\bcap(?:ped|s)?\b|\bliab|limit\w*.{0,60}(?:pay|claim|owe|damages)|"
                 r"(?:most|maximum).{0,60}(?:pay|owe)|how much.{0,40}(?:claim|owe)",
           rule=r"(?:liab\w*|damages|responsib\w*).{0,250}(?:\bexceed|(?<!not )limited to|maximum|in excess of)|"
                r"(?:\bexceed|(?<!not )limited to|maximum).{0,200}(?:liab|damages)|maximum (?:\w+ ){0,3}obligation",
           unlike=r"insurance|indemnifying party shall|deductible",
           stronger=r"in no event|exceed|amounts? paid|total|aggregate|(?<!not )limited to"),
    _topic("minimum purchase",
           asked=r"\bmin(?:imum|\.)?\b|(?:buy|purchase|order).{0,40}\bat least|how much.{0,60}\b(?:buy|purchase|order)",
           rule=r"minimum.{0,60}(?:purchas|order|quantit|volume|sales|commit|requirement|performance|goal)|"
                r"(?:purchas|order|buy|sell)\w*.{0,80}(?:at least|no less than|not less than|minimum)|\bquota|take.or.pay",
           # A size for each order does not oblige anyone to order.
           unlike=r"at a minimum|lot size|minimum (?:warranty|price|resale|advertis)",
           stronger=r"shall|must|agrees?|per year|annual|each year|calendar"),
    _topic("change of control",
           asked=r"chang\w*.{0,20}(?:control|owner)|owner\w*.{0,10}chang|\bsold\b|\bbought\b|\bacquired\b|\bmerge|take.?over",
           rule=r"chang\w* (?:of|in)(?: the)? (?:\w+ ){0,3}(?:control|ownership)|controlling interest|"
                r"\bmerger\b|\bmerges? (?:with|into)|consolidation (?:with|of)|"
                r"(?:sale|transfer|acquisition) of (?:all|substantially|its business|the business|a (?:majority|controlling))|"
                r"(?:majority|(?:all or )?substantially all) of (?:its|the).{0,40}(?:stock|shares|assets|equity|business)|"
                r"(?:purchaser|buyer|acquirer) of (?:the|its|all|substantially).{0,40}(?:business|assets|stock|shares)",
           unlike=r"entire agreement|supersede|prior (?:understandings|negotiations|agreements)",
           stronger=r"terminat|consent|assign|notice|control"),
    _topic("assignment",
           asked=r"\bassign|hand\w*.{0,60}\bover\b|transfer.{0,40}(?:agreement|contract|rights)",
           rule=r"\b(?:assign|transfer)(?:s|ed|ment|able|ring)?\b.{0,250}(?:consent|permission|approval)|"
                r"(?:consent|not|without|neither).{0,150}\bassign",
           stronger=r"prior written consent|shall not|may not|neither party|void"),
    _topic("renewal notice",
           asked=r"(?:notice|tell|by when|how early|deadline|stop).{0,90}renew|renew.{0,90}(?:notice|deadline|by when)",
           rule=r"(?:renew|extend|extension|successive).{0,350}(?:notice|notif|advis|inform)|"
                r"(?:notice|notif|advis|inform).{0,350}(?:renew|extend (?:this|the)|extension of (?:this|the))",
           stronger=r"\bdays\b|\bmonths?\b|prior to|before|unless|intent"),
    _topic("renewal",
           asked=r"renew|roll\w* over|carry on|first term|initial term|term (?:ends|is over|runs out)",
           rule=r"\brenew|successive|automatically extend|extend\w* (?:for|the term)|indefinite|"
                r"continue.{0,40}(?:in (?:full )?(?:force|effect)|until)|remain in.{0,20}(?:force|effect)",
           stronger=r"\bterm\b|automatic|year|initial|unless|expir"),
    _topic("exclusivity",
           asked=r"exclusiv|only (?:for|one)|anyone (?:else|other)|someone else|other (?:pharma )?compan|"
                 r"same (?:product|territory)|territory|\barea\b",
           rule=r"(?<!non-)(?<!non )\bexclusiv(?:e|ity|ely)\b|\bsole (?:and|distributor|right|supplier)|"
                r"shall not.{0,60}(?:appoint|grant|licen[cs]e).{0,80}(?:any other|third part|another).{0,80}(?:territory|distribut|product)",
           unlike=r"not exclusive of|exclusive (?:benefit|jurisdiction|property|remed|owner)|exclusively (?:by|in) the (?:court|laws)|sole (?:and exclusive )?(?:remed|discretion)",
           stronger=r"territory|distribut|right|appoint|grant|within"),
    _topic("competing products",
           asked=r"compet|similar product|another supplier|other supplier|rival",
           rule=r"\bcompet(?:e|es|ing|itive|itors?)\b|shall not.{0,120}(?:sell|distribut|market|promot|manufactur|carry).{0,120}(?:other|similar)",
           stronger=r"shall not|refrain|during the term|directly or indirectly|agree"),
    _topic("exit without cause",
           asked=r"\bleav|\bexit|walk away|stop.{0,60}(?:midway|early)|end.{0,40}early|without.{0,20}reason|"
                 r"without.{0,20}cause|convenience|no.{0,20}reason|get out|nothing wrong",
           rule=rf"(?:may|right to|entitled to|option to|elect to)\b.{{0,120}}(?:terminat|cancel|\bend).{{0,200}}(?:{_FREE})|"
                rf"(?:{_FREE}|at any time).{{0,120}}(?:may|right to|entitled to|\bto)\b.{{0,60}}(?:terminat|cancel)|"
                r"(?:may|right to|entitled to|option to)\b.{0,60}(?:terminat|cancel).{0,160}(?:notice|at any time)|"
                r"terminated by either party.{0,60}notice",
           # An exit that needs a reason is not a free exit.
           unlike=rf"^(?!.*(?:{_FREE})).*(?:{_CAUSE})",
           stronger=r"\bdays\b|written notice|either party|may"),
    _topic("termination",
           asked=r"terminat|cancel",
           rule=r"(?:may|right to|entitled to|option to|elect to)\b.{0,120}(?:terminat|cancel)|terminated by either party",
           stronger=r"\bdays\b|written notice|either party|immediately|breach"),
)

_BREAK = re.compile(r"(?<=[.;])\s+(?=[A-Z(\d])")
_SHORT = re.compile(r"\b(?:Inc|Corp|Ltd|Co|No|Sec|Art|Mr|Ms|Dr|[A-Z]|\d+)\.$")
_PARAGRAPH = re.compile(r"\S(?:.*?\S)?(?=\s*\n\s*\n|\s*\Z)", re.S)


def find_topic(question):
    return next((t for t in TOPICS if t.asked.search(question)), None)


def _sentence_starts(text):
    starts = [0]
    for cut in _BREAK.finditer(text):
        if not _SHORT.search(text[starts[-1]:cut.start()]):
            starts.append(cut.end())
    return starts


def strength(topic, text):
    """0 when no single sentence states a rule on the topic. Higher when the wording is more typical."""
    flat = " ".join(text.split())
    starts = _sentence_starts(flat)
    sentences = [flat[a:b] for a, b in zip(starts, starts[1:] + [None])]
    if not any(topic.rule.search(s) and not topic.unlike.search(s) for s in sentences):
        return 0
    return 1 + len({m.lower() for m in topic.stronger.findall(flat)})


def count_words(text):
    """Count as the client does."""
    return len(re.findall(r"[a-z0-9]+", text.lower()))


def clauses(text):
    """Yield exact slices of a passage: a paragraph with its heading, or whole sentences of a long one."""
    paragraphs = []
    for start, end in (p.span() for p in _PARAGRAPH.finditer(text)):
        # A page break can cut a sentence in two.
        if paragraphs and text[start].islower() and text[paragraphs[-1][1] - 1] not in ".;:!?":
            start = paragraphs.pop()[0]
        paragraphs.append((start, end))
    spans = []
    for start, end in paragraphs:
        cuts = [start + n for n in _sentence_starts(text[start:end])] + [end]
        first = 0
        for i in range(2, len(cuts)):
            if count_words(text[cuts[first]:cuts[i]]) > 110:
                spans.append((cuts[first], cuts[i - 1]))
                first = i - 1
        spans.append((cuts[first], end))
    heading = None
    for start, end in spans:
        if heading is not None and count_words(text[heading:end]) <= 120:
            start = heading
        heading = start if count_words(text[start:end]) < 8 else None
        # A sentence over the client's limit is never cut short.
        if 8 <= count_words(text[start:end]) <= 120:
            yield text[start:end].strip()
