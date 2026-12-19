"""UC-05 workflow: confirm premise → plan → (review) → steps with branching → conclude.

The engine is a LangGraph state machine over one Plan. `save(plan)` is called
after every state change; the worker persists it as a checkpoint, so a crashed
run resumes from the last committed step without repeating its queries.
"""
import hashlib
import json
from typing import Any, Callable, TypedDict
from langgraph.graph import END, START, StateGraph
from .contribution import decide, num, segment_stats, shapley_product
from .dimensions import DIMENSIONS, segment_label
from .intent import parse
from .metrics import COMPONENT_LABELS, METRICS
from .plan import Limits, Plan, allowed_dimensions, build_steps, default_dimensions
from .report import conclude
from .sql_builder import Period, breakdown_sql, events_sql, promotions_sql, totals_sql

NO_CHANGE = 0.005
COVERAGE = 0.2
STOP_REASONS = ('query_limit', 'depth_limit', 'branch_too_small')


class SimulatedCrash(SystemExit):
    """Test-only process death after a committed step (UC05_CRASH_AFTER_STEP)."""


class NeedsClarification(Exception):
    def __init__(self, missing):
        self.missing = missing
        super().__init__(','.join(missing))


class GraphState(TypedDict):
    plan: Any


def principal_fingerprint(principal) -> str:
    return hashlib.sha256(json.dumps(principal.model_dump(), sort_keys=True).encode()).hexdigest()


def catalogs_from_schema(schema) -> dict:
    found = {}
    for table in getattr(schema, 'tables', []):
        if table.table_name == 'channels':
            found['channel'] = {r['channel_id']: r['channel_name'] for r in table.value_catalog if 'channel_name' in r}
        if table.table_name == 'regions':
            found['region'] = {r['region_id']: r['region_name'] for r in table.value_catalog if 'region_name' in r}
    return found


def new_plan(question, principal, run_id, schema, options=None) -> Plan:
    options = options or {}
    catalogs = catalogs_from_schema(schema)
    intent = parse(question, catalogs)
    if intent.missing:
        raise NeedsClarification(intent.missing)
    scope = intent.scope
    if principal.role == 'regional_manager':
        # The validator would scope rows anyway; naming the region keeps peers and labels honest.
        scope = [f for f in scope if f['dimension'] != 'region'] + [
            {'dimension': 'region', 'value': principal.assigned_region}]
    for item in scope:
        item['label'] = segment_label(item['dimension'], item['value'], catalogs)
    limits = Limits(**{k: options[k] for k in ('max_depth', 'max_queries') if k in options})
    return Plan(run_id=str(run_id), question=question, metric=intent.metric, active_metric=intent.metric,
                periods={'current': intent.current.as_list(), 'baseline': intent.baseline.as_list(),
                         'direction': intent.direction},
                scope=scope, principal_fingerprint=principal_fingerprint(principal), limits=limits,
                catalogs=catalogs)


