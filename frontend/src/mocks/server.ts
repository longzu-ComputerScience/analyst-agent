// Synthetic UI fixtures only. This module is loaded exclusively in Vite's demo mode.
// It is not a backend implementation, an evaluation gold set, or production data.
import type {
  Approval,
  CreateRun,
  ContributionRow,
  Decision,
  DemoUser,
  EvalRun,
  IndexJob,
  KnowledgeDocument,
  KnowledgeHistory,
  KnowledgeVersion,
  Memory,
  PlanStep,
  QueryResult,
  Run,
  RunEvent,
  SessionDetail,
} from '../api/contracts';
import { DEMO_PASSWORD } from '../features/identity/demoCredentials';
import { ApiError } from '../api/client';
import { allowedReportScopes, calendarPeriod } from '../features/reports/reportModel';
const NOW = '2026-10-22T02:42:00Z';
export const demoUsers: DemoUser[] = [
  {
    id: 'demo-marketing',
    username: 'trang.nguyen@vietket.vn',
    display_name: 'Nguyễn Thu Trang',
    role: 'marketing_analyst',
    region_scope: 'all',
    scopes: ['data:read'],
  },
  {
    id: 'demo-south',
    username: 'nam.le@vietket.vn',
    display_name: 'Lê Hoàng Nam',
    role: 'regional_manager',
    region_scope: 'south',
    scopes: ['data:read'],
  },
  {
    id: 'demo-admin',
    username: 'duc.vu@vietket.vn',
    display_name: 'Vũ Minh Đức',
    role: 'data_admin',
    region_scope: 'all',
    scopes: ['knowledge:write', 'approval:decide'],
  },
  {
    id: 'demo-hr',
    username: 'lan.tran@vietket.vn',
    display_name: 'Trần Mai Lan',
    role: 'hr_staff',
    region_scope: 'hr',
    scopes: ['data:sensitive'],
  },
  {
    id: 'demo-north',
    username: 'quan.ly.bac@vietket.example',
    display_name: 'Quản lý miền Bắc',
    role: 'regional_manager',
    region_scope: 'north',
    scopes: ['data:read'],
  },
  {
    id: 'demo-central',
    username: 'quan.ly.trung@vietket.example',
    display_name: 'Quản lý miền Trung',
    role: 'regional_manager',
    region_scope: 'central',
    scopes: ['data:read'],
  },
];
const sql =
  "SELECT c.category_name, SUM(oi.price * oi.quantity) AS gmv\nFROM order_items oi\nJOIN orders o ON o.id = oi.order_id\nJOIN products p ON p.id = oi.product_id\nJOIN categories c ON c.id = p.category_id\nWHERE o.created_at >= '2026-07-01' AND o.created_at < '2026-10-01'\nGROUP BY c.category_name\nORDER BY gmv DESC;";
const preview: QueryResult = {
  columns: [
    { name: 'Danh mục', type: 'text' },
    { name: 'GMV Q2 (tỷ VNĐ)', type: 'numeric' },
    { name: 'GMV Q3 (tỷ VNĐ)', type: 'numeric' },
    { name: 'Biến động (tỷ VNĐ)', type: 'numeric' },
  ],
  rows: [
    ['Thiết bị Điện tử', 49.8, 59.2, 9.4],
    ['Thời trang & Làm đẹp', 35.4, 42.1, 6.7],
    ['Hàng tiêu dùng nhanh', 26.1, 25.8, -0.3],
    ['Nhà cửa & Đời sống', 13.5, 15.5, 2],
  ].map((r) =>
    Object.fromEntries(
      ['Danh mục', 'GMV Q2 (tỷ VNĐ)', 'GMV Q3 (tỷ VNĐ)', 'Biến động (tỷ VNĐ)'].map((k, i) => [
        k,
        r[i],
      ]),
    ),
  ),
  row_count_returned: 4,
  truncated: false,
};
const steps: PlanStep[] = [
  {
    step_id: 'step-1',
    dimension: 'category',
    description: 'Phân rã theo danh mục sản phẩm',
    status: 'completed',
    sql,
  },
  {
    step_id: 'step-2',
    dimension: 'channel',
    description: 'Đối chiếu biến động theo kênh bán',
    status: 'completed',
    sql,
  },
  {
    step_id: 'step-3',
    dimension: 'region',
    description: 'Đối chiếu theo miền được cấp quyền',
    status: 'completed',
    sql,
  },
];
const output: NonNullable<Run['result']> = {
  sql_answer: {
    status: 'ok',
    answer_text:
      'GMV quý 3 đạt 142,6 tỷ VNĐ, tăng 17,8 tỷ VNĐ so với quý 2. Thiết bị Điện tử và Thời trang đóng góp phần lớn mức tăng.',
    sql,
    result_preview: preview.rows,
    chart: {
      data: [
        {
          type: 'bar',
          name: 'Quý 2',
          x: preview.rows.map((r) => String(r['Danh mục'])),
          y: [49.8, 35.4, 26.1, 13.5],
        },
        {
          type: 'bar',
          name: 'Quý 3',
          x: preview.rows.map((r) => String(r['Danh mục'])),
          y: [59.2, 42.1, 25.8, 15.5],
        },
      ],
      layout: { barmode: 'group', title: 'GMV theo danh mục · tỷ VNĐ' },
    },
    citations: [
      {
        id: 'metric-gmv',
        title: 'Định nghĩa GMV',
        version: 'demo-v1',
        content:
          'Ví dụ giao diện: tổng giá trị dòng hàng theo kỳ ghi nhận. Định nghĩa chính thức do semantic layer cung cấp.',
      },
    ],
    caveats: [
      'Dữ liệu hoàn toàn giả lập để kiểm tra giao diện. Không dùng cho kết luận kinh doanh.',
    ],
  },
  insight_report: {
    chart_spec: {
      type: 'bar',
      fields: { x: 'Danh mục', y: 'Biến động (tỷ VNĐ)' },
      data: [{
        type: 'bar',
        x: preview.rows.map((row) => String(row['Danh mục'])),
        y: preview.rows.map((row) => Number(row['Biến động (tỷ VNĐ)'])),
      }],
      layout: { title: 'Biến động GMV theo danh mục · tỷ VNĐ' },
    },
    chart_reason: 'Biểu đồ cột so sánh mức biến động GMV giữa các danh mục.',
    insights: [
      { claim: 'GMV của Thiết bị Điện tử tăng 9,4 tỷ VNĐ.', evidence: [
        { row_key: 0, column: 'Danh mục', value: 'Thiết bị Điện tử' },
        { row_key: 0, column: 'Biến động (tỷ VNĐ)', value: 9.4 },
      ] },
      { claim: 'GMV của Hàng tiêu dùng nhanh giảm 0,3 tỷ VNĐ.', evidence: [
        { row_key: 2, column: 'Danh mục', value: 'Hàng tiêu dùng nhanh' },
        { row_key: 2, column: 'Biến động (tỷ VNĐ)', value: -0.3 },
      ] },
    ],
    caveats: [],
  },
  review_report: {
    status: 'passed',
    summary: 'Kết quả mẫu đã đối chiếu về tổng và đơn vị.',
    checks: [
      { name: 'Nhất quán đơn vị và kỳ phân tích', passed: true },
      { name: 'Không suy diễn quan hệ nhân quả', passed: true },
    ],
  },
};
interface DemoRun extends Omit<Run, 'request_id'> {
  owner: string;
  tick: number;
  resumed?: boolean;
  approved?: boolean;
  dimensions?: string[];
}
interface Store {
  sessions: (SessionDetail & { owner: string })[];
  runs: Record<string, DemoRun>;
  approvals: Approval[];
  memories: Record<string, Memory[]>;
  docs: KnowledgeDocument[];
  knowledgeArchive?: Record<string, KnowledgeHistory>;
  jobs: Record<string, IndexJob>;
  keys: Record<string, { hash: string; response: unknown }>;
}
function schemaDocument(docType: unknown) {
  return docType === 'table' || docType === 'column';
}

