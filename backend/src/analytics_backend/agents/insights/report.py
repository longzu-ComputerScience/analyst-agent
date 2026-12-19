"""Prepare a value-free plan once; hydrate exclusively from the authorized result."""
import re
from time import perf_counter

import sqlglot
from pydantic import ValidationError
from sqlglot import exp
from analytics_db_tools.output_safety import safe_trace, scan_output
from analytics_backend.agents.reviewer.reviewer import safe_text
from analytics_backend.llm.client import ModelOutputError
from analytics_backend.schemas.uc03 import ChartChoice, ClaimProposal, InsightPlan, InsightReport
from .charts import CHART_REASON, ResultShape, build_chart, folded
from .evidence import bind, candidates, evaluate

CAVEATS = {
    'empty': 'Không có dòng nào trong phạm vi truy vấn.',
    'partial': 'Chỉ xét các dòng được trả về trong kết quả giới hạn.',
    'period_gap': 'Chuỗi thời gian có khoảng thiếu dữ liệu hoặc kỳ chưa đủ. Chỉ mô tả các giá trị quan sát được.',
    'masked': 'Kết quả có trường được che theo quyền truy cập.',
    'limited_evidence': 'Chỉ có đủ bằng chứng cho các nhận xét được hiển thị.',
}


def sql_limited(sql, size):
    # The UC-01 validator also inserts a probe LIMIT (max_rows + 1); this
    # cannot be mistaken for a user-selected top N if fewer rows came back.
    try:
        tree = sqlglot.parse_one(sql, read='postgres')
        for query in tree.find_all(exp.Select):
            limit = query.args.get('limit')
            if query.args.get('offset') or (limit and (
                    query is not tree or not isinstance(limit.expression, exp.Literal)
                    or not limit.expression.is_int or int(limit.expression.this) <= size)):
                return True
        return False
    except (sqlglot.errors.SqlglotError, TypeError, ValueError, AttributeError):
        return True


def render_insights(plan, columns, rows):
    try:
        recipe = InsightPlan.model_validate(plan)
        shape = ResultShape(columns, rows)
        flags = recipe.caveats
        if (len(set(flags)) != len(flags) or ('empty' in flags) != (not rows)
                or ('masked' in flags and (recipe.claims or recipe.chart.type not in ('none', 'table')))):
            return None
        spec = build_chart(shape, recipe.chart, 'partial' in flags)
        limited = 'partial' in flags or 'period_gap' in flags
        reports = [bind(shape, c, limited)[0] for c in recipe.claims]
        report = InsightReport(chart_spec=spec, insights=reports, chart_reason=CHART_REASON[recipe.chart.type],
                               caveats=[CAVEATS[c] for c in flags])
        return scan_output(report.model_dump(mode='json'))
    except (ValidationError, ValueError, KeyError, TypeError, ArithmeticError):
        return None


def checked_claims(shape, raw, limited, request_id, stats):
    plans = []
    stats['proposed'] += len(raw)
    for draft in raw:
        error = None
        try:
            proposal = ClaimProposal.model_validate(draft)
            valid = evaluate(shape, proposal, limited)
            if valid in plans:
                error = 'UC03_DUPLICATE'
            else:
                plans.append(valid)
        except ValidationError:
            error = 'UC03_CLAIM_SCHEMA'
        except ValueError as exc:
            # Only our controlled codes can enter the trace.
            error = str(exc) if str(exc) in CLAIM_CODES else 'UC03_CLAIM_INVALID'
        if error:
            safe_trace(request_id=request_id, stage='uc03_claim', error_code=error)
            stats['rejected'] += 1
    return plans


CLAIM_CODES = {'UC03_CELL_INVALID', 'UC03_DIMENSION_INVALID', 'UC03_SCOPE_INVALID',
               'UC03_CELL_INVALID', 'UC03_VALUE_MISSING', 'UC03_BASE_INVALID', 'UC03_UNIT_MISMATCH',
               'UC03_RANK_INVALID', 'UC03_LABEL_MISMATCH', 'UC03_DIRECTION_MISMATCH', 'UC03_VALUE_MISMATCH'}


