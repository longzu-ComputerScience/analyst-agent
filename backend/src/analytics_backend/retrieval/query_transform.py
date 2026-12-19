"""Multi-query rewriting that falls back to the exact user wording on provider errors."""
from pydantic import BaseModel, Field
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI


class QueryVariants(BaseModel):
    queries: list[str] = Field(description='At most three concise search queries preserving exact identifiers.')


class QueryTransformer:
    def __init__(self, settings):
        llm = ChatOpenAI(api_key=settings.required('AGENT_API_KEY'),
            model=settings.get('UC02_CHAT_MODEL') or settings.required('AGENT_MODEL'),
            base_url=settings.get('UC02_CHAT_ENDPOINT') or settings.required('AGENT_ENDPOINT'),
            temperature=0, timeout=30, max_retries=0)
        prompt = ChatPromptTemplate.from_messages([
            ('system', '''Tạo tối đa 3 truy vấn tìm kiếm độc lập cho kho tri thức phân tích dữ liệu.
Giữ nguyên mọi mã, tên bảng/cột, metric ID và số phiên bản; thêm biến thể diễn đạt tiếng Việt/Anh.
Chỉ trả về truy vấn, không trả lời câu hỏi.'''),
            ('human', '{question}')])
        self.chain = prompt | llm.with_structured_output(QueryVariants, method='function_calling')

    def transform(self, question: str) -> list[str]:
        try:
            variants = self.chain.invoke({'question': question}).queries
        except Exception:
            variants = []
        ordered = [question]
        for value in variants:
            normalized = ' '.join(value.split())
            if normalized and normalized.casefold() not in {item.casefold() for item in ordered}:
                ordered.append(normalized)
            if len(ordered) == 3:
                break
        return ordered
