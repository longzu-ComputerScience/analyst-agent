# UC-02 evaluation

This suite evaluates UC-02 only: semantic retrieval, RAG answers, citation validity, metadata/sensitivity filtering, and abstention for an unknown term. It does not import, call, or compare the UC-01 SQL agent and has no gold SQL or business-database dependency.

LangChain is used in two places: `backend/src/analytics_backend/retrieval/semantic_layer.py` uses `OpenAIEmbeddings` for vector retrieval, while `backend/src/analytics_backend/retrieval/semantic_answer.py` builds a LangChain `ChatPromptTemplate | ChatOpenAI.with_structured_output(...)` chain to answer from retrieved chunks. The model is `UC02_CHAT_MODEL` (falls back to `AGENT_MODEL`); its endpoint is `UC02_CHAT_ENDPOINT` (falls back to `AGENT_ENDPOINT`), and it uses `AGENT_API_KEY`. `ChatOpenAI` is the LangChain connector; the actual provider/model depends on those settings. Point them at OpenAI's API and select a supported GPT model to use ChatGPT through the API. This is not the ChatGPT web app. The eval runner calls the UC-02 retriever and answer chain only; it does not call UC-01.

`questions/retrieval.jsonl` is a 20-question UC-02 golden set with 15 answerable cases and 5 no-answer cases (25%). Gold citations point to the seed metrics and individual join-rule sections. The runner compares vector-only baseline with the complete retrieval cascade by default.

`questions/knowledge_extension.jsonl` covers the additional metrics, reviewed column metadata and the promotion join rule. Run it after indexing the extended seed and PostgreSQL dictionary.

```powershell
python -m evals.uc02.runner --cases evals/uc02/questions/knowledge_extension.jsonl
```

Compare runs with the same `case_set_sha256`. The original regression set remains the default.

Run from `nhom-24/` after installing backend dependencies and configuring read-only `analytics_rag` credentials, chat model, and embedding endpoint:

```sh
cd backend
PYTHONPATH=src:../db-tools/src:.. python -m evals.uc02.runner --knowledge-snapshot current
```

The JSON report is written under `_local/artifacts/uc02/`. It includes Recall@5/20, Precision@5, MRR, LLM-judged faithfulness, citation existence, citation accuracy, unknown-term abstention, p50 latency, model/release identity, and each query result. Compare configurations with `--strategies vector,cascade` or include `hybrid`. Results are not claimed until the runner completes against a published release and real credentials.

The set covers the three metric definitions and two join rules currently seeded in `data/semantic/knowledge.jsonl`; expand it as the reviewed dictionary grows. The Cross-Encoder model is downloaded on first use by `sentence-transformers` and runs on CPU by default.
