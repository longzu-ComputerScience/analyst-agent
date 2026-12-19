"""LangChain retrieval tools for optional just-in-time/agentic UC-02 search."""
import json

from langchain_core.tools import tool


def make_search_knowledge_tool(semantic_layer, role: str, collected: dict):
    @tool
    def search_knowledge(query: str, source_type: str = 'any', k: int = 5) -> str:
        """Search approved knowledge by meaning and exact terms; return cited chunks."""
        if source_type not in {'any', 'document', 'code', 'issue', 'metric', 'join_rule', 'column', 'table'}:
            return 'Invalid source_type; use any, document, code, issue, metric, join_rule, column, or table.'
        strat = semantic_layer.settings.get('UC02_RETRIEVAL_STRATEGY', 'vector')
        result = semantic_layer.retrieve(query, top_k=max(1, min(int(k), 5)), role=role,
            strategy=strat, source_type=source_type)
        for chunk in result.chunks:
            collected.setdefault(chunk['chunk_id'], chunk)
        return json.dumps([{'chunk_id': item['chunk_id'], 'citation_ref': item['citation_ref'],
            'title': (item.get('metadata') or {}).get('title'), 'content': item['content'],
            'version': item['version']} for item in result.chunks], ensure_ascii=False)
    return search_knowledge
