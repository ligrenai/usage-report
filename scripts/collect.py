#!/usr/bin/env python3
"""Collect provider token usage and publish API plus subscription billing views -> out/usage.json

  daily  : per local day, per account, per model, short/long context split, API-equivalent USD and credits
  cycles : eligible weekly windows, quota-funded tokens + USD/estimated credits per 1 %
  weekly_windows : last N observed windows per account, including sparse and over-limit usage

Time range: --since/--until, else daily = --last-days (default 14) and quota cycles = all data unless --cycle-days is supplied, ending today. Accounts: none given = the
provider's single default home (codex: $CODEX_HOME or ~/.codex); --home label=path ... for several.
"""
import argparse, bisect, collections, datetime, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from providers import PROVIDERS
from quota import cluster_resets, credit_usage, split_events

def parse_ts(ts): return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00'))

def load_prices(path):
    with open(path, encoding='utf-8') as source:
        p = json.load(source)
    ov = os.path.join(os.path.dirname(os.path.abspath(path)), 'prices.overrides.json')
    if os.path.exists(ov):
        with open(ov, encoding='utf-8') as source:
            o = json.load(source)
        used = []
        for m, cols in o.get('models', {}).items():
            for cls, vals in cols.items():
                if not isinstance(vals, dict): continue
                slot = p['models'].setdefault(m, {})
                if slot.get(cls, {}).get('input') is None:   # fetched page wins; overrides only fill what the page does not publish
                    slot[cls] = dict(vals); used.append(f'{m}/{cls}')
        p['long_context_threshold'] = p.get('long_context_threshold') or o.get('long_context_threshold', 272000)
        rule = o.get('long_context_rule') or {}
        for m, cols in p['models'].items():
            # Model pages state "more than 272K input tokens are priced at 2x input and cache rates and 1.5x
            # output". Applied only when neither the page nor an explicit override gives a long column.
            if cols.get('long') or not cols.get('short') or not any(m.startswith(x) for x in rule.get('applies_to_prefixes', [])):
                continue
            cols['long'] = {k: round(v * rule.get('multipliers', {}).get(k, 1.0), 6) for k, v in cols['short'].items()}
            used.append(f'{m}/long (rule)')
        # aliases: a model the page does not publish yet, priced at a named model's rates (explicit prices win).
        p['_aliases'] = {m: t for m, t in (o.get('aliases') or {}).items() if not m.startswith('_') and isinstance(t, str)}
        for m, target in p['_aliases'].items():
            if m not in p['models'] and target in p['models']:
                p['models'][m] = json.loads(json.dumps(p['models'][target])); used.append(f'{m} = {target} (alias)')
        p['_overrides'] = os.path.basename(ov); p['_overrides_used'] = used
    return p


def load_quota_weights(path):
    """Quota multiplier table (prices.quota.json). Missing file = every model 1x."""
    if not path or not os.path.exists(path):
        return {'default_multiplier': 1, 'models': {}, 'prefix_rules': [], '_source': None, '_path': None}
    with open(path, encoding='utf-8') as source:
        table = json.load(source)
    table.setdefault('default_multiplier', 1); table.setdefault('models', {}); table.setdefault('prefix_rules', [])
    for name, entry in list(table['models'].items()) + [(r.get('prefix'), r) for r in table['prefix_rules']]:
        value = entry.get('quota_multiplier') if isinstance(entry, dict) else None
        if not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f'quota_multiplier must be a positive number: {name}')
    if not isinstance(table['default_multiplier'], (int, float)) or table['default_multiplier'] <= 0:
        raise ValueError('default_multiplier must be a positive number')
    table['_path'] = os.path.basename(path)
    return table


def quota_entry(table, model, ts=None):
    """(multiplier, entry or None) for one request; exact model beats the longest matching prefix rule."""
    def active(entry):
        if ts is None: return True
        start, end = entry.get('effective_from'), entry.get('effective_until')
        return (not start or ts >= start) and (not end or ts < end)
    entry = table['models'].get(model)
    if entry and active(entry):
        return float(entry['quota_multiplier']), entry
    rules = sorted((r for r in table['prefix_rules'] if r.get('prefix') and model.startswith(r['prefix']) and active(r)),
                   key=lambda r: -len(r['prefix']))
    if rules:
        return float(rules[0]['quota_multiplier']), rules[0]
    return float(table['default_multiplier']), None


def quota_multiplier(table, model, ts=None):
    return quota_entry(table, model, ts)[0]


def load_subscription_prices(path):
    with open(path, encoding='utf-8') as source:
        return json.load(source)

