"""Codex CLI provider: reads rollout-*.jsonl under <CODEX_HOME>/sessions/YYYY/MM/DD/ (read-only).

Per-request tokens: `token_usage_record` events (codex >= 0.15x). Older rollouts use
`token_count.info.total_token_usage` deltas, while treating the first snapshot as a
possibly inherited fork baseline. A file can contain both formats during an upgrade:
legacy events before the first usage record are retained, and overlapping legacy events
after that transition are ignored. Reliable records are de-duplicated by `response_id`
across rollout files because forked children can replay parent records with new timestamps.
Records also carry the observed service tier (`standard`, `fast`, or `unknown`) and its
source. Historical `priority` settings are normalized to `fast`; when the usage event
does not carry a tier, the surrounding `thread_settings_applied` timeline is used.
Legacy-only forked rollouts with a resolvable parent have their matching legacy prefix
removed, preserving usage appended after the fork; unresolved sibling replays use an
exact same-tier fallback.
Quota: `token_count.rate_limits.primary|secondary` samples whose window is the weekly one (>= 10000 min;
pro/promax report it in primary, plus in secondary) and whose `limit_id` is absent or `codex`.
Some forked/subagent rollouts stamp every event with the file-creation time; those events
are re-timed to `task_started.started_at` only when the outer timestamp is stale: the file
stamps every event with one identical outer timestamp, or an event is stamped more than an
hour *before* its own turn started. A long turn whose events run hours after its start keeps
its real event timestamps (v2 fix: re-timing those moved hours of usage onto the turn start).
Extra session roots (for example an archive of old rollouts) can be scanned per account;
they may hold `rollout-*.jsonl` or zstd-compressed `rollout-*.jsonl.zst` (decompressed with
the `zstd` binary, `--long=27`). A rollout present in both places is read once (live copy wins).
"""
import datetime
import glob, json, os, subprocess
from collections import defaultdict

NAME = 'codex'

def parse_homes(specs):
    homes = {}
    for spec in specs or []:
        label, path = (spec.split('=', 1) if '=' in spec else (None, spec))
        path = os.path.expanduser(path)
        homes[label or os.path.basename(path.rstrip(os.sep)) or path] = path
    return homes

def default_homes(args=None):
    home = os.environ.get('CODEX_HOME') or os.path.expanduser('~/.codex')
    return {os.path.basename(home.rstrip(os.sep)) or 'codex': home}

def expand_root(root, names=None):
    """A directory whose children are CODEX_HOMEs (multi-account layout) -> {child: path}."""
    root = os.path.expanduser(root); homes = {}
    if os.path.isdir(os.path.join(root, 'sessions')): return {os.path.basename(root.rstrip(os.sep)): root}
    for d in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        if os.path.isdir(os.path.join(root, d, 'sessions')) and (not names or d in names): homes[d] = os.path.join(root, d)
    return homes

def _usage_tuple(value):
    value = value or {}
    return tuple(int(value.get(k) or 0) for k in ('input_tokens', 'cached_input_tokens', 'output_tokens'))


def _service_tier(value):
    """Normalize Codex's historical priority label to the current Fast name."""
    value = str(value or '').strip().lower()
    if value in ('fast', 'priority'):
        return 'fast'
    if value in ('standard', 'default'):
        return 'standard'
    return None


def _direct_service_tier(payload):
    """Read a tier if a future/current per-request event records one directly."""
    if not isinstance(payload, dict):
        return None
    for candidate in (
        payload.get('service_tier'),
        (payload.get('usage') or {}).get('service_tier'),
        (payload.get('metadata') or {}).get('service_tier'),
    ):
        tier = _service_tier(candidate)
        if tier:
            return tier
    return None


def _has_usage_fields(value):
    return isinstance(value, dict) and any(k in value for k in ('input_tokens', 'cached_input_tokens', 'output_tokens'))


def _fill_unknown_model(events, model):
    if not model or model == '?': return events
    return [event[:2] + (model,) + event[3:] if event[2] == '?' else event for event in events]


