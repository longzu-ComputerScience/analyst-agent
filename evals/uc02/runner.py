"""UC-02-only RAG harness: retrieval, grounding, citation existence and abstention."""
import argparse
import hashlib
import json
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from psycopg.rows import dict_row

from analytics_backend.config import ROOT, Settings
from analytics_backend.retrieval.semantic_answer import UC02RAGAnswerer, clarify_unknown_definition
from analytics_backend.retrieval.semantic_layer import SemanticLayer

CASES_PATH = Path(__file__).parent / 'questions' / 'retrieval.jsonl'


class ClaimSupport(BaseModel):
    supported: list[bool] = Field(description='Một giá trị cho mỗi claim theo đúng thứ tự.')


def read_cases(path=CASES_PATH):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def faithfulness_judge(settings):
    model = ChatOpenAI(api_key=settings.required('AGENT_API_KEY'),
        model=settings.get('UC02_CHAT_MODEL') or settings.required('AGENT_MODEL'),
        base_url=settings.get('UC02_CHAT_ENDPOINT') or settings.required('AGENT_ENDPOINT'),
        temperature=0, timeout=45, max_retries=0)
    prompt = ChatPromptTemplate.from_messages([
        ('system', '''Đánh giá entailment: mỗi claim có được các evidence tương ứng chứng minh trực tiếp không?
Chỉ chấm true khi evidence đủ và không mâu thuẫn; kiến thức ngoài không được tính.'''),
        ('human', 'Claims và evidence JSON:\n{payload}')])
    return prompt | model.with_structured_output(ClaimSupport, method='function_calling')


def evaluate_faithfulness(judge, answer, chunks):
    if answer.abstained:
        return None
    by_ref = {}
    for chunk in chunks:
        by_ref.setdefault(chunk['citation_ref'], []).append(chunk['content'])
    claims = [{'claim': claim.text,
        'evidence': [text for ref in claim.citations for text in by_ref.get(ref, [])]}
        for claim in answer.claims]
    if not claims or any(not claim['evidence'] for claim in claims):
        return 0.0
    result = judge.invoke({'payload': json.dumps(claims, ensure_ascii=False)})
    if len(result.supported) != len(claims):
        return 0.0
    return sum(result.supported) / len(result.supported)


