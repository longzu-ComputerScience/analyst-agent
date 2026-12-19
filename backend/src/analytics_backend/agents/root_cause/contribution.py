"""Pure contribution arithmetic. No I/O, so every rule is unit-testable."""
from dataclasses import dataclass

OTHER = '__OTHER__'


def num(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def growth(v0: float, v1: float) -> float | None:
    return None if not v0 else (v1 - v0) / abs(v0)


def segment_stats(rows: list[dict]) -> tuple[list[dict], float]:
    """Δ, share of the focus Δ, peer growth and abnormal (peer-adjusted) contribution.

    excess = Δs - v0(s) * g_peer(s): the part of a segment's change not explained by
    how the same segment moved outside the focus. Without a usable peer the focus's
    own overall growth is the baseline.
    """
    rows = [dict(r, v0=num(r.get('v0')), v1=num(r.get('v1')), p0=num(r.get('p0')), p1=num(r.get('p1')),
                 n0=num(r.get('n0', r.get('v0'))), n1=num(r.get('n1', r.get('v1')))) for r in rows]
    total_v0 = sum(r['v0'] for r in rows)
    parent = sum(r['v1'] - r['v0'] for r in rows)
    parent_growth = growth(total_v0, total_v0 + parent) or 0.0
    out = []
    for r in rows:
        delta = r['v1'] - r['v0']
        peer = growth(r['p0'], r['p1'])
        baseline = peer if peer is not None else parent_growth
        out.append({**r, 'delta': delta, 'share': delta / parent if parent else 0.0,
                    'peer_growth': peer, 'excess': delta - r['v0'] * baseline,
                    'growth': growth(r['v0'], r['v1'])})
    return out, parent


@dataclass
class Decision:
    action: str                 # drill | spread | none
    segment: str | None = None
    rule: str = ''
    share: float = 0.0
    excess_share: float = 0.0

    def as_dict(self):
        return {'action': self.action, 'segment': self.segment, 'rule': self.rule,
                'share': round(self.share, 4), 'excess_share': round(self.excess_share, 4)}


def holds_whole_focus(stats: list[dict], segment: dict, level=0.95) -> bool:
    """A segment holding ~all of the focus's orders in both periods does not discriminate anything.

    Measured on order volume, not on the metric: a refund that appears only in one
    channel is a real finding even though that channel holds 100% of the refund.
    """
    shares = []
    for key in ('n0', 'n1'):
        total = sum(s[key] for s in stats)
        if total:
            shares.append(segment[key] / total)
    return bool(shares) and all(share >= level for share in shares)


def decide(stats: list[dict], parent: float, drill_share=0.5, drill_excess=0.3, dominance=1.5) -> Decision:
    """Branch on raw share first (spec rule), then on a clearly dominant abnormal contributor."""
    if not parent:
        return Decision('none', rule='no_change')
    same_sign = [s for s in stats if s['segment'] != OTHER and s['delta'] * parent > 0]
    if not same_sign:
        return Decision('spread', rule='no_same_sign_segment')
    top = max(same_sign, key=lambda s: s['share'])
    if holds_whole_focus(stats, top):
        return Decision('spread', top['segment'], 'non_discriminating', top['share'])
    if top['share'] >= drill_share:
        return Decision('drill', top['segment'], f'share>={drill_share}', top['share'],
                        top['excess'] / parent)
    ranked = sorted((s for s in same_sign if s['excess'] * parent > 0), key=lambda s: abs(s['excess']), reverse=True)
    if ranked:
        best = ranked[0]
        ratio = abs(best['excess']) / abs(parent)
        runner_up = abs(ranked[1]['excess']) if len(ranked) > 1 else 0.0
        if ratio >= drill_excess and abs(best['excess']) >= dominance * runner_up:
            return Decision('drill', best['segment'], f'excess>={drill_excess} and {dominance}x runner-up',
                            best['share'], ratio)
    return Decision('spread', rule='no_dominant_segment', share=top['share'])


def shapley_product(n0, n1, a0, a1) -> dict:
    """Exact two-factor split of Δ(N×A): count effect + average effect = Δ."""
    return {'count_effect': (n1 - n0) * (a0 + a1) / 2, 'average_effect': (a1 - a0) * (n0 + n1) / 2}


def reconcile(parts: list[float], total: float, tolerance=0.05) -> dict:
    explained = sum(parts)
    gap = abs(explained - total) / abs(total) if total else (0.0 if not explained else 1.0)
    return {'total_change': total, 'explained_sum': explained, 'gap_percent': round(gap * 100, 3),
            'passed': gap <= tolerance}
