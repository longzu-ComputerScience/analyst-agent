"""CPU Cross-Encoder reranking for the small candidate set produced by hybrid search."""


class CrossEncoderReranker:
    def __init__(self, model_name: str):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(model_name, max_length=512, device='cpu')

    def rerank(self, query: str, hits: list[dict], *, top_n: int, min_score: float | None = None) -> list[dict]:
        if not hits:
            return []
        scores = self.model.predict([(query, hit['content']) for hit in hits], show_progress_bar=False)
        ranked = [{**hit, 'rerank_score': float(score)} for hit, score in zip(hits, scores)]
        ranked.sort(key=lambda item: item['rerank_score'], reverse=True)
        if min_score is not None:
            ranked = [item for item in ranked if item['rerank_score'] >= min_score]
        return ranked[:top_n]