def main():
    parser = argparse.ArgumentParser(description='Evaluate UC-02 RAG configurations only.')
    parser.add_argument('--knowledge-snapshot', default='current')
    parser.add_argument('--cases', type=Path, default=CASES_PATH)
    parser.add_argument('--strategies', default='hybrid', help='Comma-separated: vector,hybrid,cascade')
    parser.add_argument('--output', default='_local/artifacts/uc02')
    parser.add_argument('--report-path', type=Path, default=None, help='Optional explicit JSON path for the final report')
    parser.add_argument('--case-id', action='append', help='Run selected case IDs only; repeatable')
    parser.add_argument('--checkpoint', type=Path, help='Append completed case/strategy results to a JSONL snapshot')
    parser.add_argument('--resume', action='store_true', help='Skip valid measured case/strategy pairs already in --checkpoint')
    args = parser.parse_args()

    from analytics_backend.evaluation_dashboard import MAX_CASE_SPANS
    from analytics_backend.observability import Capture
    from evals.checkpoint import CheckpointStore, ConsecutiveInfraGuard, TEMPFAIL_QUOTA

    settings = Settings.read()
    strategies = [item.strip() for item in args.strategies.split(',') if item.strip()]
    allowed = {'vector', 'structured', 'hybrid', 'cascade'}
    if not strategies or set(strategies) - allowed:
        parser.error('strategies must be a non-empty subset of vector,structured,hybrid,cascade')
    rag_kwargs = settings.rag_db_kwargs()
    semantic = SemanticLayer(
        lambda: psycopg.connect(**rag_kwargs, row_factory=dict_row),
        settings,
        pinned_release=args.knowledge_snapshot,
    )
    answerer = UC02RAGAnswerer(settings)
    judge = faithfulness_judge(settings)
    cases = read_cases(args.cases)
    expected_unknown_cases = sum(bool(case.get('expected_no_match')) for case in cases)
    if args.case_id:
        known = {case['id'] for case in cases}
        if set(args.case_id) - known:
            parser.error('unknown case ID')
        selected = set(args.case_id)
        cases = [case for case in cases if case['id'] in selected]
    checkpoint = args.checkpoint
    if checkpoint is not None:
        checkpoint = checkpoint if checkpoint.is_absolute() else ROOT / checkpoint
    with semantic.connect() as conn:
        release_id = semantic._resolve_release(conn)
        if not release_id:
            raise SystemExit('No published UC-02 knowledge release; index the knowledge sources first.')
        release = {'version': release_id}
        rows = conn.execute('''SELECT DISTINCT c.id,c.metadata->>'citation_ref' AS citation_ref,
                e.knowledge_version
            FROM chunks c JOIN documents d ON d.id=c.document_id
            JOIN embeddings e ON e.chunk_id=c.id
            WHERE d.active AND e.model_id=%s AND e.knowledge_version=%s''',
            (semantic.model_id, release['version'])).fetchall()
        corpus = {str(row['id']): row for row in rows}
    valid_refs = {row['citation_ref'] for row in corpus.values() if row['citation_ref']}
    case_set_sha256 = hashlib.sha256(args.cases.read_bytes()).hexdigest()
    checkpoint_meta = {'knowledge_snapshot': args.knowledge_snapshot, 'scoring_version': 'unknown-clarification-v1',
        'knowledge_version': release['version'], 'case_set_sha256': case_set_sha256,
        'embedding_model': semantic.model_id, 'chat_model': answerer.model_name}
    store = CheckpointStore(checkpoint, checkpoint_meta, key_fn=lambda item: (item['id'], item['strategy']))
    if args.resume:
        try:
            store.load()
        except ValueError as exc:
            parser.error(str(exc))

    infra_guard = ConsecutiveInfraGuard(max_consecutive=3)
    reports = {strategy: [] for strategy in strategies}
    for case in cases:
        for strategy in strategies:
            key = (case['id'], strategy)
            if args.resume:
                cached = store.get_resumable(key)
                if cached is not None:
                    reports[strategy].append(cached)
                    continue
            started = time.perf_counter()
            report = {'id': case['id'], 'strategy': strategy}
            capture = Capture(limit=MAX_CASE_SPANS)
            trace_token = capture.start()
            try:
                role = case.get('role', 'marketing_analyst')
                retrieved = semantic.retrieve(case['question'], top_k=20, role=role, strategy=strategy)
                ranked = retrieved.chunks
                additional = answerer.search_more(case['question'], ranked, semantic, role,
                    enabled=strategy == 'cascade')
                if additional:
                    existing_ids = {chunk['chunk_id'] for chunk in ranked}
                    ranked = (ranked + [chunk for chunk in additional if chunk['chunk_id'] not in existing_ids])[:20]
                answer_chunks = ranked[:5]
                answer = answerer.answer(case['question'], answer_chunks)
                refs = [chunk['citation_ref'] for chunk in ranked]
                gold = set(case.get('gold_citations', []))
                positions = [index + 1 for index, ref in enumerate(refs) if ref in gold]
                report.update(knowledge_version=retrieved.knowledge_version,
                    retrieval_mode=retrieved.retrieval_mode,
                    retrieved=[{'chunk_id': chunk['chunk_id'], 'citation_ref': chunk['citation_ref'],
                        'score': round(float(chunk['score']), 6)} for chunk in ranked],
                    answer_abstained=answer.abstained,
                    answer_claims=[{'text': claim.text, 'citations': claim.citations} for claim in answer.claims],
                    answer_citations=answer.citations,
                    recall_hit_at_5=any(ref in gold for ref in refs[:5]) if gold else None,
                    recall_hit_at_20=bool(positions) if gold else None,
                    reciprocal_rank=1 / min(positions) if positions else (0.0 if gold else None),
                    precision_at_5=sum(ref in gold for ref in refs[:5]) / min(5, len(refs)) if gold and refs else 0.0 if gold else None)

                claim_refs = [ref for claim in answer.claims for ref in claim.citations]
                answer_refs = set(answer.citations) | set(claim_refs)
                retrieved_refs = {chunk['citation_ref'] for chunk in answer_chunks}
                valid_answer_citations = bool(claim_refs) and all(
                    ref in valid_refs and ref in retrieved_refs for ref in answer_refs)
                report['citation_existence'] = valid_answer_citations
                report['answer_cites_gold'] = bool(set(answer.citations).intersection(gold)) if gold else None
                report['answer_passed'] = (not answer.abstained and report['answer_cites_gold']
                    and valid_answer_citations) if gold else None
                if case.get('expected_no_match'):
                    clarified = bool(answer.abstained and not answer.citations and not answer.claims)
                    report['unknown_clarification_passed'] = clarified
                    report['unknown_abstention_passed'] = not ranked and clarified
                    report['unknown_clarification_reply'] = clarify_unknown_definition(answer).answer_text if clarified else None
                else:
                    report['unknown_clarification_passed'] = None
                    report['unknown_abstention_passed'] = None
                try:
                    report['faithfulness'] = evaluate_faithfulness(judge, answer, answer_chunks)
                except Exception:
                    report['faithfulness'] = None
                report['duration_ms'] = round((time.perf_counter() - started) * 1000, 2)
                capture.record({'stage': 'semantic_answer', 'duration_ms': report['duration_ms']})
            except Exception as exc:
                report.update(
                    error_code='EVAL_ERROR',
                    infra_error=True,
                    eval_failure_type=type(exc).__name__,
                    duration_ms=round((time.perf_counter() - started) * 1000, 2),
                )
                capture.record({'stage': 'semantic_answer', 'error_code': 'EVAL_ERROR', 'duration_ms': report['duration_ms']})
            finally:
                capture.stop(trace_token)
            report['trace'] = [span for _, span in capture.spans]
            report['trace_truncated'] = bool(capture.dropped)
            reports[strategy].append(report)
            store.append(report)
            if infra_guard.observe(report):
                print(
                    f'FAIL-FAST (quota/provider): {infra_guard.last_reason}. '
                    f'Saved checkpoint; re-run with --resume.'
                )
                raise SystemExit(TEMPFAIL_QUOTA)

    aggregate = {}
    for strategy, items in reports.items():
        successes = [item for item in items if 'error_code' not in item]
        positives = [item for item in successes if item.get('recall_hit_at_5') is not None]
        negatives = [item for item in successes if item.get('unknown_abstention_passed') is not None]
        aggregate[strategy] = {
            'recall_at_5': sum(bool(item['recall_hit_at_5']) for item in positives) / len(positives) if positives else None,
            'recall_at_20': sum(bool(item['recall_hit_at_20']) for item in positives) / len(positives) if positives else None,
            'precision_at_5': statistics.mean(item['precision_at_5'] for item in positives) if positives else None,
            'mean_reciprocal_rank': statistics.mean(item['reciprocal_rank'] for item in positives) if positives else None,
            'faithfulness': statistics.mean(item['faithfulness'] for item in successes if item.get('faithfulness') is not None) if any(item.get('faithfulness') is not None for item in successes) else None,
            'citation_existence': sum(bool(item.get('citation_existence')) for item in positives) / len(positives) if positives else None,
            'answer_citation_accuracy': sum(bool(item.get('answer_passed')) for item in positives) / len(positives) if positives else None,
            'unknown_abstention_rate': sum(bool(item['unknown_abstention_passed']) for item in negatives) / len(negatives) if negatives else None,
            'unknown_clarification_rate': sum(bool(item['unknown_clarification_passed']) for item in negatives) / len(negatives) if negatives else None,
            'answerable_cases': len(positives), 'unknown_cases': len(negatives),
            'latency_p50_ms': statistics.median(item['duration_ms'] for item in successes) if successes else None,
            'error_cases': len(items) - len(successes),
        }
    try:
        commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True,
            text=True, check=True).stdout.strip()
    except Exception:
        commit = None
    output = ROOT / args.output
    output.mkdir(parents=True, exist_ok=True)
    result = {'suite': 'uc02', 'knowledge_snapshot': args.knowledge_snapshot,
        'knowledge_version': release['version'], 'commit': commit,
        'case_set': args.cases.name, 'case_set_sha256': case_set_sha256,
        'timestamp': datetime.now(timezone.utc).isoformat(), 'chat_model': answerer.model_name,
        'embedding_model': semantic.model_id,
        'reranker_model': settings.get('UC02_RERANKER_MODEL', 'cross-encoder/mmarco-mMiniLMv2-L12-H384-v1'),
        'cases': len(cases), 'case_ids': [case['id'] for case in cases], 'configurations': aggregate,
        'acceptance_targets': {'recall_at_5': 0.85, 'min_answerable_cases': 15,
            'citation_existence': 1.0, 'unknown_clarification_rate': 1.0},
        'case_results': reports}
    result['acceptance_targets']['met'] = all(
        aggregate[strategy]['error_cases'] == 0
        and aggregate[strategy]['answerable_cases'] >= 15
        and aggregate[strategy]['recall_at_5'] is not None
        and aggregate[strategy]['recall_at_5'] >= 0.85
        and aggregate[strategy]['citation_existence'] == 1.0
        and expected_unknown_cases > 0
        and aggregate[strategy]['unknown_cases'] == expected_unknown_cases
        and aggregate[strategy]['unknown_clarification_rate'] == 1.0
        for strategy in strategies)
    destination = (
        (args.report_path if args.report_path.is_absolute() else ROOT / args.report_path)
        if args.report_path is not None
        else output / ('uc02-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f') + '.json')
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Report: {destination}; configurations={json.dumps(aggregate, ensure_ascii=False)}')
    from evals.dashboard import publish
    if all(aggregate[strategy]['error_cases'] == 0 for strategy in strategies):
        publish(result, 'UC-02', settings)
    if any(aggregate[strategy]['error_cases'] > 0 for strategy in strategies):
        raise SystemExit(TEMPFAIL_QUOTA)
    if not result['acceptance_targets']['met']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
