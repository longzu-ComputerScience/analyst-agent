import json
from time import perf_counter
from analytics_db_tools.output_safety import safe_trace
from langchain_openai import ChatOpenAI
from langchain_core.exceptions import OutputParserException
from pydantic import ValidationError
from langsmith import tracing_context


class ModelOutputError(Exception):
    def __init__(self, code='MODEL_OUTPUT_INVALID', *, diagnostics=None):
        super().__init__(code)
        self.diagnostics = diagnostics or []


class StructuredModelClient:
    default_system = ''

    def __init__(self, settings):
        model = ChatOpenAI(api_key=settings.required('AGENT_API_KEY'),
            model=settings.required('AGENT_MODEL'), base_url=settings.required('AGENT_ENDPOINT'),
            temperature=0, timeout=60, max_retries=0)
        self._init_client(model)

    def _init_client(self, model):
        self.model = model
        self.output_repairs = 0
        self.tokens = {'input_tokens': 0, 'output_tokens': 0, 'total_tokens': 0}
        self.usage_requests = self.usage_observations = 0

    def _call(self, schema, data, *, system=None, allow_repair=True):
        system = self.default_system if system is None else system
        messages = [('system', system), ('human', json.dumps(data, ensure_ascii=False, default=str))]
        diagnostics = []
        for repair in range(3):
            reason = 'invalid_tool_arguments'
            try:
                started = perf_counter()
                usage = {}
                failed = True
                try:
                    with tracing_context(enabled=False):
                        self.usage_requests = getattr(self, 'usage_requests', 0) + 1
                        result = self.model.with_structured_output(schema, method='function_calling',
                            tool_choice=schema.__name__, include_raw=True).invoke(messages)
                    usage = getattr(result.get('raw'), 'usage_metadata', None) or {}
                    failed = bool(result.get('parsing_error'))
                finally:
                    # Usage can be absent on a failed call or on providers without metadata.
                    # Never estimate missing tokens from prompt text.
                    observed = {k: usage[k] for k in ('input_tokens', 'output_tokens', 'total_tokens')
                                if type(usage.get(k)) is int and 0 <= usage[k] <= 10**12}
                    safe_trace(stage='llm.call', duration_ms=round((perf_counter()-started)*1000, 3),
                               tokens=observed, error_code='MODEL_OUTPUT_INVALID' if failed else None)
                if all(key in usage and usage[key] is not None for key in self.tokens):
                    self.usage_observations = getattr(self, 'usage_observations', 0) + 1
                for key in self.tokens:
                    self.tokens[key] += usage.get(key, 0)
                if result.get('parsing_error') or result.get('parsed') is None:
                    raw = result.get('raw')
                    # Some gateways return JSON text despite the forced tool choice.
                    # Accept only a complete JSON document passing the SAME schema.
                    # Never salvage a broken tool call from unrelated response text.
                    if not result.get('parsing_error') and not getattr(raw, 'tool_calls', None) and not getattr(raw, 'invalid_tool_calls', None):
                        content = getattr(raw, 'content', None)
                        reason = 'missing_tool_call'
                        if isinstance(content, str) and content.strip():
                            reason = 'invalid_json_content'
                            parsed = json.loads(content)
                            reason = 'schema_validation_failed'
                            answer = schema.model_validate(parsed)
                            self.last_output_format = 'json_content'
                            return answer
                    raise OutputParserException('Invalid structured output')
                answer = schema.model_validate(result['parsed'])
                self.last_output_format = 'tool_call'
                return answer
            except (ValidationError, OutputParserException, json.JSONDecodeError) as exc:
                issues = []
                if isinstance(exc, ValidationError):
                    reason = 'schema_validation_failed'
                    issues = [{'field': e['loc'][0] if e['loc'] and e['loc'][0] in schema.model_fields else '$other',
                               'type': e['type']} for e in exc.errors()[:8]]
                # No invalid content, raw response or exception string enters logs/feedback.
                diagnostics.append({'schema': schema.__name__, 'reason': reason, 'issues': issues})
                if not allow_repair or self.output_repairs >= 2:
                    break
                self.output_repairs += 1
                messages.append(('human', json.dumps({'repair': 'Call the requested function with arguments matching its schema. Return no prose.',
                    'schema': schema.__name__, 'required_fields': schema.model_json_schema().get('required', []),
                    'reason': reason, 'issues': issues})))
        raise ModelOutputError(diagnostics=diagnostics)