class RootCauseEngine:
    def __init__(self, runner, save: Callable[[Plan], None] = lambda plan: None, *,
                 auto_approve=False, crash_after_step=None):
        self.runner, self.save = runner, save
        self.auto_approve, self.crash_after_step = auto_approve, crash_after_step

    # -- helpers -----------------------------------------------------------
    def _periods(self, plan):
        return Period.of(plan.periods['baseline']), Period.of(plan.periods['current'])

    def _query(self, plan, step_id, sql):
        def take():
            if plan.queries_used >= plan.limits.max_queries:
                return False
            plan.queries_used += 1
            return True
        outcome = self.runner.run(sql, take)
        for attempt in range(1, outcome.attempts + 1):
            plan.query_log.append({'step_id': step_id, 'fingerprint': outcome.fingerprint, 'attempt': attempt,
                                   'ok': outcome.success and attempt == outcome.attempts,
                                   # Per-attempt times are not reported separately; book the total on the last one.
                                   'ms': round(outcome.elapsed_ms, 1) if attempt == outcome.attempts else 0})
        return outcome

    def _focus(self, plan):
        return plan.scope + [f for f in plan.focus_path if f['dimension'] in DIMENSIONS]

    def _skip_rest(self, plan, reason):
        for step in plan.steps:
            if step.status == 'todo':
                plan.move(step, 'skipped', skip_reason=reason)

    # -- nodes -------------------------------------------------------------
    def confirm_premise(self, state):
        plan = state['plan']
        if plan.premise:
            return {'plan': plan}
        baseline, current = self._periods(plan)
        sql = totals_sql(plan.metric, plan.scope, baseline, current)
        outcome = self._query(plan, 'premise', sql)
        if not outcome.success:
            plan.premise = {'status': 'failed', 'error_code': outcome.error_code, 'error_safe': outcome.error_safe}
            plan.outcome, plan.status = 'failed', 'finished'
            self.save(plan)
            return {'plan': plan}
        rows = {int(r['is_current']): r for r in outcome.rows}
        before, after = rows.get(0, {}), rows.get(1, {})
        v0, v1 = num(before.get('value')), num(after.get('value'))
        o0, o1 = num(before.get('orders')), num(after.get('orders'))
        delta = v1 - v0
        premise = {'status': 'confirmed', 'baseline': v0, 'current': v1, 'total_change': delta,
                   'change_percent': round(delta / abs(v0) * 100, 2) if v0 else None,
                   'orders': {'baseline': o0, 'current': o1}, 'sql': outcome.sql,
                   'sql_fingerprint': outcome.fingerprint}
        metric = METRICS[plan.metric]
        if metric.components:
            premise['components'] = {key: {'baseline': num(before.get(f'{key}_part')),
                                           'current': num(after.get(f'{key}_part')), 'sign': sign}
                                     for key, sign in metric.components}
        if plan.metric == 'gmv' and o0 and o1:
            premise['decomposition'] = shapley_product(o0, o1, v0 / o0, v1 / o1)
        direction = plan.periods.get('direction', 'none')
        relative = abs(delta) / abs(v0) if v0 else (1.0 if delta else 0.0)
        if not (o0 or o1):
            premise['status'] = 'no_data'
        elif min(o0, o1) < COVERAGE * max(o0, o1):
            premise['status'] = 'incomplete_period'
        elif (direction == 'decrease' and delta > 0) or (direction == 'increase' and delta < 0):
            premise['status'] = 'premise_false'
        elif relative < NO_CHANGE:
            premise['status'] = 'no_change'
        plan.premise = premise
        if premise['status'] != 'confirmed':
            plan.outcome, plan.status = premise['status'], 'finished'
        else:
            plan.focus_delta = delta
        self.save(plan)
        return {'plan': plan}

    def build_plan(self, state):
        plan = state['plan']
        if plan.steps or plan.status == 'finished':
            return {'plan': plan}
        allowed = allowed_dimensions(plan.metric, self.role, plan.scope)
        plan.steps = build_steps(plan.metric, default_dimensions(plan.metric, allowed))
        plan.status = 'approved' if self.auto_approve else 'awaiting_review'
        self.save(plan)
        return {'plan': plan}

    def run_step(self, state):
        plan = state['plan']
        plan.status = 'running'
        step = plan.next_todo()
        total = plan.premise['total_change']
        if plan.queries_used >= plan.limits.max_queries:
            self._skip_rest(plan, 'query_limit')
        elif plan.depth >= plan.limits.max_depth:
            self._skip_rest(plan, 'depth_limit')
        elif abs(plan.focus_delta or 0) < plan.limits.min_branch_share * abs(total):
            self._skip_rest(plan, 'branch_too_small')
        elif step.kind == 'metric':
            self._metric_step(plan, step)
        elif step.dimension in METRICS[plan.active_metric].blocked_dimensions:
            plan.move(step, 'skipped', skip_reason='not_applicable')
        elif step.dimension in {f['dimension'] for f in self._focus(plan)}:
            plan.move(step, 'skipped', skip_reason='fixed_by_scope')
        else:
            self._dimension_step(plan, step)
        self.save(plan)
        finished = sum(s.status in ('done', 'failed') for s in plan.steps)
        if self.crash_after_step and finished == self.crash_after_step and step and step.status in ('done', 'failed'):
            raise SimulatedCrash(f'crash after step {finished}')
        return {'plan': plan}

    def _metric_step(self, plan, step):
        total = plan.premise['total_change']
        rows = []
        for key, part in plan.premise['components'].items():
            change = part['current'] - part['baseline']
            contribution = part['sign'] * change
            rows.append({'segment': key, 'label': COMPONENT_LABELS[key], 'v0': part['baseline'], 'v1': part['current'],
                         'delta': change, 'contribution': contribution,
                         'share': contribution / total if total else 0.0})
        top = max(rows, key=lambda r: r['share'])
        decision = {'action': 'spread', 'segment': None, 'rule': 'no_dominant_component', 'share': round(top['share'], 4)}
        if top['share'] >= plan.limits.drill_share:
            decision = {'action': 'drill', 'segment': top['segment'], 'rule': f'share>={plan.limits.drill_share}',
                        'share': round(top['share'], 4)}
            plan.active_metric = top['segment']
            plan.sign = plan.premise['components'][top['segment']]['sign']
            plan.focus_delta = top['delta']
            plan.focus_path.append({'dimension': 'metric', 'value': top['segment'], 'label': top['label'],
                                    'change': top['delta'], 'contribution': top['contribution'],
                                    'share_of_total': top['share'], 'previous': top['v0'], 'current': top['v1'],
                                    'rest': [r for r in rows if r['segment'] != top['segment']],
                                    'step_id': step.step_id})
        plan.move(step, 'doing', metric=plan.metric)
        plan.move(step, 'done', rows=rows, decision=decision, sql=plan.premise.get('sql'),
                  sql_fingerprint=plan.premise.get('sql_fingerprint'))

    def _labels(self, plan, dimension):
        if dimension == 'promotion' and 'promotion' not in plan.catalogs:
            outcome = self._query(plan, 'labels', promotions_sql())
            plan.catalogs['promotion'] = {r['promotion_id']: r['promotion_name'] for r in outcome.rows} \
                if outcome.success else {}
        return plan.catalogs

    def _dimension_step(self, plan, step):
        baseline, current = self._periods(plan)
        focus = self._focus(plan)
        plan.move(step, 'doing', focus=focus, metric=plan.active_metric)
        self.save(plan)
        outcome = self._query(plan, step.step_id,
                              breakdown_sql(plan.active_metric, step.dimension, focus, baseline, current))
        step.attempts, step.sql, step.sql_fingerprint = outcome.attempts, outcome.sql, outcome.fingerprint
        if not outcome.success:
            plan.move(step, 'failed', error_safe=outcome.error_safe)
            plan.caveats.append(f'Bước phân rã theo {DIMENSIONS[step.dimension].label.lower()} thất bại '
                                f'sau {outcome.attempts} lần thử; chiều này chưa được phân tích.')
            return
        catalogs = self._labels(plan, step.dimension)
        stats, parent = segment_stats(outcome.rows)
        expected = plan.focus_delta
        gap = abs(parent - expected) / abs(expected) if expected else 0.0
        reconciliation = {'expected': expected, 'sum': parent, 'gap_percent': round(gap * 100, 3), 'passed': gap <= 0.05}
        if reconciliation['passed']:
            decision = decide(stats, parent, plan.limits.drill_share, plan.limits.drill_excess).as_dict()
        else:
            decision = {'action': 'spread', 'segment': None, 'rule': 'unreconciled', 'share': 0, 'excess_share': 0}
            plan.caveats.append(f'Tổng các nhóm theo {DIMENSIONS[step.dimension].label.lower()} lệch '
                                f'{reconciliation["gap_percent"]}% so với mức thay đổi của nhánh; không đi sâu theo chiều này.')
        rows = [{'segment': s['segment'], 'label': segment_label(step.dimension, s['segment'], catalogs),
                 'v0': s['v0'], 'v1': s['v1'], 'p0': s['p0'], 'p1': s['p1'], 'n0': s['n0'], 'n1': s['n1'],
                 'delta': s['delta'],
                 'share': round(s['share'], 6), 'excess': round(s['excess'], 4),
                 'peer_growth': None if s['peer_growth'] is None else round(s['peer_growth'], 6)} for s in stats]
        if decision['action'] == 'drill':
            chosen = next(r for r in rows if r['segment'] == decision['segment'])
            total = plan.premise['total_change']
            plan.focus_path.append({'dimension': step.dimension, 'value': chosen['segment'], 'label': chosen['label'],
                                    'change': chosen['delta'], 'contribution': plan.sign * chosen['delta'],
                                    'share_of_parent': chosen['share'],
                                    'share_of_total': plan.sign * chosen['delta'] / total if total else 0.0,
                                    'previous': chosen['v0'], 'current': chosen['v1'],
                                    'rest_previous': sum(r['v0'] for r in rows if r is not chosen),
                                    'rest_current': sum(r['v1'] for r in rows if r is not chosen),
                                    'rest_change': sum(r['delta'] for r in rows if r is not chosen),
                                    'rule': decision['rule'], 'step_id': step.step_id})
            plan.depth += 1
            plan.focus_delta = chosen['delta']
        plan.move(step, 'done', rows=rows, decision=decision, reconciliation=reconciliation)

    def finish(self, state):
        plan = state['plan']
        if plan.status != 'finished':
            baseline, current = self._periods(plan)
            if plan.queries_used < plan.limits.max_queries:
                outcome = self._query(plan, 'context', events_sql(current))
                plan.events = outcome.rows if outcome.success else []
            stopped = [s for s in plan.steps if s.skip_reason in ('query_limit', 'depth_limit')]
            plan.outcome = 'limit_reached' if stopped else 'completed'
            plan.unanalyzed = [{'step_id': s.step_id, 'dimension': s.dimension,
                                'reason': s.skip_reason or 'failed'} for s in plan.steps
                               if s.skip_reason in STOP_REASONS or s.status == 'failed']
            plan.status = 'finished'
            conclude(plan)
            self.save(plan)
        return {'plan': plan}

    # -- graph -------------------------------------------------------------
    def run(self, plan: Plan, role: str) -> Plan:
        self.role = role
        plan.recover()
        graph = StateGraph(GraphState)
        graph.add_node('confirm_premise', self.confirm_premise)
        graph.add_node('build_plan', self.build_plan)
        graph.add_node('run_step', self.run_step)
        graph.add_node('finish', self.finish)
        graph.add_edge(START, 'confirm_premise')
        graph.add_conditional_edges('confirm_premise',
                                    lambda s: END if s['plan'].status == 'finished' else 'build_plan')
        graph.add_conditional_edges('build_plan',
                                    lambda s: END if s['plan'].status == 'awaiting_review'
                                    else 'run_step' if s['plan'].next_todo() else 'finish')
        graph.add_conditional_edges('run_step', lambda s: 'run_step' if s['plan'].next_todo() else 'finish')
        graph.add_edge('finish', END)
        return graph.compile().invoke({'plan': plan}, {'recursion_limit': 100})['plan']