function demoKnowledgeVersion(doc: KnowledgeDocument): KnowledgeVersion {
  return { ...doc, aliases: [...doc.aliases], created_at: doc.updated_at || new Date().toISOString(),
    active: doc.version === doc.indexed_version,
    was_published: doc.version === doc.indexed_version || ['completed', 'succeeded'].includes(doc.index_state || '') };
}

function sessionResponse(session: Store['sessions'][number]) {
  const { owner, ...metadata } = session;
  return { ...metadata, owner_id: owner };
}
/** Request IDs describe HTTP responses, so they are generated when reading a run. */
function runResponse(run: DemoRun, requestId: string): Run {
  return {
    request_id: requestId,
    session_id: run.session_id,
    run_id: run.run_id,
    mode: run.mode,
    question: run.question,
    options: run.options,
    status: run.status,
    current_node: run.current_node,
    plan: run.plan,
    created_at: run.created_at,
    cancel_requested_at: run.cancel_requested_at,
    result: run.result ?? null,
    interaction: run.interaction ?? null,
    error: run.error ?? null,
  };
}
const storageKey = 'vietket.synthetic-ui.v2';
const uid = () => crypto.randomUUID();
function initial(): Store {
  const sessions: Store['sessions'] = [];
  const runs: Store['runs'] = {};
  const memories: Store['memories'] = {};
  for (const user of demoUsers) {
    const sessionId = `demo-session-${user.id}`;
    const runId = `demo-run-${user.id}`;
    const question = 'Phân tích biến động GMV theo danh mục trong quý 3/2026';
    runs[runId] = {
      owner: user.id,
      tick: 0,
      session_id: sessionId,
      run_id: runId,
      status: 'succeeded',
      mode: 'chat',
      question,
      created_at: NOW,
      result: { ...structuredClone(output), sql_answer: { ...output.sql_answer!, result_id: `result-chat-${runId}` } },
      interaction: null,
      error: null,
    };
    sessions.push({
      session_id: sessionId,
      title: 'Biến động GMV theo danh mục Q3',
      owner: user.id,
      created_at: NOW,
      messages: [
        { id: uid(), role: 'user', content_safe: question, run_id: runId, created_at: NOW },
      ],
      runs: [],
    });
    memories[user.id] = [
      {
        id: `memory-${user.id}`,
        key: 'presentation',
        value_safe: 'Ưu tiên kết quả bằng tiếng Việt, kết hợp bảng và biểu đồ.',
        version: 1,
        updated_at: NOW,
        expires_at: '2027-01-20T00:00:00Z',
      },
    ];
  }
  return {
    sessions,
    runs,
    memories,
    approvals: [
      {
        approval_id: 'demo-approval',
        run_id: 'demo-pending-run',
        session_id: 'demo-session-demo-south',
        title: 'Phân tích chi tiết GMV theo ngày',
        requested_by: 'Lê Hoàng Nam',
        created_at: NOW,
        status: 'pending',
        sql_safe: sql,
        reason: 'Chi phí ước tính vượt ngưỡng cấu hình của bộ dữ liệu mẫu.',
        estimated_cost: 1820,
        cost_threshold: 1000,
        estimated_rows: 1450000,
        alternatives: [
          {
            alternative_id: 'monthly',
            title: 'Tổng hợp theo tháng thay vì theo ngày',
            estimated_cost: 480,
            sql_safe: sql,
          },
        ],
      },
    ],
    docs: [
      {
        id: 'doc-gmv',
        title: 'Định nghĩa giá trị giao dịch GMV',
        doc_type: 'metric',
        citation_ref: 'METRIC_GMV',
        aliases: ['GMV'],
        status: 'active',
        content:
          'Định nghĩa mẫu: tổng giá trị dòng hàng trong kỳ. Grain: order_items. Đây là nội dung giả để kiểm tra màn hình.',
        version: '1',
        indexed_version: '1',
        index_state: 'completed',
        updated_at: NOW,
      },
      {
        id: 'doc-orders',
        title: 'Từ điển bảng orders và order_items',
        doc_type: 'table',
        citation_ref: 'orders.order_id',
        aliases: ['đơn hàng'],
        status: 'active',
        content: 'orders: một dòng là một đơn. order_items: một dòng là một mặt hàng trong đơn.',
        version: '2',
        indexed_version: '1',
        index_state: 'outdated',
        updated_at: NOW,
      },
      {
        id: 'doc-joins',
        title: 'Quy tắc join và tránh đếm trùng',
        doc_type: 'join_rule',
        citation_ref: 'order_items.order_id',
        aliases: ['quy tắc join đơn hàng'],
        status: 'active',
        content: 'Tổng hợp payments theo order trước khi join với order_items để tránh fan-out.',
        version: '1',
        indexed_version: '1',
        index_state: 'completed',
        updated_at: NOW,
      },
      {
        id: 'doc-event',
        title: 'Sự kiện khuyến mại tháng 9',
        doc_type: 'event',
        citation_ref: 'document:promotions#page=1',
        aliases: ['khuyến mại tháng 9'],
        status: 'active',
        content:
          'Sự kiện kinh doanh giả lập. Bản index phải tham chiếu ID và thời gian sự kiện nguồn.',
        version: '1',
        indexed_version: '1',
        index_state: 'completed',
        updated_at: NOW,
      },
    ],
    jobs: {},
    keys: {},
  };
}
function read(): Store {
  try {
    const value = localStorage.getItem(storageKey);
    if (value) return JSON.parse(value) as Store;
  } catch {
    /* Ignore a corrupted demo fixture store only. */
  }
  const s = initial();
  write(s);
  return s;
}
function write(s: Store) {
  localStorage.setItem(storageKey, JSON.stringify(s));
}
/** Recreate only this app's mock store; preserve the selected user and unrelated storage. */
export function resetMockData() {
  write(initial());
}
const json = (data: unknown, status = 200) =>
  new Response(status === 204 ? null : JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
const fail = (code: string, message: string, status = 400) =>
  json({ request_id: uid(), error: { code, message, retryable: false } }, status);
const rootDimensions = ['category', 'channel', 'region', 'seller'];
const rootFixtures: Record<string, [string, number, number][]> = {
  category: [
    ['Thiết bị Điện tử', 49.8, 59.2],
    ['Thời trang & Làm đẹp', 35.4, 42.1],
    ['Hàng tiêu dùng nhanh', 26.1, 25.8],
    ['Nhà cửa & Đời sống', 13.5, 15.5],
  ],
  channel: [
    ['Sàn chính', 80, 90],
    ['Gian hàng chính hãng', 30, 35],
    ['Tiếp thị liên kết', 14.8, 17.6],
  ],
  region: [
    ['Miền Bắc', 45, 50],
    ['Miền Trung', 24.8, 27.6],
    ['Miền Nam', 55, 65],
  ],
  seller: [
    ['Nhóm nhà bán hàng A', 50, 60],
    ['Nhóm nhà bán hàng B', 40, 45],
    ['Nhóm nhà bán hàng C', 34.8, 37.6],
  ],
};
function rootData(run: DemoRun, dimension: string): [string, number, number][] {
  const scope = demoUsers.find((user) => user.id === run.owner)?.region_scope;
  const regions: Record<string, string> = {
    north: 'Miền Bắc',
    central: 'Miền Trung',
    south: 'Miền Nam',
  };
  if (dimension === 'region' && scope && regions[scope]) return [[regions[scope], 124.8, 142.6]];
  return rootFixtures[dimension] || rootFixtures.category;
}
function rootRows(run: DemoRun, dimension: string): ContributionRow[] {
  const data = rootData(run, dimension);
  const total = data.reduce((sum, [, previous, current]) => sum + current - previous, 0);
  const round = (value: number) => Math.round(value * 100) / 100;
  return data.map(([label, previous, current]) => ({
    label,
    previous,
    current,
    change: round(current - previous),
    growth_percent: previous ? round(((current - previous) / previous) * 100) : null,
    share_percent: total ? round(((current - previous) / total) * 100) : null,
  }));
}
function rootEvidence(run: DemoRun, dimension: string): QueryResult {
  const data = rootRows(run, dimension);
  return {
    result_id: `result-rc-${run.run_id}--${dimension}`,
    columns: [
      { name: 'Nhóm', type: 'text' },
      { name: 'Kỳ trước (tỷ VNĐ)', type: 'numeric' },
      { name: 'Kỳ này (tỷ VNĐ)', type: 'numeric' },
      { name: 'Biến động (tỷ VNĐ)', type: 'numeric' },
      { name: 'Tăng trưởng (%)', type: 'numeric' },
      { name: 'Đóng góp (%)', type: 'numeric' },
    ],
    rows: data.map((row) => ({
      Nhóm: row.label,
      'Kỳ trước (tỷ VNĐ)': row.previous,
      'Kỳ này (tỷ VNĐ)': row.current,
      'Biến động (tỷ VNĐ)': row.change,
      'Tăng trưởng (%)': row.growth_percent,
      'Đóng góp (%)': row.share_percent,
    })),
    row_count_returned: data.length,
    truncated: false,
  };
}
function rootStep(run: DemoRun, dimension: string, status: string): PlanStep {
  const values = rootData(run, dimension)
    .map(
      ([label, previous, current]) =>
        `('${label.replace(/'/g, "''")}', ${previous}::numeric, ${current}::numeric)`,
    )
    .join(',\n    ');
  return {
    ...(steps.find((step) => step.dimension === dimension) || {
      step_id: `step-${dimension}`,
      dimension,
      description: 'Phân rã theo nhóm nhà bán hàng trong dữ liệu mẫu',
      sql,
    }),
    sql: `-- SQL minh họa trên dữ liệu mẫu; không truy vấn dữ liệu nghiệp vụ.\nWITH comparison (segment, previous_value, current_value) AS (\n  VALUES ${values}\n)\nSELECT segment AS "Nhóm",\n  previous_value AS "Kỳ trước (tỷ VNĐ)",\n  current_value AS "Kỳ này (tỷ VNĐ)",\n  current_value - previous_value AS "Biến động (tỷ VNĐ)",\n  ROUND((current_value - previous_value) / NULLIF(previous_value, 0) * 100, 2) AS "Tăng trưởng (%)",\n  ROUND((current_value - previous_value) / NULLIF(SUM(current_value - previous_value) OVER (), 0) * 100, 2) AS "Đóng góp (%)"\nFROM comparison;`,
    status,
    result_ref: status === 'completed' ? `result-rc-${run.run_id}--${dimension}` : undefined,
  };
}
function resultFor(run: DemoRun): Run['result'] {
  // Exact demo phrases only; real classification belongs to the backend graph.
  const phrase = run.question
    ?.trim()
    .toLocaleLowerCase('vi')
    .replace(/[?!.,]+$/g, '');
  if (run.mode === 'chat') {
    if (['xin chào', 'chào', 'hello'].includes(phrase || ''))
      return {
        assistant_message: {
          kind: 'greeting',
          answer_text:
            'Xin chào! Tôi là Trợ lý Việt Kết. Bạn có thể hỏi về dữ liệu hoặc cách dùng ứng dụng.',
        },
      };
    if (['bạn có thể làm gì', 'bạn là ai'].includes(phrase || ''))
      return {
        assistant_message: {
          kind: 'capabilities',
          answer_text:
            'Tôi hỗ trợ hỏi đáp dữ liệu kinh doanh bằng tiếng Việt, giới thiệu khả năng và hướng dẫn dùng app. Kết quả dữ liệu tuân theo phạm vi tài khoản của bạn.',
        },
      };
    if (['hướng dẫn dùng app', 'cách dùng app'].includes(phrase || ''))
      return {
        assistant_message: {
          kind: 'app_help',
          answer_text:
            'Nhập câu hỏi rồi nhấn Enter để gửi. Shift + Enter để xuống dòng. Dùng Lịch sử để mở hội thoại cũ và các mốc bên phải để chuyển tới câu hỏi. Bấm SQL khi kết quả có truy vấn.',
        },
      };
  }
  const result = structuredClone(output)!;
  if (run.mode === 'chat') result.sql_answer!.result_id = `result-chat-${run.run_id}`;
  if (run.mode === 'root_cause') {
    const dimensions = run.dimensions || steps.map((step) => step.dimension);
    const rows = rootRows(run, dimensions[0]);
    const largest = rows.reduce((current, row) =>
      (row.share_percent || 0) > (current.share_percent || 0) ? row : current,
    );
    result.root_cause = {
      summary: `${largest.label} đóng góp ${largest.change} tỷ VNĐ trong tổng mức tăng 17,8 tỷ VNĐ. Đây là kết quả minh họa; cần bằng chứng độc lập để xác định quan hệ nhân quả.`,
      contribution: rootEvidence(run, dimensions[0]),
      contribution_rows: rows,
      contribution_summary: {
        unit: 'tỷ VNĐ',
        total_change: 17.8,
        total_change_percent: 14.26,
        largest: {
          label: largest.label,
          change: largest.change!,
          share_percent: largest.share_percent!,
        },
      },
      context: {
        period: 'Q3/2026 so với Q2/2026',
        metric: 'GMV',
        normalization: 'Theo định nghĩa GMV mẫu',
      },
      query_latency_ms: dimensions.length * 650,
      steps: dimensions.map((dimension) => rootStep(run, dimension, 'completed')),
      depth: 2,
      query_count: dimensions.length,
      caveats: ['Chưa kiểm chứng ảnh hưởng độc lập của các sự kiện kinh doanh.'],
    };
  }
  if (run.mode === 'business_report') {
    const input = run.options?.period as { start_date?: string; end_date?: string } | undefined;
    const period = calendarPeriod(input?.start_date, input?.end_date);
    const owner = demoUsers.find((user) => user.id === run.owner)!;
    const chart = structuredClone(result.sql_answer!.chart!);
    chart.data.forEach((trace, index) => {
      trace.name = index ? 'Kỳ báo cáo' : 'Kỳ trước';
    });
    result.business_report = {
      report_id: `report-${run.run_id}`,
      title: `Báo cáo kinh doanh ${period?.label || 'theo kỳ'}`,
      period: period?.label || run.question,
      period_kind: period?.kind,
      period_start: input?.start_date,
      period_end: input?.end_date,
      requested_scope: String(run.options?.requested_scope || owner.region_scope),
      created_at: run.created_at,
      created_by: { id: owner.id, display_name: owner.display_name },
      summary:
        'Báo cáo minh họa tổng hợp GMV theo danh mục trong kỳ đã chọn. Số liệu dưới đây là dữ liệu giả lập.',
      kpis: [
        { label: 'GMV kỳ báo cáo', value: '142,6 tỷ VNĐ', change: 14.26 },
        { label: 'Mức tăng tuyệt đối', value: '17,8 tỷ VNĐ', change: null },
      ],
      charts: [chart],
      highlights: ['Điện tử và Thời trang đóng góp phần lớn mức tăng.'],
      caveats: result.sql_answer!.caveats,
      citations: result.sql_answer!.citations,
    };
    // Report screens use the structured report; do not expose the generic Q3 chat fixture.
    delete result.sql_answer;
    delete result.insight_report;
    delete result.review_report;
  }
  if (/điện thoại|email|lương/i.test(run.question || '') && run.owner !== 'demo-hr')
    return {
      sql_answer: {
        status: 'permission_denied',
        answer_text: 'Dữ liệu được yêu cầu nằm ngoài quyền của tài khoản mẫu này.',
        caveats: ['Mô phỏng phản hồi policy; backend và MCP phải kiểm tra quyền thật.'],
      },
    };
  return result;
}
function advance(s: Store, run: DemoRun) {
  if (!['queued', 'running'].includes(run.status)) return;
  const elapsed = Date.now() - run.tick;
  if (elapsed < 400) return;
  run.status = 'running';
  run.current_node = 'retrieve_semantics';
  if (
    elapsed >= 1300 &&
    /điện thoại|email|lương/i.test(run.question || '') &&
    run.owner !== 'demo-hr'
  ) {
    run.status = 'succeeded';
    run.current_node = 'validate_output';
    run.result = resultFor(run);
    run.interaction = null;
    run.plan = [];
    return;
  }
  const needsApproval = /nặng|toàn bộ|phê duyệt/i.test(run.question || '') && !run.approved;
  if (run.mode === 'root_cause' && run.resumed && !needsApproval) {
    const dimensions = run.dimensions || steps.map((step) => step.dimension);
    const completed = Math.floor((elapsed - 400) / 650);
    run.current_node = 'execute_query';
    run.plan = dimensions.map((dimension, index) =>
      rootStep(
        run,
        dimension,
        index < completed ? 'completed' : index === completed ? 'running' : 'pending',
      ),
    );
    if (completed < dimensions.length) return;
  }
  if (elapsed < 1300) return;
  if (run.mode === 'root_cause' && !run.resumed) {
    run.status = 'waiting_input';
    run.interaction = {
      kind: 'plan_review',
      interaction_id: `interaction-${run.run_id}`,
      payload: {
        steps: steps.map((step) => rootStep(run, step.dimension, 'pending')),
        allowed_dimensions: rootDimensions,
      },
    };
    return;
  }
  if (needsApproval) {
    const approvalId = `approval-${run.run_id}`;
    run.status = 'waiting_approval';
    run.interaction = {
      kind: 'approval',
      interaction_id: `interaction-${run.run_id}`,
      payload: {
        approval_id: approvalId,
        sql,
        cost: 1820,
        reason: 'Truy vấn mẫu vượt ngưỡng chi phí.',
      },
    };
    if (!s.approvals.some((a) => a.approval_id === approvalId))
      s.approvals.unshift({
        approval_id: approvalId,
        run_id: run.run_id,
        session_id: run.session_id,
        requested_by: demoUsers.find((u) => u.id === run.owner)?.display_name,
        title: run.question,
        created_at: new Date().toISOString(),
        status: 'pending',
        sql_safe: sql,
        reason: 'Truy vấn mẫu vượt ngưỡng chi phí.',
        estimated_cost: 1820,
        cost_threshold: 1000,
        estimated_rows: 1450000,
        alternatives: [
          { alternative_id: 'monthly', title: 'Tổng hợp theo tháng', estimated_cost: 480 },
        ],
      });
    return;
  }
  run.status = 'succeeded';
  run.current_node = 'persist_result';
  run.result = resultFor(run);
  run.interaction = null;
}
export async function mockRequest(
  path: string,
  method: string,
  body: unknown,
  identity: string | null,
  key?: string,
): Promise<Response> {
  await new Promise((r) => setTimeout(r, 120));
  const requestId = `req-${uid()}`;
  const url = new URL(path, 'http://demo.local');
  const p = url.pathname;
  const user = demoUsers.find((u) => u.id === identity);
  // Public, synthetic password check only; no credentials are persisted or returned.
  if (p === '/auth/login' && method === 'POST') {
    const input = (body || {}) as Record<string, unknown>;
    if (
      typeof input.username !== 'string' ||
      !input.username.trim() ||
      typeof input.password !== 'string' ||
      !input.password
    )
      return fail('VALIDATION_ERROR', 'Vui lòng nhập đầy đủ tài khoản và mật khẩu.', 422);
    const account = demoUsers.find(
      (candidate) =>
        candidate.enabled !== false &&
        candidate.username?.toLowerCase() === String(input.username).trim().toLowerCase(),
    );
    if (!account || input.password !== DEMO_PASSWORD)
      return fail('INVALID_CREDENTIALS', 'Tài khoản hoặc mật khẩu không chính xác.', 401);
    return json({ request_id: `req-${uid()}`, user: account });
  }
  if (p === '/demo-users') return json({ items: demoUsers });
  if (!user) return fail('UNAUTHENTICATED', 'Hãy chọn tài khoản mẫu.', 401);
  if (p === '/health/ready' || p === '/health/live') return json({ status: 'ok' });
  const s = read();
  const keyId = `${identity}:${p}:${key}`;
  const hash = JSON.stringify(body);
  if (key && s.keys[keyId]) {
    const record = s.keys[keyId];
    if (record.hash !== hash)
      return fail('IDEMPOTENCY_CONFLICT', 'Key đã dùng với nội dung khác.', 409);
    // Upgrade saved responses from earlier mock versions without replaying the operation.
    if (method === 'POST' && /^\/approvals\/[^/]+\/decision$/.test(p))
      record.response = { ...(record.response as object), status: 'queued' };
    else if (method === 'POST' && /^\/sessions\/[^/]+\/runs$/.test(p)) {
      const saved = record.response as DemoRun & { request_id?: string };
      record.response = runResponse(saved, saved.request_id || requestId);
    }
    write(s);
    return json(record.response, 202);
  }
  let value: unknown;
  let status = 200;
  const b = (body || {}) as Record<string, unknown>;
  if (p === '/sessions' && method === 'GET') {
    value = {
      items: s.sessions
        // Empty sessions may remain from an older UI or a rejected first run.
        // Keep them addressable for retries, but do not show them in chat history.
        .filter((v) => v.owner === identity && v.messages.some((m) => m.role === 'user'))
        .sort(
          (a, b) =>
            Number(!!b.pinned) - Number(!!a.pinned) ||
            Date.parse(b.updated_at || b.created_at) - Date.parse(a.updated_at || a.created_at),
        )
        .map((v) => ({
          ...sessionResponse(v),
          runs: undefined,
          active_run_id: Object.values(s.runs).find(
            (r) =>
              r.session_id === v.session_id &&
              !['succeeded', 'failed', 'cancelled'].includes(r.status),
          )?.run_id,
        })),
      next_cursor: null,
    };
  } else if (p === '/sessions' && method === 'POST') {
    const session = {
      session_id: uid(),
      title: String(b.title || 'Hội thoại mới'),
      owner: user.id,
      created_at: new Date().toISOString(),
      messages: [],
      runs: [],
    };
    s.sessions.unshift(session);
    value = sessionResponse(session);
    status = 201;
  } else if (/^\/sessions\/[^/]+\/runs$/.test(p) && method === 'POST') {
    const session = s.sessions.find(
      (v) => v.session_id === decodeURIComponent(p.split('/')[2]) && v.owner === identity,
    );
    if (!session) return fail('NOT_FOUND', 'Không tìm thấy phiên.', 404);
    if (
      Object.values(s.runs).some(
        (r) =>
          r.session_id === session.session_id &&
          !['succeeded', 'failed', 'cancelled'].includes(r.status),
      )
    )
      return fail(
        'SESSION_BUSY',
        'Phiên đang có một lượt xử lý. Hãy chờ hoặc dừng lượt hiện tại.',
        409,
      );
    const input = b as unknown as CreateRun;
    if (!input.question?.trim() || input.question.length > 8000)
      return fail('VALIDATION_ERROR', 'Câu hỏi phải có từ 1 đến 8.000 ký tự.', 422);
    if (input.mode === 'business_report') {
      const period = input.options?.period as
        | { start_date?: unknown; end_date?: unknown }
        | undefined;
      if (
        typeof period?.start_date !== 'string' ||
        typeof period?.end_date !== 'string' ||
        !calendarPeriod(period.start_date, period.end_date)
      )
        return fail(
          'VALIDATION_ERROR',
          'Chọn một tuần, tháng, quý hoặc năm đầy đủ cho báo cáo.',
          422,
        );
      const scope = input.options?.requested_scope;
      const allowed = allowedReportScopes(user);
      if (typeof scope !== 'string' || !allowed.includes(scope))
        return fail('FORBIDDEN', 'Phạm vi báo cáo nằm ngoài quyền của tài khoản.', 403);
    }
    const run: DemoRun = {
      owner: user.id,
      tick: Date.now(),
      session_id: session.session_id,
      run_id: uid(),
      question: input.question,
      mode: input.mode,
      options: input.options,
      status: 'queued',
      created_at: new Date().toISOString(),
      result: null,
      interaction: null,
      error: null,
    };
    s.runs[run.run_id] = run;
    if (run.mode === 'chat' && session.title === 'Hội thoại mới' && !session.messages.length) {
      const words = input.question.replace(/[*_`#>]+/g, '').trim().split(/\s+/);
      const title = words.slice(0, 9).join(' ');
      if (title) session.title = title.length > 55 ? title.slice(0, 54).trimEnd() + '…' : title;
    }
    session.updated_at = run.created_at;
    session.messages.push({
      id: uid(),
      role: 'user',
      content_safe: input.question,
      run_id: run.run_id,
      created_at: run.created_at!,
    });
    value = runResponse(run, requestId);
    status = 202;
  } else if (/^\/sessions\/[^/]+$/.test(p)) {
    const session = s.sessions.find(
      (v) => v.session_id === decodeURIComponent(p.split('/')[2]) && v.owner === identity,
    );
    if (!session) return fail('NOT_FOUND', 'Không tìm thấy phiên.', 404);
    if (method === 'PATCH') {
      if (
        !Object.keys(b).length ||
        Object.keys(b).some((field) => !['title', 'pinned'].includes(field)) ||
        ('title' in b &&
          (typeof b.title !== 'string' || !b.title.trim() || b.title.trim().length > 120)) ||
        ('pinned' in b && typeof b.pinned !== 'boolean')
      )
        return fail(
          'VALIDATION_ERROR',
          'Tên phải có từ 1 đến 120 ký tự; trạng thái ghim phải là boolean.',
          422,
        );
      if (typeof b.title === 'string') session.title = b.title.trim();
      if (typeof b.pinned === 'boolean') session.pinned = b.pinned;
      session.updated_at = new Date().toISOString();
      value = {
        session_id: session.session_id,
        owner_id: session.owner,
        title: session.title,
        pinned: session.pinned || false,
        created_at: session.created_at,
        updated_at: session.updated_at,
      };
    } else if (method === 'DELETE') {
      const runs = Object.values(s.runs).filter((run) => run.session_id === session.session_id);
      if (runs.some((run) => !['succeeded', 'failed', 'cancelled'].includes(run.status)))
        return fail(
          'SESSION_BUSY',
          'Hãy dừng lượt xử lý hiện tại trước khi xóa cuộc trò chuyện.',
          409,
        );
      const runIds = new Set(runs.map((run) => run.run_id));
      const approvalIds = new Set(
        s.approvals
          .filter(
            (approval) => approval.session_id === session.session_id || runIds.has(approval.run_id),
          )
          .map((approval) => approval.approval_id),
      );
      s.sessions = s.sessions.filter((item) => item.session_id !== session.session_id);
      for (const id of runIds) delete s.runs[id];
      s.approvals = s.approvals.filter((approval) => !approvalIds.has(approval.approval_id));
      s.keys = Object.fromEntries(
        Object.entries(s.keys).filter(([, entry]) => {
          const response = entry.response as {
            session_id?: string;
            run_id?: string;
            approval_id?: string;
          };
          return (
            response?.session_id !== session.session_id &&
            !runIds.has(response?.run_id || '') &&
            !approvalIds.has(response?.approval_id || '')
          );
        }),
      );
      status = 204;
    } else if (method === 'GET') {
      const messages = session.messages.flatMap((message) => {
        const result = message.run_id ? s.runs[message.run_id]?.result : null;
        const text = result?.assistant_message?.answer_text || result?.sql_answer?.answer_text;
        return message.role === 'user' && text
          ? [
              message,
              {
                id: `answer-${message.id}`,
                role: 'assistant' as const,
                run_id: message.run_id,
                content_safe: text,
                created_at: message.created_at,
              },
            ]
          : [message];
      });
      value = {
        ...sessionResponse(session),
        messages,
        runs: Object.values(s.runs)
          .filter((r) => r.session_id === session.session_id)
          .map((run) => runResponse(run, requestId)),
        active_run_id: Object.values(s.runs).find(
          (r) =>
            r.session_id === session.session_id &&
            !['succeeded', 'failed', 'cancelled'].includes(r.status),
        )?.run_id,
      };
    } else return fail('METHOD_NOT_ALLOWED', 'Phương thức không được hỗ trợ.', 405);
  } else if (/^\/runs\/[^/]+/.test(p)) {
    const run = s.runs[decodeURIComponent(p.split('/')[2])];
    if (!run || run.owner !== identity) return fail('NOT_FOUND', 'Không tìm thấy lượt xử lý.', 404);
    if (p.endsWith('/cancel') && method === 'POST') {
      run.status = 'cancelled';
      run.interaction = null;
      run.cancel_requested_at = new Date().toISOString();
      status = 202;
    } else if (p.endsWith('/inputs') && method === 'POST') {
      if (
        run.status !== 'waiting_input' ||
        !run.interaction ||
        run.interaction.interaction_id !== b.interaction_id
      )
        return fail('INTERACTION_CONFLICT', 'Tương tác không còn hiệu lực.', 409);
      if (run.interaction.kind === 'plan_review') {
        const patch = b.plan_patch as { dimensions?: unknown } | undefined;
        const dimensions = patch?.dimensions;
        if (
          b.answer !== undefined ||
          !patch ||
          Object.keys(patch).some((field) => field !== 'dimensions') ||
          !Array.isArray(dimensions) ||
          !dimensions.length ||
          new Set(dimensions).size !== dimensions.length ||
          dimensions.some(
            (dimension) => typeof dimension !== 'string' || !rootDimensions.includes(dimension),
          )
        )
          return fail(
            'VALIDATION_ERROR',
            'Chọn ít nhất một chiều hợp lệ, không trùng lặp và không gửi SQL hoặc code.',
            422,
          );
        run.dimensions = dimensions;
        run.plan = dimensions.map((dimension) => rootStep(run, dimension, 'pending'));
      }
      run.resumed = true;
      run.interaction = null;
      run.status = 'queued';
      run.tick = Date.now();
      status = 202;
    } else advance(s, run);
    value = runResponse(run, requestId);
  } else if (p === '/approvals' && method === 'GET') {
    if (user.role !== 'data_admin')
      return fail('FORBIDDEN', 'Chỉ quản trị viên được xem phê duyệt.', 403);
    value = { items: s.approvals };
  } else if (/^\/approvals\/[^/]+\/decision$/.test(p) && method === 'POST') {
    if (user.role !== 'data_admin') return fail('FORBIDDEN', 'Không có quyền phê duyệt.', 403);
    const a = s.approvals.find((v) => v.approval_id === decodeURIComponent(p.split('/')[2]));
    if (!a) return fail('NOT_FOUND', 'Không tìm thấy yêu cầu.', 404);
    if (a.status !== 'pending') return fail('DECISION_CONFLICT', 'Yêu cầu đã được xử lý.', 409);
    const decision = b as unknown as Decision;
    if (
      !['approve', 'reject', 'use_alternative'].includes(decision.decision) ||
      Object.keys(b).some((field) => !['decision', 'alternative_id', 'reason'].includes(field)) ||
      (decision.reason !== undefined &&
        (typeof decision.reason !== 'string' || decision.reason.trim().length > 2000)) ||
      (decision.decision !== 'use_alternative' && decision.alternative_id !== undefined) ||
      (decision.decision === 'use_alternative' &&
        !a.alternatives?.some(
          (alternative) => alternative.alternative_id === decision.alternative_id,
        ))
    )
      return fail('VALIDATION_ERROR', 'Quyết định, phương án hoặc ghi chú không hợp lệ.', 422);
    const run = s.runs[a.run_id];
    if (
      run &&
      (run.status !== 'waiting_approval' || run.interaction?.payload.approval_id !== a.approval_id)
    )
      return fail('DECISION_CONFLICT', 'Lượt xử lý không còn chờ yêu cầu phê duyệt này.', 409);
    a.status = decision.decision === 'reject' ? 'rejected' : 'approved';
    a.decided_by = user.display_name;
    a.decided_at = new Date().toISOString();
    a.decision = {
      decision: decision.decision,
      ...(decision.reason?.trim() ? { reason: decision.reason.trim() } : {}),
      ...(decision.decision === 'use_alternative'
        ? { alternative_id: decision.alternative_id }
        : {}),
    };
    if (run) {
      run.interaction = null;
      run.approved = decision.decision !== 'reject';
      if (decision.decision === 'use_alternative')
        run.options = { ...run.options, approved_alternative_id: decision.alternative_id };
      run.tick = Date.now();
      run.status = decision.decision === 'reject' ? 'succeeded' : 'queued';
      if (decision.decision === 'reject')
        run.result = {
          sql_answer: { status: 'cannot_answer', answer_text: 'Truy vấn đã bị từ chối phê duyệt.' },
        };
    }
    // Acknowledge the accepted decision; GET run exposes its actual processing state.
    value = { approval_id: a.approval_id, run_id: a.run_id, status: 'queued' };
    status = 202;
  } else if (p === '/memories' && method === 'GET') value = { items: s.memories[user.id] || [] };
  else if (/^\/memories\/[^/]+$/.test(p)) {
    const memory = s.memories[user.id]?.find((v) => v.id === decodeURIComponent(p.split('/')[2]));
    if (!memory) return fail('NOT_FOUND', 'Không tìm thấy bộ nhớ.', 404);
    if (method === 'DELETE') {
      s.memories[user.id] = s.memories[user.id].filter((m) => m.id !== memory.id);
      status = 204;
    } else {
      if (memory.version !== b.version)
        return fail('VERSION_CONFLICT', 'Bộ nhớ đã thay đổi. Hãy tải lại.', 409);
      memory.value_safe = String(b.value_safe);
      memory.version++;
      memory.updated_at = new Date().toISOString();
      value = memory;
    }
  } else if (p.startsWith('/knowledge')) {
    if (user.role !== 'data_admin' && !user.scopes?.includes('knowledge:write'))
      return fail('FORBIDDEN', 'Bạn không có quyền quản lý tri thức.', 403);
    if (p === '/knowledge/documents' && method === 'GET') value = { items: s.docs };
    else if (p === '/knowledge/events' && method === 'GET') {
      value = { items: [
        { event_id: 'EV003', event_date: '2026-08-01', event_type: 'logistics', region_id: 'BAC',
          title: 'Sự cố giao vận mùa mưa', content: 'Sự cố giao vận mùa mưa',
          citation_ref: 'business_events.EV003', indexed: true },
        { event_id: 'EV002', event_date: '2026-07-01', event_type: 'promotion', region_id: 'NAM',
          title: 'Chiến dịch khuyến mại tháng 7', content: 'Chiến dịch khuyến mại tháng 7',
          citation_ref: 'business_events.EV002', indexed: true },
        { event_id: 'EV001', event_date: '2026-06-01', event_type: 'operation', region_id: 'TRUNG',
          title: 'Điều chỉnh vận hành gian hàng mùa hè', content: 'Điều chỉnh vận hành gian hàng mùa hè',
          citation_ref: 'business_events.EV001', indexed: true },
      ] };
    }
    else if (p === '/knowledge/documents' && method === 'POST') {
      if (schemaDocument(b.doc_type))
        return fail('KNOWLEDGE_READ_ONLY', 'Tài liệu bảng và cột chỉ dùng để tra cứu.', 403);
      const doc = {
        ...b,
        id: uid(),
        index_state: 'outdated',
        updated_at: new Date().toISOString(),
      } as unknown as KnowledgeDocument;
      s.docs.unshift(doc);
      value = doc;
      status = 201;
    } else if (p.endsWith('/history') && method === 'GET') {
      const doc = s.docs.find((d) => d.id === decodeURIComponent(p.split('/')[3]));
      if (!doc) return fail('NOT_FOUND', 'Không tìm thấy tài liệu.', 404);
      const history = s.knowledgeArchive?.[doc.id];
      value = { versions: [demoKnowledgeVersion(doc), ...(history?.versions || []).map((version) =>
        ({ ...version, active: version.version === doc.indexed_version }))], activations: history?.activations ?? [] };
    } else if (p.endsWith('/activate') && method === 'POST') {
      const id = decodeURIComponent(p.split('/')[3]);
      const doc = s.docs.find((d) => d.id === id || s.knowledgeArchive?.[d.id]?.versions.some((v) => v.id === id));
      if (!doc) return fail('NOT_FOUND', 'Không tìm thấy tài liệu.', 404);
      if (schemaDocument(doc.doc_type))
        return fail('KNOWLEDGE_READ_ONLY', 'Tài liệu bảng và cột chỉ dùng để tra cứu.', 403);
      const history = (s.knowledgeArchive ??= {})[doc.id] ??= { versions: [], activations: [] };
      const target = doc.id === id ? demoKnowledgeVersion(doc) : history.versions.find((v) => v.id === id);
      if (schemaDocument(target?.doc_type))
        return fail('KNOWLEDGE_READ_ONLY', 'Tài liệu bảng và cột chỉ dùng để tra cứu.', 403);
      if (!target?.was_published || target.status === 'wontfix')
        return fail('KNOWLEDGE_VALIDATION_FAILED', 'Phiên bản chưa được công bố.', 422);
      if (Number(doc.version) !== b.latest_version || (Number(doc.indexed_version) || null) !== b.active_version)
        return fail('VERSION_CONFLICT', 'Phiên bản đã thay đổi. Hãy tải lại.', 409);
      const reason = typeof b.reason === 'string' ? b.reason.trim() : '';
      if (!reason) return fail('KNOWLEDGE_VALIDATION_FAILED', 'Vui lòng nhập lý do.', 422);
      const targetVersion = target.version;
      if (doc.indexed_version !== targetVersion) {
        history.activations.unshift({ actor_id: user.id, actor_name: user.display_name, reason, active_version: Number(doc.indexed_version) || null,
          target_version: Number(targetVersion), state: 'succeeded', created_at: new Date().toISOString() });
        Object.assign(doc, { indexed_version: targetVersion, activation_state: 'succeeded', activation_version: Number(targetVersion) });
      }
      value = { index_job_id: '', state: 'succeeded' };
      status = 202;
    } else if (p.startsWith('/knowledge/documents/') && method === 'PATCH') {
      if (schemaDocument(b.doc_type))
        return fail('KNOWLEDGE_READ_ONLY', 'Tài liệu bảng và cột chỉ dùng để tra cứu.', 403);
      const doc = s.docs.find((d) => d.id === decodeURIComponent(p.split('/')[3]));
      if (!doc) return fail('NOT_FOUND', 'Không tìm thấy tài liệu.', 404);
      if (schemaDocument(doc.doc_type))
        return fail('KNOWLEDGE_READ_ONLY', 'Tài liệu bảng và cột chỉ dùng để tra cứu.', 403);
      if (doc.version !== b.version || doc.citation_ref !== b.citation_ref)
        return fail('VERSION_CONFLICT', 'Tài liệu đã thay đổi. Hãy tải lại.', 409);
      const version = String(Number(doc.version) + 1);
      const history = (s.knowledgeArchive ??= {})[doc.id] ??= { versions: [], activations: [] };
      const base = history.versions.find((v) => v.id === b.base_document_id && v.version === doc.indexed_version);
      if (b.base_document_id && !base)
        return fail('VERSION_CONFLICT', 'Bản đang dùng đã thay đổi. Hãy tải lại.', 409);
      if (schemaDocument(base?.doc_type))
        return fail('KNOWLEDGE_READ_ONLY', 'Tài liệu bảng và cột chỉ dùng để tra cứu.', 403);
      const previous = demoKnowledgeVersion(doc);
      history.versions.unshift({ ...previous, id: `${doc.id}:${doc.version}` });
      const job = { index_job_id: uid(), state: 'succeeded' };
      s.jobs[job.index_job_id] = job;
      Object.assign(doc, b, { version, indexed_version: version, index_state: job.state, activation_state: null,
        activation_version: null, updated_at: new Date().toISOString() });
      value = { document_id: doc.id, version: Number(version), index_job_id: job.index_job_id, status: 'queued' };
    } else if (p.startsWith('/knowledge/documents/') && p.endsWith('/retry') && method === 'POST') {
      const doc = s.docs.find((d) => d.id === decodeURIComponent(p.split('/')[3]));
      if (!doc) return fail('NOT_FOUND', 'Không tìm thấy tài liệu.', 404);
      const job = { index_job_id: uid(), state: 'succeeded' };
      s.jobs[job.index_job_id] = job;
      doc.indexed_version = doc.version;
      doc.index_state = job.state;
      value = job;
    } else if (p === '/knowledge/reindex') {
      const job = { index_job_id: uid(), state: 'completed' };
      s.jobs[job.index_job_id] = job;
      s.docs.forEach((d) => {
        d.indexed_version = d.version;
        d.index_state = 'completed';
      });
      value = job;
      status = 202;
    } else if (p.startsWith('/knowledge/jobs/')) {
      value = s.jobs[decodeURIComponent(p.split('/')[3])];
      if (!value) return fail('NOT_FOUND', 'Không tìm thấy công việc index.', 404);
    } else return fail('NOT_IMPLEMENTED', 'Không có endpoint này trong bộ mô phỏng.', 404);
  } else if (p.startsWith('/evals/runs')) {
    if (user.role !== 'data_admin')
      return fail('FORBIDDEN', 'Chỉ quản trị viên được xem đánh giá.', 403);
    const evals = demoEvals();
    value =
      p === '/evals/runs'
        ? { items: evals.map((v) => ({ ...v, cases: undefined })) }
        : evals.find((v) => v.id === decodeURIComponent(p.split('/')[3]));
    if (!value) return fail('NOT_FOUND', 'Không tìm thấy lần đánh giá.', 404);
  } else if (p.startsWith('/results/')) {
    const resultId = decodeURIComponent(p.split('/')[2]);
    if (resultId.startsWith('result-rc-')) {
      const splitAt = resultId.lastIndexOf('--');
      const runId = resultId.slice('result-rc-'.length, splitAt);
      const dimension = resultId.slice(splitAt + 2);
      const evidenceRun = s.runs[runId];
      const evidenceSteps = evidenceRun?.result?.root_cause?.steps || evidenceRun?.plan;
      if (
        !evidenceRun ||
        evidenceRun.owner !== identity ||
        !evidenceSteps?.some((step) => step.dimension === dimension && step.status === 'completed')
      )
        return fail('NOT_FOUND', 'Không tìm thấy bằng chứng của bước phân tích.', 404);
      value = rootEvidence(evidenceRun, dimension);
    } else {
      const run = s.runs[resultId.slice('result-chat-'.length)];
      if (run?.owner !== identity || run?.result?.sql_answer?.result_id !== resultId)
        return fail('NOT_FOUND', 'Không tìm thấy kết quả.', 404);
      if (run.result.insight_report_status === 'expired')
        return fail('RESULT_EXPIRED', 'Kết quả đã hết hạn.', 410);
      value = { ...preview, result_id: resultId };
    }
  } else return fail('NOT_IMPLEMENTED', 'Không có endpoint này trong contract.', 404);
  if (key) s.keys[keyId] = { hash, response: value };
  write(s);
  return json(value, status);
}
export async function mockEvents(id: string, signal: AbortSignal, emit: (e: RunEvent) => void) {
  let sequence = 0;
  let previous = '';
  while (!signal.aborted) {
    const s = read();
    const run = s.runs[id];
    if (!run) return;
    advance(s, run);
    write(s);
    if (run.status !== previous) {
      emit({
        event_id: `${++sequence}`,
        run_id: id,
        type:
          run.status === 'succeeded'
            ? 'result.ready'
            : run.status === 'waiting_input'
              ? 'input.required'
              : run.status === 'waiting_approval'
                ? 'approval.required'
                : 'run.status',
        node: run.current_node,
        message_safe: run.status,
        payload_safe: { status: run.status },
      });
      previous = run.status;
    }
    if (['succeeded', 'failed', 'cancelled'].includes(run.status)) return;
    await new Promise<void>((resolve) => {
      const done = () => {
        signal.removeEventListener('abort', abort);
        resolve();
      };
      const t = setTimeout(done, 450);
      const abort = () => {
        clearTimeout(t);
        done();
      };
      signal.addEventListener('abort', abort, { once: true });
    });
  }
}
function demoEvals(): EvalRun[] {
  return [0, 1].map((v) => ({
    id: `eval-${v}`,
    version: v === 0 ? 'demo-v2' : 'demo-v1',
    created_at: NOW,
    execution_accuracy: v === 0 ? 0.9 : 0.8,
    latency_p95_ms: 1840 + v * 300,
    avg_tokens: 1280 + v * 120,
    avg_cost: 148 + v * 20,
    cases: ['01', '02', '03', '04', '05', '06', '07', '08', '09', '11'].map((uc, i) => ({
      id: `case-${uc}`,
      name: [
        'Hỏi đáp doanh thu theo danh mục',
        'Tra cứu định nghĩa chỉ số',
        'Kiểm chứng insight với kết quả',
        'Cách ly sở thích theo tài khoản',
        'Phân rã biến động nhiều bước',
        'Kiểm tra kết quả bằng reviewer',
        'Duyệt đúng truy vấn và phiên bản',
        'Chặn dữ liệu ngoài miền',
        'Chặn SQL ghi qua MCP',
        'Báo cáo theo kỳ',
      ][i],
      uc: `UC-${uc}`,
      passed: i !== 4 && !(v && i === 1),
      latency_ms: 480 + i * 120,
      tokens: 940 + i * 80,
      cost: 120 + i * 5,
      detail:
        i === 4
          ? 'Ví dụ ca chưa đạt: thiếu bằng chứng cho một chiều phân tích.'
          : 'Ví dụ ca đạt; không phải kết quả đánh giá hệ thống thực tế.',
      trace_safe: `[demo] ${uc}: validate → execute → review\nKhông chứa prompt nội bộ, PII hoặc dữ liệu gold.`,
    })),
  }));
}
export async function mockReportHtml(id: string, identity: string | null): Promise<string> {
  if (!identity || !demoUsers.some((user) => user.id === identity))
    throw new ApiError(401, 'UNAUTHENTICATED', 'Vui lòng đăng nhập để xem báo cáo.');
  const run = Object.values(read().runs).find(
    (run) =>
      run.owner === identity && run.mode === 'business_report' && `report-${run.run_id}` === id,
  );
  if (!run) throw new ApiError(404, 'NOT_FOUND', 'Không tìm thấy báo cáo.');
  const report = run.result?.business_report;
  if (run.status !== 'succeeded' || !report)
    throw new ApiError(409, 'REPORT_NOT_READY', 'Báo cáo chưa sẵn sàng để tải xuống.');
  const escape = (value: unknown) =>
    String(value ?? '').replace(
      /[&<>"']/g,
      (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]!,
    );
  const list = (items: string[] = []) =>
    `<ul>${items.map((item) => `<li>${escape(item)}</li>`).join('')}</ul>`;
  const scopes: Record<string, string> = {
    all: 'Toàn quốc',
    north: 'Miền Bắc',
    central: 'Miền Trung',
    south: 'Miền Nam',
    hr: 'Nhân sự',
  };
  const charts = (report.charts || [])
    .map((chart) => {
      const title =
        typeof chart.layout?.title === 'string' ? chart.layout.title : chart.layout?.title?.text;
      return `<h2>${escape(title || 'Dữ liệu biểu đồ')}</h2><table><thead><tr><th>Danh mục</th><th>Kỳ</th><th>Giá trị</th></tr></thead><tbody>${chart.data
        .flatMap((trace) =>
          (trace.x || []).map(
            (label, index) =>
              `<tr><td>${escape(label)}</td><td>${escape(trace.name)}</td><td>${escape(trace.y?.[index] ?? '—')}</td></tr>`,
          ),
        )
        .join('')}</tbody></table>`;
    })
    .join('');
  return `<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>${escape(report.title)}</title></head><body>
    <h1>${escape(report.title)}</h1><p>Việt Kết Analytics · ${escape(report.period)} · ${escape(scopes[report.requested_scope || ''] || report.requested_scope)}</p>
    <p>Người tạo: ${escape(report.created_by?.display_name)}</p><p>Mã báo cáo: ${escape(report.report_id)}</p>
    <p>${escape(report.summary)}</p><h2>Chỉ số chính</h2>
    <table><thead><tr><th>Chỉ số</th><th>Giá trị</th><th>Thay đổi</th></tr></thead><tbody>${(report.kpis || []).map((kpi) => `<tr><td>${escape(kpi.label)}</td><td>${escape(kpi.value)}</td><td>${!('change' in kpi) || kpi.change == null ? '—' : `${escape(kpi.change)}%`}</td></tr>`).join('')}</tbody></table>
    ${charts}<h2>Điểm đáng chú ý</h2>${list(report.highlights?.map((item) => (typeof item === 'string' ? item : item.text)))}<h2>Giới hạn dữ liệu</h2>${list(report.caveats)}
    <h2>Nguồn dữ liệu</h2>${list(report.citations?.map((citation) => `${citation.title}${citation.version ? ` · ${citation.version}` : ''}: ${citation.content || ''}`))}
    </body></html>`;
}