def current_by_account(homes, recs, series, cycles):
    """Latest local weekly sample and token record, independent of report dates."""
    current = {}
    for account in homes:
        samples = sorted(series.get(account, []), key=lambda item: item[0])
        records = [row[0] for row in recs if row[1] == account]
        latest = samples[-1] if samples else None
        current[account] = {
            'weekly_used_percent': latest[1] if latest else None,
            'weekly_resets_at_utc': (datetime.datetime.fromtimestamp(latest[2], datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ') if latest else None),
            'last_record_utc': max(records) if records else None,
            'latest_quota_sample_utc': latest[0] if latest else None,
            'cycles_in_period': sum(c['account'] == account for c in cycles),
        }
    return current

def capacity_from_account_dates(windows, account_from, tz_offset_hours):
    """Keep windows whose first observation is on/after the account's local start date."""
    offset = datetime.timedelta(hours=tz_offset_hours)
    return {account: [window for window in account_windows
                      if account not in account_from or
                      (parse_ts(window['first_sample_time']) + offset).date().isoformat() >= account_from[account]]
            for account, account_windows in windows.items()}

ARCHIVE_CANDIDATES = ('~/.codex-archive',)


def archive_roots(candidates=None):
    """Archive roots for --auto-archive: $USAGE_REPORT_ARCHIVE_ROOT (os.pathsep list) or ~/.codex-archive, when present."""
    env = os.environ.get('USAGE_REPORT_ARCHIVE_ROOT')
    names = candidates if candidates is not None else ([e for e in env.split(os.pathsep) if e] if env else ARCHIVE_CANDIDATES)
    return [os.path.expanduser(n) for n in names if os.path.isdir(os.path.expanduser(n))]


def parse_extra_sessions(specs, homes, auto_archive=False, archive_candidates=None):
    """--extra-sessions LABEL=DIR (repeatable) and $USAGE_REPORT_EXTRA_SESSIONS (LABEL=DIR entries separated by os.pathsep).

    DIR has the sessions layout YYYY/MM/DD/rollout-*.jsonl[.zst], for example an archive of older rollouts.
    A label may also be '*' with DIR containing one child per account label (DIR/<label>/sessions or DIR/<label>).
    auto_archive adds '*=<root>' for every detected archive root (see archive_roots). A directory listed more
    than once (explicitly and auto-detected) is scanned once, and the provider reads a rollout found both live
    and archived once (live copy wins), so archives never double count.
    """
    entries = list(specs or [])
    env = os.environ.get('USAGE_REPORT_EXTRA_SESSIONS')
    if env: entries += [e for e in env.split(os.pathsep) if e]
    if auto_archive:
        entries += ['*=' + root for root in archive_roots(archive_candidates)]
    extra = collections.defaultdict(list)
    for entry in entries:
        if '=' not in entry: raise ValueError(f'extra sessions entry needs LABEL=DIR: {entry}')
        label, path = entry.split('=', 1); path = os.path.expanduser(path)
        targets = list(homes) if label == '*' else [label]
        for acc in targets:
            if acc not in homes: raise ValueError(f'extra sessions label is not a selected account: {acc}')
            d = path
            if label == '*':
                d = os.path.join(path, acc, 'sessions') if os.path.isdir(os.path.join(path, acc, 'sessions')) else os.path.join(path, acc)
            if os.path.isdir(d) and os.path.realpath(d) not in {os.path.realpath(x) for x in extra[acc]}:
                extra[acc].append(d)
    return dict(extra)

def collect(args):
    prov = PROVIDERS[args.provider]
    prices = load_prices(args.prices)
    subscription = load_subscription_prices(args.subscription_prices)
    TH = prices['long_context_threshold']
    tz = datetime.timedelta(hours=args.tz)
    today = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + tz).date()
    since = args.since or (today - datetime.timedelta(days=args.last_days)).isoformat()
    until = args.until or today.isoformat()
    cycle_since = args.since or ((today - datetime.timedelta(days=args.cycle_days)).isoformat() if args.cycle_days is not None else None)
    cycle_until = args.until
    if args.home: homes = prov.parse_homes(args.home)
    elif args.accounts_root: homes = prov.expand_root(args.accounts_root, args.accounts)
    else: homes = prov.default_homes(args)
    extra_sessions = parse_extra_sessions(getattr(args, 'extra_sessions', None), homes,
                                          auto_archive=getattr(args, 'auto_archive', False))
    quota_path = getattr(args, 'quota_weights', None)
    if quota_path is None:
        quota_path = os.path.join(os.path.dirname(os.path.abspath(args.prices)), 'prices.quota.json')
    quota_table = load_quota_weights(quota_path)
    quota_details = collections.defaultdict(list)
    limit_counts = collections.defaultdict(collections.Counter); reached_counts = collections.defaultdict(collections.Counter)
    credit_flags = collections.defaultdict(collections.Counter); balance_stream = collections.defaultdict(list)
    def receive_quota(account, ts, limits):
        limit_counts[account][str(limits.get('limit_id') or 'none')] += 1
        reached_counts[account][str(limits.get('rate_limit_reached_type') or limits.get('rateLimitReachedType') or 'none')] += 1
        credits_all = limits.get('credits') or {}
        for flag in ('has_credits', 'unlimited'):
            if credits_all.get(flag) is not None: credit_flags[account][f'{flag}={bool(credits_all[flag])}'] += 1
        if limits.get('limit_id') not in (None, '', 'codex'):
            return
        try:
            account_balance = float(credits_all['balance']) if credits_all.get('balance') is not None else None
            weekly = next((limits.get(slot) for slot in ('primary', 'secondary')
                           if ((limits.get(slot) or {}).get('window_minutes') or 0) >= 10000), None) or {}
            used_now = float(weekly['used_percent']) if weekly.get('used_percent') is not None else None
            if account_balance is not None and math.isfinite(account_balance) and account_balance >= 0:
                balance_stream[account].append((ts, account_balance, used_now))
        except (TypeError, ValueError):
            pass
        for slot in ('primary', 'secondary'):
            value = limits.get(slot) or {}
            if (value.get('window_minutes') or 0) < 10000 or not value.get('resets_at'):
                continue
            credits = value.get('credits') or limits.get('credits') or {}
            balance = credits.get('balance')
            try:
                balance = float(balance) if balance is not None else None
                if balance is not None and (not math.isfinite(balance) or balance < 0):
                    balance = None
            except (TypeError, ValueError):
                balance = None
            reached = (value.get('rate_limit_reached_type') or value.get('rateLimitReachedType') or
                       limits.get('rate_limit_reached_type') or limits.get('rateLimitReachedType'))
            quota_details[account].append((ts, int(value['resets_at']),
                                           reached == 'rate_limit_reached', balance))
    session_stats = []
    import inspect
    scan_options = ({'session_stats': session_stats} if 'session_stats' in inspect.signature(prov.scan).parameters else {})
    recs, series = prov.scan(homes, quota_callback=receive_quota, extra_sessions=extra_sessions, **scan_options)
    # One window per reset: resets_at jitters by seconds to minutes between samples of the same window.
    canonical = {acc: cluster_resets([int(x[2]) for x in series.get(acc, [])] + [x[1] for x in quota_details[acc]])
                 for acc in homes}
    series = {acc: [(ts, used, canonical[acc][int(resets)], plan) for ts, used, resets, plan in s] for acc, s in series.items()}
    for acc in list(quota_details):
        quota_details[acc] = [(ts, canonical[acc][reset], reached, balance) for ts, reset, reached, balance in quota_details[acc]]
    plans = {acc: (collections.Counter(x[3] for x in s).most_common(1) or [('?', 0)])[0][0] for acc, s in series.items()}
    unpriced = collections.defaultdict(lambda: {'requests': 0, 'input': 0, 'output': 0})
    def price(model, cls):
        m = prices['models'].get(model) or prices['models'][prices['fallback_model']]
        return m.get(cls) or m['short']
    def note_unpriced(model, i, o):
        if model not in prices['models']:
            u = unpriced[model]; u['requests'] += 1; u['input'] += i; u['output'] += o
    def cost(model, cls, i, c, o):
        p = price(model, cls); return (i - c) / 1e6 * p.get('input', 0) + c / 1e6 * p.get('cached', 0) + o / 1e6 * p.get('output', 0)
    def subscription_model(model):
        alias = prices.get('_aliases', {}).get(model)
        return (subscription['models'].get(model) or subscription['models'].get(alias)
                or subscription['models'][subscription['fallback_model']])
    def credit_cost(model, i, c, o):
        p = subscription_model(model).get('standard', {})
        return (i - c) / 1e6 * p.get('input', 0) + c / 1e6 * p.get('cached', 0) + o / 1e6 * p.get('output', 0)
    def fast_multiplier(model):
        return float(subscription_model(model).get('fast_multiplier', 1.0))
    def api_reference_cost(model, i, c, o):
        """Price subscription usage at the current API Standard reference rates."""
        p = subscription.get('_api_reference_prices', {}).get(model) or subscription.get('_api_reference_prices', {}).get(prices.get('_aliases', {}).get(model))
        if not p:
            current = price(model, 'short')
            p = {field: current.get(field, 0) for field in ('input', 'cached', 'output')}
        return (i - c) / 1e6 * p.get('input', 0) + c / 1e6 * p.get('cached', 0) + o / 1e6 * p.get('output', 0)
    def empty_metrics():
        return {'input': 0, 'cached': 0, 'output': 0, 'requests': 0, 'usd': 0.0, 'usd_standard': 0.0,
                'credits_standard': 0.0, 'credits': 0.0, 'credits_fast': 0.0, 'api_usd_from_credits': 0.0,
                'billable_uncached': 0.0, 'billable_cached': 0.0, 'billable_output': 0.0,
                'usd_quota_weighted': 0.0, 'credits_quota_weighted': 0.0, 'quota_boosted_requests': 0,
                'fast_requests': 0, 'standard_requests': 0, 'unknown_requests': 0}
    for _ts, _acc, _model, _i, _c, _o, *_rest in recs:
        note_unpriced(_model, _i, _o)
    def add_metrics(target, model, cls, i, c, o, tier, ts=None):
        base_credits = credit_cost(model, i, c, o)
        multiplier = fast_multiplier(model) if tier == 'fast' else 1.0
        consumed_credits = base_credits * multiplier
        usd = cost(model, cls, i, c, o)
        # Quota weighting: a model granting N x the Codex quota draws usd / N of a 1x quota (raw usd unchanged).
        boost = quota_multiplier(quota_table, model, ts)
        target['input'] += i; target['cached'] += c; target['output'] += o; target['requests'] += 1
        target['usd'] += usd; target['usd_standard'] += cost(model, 'short', i, c, o)
        target['usd_quota_weighted'] += usd / boost; target['credits_quota_weighted'] += consumed_credits / boost
        target['quota_boosted_requests'] += 1 if boost != 1 else 0
        target['credits_standard'] += base_credits; target['credits'] += consumed_credits
        target['credits_fast'] += consumed_credits if tier == 'fast' else 0.0
        target['api_usd_from_credits'] += api_reference_cost(model, i, c, o) * multiplier
        target[f'{tier}_requests'] += 1
        # Billable tokens: long-context tokens weighted by long/short price per token type.
        ps, pl = price(model, 'short'), price(model, cls)
        w = lambda f: (pl.get(f, 0) / ps.get(f)) if ps.get(f) else 1.0
        target['billable_uncached'] += (i - c) * w('input'); target['billable_cached'] += c * w('cached'); target['billable_output'] += o * w('output')
    def add(bucket, model, cls, i, c, o, tier, ts=None):
        key = model if cls == 'short' else f'{model}[1m]'
        b = bucket.setdefault(key, {'model': model, 'context': cls, **empty_metrics()})
        add_metrics(b, model, cls, i, c, o, tier, ts)
        tiers = bucket.setdefault('_service_tiers', {})
        add_metrics(tiers.setdefault(tier, empty_metrics()), model, cls, i, c, o, tier, ts)
    acc_from = dict(s.split('=', 1) for s in (args.account_from or []))
    daily = collections.defaultdict(dict); hourly = collections.defaultdict(dict)
    tier_counts = collections.Counter()
    tier_source_counts = collections.Counter()
    for ts, acc, model, i, c, o, size, tier, tier_source in recs:
        d = (parse_ts(ts) + tz).strftime('%Y-%m-%d')
        if d < since or d > until or (acc in acc_from and d < acc_from[acc]): continue
        tier_counts[tier] += 1
        tier_source_counts[tier_source] += 1
        add(daily[d].setdefault(acc, {}), model, 'long' if size > TH else 'short', i, c, o, tier, ts)
        add(hourly[parse_ts(ts).strftime('%Y-%m-%dT%H:00Z')].setdefault(acc, {}), model, 'long' if size > TH else 'short', i, c, o, tier, ts)
    daily_pct = collections.defaultdict(lambda: collections.defaultdict(float)); hourly_pct = collections.defaultdict(lambda: collections.defaultdict(float))
    for acc, s in series.items():
        counts = collections.Counter(x[2] for x in s)
        runmax = {}   # per weekly window: running maximum of used_percent (session reports jitter by a few points)
        for ts, used, resets, plan in sorted(set(s)):
            d = (parse_ts(ts) + tz).strftime('%Y-%m-%d')
            if counts[resets] < args.min_samples: continue
            prev = runmax.get(resets)
            if prev is None: runmax[resets] = used; continue
            if used > prev:
                if since <= d <= until:
                    daily_pct[d][acc] += used - prev; hourly_pct[parse_ts(ts).strftime('%Y-%m-%dT%H:00Z')][acc] += used - prev
                runmax[resets] = used
    for d in daily:
        for acc in daily[d]: daily[d][acc]['_usage_pct'] = round(daily_pct[d].get(acc, 0.0), 1)
    for h in set(hourly) | set(hourly_pct):
        for acc in set(hourly[h]) | set(hourly_pct[h]): hourly[h].setdefault(acc, {})['_usage_pct'] = round(hourly_pct[h].get(acc, 0.0), 1)
    if getattr(args, 'windows', 5) < 1:
        raise ValueError('windows must be positive')
    cycles = []; weekly_windows = []
    records_by_account = collections.defaultdict(list)
    for record in recs:
        records_by_account[record[1]].append(record)
    for records in records_by_account.values():
        records.sort(key=lambda row: row[0])
    def totals(by):
        values = [v for k, v in by.items() if not k.startswith('_')]
        return {field: sum(v[field] for v in values) for field in empty_metrics()}
    def funded_metrics(records):
        by = {}
        for ts, acc, model, i, c, o, size, tier, tier_source in records:
            add(by, model, 'long' if size > TH else 'short', i, c, o, tier, ts)
        return dict(totals(by), by_model=by)
    for acc in homes:
        balance_stream[acc].sort(key=lambda item: item[0])
    account_credits = {acc: credit_usage(balance_stream[acc]) for acc in homes}
    for acc in homes:
        samples = series.get(acc, [])
        groups = collections.defaultdict(list)
        for sample in sorted(set(samples)): groups[sample[2]].append(sample)
        account_windows = []
        records = records_by_account[acc]; record_times = [row[0] for row in records]
        details = collections.defaultdict(list)
        for ts, reset, reached, balance in quota_details[acc]:
            details[reset].append((ts, reached, balance))
        observations = {reset: sorted({x[0] for x in groups[reset]} | {x[0] for x in details[reset]})
                        for reset in set(groups) | set(details)}
        ordered = sorted(observations, key=lambda reset: (observations[reset][0], reset))
        for gi, reset in enumerate(ordered):
            group = groups[reset]
            nxt = observations[ordered[gi + 1]][0] if gi + 1 < len(ordered) else None
            seg = [x for x in group if nxt is None or x[0] < nxt] or group
            t0, t1 = observations[reset][0], observations[reset][-1]
            d0 = parse_ts(t0) + tz; d1 = parse_ts(t1) + tz
            detail = [x for x in details[reset] if t0 <= x[0] <= t1 and (nxt is None or x[0] < nxt)]
            cutoffs = ([x[0] for x in group if x[1] >= 100] +
                       [ts for ts, reached, _ in details[reset] if reached])
            cutoff = min(cutoffs) if cutoffs else None
            if acc in acc_from and d0.strftime('%Y-%m-%d') < acc_from[acc]: continue
            high = bisect.bisect_left(record_times, nxt) if nxt is not None else len(records)
            selected = records[bisect.bisect_left(record_times, t0):high]
            quota = funded_metrics([r for r in selected if cutoff is None or r[0] <= cutoff])
            over = funded_metrics([r for r in selected if cutoff is not None and r[0] > cutoff])
            peak = max((x[1] for x in seg), default=None)
            peak_ts = next((x[0] for x in seg if x[1] == peak), None)
            consumed = max(0, min(peak, 100) - min(seg[0][1], 100)) if seg else None
            reasons = [] if seg else ['no percentage samples']
            if len(group) < args.min_samples: reasons.append('below min_samples')
            if len(seg) < 5: reasons.append('fewer than 5 segment samples')
            if quota['input'] < args.min_tokens: reasons.append('below min_tokens')
            balances = sorted({(ts, balance) for ts, _, balance in detail
                               if cutoff is not None and ts >= cutoff and balance is not None})
            purchased = None; purchased_reason = None
            if cutoff is None: purchased_reason = 'no observed exhaustion cutoff'
            elif len({ts for ts, _ in balances}) < 2: purchased_reason = 'fewer than two over-limit balance observations'
            elif len(balances) != len({ts for ts, _ in balances}):
                purchased_reason = 'conflicting credit balances at the same timestamp'
            elif balances[-1][1] > balances[0][1]: purchased_reason = 'balance increased; purchases obscure spending'
            else: purchased = balances[0][1] - balances[-1][1]
            plan = (collections.Counter(x[3] for x in seg).most_common(1) or [('?', 0)])[0][0]
            in_window = [b for ts, b, _u in balance_stream[acc] if ts >= t0 and (nxt is None or ts < nxt)]
            window_spend = {'first_balance': in_window[0] if in_window else None,
                            'lowest_balance': min(in_window) if in_window else None,
                            **split_events(account_credits[acc]['events'], t0, nxt),
                            'possible_topups': [t for t in account_credits[acc]['possible_topups']
                                                if t['at_utc'] >= t0 and (nxt is None or t['at_utc'] < nxt)]}
            window = {'account': acc, 'plan': plan, 'resets_at': reset, 'credits_balance': window_spend,
                      'resets_at_utc': datetime.datetime.fromtimestamp(reset, datetime.timezone.utc).isoformat(),
                      'resets_at_local': (datetime.datetime.fromtimestamp(reset, datetime.timezone.utc) + tz).strftime('%Y-%m-%d %H:%M'),
                      'first_sample_time': t0, 'last_sample_time': t1,
                      'start_pct': seg[0][1] if seg else None, 'peak_pct': peak, 'end_pct': seg[-1][1] if seg else None,
                      'consumed_pct': round(consumed, 4) if consumed is not None else None,
                      'complete': peak is not None and peak >= args.complete_pct,
                      'partial': bool(reasons), 'partial_reasons': reasons,
                      'quota_funded': quota, 'over_limit': over, 'exhaustion_at_utc': cutoff,
                      'purchased_credits_used': purchased, 'purchased_credits_reason': purchased_reason,
                      'first_over_limit_balance': balances[0][1] if balances else None,
                      'last_over_limit_balance': balances[-1][1] if balances else None,
                      'per_1_percent': {field: quota[field] / consumed if consumed else None
                                        for field in ('input', 'cached', 'output', 'usd', 'usd_quota_weighted', 'credits')}}
            account_windows.append(window)
            if reasons or (cycle_since and d1.strftime('%Y-%m-%d') < cycle_since) or (cycle_until and d0.strftime('%Y-%m-%d') > cycle_until): continue
            cycle = {'account': acc, 'plan': plan, 'start': d0.strftime('%Y-%m-%d %H:%M'),
                     'end': d1.strftime('%Y-%m-%d %H:%M'), 'start_utc': t0, 'end_utc': t1,
                     'peak_at_utc': peak_ts, 'peak_at': (parse_ts(peak_ts) + tz).strftime('%Y-%m-%d %H:%M'),
                     'hours': round((d1 - d0).total_seconds() / 3600, 1),
                     'start_pct': seg[0][1], 'peak_pct': peak, 'end_pct': seg[-1][1],
                     'consumed_pct': round(consumed, 1), 'complete': peak >= args.complete_pct,
                     'by_model': quota['by_model'], 'resets_at_utc': datetime.datetime.fromtimestamp(reset, datetime.timezone.utc).strftime('%Y-%m-%d %H:%M')}
            for field in ('input', 'output', 'usd', 'usd_standard', 'usd_quota_weighted', 'credits', 'credits_standard', 'credits_fast', 'api_usd_from_credits'):
                cycle[field] = round(quota[field], 2)
            for field in ('usd', 'usd_standard', 'usd_quota_weighted', 'credits', 'api_usd_from_credits'):
                cycle[field + '_per_pct'] = round(quota[field] / consumed, 2) if consumed else None
            cycles.append(cycle)
        account_windows.sort(key=lambda window: window['resets_at'])
        weekly_windows.extend(account_windows[-getattr(args, 'windows', 5):])
    baseline = getattr(args, 'baseline_account', None) or next(iter(homes), None)
    if baseline is not None and baseline not in homes:
        raise ValueError('baseline account is not a selected account')
    ranked = {acc: sorted([w for w in weekly_windows if w['account'] == acc],
                          key=lambda w: w['resets_at'], reverse=True) for acc in homes}
    account_comparison = []
    for rank in range(getattr(args, 'windows', 5)):
        reference = ranked.get(baseline, [])
        ref = reference[rank]['per_1_percent'] if rank < len(reference) else {}
        for acc, windows in ranked.items():
            if rank >= len(windows): continue
            w = windows[rank]; per = w['per_1_percent']
            account_comparison.append({'account': acc, 'plan': w['plan'], 'recency_rank': rank + 1,
                                       'resets_at': w['resets_at'], 'baseline_account': baseline,
                                       'per_1_percent': per,
                                       'ratios_to_baseline': {f: per[f] / ref[f] if per[f] is not None and ref.get(f) else None
                                                              for f in ('input', 'output', 'usd')},
                                       'ratio_reason': None if all(ref.get(f) and per[f] is not None for f in ('input', 'output', 'usd'))
                                       else 'missing or zero baseline, or no observed quota increase'})
    cycles.sort(key=lambda c: (c['account'], c['start']))
    # summary: what one full weekly window (100 %) is worth, per model family, from complete cycles dominated (>= 75 % of input tokens) by one base model
    fam = collections.defaultdict(list)
    for c in cycles:
        if not c['complete'] or c['consumed_pct'] < 50: continue
        share = collections.Counter()
        for k, v in c['by_model'].items():
            if not k.startswith('_'): share[v['model']] += v['input']
        if not share: continue
        model, top = share.most_common(1)[0]
        if top / max(c['input'], 1) >= 0.75: fam[model].append(c)
    def window_stats(cs):
        n = len(cs); scale = [100.0 / c['consumed_pct'] for c in cs]   # normalise each window to a full 100 %
        return {'windows': n, 'accounts': sorted({c['account'] for c in cs}), 'cycle_ids': [f"{c['account']} {c['start']}" for c in cs],
                'avg_hours_per_window': round(sum(c['hours'] * k for c, k in zip(cs, scale)) / n, 1),
                'avg_input_per_window': round(sum(c['input'] * k for c, k in zip(cs, scale)) / n),
                'avg_output_per_window': round(sum(c['output'] * k for c, k in zip(cs, scale)) / n),
                'avg_usd_per_window': round(sum(c['usd'] * k for c, k in zip(cs, scale)) / n, 2),
                'avg_usd_standard_per_window': round(sum(c['usd_standard'] * k for c, k in zip(cs, scale)) / n, 2),
                'avg_credits_per_window': round(sum(c['credits'] * k for c, k in zip(cs, scale)) / n, 2),
                'avg_credits_standard_per_window': round(sum(c['credits_standard'] * k for c, k in zip(cs, scale)) / n, 2),
                'avg_credits_fast_per_window': round(sum(c['credits_fast'] * k for c, k in zip(cs, scale)) / n, 2),
                'avg_api_usd_from_credits_per_window': round(sum(c['api_usd_from_credits'] * k for c, k in zip(cs, scale)) / n, 2),
                'usd_standard_per_pct': round(sum(c['usd_standard_per_pct'] for c in cs) / n, 2),
                'plans': sorted({c['plan'] for c in cs}),
                'usd_per_pct': round(sum(c['usd_per_pct'] for c in cs) / n, 2),
                'input_per_pct': round(sum(c['input'] / c['consumed_pct'] for c in cs) / n),
                'long_share_of_input': round(sum(v['input'] for c in cs for k, v in c['by_model'].items() if not k.startswith('_') and v['context'] == 'long') / max(sum(c['input'] for c in cs), 1), 3)}
    eras = {}
    if args.era_split:
        for model, cs in fam.items():
            for era, sel in (('before', [c for c in cs if c['start'][:10] < args.era_split]), ('after', [c for c in cs if c['start'][:10] >= args.era_split])):
                if sel: eras[f'{era} {args.era_split} · {model}'] = dict(window_stats(sel), era=era, model=model, split=args.era_split)
    summary = {}
    for model, cs in fam.items():
        summary[model] = window_stats(cs)
    from runs import capacity
    current = current_by_account(homes, recs, series, cycles)
    plan_capacity = capacity_from_account_dates(capacity(homes, prices, extra_sessions), acc_from, args.tz) if args.provider == 'codex' else {}
    plan_capacity = {acc: [w for w in windows
        if (not cycle_since or (parse_ts(w['last_sample_time']) + tz).date().isoformat() >= cycle_since)
        and (not cycle_until or (parse_ts(w['first_sample_time']) + tz).date().isoformat() <= cycle_until)]
        for acc, windows in plan_capacity.items()}
    credits_summary = {}
    for acc in homes:
        spend = account_credits[acc]
        credits_summary[acc] = {**{k: spend[k] for k in ('first_balance', 'lowest_balance', 'spent', 'spent_at_or_over_100', 'spent_below_100', 'possible_topups')},
                                'balance_samples': len(balance_stream[acc]), 'limit_id_counts': dict(limit_counts[acc]),
                                'rate_limit_reached_type_counts': dict(reached_counts[acc]), 'credit_flags': dict(credit_flags[acc])}
    if unpriced:
        print('WARNING unpriced models (priced at fallback ' + prices['fallback_model'] + '): ' +
              ', '.join(f"{m} requests={u['requests']} input={u['input']} output={u['output']}" for m, u in sorted(unpriced.items())), file=sys.stderr)
    # Top sessions (rollouts) by raw API value within the daily range; every record already de-duplicated by the provider.
    sessions = []
    for stat in session_stats:
        acc = stat['account']; by = {}; first = last = None
        for ts, _acc, model, i, c, o, size, tier, *_ in stat['records']:
            d = (parse_ts(ts) + tz).strftime('%Y-%m-%d')
            if d < since or d > until or (acc in acc_from and d < acc_from[acc]): continue
            add(by, model, 'long' if size > TH else 'short', i, c, o, tier, ts)
            first = ts if first is None or ts < first else first; last = ts if last is None or ts > last else last
        if first is None: continue
        total = totals(by)
        models = {k: {'usd': round(v['usd'], 4), 'usd_quota_weighted': round(v['usd_quota_weighted'], 4), 'requests': v['requests'],
                      'input': v['input'], 'cached': v['cached'], 'output': v['output']}
                  for k, v in by.items() if not k.startswith('_')}
        sessions.append({'account': acc, 'session_id': stat.get('session_id'), 'rollout': stat.get('rollout'),
                         'archived': bool(stat.get('archived')), 'forked': bool(stat.get('forked_from_id')),
                         'start_utc': first, 'end_utc': last,
                         'hours': round((parse_ts(last) - parse_ts(first)).total_seconds() / 3600, 2),
                         **{f: (round(total[f], 4) if isinstance(total[f], float) else total[f])
                            for f in ('input', 'cached', 'output', 'requests', 'usd', 'usd_quota_weighted', 'credits', 'credits_fast', 'fast_requests', 'quota_boosted_requests')},
                         'models': models})
    session_count = len(sessions)
    sessions.sort(key=lambda s: -s['usd'])
    sessions = sessions[:max(0, getattr(args, 'top_sessions', 200))]
    quota_meta = {'source': quota_table.get('_source'), 'file': quota_table.get('_path'),
                  'default_multiplier': quota_table['default_multiplier'],
                  'models': {m: {k: v for k, v in e.items() if not k.startswith('_')} for m, e in quota_table['models'].items()},
                  'prefix_rules': [{k: v for k, v in r.items() if not k.startswith('_')} for r in quota_table['prefix_rules']],
                  'observed': {m: quota_multiplier(quota_table, m) for m in sorted({r[2] for r in recs})}}
    out = {'weekly_windows': weekly_windows, 'credits': credits_summary, 'account_comparison': account_comparison, 'meta': {'provider': args.provider, 'generated': (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + tz).strftime('%Y-%m-%d %H:%M'),
                    'generated_utc': datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).strftime('%Y-%m-%dT%H:%MZ'), 'tz_offset_hours': args.tz,
                    'accounts': sorted(homes), 'homes': ({k: '<redacted>' for k in homes} if args.redact_homes else homes), 'plans': plans, 'since': since, 'until': until, 'cycle_since': cycle_since, 'windows': getattr(args, 'windows', 5), 'baseline_account': baseline, 'account_from': acc_from,
                    'long_context_threshold': TH, 'prices': prices['models'], 'prices_source': prices.get('_source'), 'prices_fetched_at': prices.get('_fetched_at'),
                    'prices_overrides': prices.get('_overrides'), 'prices_overrides_used': prices.get('_overrides_used'), 'complete_pct': args.complete_pct,
                    'unpriced_models': {m: dict(u, priced_as=prices['fallback_model']) for m, u in sorted(unpriced.items())},
                    'reset_tolerance_seconds': 900, 'extra_session_roots': {a: len(v) for a, v in extra_sessions.items()},
                    'auto_archive': bool(getattr(args, 'auto_archive', False)),
                    'quota_weights': quota_meta, 'sessions_total': session_count, 'sessions_listed': len(sessions),
                    'price_aliases': prices.get('_aliases', {}),
                    'subscription_prices': subscription['models'], 'subscription_prices_source': subscription.get('_source'), 'subscription_prices_fetched_at': subscription.get('_fetched_at'),
                    'credits_per_api_usd': subscription['_credits_per_api_usd'], 'api_equivalent_basis': subscription.get('_api_equivalent_basis', 'current_api_price'),
                    'api_reference_prices': subscription.get('_api_reference_prices', {}), 'api_reference_note': subscription.get('_api_reference_note'),
                    'service_tier_counts': dict(tier_counts), 'service_tier_source_counts': dict(tier_source_counts),
                    'notes': ['tokens come only from files on this machine; usage elsewhere is invisible',
                              'input includes cached; uncached = input - cached; output includes reasoning',
                              'cache writes are not counted (no counter in the source files)',
                              'cycle = one weekly used_percent window: resets_at values within 900 s are one window (the CLI jitters them), an early reset starts a new window; weekly = the primary or secondary slot with window_minutes 10080 (pro/promax: primary; plus: secondary); complete = peak >= complete_pct',
                              'credits: balance from rate_limits.credits; spent = decrease of the running minimum of the balance (concurrent sessions report stale values), split at weekly used >= 100 %; a new maximum is listed as a possible top-up',
                              'unpriced_models: models absent from the price table, priced at the fallback model and listed here; refresh prices with scripts/fetch_prices.py',
                              'long context = request input > threshold, priced at the long column and keyed as <model>[1m]',
                              'daily _usage_pct = weekly quota percentage consumed that day per account (sum of used_percent increases)',
                              'daily is bucketed at tz_offset_hours (default 0 = UTC); hourly is UTC (keys YYYY-MM-DDTHH:00Z) so a viewer can re-bucket into local days',
                              'cycle start/end/peak_at are at tz_offset_hours; *_utc fields are UTC ISO',
                              'usd_standard = the same tokens priced at the standard (short-context) column, ignoring the long-context surcharge',
                              'credits_standard = published subscription credits at standard speed; credits = estimated subscription credits after the observed Fast multiplier',
                              'credits_fast = the estimated credits attributable to Fast/priority records; _service_tiers splits standard, fast, and unknown records',
                              'api_usd_from_credits = subscription credits mapped to the current API Standard reference prices, with the observed subscription Fast multiplier; this is approximate, not an official subscription billing rule or subscription money paid',
                              'service_tier is read directly when present, otherwise inferred from thread_settings_applied; unknown tiers are priced at standard speed',
                              'billable_* = tokens weighted by long price / short price per token type for [1m] buckets (weight 1 for short buckets); use these for token charts that should follow the pricing rule',
                              'plan = ChatGPT plan_type reported by the CLI for that account/cycle (plus, pro, prolite, promax); quota sizes differ per plan',
                              'usd_quota_weighted = usd / quota_multiplier (meta.quota_weights, prices.quota.json): a model that grants N x the Codex subscription quota (gpt-6.3-astra: 3x) draws 1/N of a standard 1x quota per raw API dollar; usd stays the raw API-equivalent value; credits_quota_weighted applies the same factor to credits; quota_boosted_requests counts requests with a multiplier other than 1',
                              'sessions = top rollouts by raw API value inside since..until (records after provider de-duplication; live and archived copies of one rollout are read once)']},
           'summary': {'per_model_full_window': summary, 'per_era_full_window': eras, 'method': 'complete cycles (peak >= complete_pct, consumed >= 50 pts) whose top base model holds >= 75 % of input tokens; each window scaled to 100 %'},
           'daily': {d: daily[d] for d in sorted(daily)}, 'hourly': {h: hourly[h] for h in sorted(hourly)}, 'cycles': cycles,
           'current': current, 'capacity': plan_capacity, 'sessions': sessions}
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, 'usage.json'), 'w', encoding='utf-8') as target:
        json.dump(out, target, indent=1, ensure_ascii=False)
    return out

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--provider', default='codex', choices=sorted(PROVIDERS))
    ap.add_argument('--home', nargs='*', metavar='[LABEL=]PATH', help='provider home dirs (codex: CODEX_HOME). One = single account; several = multi-account. Default: provider default')
    ap.add_argument('--accounts-root', help='directory whose children are provider homes (multi-account layout)')
    ap.add_argument('--accounts', nargs='*', help='with --accounts-root: child names to include')
    ap.add_argument('--since'); ap.add_argument('--until'); ap.add_argument('--last-days', type=int, default=14, help='daily range when --since is absent (default 14)')
    ap.add_argument('--windows', type=int, default=5, help='last N observed weekly windows per account')
    ap.add_argument('--baseline-account', help='comparison baseline; default first selected account')
    ap.add_argument('--cycle-days', type=int, default=None, help='quota-cycle lookback when --since is absent (default all collected data)')
    ap.add_argument('--account-from', nargs='*', metavar='LABEL=YYYY-MM-DD', help='ignore an account before a date')
    ap.add_argument('--tz', type=int, default=0, help='day-bucket offset in hours for daily/cycle text fields (default 0 = UTC; hourly is always UTC)')
    ap.add_argument('--prices', default=os.path.join(here, '..', 'prices.json'))
    ap.add_argument('--subscription-prices', default=os.path.join(here, '..', 'prices.subscription.json'), help='published ChatGPT/Codex credit rates and Fast multipliers')
    ap.add_argument('--out', default=os.path.join(here, '..', 'out'))
    ap.add_argument('--complete-pct', type=float, default=95.0)
    ap.add_argument('--redact-homes', action='store_true', help='do not write the home directory paths into usage.json (for a report you will publish)')
    ap.add_argument('--era-split', default=None, metavar='YYYY-MM-DD', help='also summarise complete windows before/after this date (by window start)')
    ap.add_argument('--extra-sessions', nargs='*', metavar='LABEL=DIR', help='extra session roots per account (YYYY/MM/DD/rollout-*.jsonl or .jsonl.zst, e.g. an archive); LABEL * = DIR/<account>[/sessions]; also $USAGE_REPORT_EXTRA_SESSIONS')
    ap.add_argument('--auto-archive', action='store_true', help='also scan detected archive roots as *=DIR: $USAGE_REPORT_ARCHIVE_ROOT or ~/.codex-archive (read once even if also given with --extra-sessions)')
    ap.add_argument('--quota-weights', default=None, metavar='JSON', help='quota multiplier table (default: prices.quota.json next to --prices)')
    ap.add_argument('--top-sessions', type=int, default=200, help='number of top sessions (rollouts) by API value to keep (default 200)')
    ap.add_argument('--min-samples', type=int, default=20); ap.add_argument('--min-tokens', type=int, default=20_000_000)
    args = ap.parse_args()
    if args.windows < 1: ap.error('--windows must be positive')
    out = collect(args)
    print(f"provider {args.provider}  accounts {out['meta']['accounts']}  range {out['meta']['since']}..{out['meta']['until']}  days {len(out['daily'])}  cycles {len(out['cycles'])}")
    for c in out['cycles']:
        print(f"{c['account']:<6} {c['start'][5:]} -> {c['end'][5:]}  {c['hours']:>6}h  {c['start_pct']:>3.0f}->{c['peak_pct']:>3.0f}%  in {c['input']/1e9:5.2f}B out {c['output']/1e6:6.2f}M  ${c['usd']:>7,.0f}  {c['credits']:>7,.0f} cr  {'FULL' if c['complete'] else 'part'}")
if __name__ == '__main__': main()