def _parse_timestamp(value):
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.datetime.fromtimestamp(float(value), datetime.timezone.utc)
        text = str(value).replace('Z', '+00:00')
        parsed = datetime.datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.timezone.utc)
        return parsed.astimezone(datetime.timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _format_timestamp(value):
    return value.isoformat(timespec='seconds').replace('+00:00', 'Z')


def _effective_timestamp(timestamp, turn_start, allow_retime=True, stale_file=False):
    """Repair rollout timestamps copied from the file-creation time.

    Some forked/subagent rollouts give every JSONL event the same outer
    timestamp (``stale_file``). When that timestamp is materially away from the
    turn's own ``started_at``, use the turn start for attribution and quota
    ordering. In a file with real per-event timestamps, only an event stamped
    more than an hour *before* its turn started is stale; an event hours after
    its turn start is an ordinary long turn and keeps its own time.
    """
    if not allow_retime or not turn_start:
        return timestamp
    event_time = _parse_timestamp(timestamp)
    if event_time is None:
        return timestamp
    delta = (event_time - turn_start).total_seconds()
    if abs(delta) <= 3600 or (not stale_file and delta > 0):
        return timestamp
    return _format_timestamp(turn_start)


def _legacy_signature(event):
    """Return the stable part of a legacy token delta for fork replay matching."""
    # Timestamp, account, tier, and tier source can all change in a copied
    # rollout. Model, deltas, and request-size metadata identify the replay.
    return event[2:7]


def _replayed_legacy_prefix(child, parent):
    """Count a child's copied legacy slice from its declared parent.

    Legacy token_count events have no response_id. Their token delta, model, and
    pricing metadata remain stable across a fork even when timestamps are rewritten.
    A fork may start at a later parent event instead of event zero. Remove
    only the longest matching child prefix so a child suffix remains billable.
    """
    if not child or not parent:
        return 0
    positions = defaultdict(list)
    for index, event in enumerate(parent):
        positions[_legacy_signature(event)].append(index)
    best = 0
    for parent_start in positions.get(_legacy_signature(child[0]), []):
        limit = min(len(child), len(parent) - parent_start)
        if limit <= best:
            continue
        matched = 0
        while matched < limit and _legacy_signature(child[matched]) == _legacy_signature(parent[parent_start + matched]):
            matched += 1
        best = max(best, matched)
    # A one-event coincidence is not enough evidence to remove a branch's
    # first request. Real copied histories contain a contiguous run.
    return best if best >= 2 else 0

def scan(homes, files=None, include_effort=False, quota_callback=None, extra_sessions=None, session_stats=None):
    """(records, weekly samples). session_stats, when a list, receives one entry per rollout with its kept records."""
    return _scan(homes, files, include_effort, quota_callback, extra_sessions=extra_sessions, session_stats=session_stats)


def _rollout_paths(home, extra_dirs):
    """Live rollouts plus extra roots (.jsonl or .jsonl.zst); one path per rollout name, live first."""
    chosen = {}
    roots = [(os.path.join(home, 'sessions'), ('rollout-*.jsonl',))]
    roots += [(d, ('rollout-*.jsonl', 'rollout-*.jsonl.zst')) for d in extra_dirs or []]
    for root, patterns in roots:
        for pattern in patterns:
            for path in glob.glob(os.path.join(root, '*', '*', '*', pattern)):
                name = os.path.basename(path)
                if name.endswith('.zst'):
                    name = name[:-4]
                chosen.setdefault(name, path)
    return list(chosen.values())


def _moved_copy(path, extra_dirs):
    """The copy of a live rollout that was moved (plain or .zst) into an extra root after discovery, or None."""
    name = os.path.basename(path)
    for d in extra_dirs or []:
        for candidate in glob.glob(os.path.join(d, '*', '*', '*', name + '.zst')) + glob.glob(os.path.join(d, '*', '*', '*', name)):
            if os.path.isfile(candidate) and not os.path.islink(candidate):
                return candidate
    return None


def _read_lines(path):
    """Yield raw lines of a rollout; .zst files are decompressed by the zstd binary (no symlinks followed)."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    if not path.endswith('.zst'):
        with os.fdopen(fd, 'rb') as fh:
            yield from fh
        return
    with os.fdopen(fd, 'rb') as fh:
        try:
            proc = subprocess.Popen(['zstd', '-dcq', '--long=27'], stdin=fh, stdout=subprocess.PIPE)
        except FileNotFoundError as error:
            raise RuntimeError('reading .jsonl.zst rollouts needs the zstd binary on PATH') from error
        try:
            yield from proc.stdout
        finally:
            proc.stdout.close()
            if proc.wait() != 0:
                raise ValueError(f'zstd could not decompress {path}')


def _parse_rollout(task):
    """Parse one rollout without cross-file state; _scan replays the results in file order.

    Returns the file's legacy/usage records, quota callbacks and weekly samples so that the
    ordered replay produces exactly what the former single-pass loop produced.
    """
    f, acc, include_effort, extra_dirs, permitted_roots, live_root, want_quota = task
    if not os.path.lexists(f):
        # Moved to an extra root (for example archived) between discovery and this read: use that copy.
        f = _moved_copy(f, extra_dirs) or f
    if os.path.islink(f) or not os.path.isfile(f):
        raise ValueError(f'not a regular rollout file: {f}')
    resolved = os.path.realpath(f)
    if not any(os.path.commonpath((root, resolved)) == root for root in permitted_roots):
        raise ValueError(f'rollout file outside sessions: {f}')
    quota_events = []; series_samples = []; usage_ids = []
    model = '?'; first_model = '?'; prev = None; effort = '?'
    session_ids = set(); primary_session_id = None; forked_from_id = None
    active_tier = None
    legacy = []; legacy_by_tier = defaultdict(list); usage_records = []
    rows = []
    try:
        lines = list(_read_lines(f))
    except FileNotFoundError:
        # Moved to an extra root after the checks above: read that copy instead.
        moved = _moved_copy(f, extra_dirs)
        if not moved:
            raise
        lines = list(_read_lines(moved))
    for raw_line in lines:
        try: j = json.loads(raw_line)
        except Exception: continue
        rows.append(j)
    outer_stamps = {j.get('timestamp') for j in rows if j.get('type') != 'session_meta' and j.get('timestamp')}
    stale_file = len(outer_stamps) == 1 and len(rows) > 1

    turn_starts = {}
    for j in rows:
        p = j.get('payload') or {}
        if j.get('type') == 'event_msg' and p.get('type') == 'task_started':
            turn_id = p.get('turn_id')
            started_at = _parse_timestamp(p.get('started_at'))
            if turn_id and started_at:
                turn_starts[turn_id] = started_at

    # A normal long-lived session can contain many turns whose legacy
    # token_count events have no turn_id. Its outer timestamps are the
    # only usable event timeline and must stay intact. Forked or
    # single-turn files retain the stale-timestamp repair for copied
    # rollout events and the existing regression case.
    declared_fork = next(
        (p.get('forked_from_id') for j in rows
         if j.get('type') == 'session_meta'
         for p in [j.get('payload') or {}]
         if p.get('forked_from_id')),
        None,
    )
    allow_retime = bool(declared_fork) or len(turn_starts) == 1
    # A fork copies the parent's quota observations along with its
    # legacy stream. Keep those rate-limit samples on their outer
    # event timeline; moving them to an inherited task start can move
    # the weekly reset days earlier and create a false cycle boundary.
    allow_retime_rate = len(turn_starts) == 1 and not declared_fork

    active_turn = None
    for j in rows:
        typ = j.get('type'); p = j.get('payload') or {}
        if typ == 'session_meta':
            # A forked file can append copied parent metadata after its own
            # metadata. Preserve the first fork marker and child id.
            if primary_session_id is None:
                primary_session_id = p.get('id') or p.get('session_id')
            for key in ('id', 'session_id'):
                if p.get(key):
                    session_ids.add(p[key])
            if forked_from_id is None and p.get('forked_from_id'):
                forked_from_id = p['forked_from_id']
            continue
        if typ == 'event_msg' and p.get('type') == 'task_started':
            active_turn = p.get('turn_id') or active_turn
            continue
        if typ == 'event_msg' and p.get('type') == 'thread_settings_applied':
            settings = p.get('thread_settings') or {}
            tier = _service_tier(settings.get('service_tier'))
            if tier:
                active_tier = tier
            continue
        if typ == 'turn_context':
            candidate = p.get('model') or '?'
            if candidate != '?':
                if first_model == '?': first_model = candidate
                model = candidate
            effort = p.get('effort') or effort
            continue
        turn_id = p.get('turn_id') or active_turn
        turn_start = turn_starts.get(turn_id)
        if not turn_start and len(turn_starts) == 1:
            turn_start = next(iter(turn_starts.values()))
        timestamp = _effective_timestamp(j.get('timestamp'), turn_start, allow_retime, stale_file)
        if typ == 'event_msg' and p.get('type') == 'token_count':
            rate_timestamp = _effective_timestamp(
                j.get('timestamp'), turn_start, allow_retime_rate, stale_file,
            )
            if want_quota:
                quota_events.append((rate_timestamp, p.get('rate_limits') or {}))
            limit_id = (p.get('rate_limits') or {}).get('limit_id')
            for k in ('primary', 'secondary') if limit_id in (None, '', 'codex') else ():
                # Other limit ids (for example "premium") are separate meters, not the weekly Codex quota.
                rl = (p.get('rate_limits') or {}).get(k)
                if rl and rl.get('used_percent') is not None and (rl.get('window_minutes') or 0) >= 10000 and rl.get('resets_at'):
                    series_samples.append((rate_timestamp, float(rl['used_percent']), int(rl['resets_at']), (p.get('rate_limits') or {}).get('plan_type') or '?'))
            info = p.get('info') or {}; total = info.get('total_token_usage')
            if not total: continue
            cur = _usage_tuple(total)
            last = info.get('last_token_usage')
            last_present = _has_usage_fields(last)
            last_usage = _usage_tuple(last)
            if prev is None:
                # A forked/resumed rollout often starts with an inherited total.
                # The first event's last usage is the only new work we can attribute.
                delta = last_usage if last_present else cur
            elif any(cur[i] < prev[i] for i in range(3)):
                # A reset starts a new cumulative segment; do not emit a negative delta.
                delta = last_usage if last_present else cur
            else:
                delta = tuple(cur[i] - prev[i] for i in range(3))
            prev = cur
            i, c, o = delta
            if i > 0 or o > 0:
                size = int(last_usage[0] or i) if last_present else i
                tier = _direct_service_tier(p) or active_tier or 'unknown'
                source = 'direct' if _direct_service_tier(p) else ('timeline' if active_tier else 'unknown')
                record = (timestamp, acc, model, i, c, o, size, tier, source)
                if include_effort: record += (effort,)
                legacy.append(record)
                legacy_by_tier[tier].append(record)
            continue
        if typ == 'token_usage_record':
            # A forked child can replay the parent's reliable usage records with a new
            # timestamp. response_id is the stable request identity; the ordered replay in
            # _scan drops ids already seen in an earlier file (or earlier in this file).
            response_id = p.get('response_id')
            u = p.get('usage') or {}
            input_tokens = int(u.get('input_tokens') or 0)
            cached_input_tokens = int(u.get('cached_input_tokens') or 0)
            output_tokens = int(u.get('output_tokens') or 0)
            tier = _direct_service_tier(p) or active_tier or 'unknown'
            source = 'direct' if _direct_service_tier(p) else ('timeline' if active_tier else 'unknown')
            record = (timestamp, acc, model, input_tokens, cached_input_tokens, output_tokens, input_tokens, tier, source)
            if include_effort: record += (effort,)
            usage_records.append(record); usage_ids.append(response_id)
    legacy = _fill_unknown_model(legacy, first_model)
    usage_records = _fill_unknown_model(usage_records, first_model)
    return {
        'rollout': os.path.basename(f)[:-4] if f.endswith('.zst') else os.path.basename(f),
        'archived': not os.path.realpath(f).startswith(live_root + os.sep),
        'session_ids': session_ids, 'quota_events': quota_events, 'series': series_samples,
        'usage_ids': usage_ids,
        'legacy': legacy,
        'legacy_by_tier': legacy_by_tier,
        'first_model': first_model,
        'usage_records': usage_records,
        'primary_session_id': primary_session_id,
        'forked_from_id': forked_from_id,
    }


def _workers(count):
    """Worker processes for a scan: $USAGE_REPORT_WORKERS, else sequential below 64 files and up to 12 above."""
    env = os.environ.get('USAGE_REPORT_WORKERS')
    if env:
        try: return max(1, int(env))
        except ValueError: pass
    if count < 64: return 1
    return max(1, min(12, (os.cpu_count() or 2) - 1))


def _parsed_in_order(tasks):
    """Yield _parse_rollout results in task order; large scans fan out over forked processes."""
    workers = _workers(len(tasks))
    context = None
    if workers > 1:
        import multiprocessing
        try: context = multiprocessing.get_context('fork')
        except ValueError: context = None
    if context is None:
        for task in tasks:
            yield _parse_rollout(task)
        return
    # Forked workers share the parent's records copy-on-write; objects frozen before the fork are
    # skipped by the children's garbage collector, so those pages are not copied into every worker.
    import gc
    gc.freeze()
    try:
        with context.Pool(workers) as pool:
            yield from pool.imap(_parse_rollout, tasks, chunksize=8)
    finally:
        gc.unfreeze()


def _scan(homes, files=None, include_effort=False, quota_callback=None, session_root=None, extra_sessions=None, session_stats=None):
    recs = []; series = {}; seen_usage_ids = set(); seen_legacy_segments = set()
    for acc, home in homes.items():
        series.setdefault(acc, [])
        parsed_files = []
        session_index = {}
        extra_dirs = list((extra_sessions or {}).get(acc, []))
        paths = files.get(acc, []) if files is not None else _rollout_paths(home, extra_dirs)
        permitted_roots = ([os.path.realpath(session_root)] if session_root is not None
                           else [os.path.join(os.path.realpath(home), 'sessions')])
        permitted_roots += [os.path.realpath(d) for d in extra_dirs]
        live_root = os.path.join(os.path.realpath(home), 'sessions')
        tasks = [(f, acc, include_effort, extra_dirs, permitted_roots, live_root, quota_callback is not None)
                 for f in sorted(paths, key=lambda path: os.path.basename(path))]
        for parsed in _parsed_in_order(tasks):
            for rate_timestamp, limits in parsed.pop('quota_events'):
                quota_callback(acc, rate_timestamp, limits)
            series[acc].extend(parsed.pop('series'))
            kept = []
            for response_id, record in zip(parsed.pop('usage_ids'), parsed['usage_records']):
                if response_id:
                    if response_id in seen_usage_ids:
                        continue
                    seen_usage_ids.add(response_id)
                kept.append(record)
            parsed['usage_records'] = kept
            parsed_files.append(parsed)
            for session_id in parsed.pop('session_ids'):
                session_index.setdefault(session_id, []).append(parsed)

        for parsed in parsed_files:
            before = len(recs)
            legacy = parsed['legacy']
            usage_records = parsed['usage_records']
            if usage_records:
                if parsed['forked_from_id']:
                    # Fork logs can replay the parent's historical token_count stream before
                    # emitting reliable per-request records. The parent log already owns that
                    # history; counting it here would charge the same work again.
                    recs.extend(usage_records)
                else:
                    first_record_ts = min(event[0] for event in usage_records)
                    # token_count continues to be emitted after token_usage_record was added.
                    # Keep the legacy history before the transition, but avoid double counting.
                    recs.extend(event for event in legacy if event[0] < first_record_ts)
                    recs.extend(usage_records)
            else:
                parent_id = parsed['forked_from_id']
                if parent_id:
                    candidates = [
                        candidate for candidate in session_index.get(parent_id, [])
                        if candidate is not parsed
                    ]
                    parent = next(
                        (candidate for candidate in candidates
                         if candidate['primary_session_id'] == parent_id),
                        candidates[0] if len(candidates) == 1 else None,
                    )
                    if parent:
                        # Legacy events have no stable request id. Match a copied
                        # parent slice by delta/model/request size and retain the
                        # child suffix.
                        legacy = legacy[_replayed_legacy_prefix(legacy, parent['legacy']):]
                    else:
                        # Some older files expose fork_from_id but no session id. Keep
                        # the existing sibling fallback for identical same-tier streams.
                        kept = []
                        for tier, events in parsed['legacy_by_tier'].items():
                            events = _fill_unknown_model(events, parsed['first_model'])
                            signature = tuple(event[3:6] for event in events)
                            marker = (acc, parent_id, tier, signature)
                            if not signature or marker in seen_legacy_segments:
                                continue
                            seen_legacy_segments.add(marker)
                            kept.extend(events)
                        legacy = kept
                recs.extend(legacy)
            if session_stats is not None and len(recs) > before:
                session_stats.append({'account': acc, 'session_id': parsed['primary_session_id'],
                                      'forked_from_id': parsed['forked_from_id'], 'rollout': parsed['rollout'],
                                      'archived': parsed['archived'], 'records': recs[before:]})
    recs.sort()
    return recs, series