def select(shape, recommended, payload, model, request_id, stats, limited):
    proposals = payload['claims']
    adapter = getattr(model, 'propose_insights', None)
    if ((recommended.type == 'line' and re.search(r'\b(?:bieu do duong|line (?:chart|graph|plot))\b',
                                                  folded(payload['question'])))
            or (recommended.type == 'bar' and recommended.x in shape.times)):
        return recommended, checked_claims(shape, proposals, limited, request_id, stats)
    if adapter is None or not shape.rows or 'masked' in payload['flags']:
        return recommended, checked_claims(shape, proposals, limited, request_id, stats)

    for attempt in range(3):
        if attempt:
            if getattr(model, 'output_repairs', 0) >= 2:
                break
            model.output_repairs = getattr(model, 'output_repairs', 0) + 1
        try:
            stats['model_calls'] += 1
            proposed = adapter(payload)
        except ModelOutputError:
            code = 'UC03_OUTPUT_SCHEMA'
        except Exception as exc:
            if getattr(exc, 'worker_control', False):
                raise
            safe_trace(request_id=request_id, stage='uc03_select', error_code='UC03_PROVIDER_ERROR')
            break
        else:
            try:
                if not isinstance(proposed, dict) or set(proposed) != {'chart', 'claims'}:
                    raise ValueError
                chart = ChartChoice.model_validate(proposed['chart'])
                # The source shape admits several truthful choices. Pie needs
                # explicit composition intent, and scatter needs paired measures.
                if chart.type in ('pie', 'scatter') and chart.type != recommended.type:
                    raise ValueError
                if recommended.type == 'none' and chart.type != 'none':
                    raise ValueError
                build_chart(shape, chart, payload['partial'])
                drafts = proposed['claims']
                if not isinstance(drafts, list) or len(drafts) > 4:
                    raise ValueError
                return chart, checked_claims(shape, drafts, limited, request_id, stats)
            except (TypeError, ValueError, KeyError):
                code = 'UC03_CHART_INVALID'
        safe_trace(request_id=request_id, stage='uc03_select', error_code=code)
        payload['error_code'] = code

    stats['fallback'] = True
    fallback = ChartChoice(type='none' if recommended.type == 'none' else 'table')
    return fallback, checked_claims(shape, proposals, limited, request_id, stats)


def prepare_insights(answer, execution, question, model=None, request_id='', *, metrics=None):
    """Returns validated JSON with templates, flags and coordinates only.

    metrics is an optional caller-owned sink, kept separate from persisted state.
    """
    start = perf_counter()
    stats = {'model_calls': 0, 'proposed': 0, 'published': 0, 'rejected': 0, 'fallback': False}
    before = dict(getattr(model, 'tokens', {}))
    observed = getattr(model, 'usage_observations', 0)
    try:
        if (getattr(answer, 'status', None) not in ('ok', 'no_data') or not getattr(execution, 'success', False)
                or (answer.status == 'no_data') != (not execution.data)):
            return None
        rows, columns = execution.data, execution.columns
        shape = ResultShape(columns, rows)
        flags = []
        partial = execution.truncated or execution.approved_preview or (rows and sql_limited(answer.sql, len(rows)))
        if partial:
            flags.append('partial')
        if not rows:
            flags.append('empty')
        # UC-08 masks physical columns. Aliases and nested projections can hide
        # which output key represents a masked field. Use the authorized table.
        if execution.masked_columns:
            flags.append('masked')
            recommended = ChartChoice(type='table' if rows else 'none')
            proposals = []
        else:
            recommended = shape.choose(question, bool(partial))
            if recommended.type == 'line':
                coverage = answer.intent.time_range
                if shape.period_gap(recommended.x, recommended.y, coverage.start, coverage.end):
                    flags.append('period_gap')
            proposals = candidates(shape, bool(partial) or 'period_gap' in flags)
        payload = {'question': safe_text(question, 1000), 'columns': list(shape.roles) if not execution.masked_columns else [],
                   'chart': recommended.model_dump(exclude_none=True), 'claims': proposals,
                   'partial': bool(partial), 'flags': flags.copy()}
        if 'masked' not in flags:
            scan_output(payload)
        chart, claims = select(shape, recommended, payload, model, request_id, stats,
                               bool(partial) or 'period_gap' in flags)
        if rows and len(claims) < 2 and (not shape.scalar() or not claims):
            flags.append('limited_evidence')
        plan = InsightPlan(version=1, chart=chart, claims=claims, caveats=flags).model_dump(exclude_defaults=True)
        if render_insights(plan, columns, rows) is None:
            safe_trace(request_id=request_id, stage='uc03_report', error_code='UC03_REPORT_INVALID')
            return None
        stats['published'] = len(claims)
        return plan
    except (ValueError, TypeError, KeyError, ArithmeticError):
        safe_trace(request_id=request_id, stage='uc03_report', error_code='UC03_SOURCE_INVALID')
        return None
    finally:
        stats['elapsed_ms'] = (perf_counter() - start) * 1000
        stats['usage_observations'] = getattr(model, 'usage_observations', 0) - observed
        tokens = getattr(model, 'tokens', {})
        for key in ('input_tokens', 'output_tokens'):
            stats[key] = tokens.get(key, 0) - before.get(key, 0)
        if metrics is not None:
            metrics.update(stats)
        safe_trace(request_id=request_id, stage='uc03_report', attempts=stats['model_calls'],
                   duration_ms=round(stats['elapsed_ms'], 3), tokens={k: stats[k] for k in ('input_tokens', 'output_tokens')},
                   error_code='UC03_FALLBACK' if stats['fallback'] else None)

