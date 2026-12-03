"""Claude's count-based review rules, calibrated to the records the demo captures."""
_KEYS = ('surveys_changed', 'quotes_stale', 'handovers_partial', 'handovers_blank_note')


def _count(metrics, key):
    value = metrics[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(key + ' must be a nonnegative integer')
    return value


def _n(count, singular, plural):
    return str(count) + ' ' + (singular if count == 1 else plural)


def recommend(metrics):
    if not isinstance(metrics, dict):
        raise TypeError('metrics must be a dict')
    if any(k not in metrics for k in _KEYS):
        raise ValueError('missing weekly metrics')
    counts = {k: _count(metrics, k) for k in _KEYS}
    out = []
    n = counts['surveys_changed']
    if n:
        out.append(dict(source='surveys_changed', finding=_n(n,'measured scope revision','measured scope revisions')+' recorded.', proposal='Ask about additional floors on the first survey and capture their area before pricing.', measure='Compare measured scope revisions with the previous week.'))
    n = counts['quotes_stale']
    if n:
        out.append(dict(source='quotes_stale', finding=_n(n,'acceptance attempt','acceptance attempts')+' used a superseded quote.', proposal='Point the buyer to the latest revision when a quote is replaced.', measure='Compare recorded stale-quote holds next week.'))
    n = counts['handovers_partial']
    if n:
        out.append(dict(source='handovers_partial', finding=_n(n,'published update contained','published updates contained')+' unfinished areas.', proposal='Prompt the supervisor for the next visit or action when an area is still open.', measure='Track partial updates week to week, alongside the work outstanding.'))
    n = counts['handovers_blank_note']
    if n:
        out.append(dict(source='handovers_blank_note', finding=_n(n,'published update had','published updates had')+' no client note.', proposal='Prompt for a short client note explaining what is ready for use.', measure='Compare updates published without a note next week.'))
    return out
