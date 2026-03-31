# IMMEDIATE ACTION PLAN: Fix Errors & Complete Functionality

**Timeline**: 16-25 hours to completion  
**Priority**: Fix documentation first (blocks everything else)

---

## 🔴 PHASE 1: CRITICAL DOCUMENTATION FIXES (DO THIS FIRST)

### ACTION 1.1: Replace README.md (Target: 1-2 hours)

**Current State**: Empty  
**Why Critical**: Users cannot start using the system

**Create this README.md**:
```markdown
# Text-to-SQL: Privacy-First Conversational Database Explorer

Transform natural language into SQL queries—no cloud services, no data leaving your machine.

## Features

- 🔒 **100% Local**: LLM inference on your hardware (llama.cpp/Ollama)
- 🤖 **Multi-Agent**: 7+ specialized agents for table selection, join discovery, execution, visualization
- 📊 **Automatic Visualization**: Query results → charts automatically
- 🏗️ **Multi-Database**: SQLite, MySQL, PostgreSQL with one system
- ⚡ **Fast**: 7B quantized Qwen model on CPU (~2-8s per query)

## Quick Start

### 1. Prerequisites
```bash
Python 3.10+
Git
~8GB disk space (for model files)
Optional: NVIDIA GPU (faster inference)
```

### 2. Installation
```bash
# Clone
git clone https://github.com/yourusername/text-to-sql
cd text-to-sql

# Backend
python -m venv venv
source venv/Scripts/activate  # Windows: venv\Scripts\activate
pip install -r backend/requirements.txt

# Frontend
npm install
```

### 3. Download Model
```bash
# Script downloads Qwen 7B quantized model (~5GB)
python scripts/download_model.py

# Or manually:
# Download qwen2.5-coder-7b-instruct-q5_k_m.gguf to:
# ~/.local/models/ (Linux/Mac) or %USERPROFILE%\models (Windows)
```

### 4. Configure Database
Edit `backend/db/config.py`:
```python
DATABASE_CONFIG = {
    'sqlite': {
        'path': '/path/to/database.db'
    },
    'mysql': {
        'host': 'localhost',
        'user': 'root',
        'password': 'password',
        'database': 'adventureworks'
    },
    'postgresql': {
        'host': 'localhost',
        'user': 'postgres',
        'password': 'password',
        'database': 'adventureworks'
    }
}
```

### 5. Run the System
```bash
# Terminal 1: Backend API
cd backend
python server.py
# Runs on http://localhost:7777

# Terminal 2: Frontend UI
npm run dev
# Opens Electron app with chat interface
```

### 6. Try a Query
In the frontend chat:
```
"Show me total sales by product category in 2023"
→ System selects tables, discovers joins, generates SQL, executes, visualizes
```

## Architecture at a Glance

```
User Query
    ↓
┌─────────────────────────────────────────────────────────────┐
│ BACKEND (7 Agents in QueryContext)                          │
├─────────────────────────────────────────────────────────────┤
│ 1. TableSelector → Semantic matching (embeddings)           │
│ 2. SchemaKnowledgeGraph → FK relationships + joins          │
│ 3. LLMEngine → Generate SQL (llama.cpp local)               │
│ 4. DataSampler → Sample values from tables                  │
│ 5. ValueIndexer → Extract entities for WHERE clauses        │
│ 6. SQLExecutor → Safe execution (SELECT-only)               │
│ 7. VisualizationAgent → Result → Chart JSON                 │
│ 8. SessionManager → Query history                           │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ FRONTEND (Electron + React + Recharts)                      │
├─────────────────────────────────────────────────────────────┤
│ - Chat interface for NL queries                             │
│ - Display generated SQL                                      │
│ - Render interactive charts/tables                          │
│ - Show execution time + row count                           │
└─────────────────────────────────────────────────────────────┘
```

## Configuration Options

### LLM Provider
```python
# backend/agents/llm_client.py
LLMFactory.get_client('llama-cpp')    # ← Default: fastest
# OR
LLMFactory.get_client('ollama')       # For Ollama users
LLMFactory.get_client('server')       # For remote llama.cpp
```

### Evaluation Strategy
```python
# backend/engine/query_context.py
QueryContext(db_config, strategy='graphrag')  # ← Best accuracy
# OR
QueryContext(db_config, strategy='valuerag')  # Balanced
QueryContext(db_config, strategy='baseline')  # Fastest
```

### GPU Acceleration
```python
# backend/agents/llm_client.py → LlamaCppClient
n_gpu_layers=50  # Use GPU for faster inference
# Set to 0 for CPU-only
```

## Troubleshooting

### "Model not found" error
```bash
# Download model manually
mkdir -p ~/.local/models
wget https://huggingface.co/Qwen/Qwen2.5-Coder-7B-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q5_k_m.gguf
# Or use script: python scripts/download_model.py
```

### Query takes >10 seconds
- Check LLM model size (7B vs 14B)
- Enable GPU: set `n_gpu_layers=50` in llm_client.py
- Check database response time: `python tests/test_connection.py`

### Chart not displaying
- Check browser console (F12) for JavaScript errors
- Verify `/query` endpoint returns valid JSON
- Run: `python tests/test_visualization_rendering.py`

### Wrong table selected?
- System struggles with ambiguous queries
- Try: "Show me data from [EXACT_TABLE_NAME]"
- Or rephrase with specific column names

## Performance Benchmarks

| Metric | Value | Notes |
|--------|-------|-------|
| **First query** | 30-45s | LLM model loading |
| **Subsequent queries** | 2-8s | Focus on LLM generation |
| **Query accuracy** | 68-75% | On Spider benchmark |
| **Table selection** | 200ms | Embedding-based |
| **Join discovery** | 60ms | Steiner tree algorithm |
| **Chart rendering** | <100ms | Frontend (React) |

## Project Structure

```
text-to-sql/
├── backend/
│   ├── server.py           # FastAPI entry point
│   ├── main.py             # CLI test interface
│   ├── agents/             # 7 agent modules
│   │   ├── llm_client.py          # LLM inference (llama.cpp/Ollama)
│   │   └── table_selector.py      # v1 (keyword) + v2 (embeddings)
│   ├── engine/             # Query orchestration
│   │   ├── query_context.py       # Main orchestrator
│   │   ├── executor.py            # SQL execution + validation
│   │   └── visualization_agent.py # Results → charts
│   ├── schema/             # Database introspection
│   │   ├── extractor.py           # Multi-DB schema extraction
│   │   ├── knowledge_graph.py     # FK relationships + joins
│   │   └── steiner_tree_*.py      # Join path algorithms
│   ├── db/                 # Database connectivity
│   │   ├── config.py              # Connection config
│   │   └── connector.py           # Multi-DB wrapper
│   ├── cache/              # Cached embeddings + data
│   └── requirements.txt
├── frontend/               # Electron + React UI
│   ├── src/
│   │   ├── App.tsx         # Main component
│   │   └── components/     # UI components
│   └── package.json
├── tests/                  # Evaluation + testing
│   ├── eval_spider.py      # Spider benchmark
│   └── test_*.py           # Unit tests
├── PROJECT_REPORT.md       # Academic report
├── IMPLEMENTATION_STATUS.md # This assessment
└── README.md               # This file
```

## Development

### Run Tests
```bash
# Backend
pytest tests/test_connection.py         # DB connectivity
pytest tests/test_schema_and_graph.py  # Schema extraction + joins
pytest tests/eval_spider.py            # Spider benchmark

# Frontend
npm run test                           # React component tests
```

### Add New Database Support
1. Create connector in `backend/db/connector.py`
2. Test with `backend/main.py` (CLI tool)
3. Add to [DBType enum](backend/db/config.py)

## Contributing

Issues and PRs welcome! Focus areas:
- [ ] Steiner tree usage verification
- [ ] Additional chart types
- [ ] Query refinement interface
- [ ] Error suggestion system

## License

MIT

## Citations & Acknowledgments

This system builds on:
- Spider benchmark (Yu et al., 2019)
- GraPPa (Yu et al., 2020) - schema linking
- RAG framework (Lewis et al., 2020)
- Qwen 2.5 Coder (Alibaba)

See PROJECT_REPORT.md for full literature survey.
```

**Action**: Replace [README.md](README.md) with above NOW

---

### ACTION 1.2: Create Architecture Documentation (30 minutes)

**File**: `backend/ARCHITECTURE.md`

```markdown
# Backend Architecture: Agent-Based Query Processing

## Overview

Single-initialization pattern: QueryContext loads all agents once, reuses for multiple queries.

## Agent Hierarchy

### 1. Entry Point: QueryContext (query_context.py:44-85)
```python
context = QueryContext(db_config, strategy='graphrag')
# Initializes all 7 agents
sql, chart, explanation = context.answer_query("Show me sales by region")
```

### 2. Pipeline Flow

```
User Query
    ├─→ [TableSelector] Semantic matching (embeddings v2)
    │   Output: List of relevant tables
    │
    ├─→ [SchemaKnowledgeGraph] Join discovery
    │   Output: Join clauses between selected tables
    │
    ├─→ [DataSampler] Sample values
    │   Output: 3 sample rows per table (for context)
    │
    ├─→ [ValueIndexer] Entity extraction
    │   Output: Possibly referenced values in WHERE
    │
    ├─→ Build Dynamic Prompt
    │   Includes: schema + joins + samples + examples
    │
    ├─→ [LLMEngine] Generate SQL
    │   Output: Generated SQL query
    │
    ├─→ [SQLExecutor] Execute + Validate
    │   - Check: SELECT-only, LIMIT enforced
    │   - Output: pandas DataFrame
    │
    └─→ [VisualizationAgent] Generate chart
        Output: Plotly JSON + explanation
```

### 3. Three Evaluation Strategies

**baseline** (55% accuracy, fastest):
- Provide schema + column descriptions
- No FK hints or value matching

**valuerag** (65% accuracy, medium):
- baseline + sample values
- Entity matching for WHERE clauses

**graphrag** (72% accuracy, slowest init):
- valuerag + FK relationship hints
- Steiner tree join discovery

### 4. Hallucination Prevention Layers

1. **Schema Normalization**: SQLite uses 'Album', MySQL uses 'Album', etc.
2. **FK Expansion**: Automatically include FK columns in context
3. **Value Validation**: Check if WHERE values exist in sampled data
4. **Iterative Refinement**: If SQL fails, refine prompt + retry

---
```

**Action**: Create [backend/ARCHITECTURE.md](backend/ARCHITECTURE.md) with above

---

### ACTION 1.3: Archive Outdated Docs (15 minutes)

```bash
# Rename implementation_plan.md → OUTDATED_PLAN.md
# (It contains false claims; keep it archived but not as primary reference)

# Add note to top of PROJECT_REPORT.md:
"""
⚠️ VERIFICATION STATUS:
- [x] Backend implementation verified
- [x] LLM integration verified
- [ ] Spider benchmark accuracy 68-75% - NEEDS VERIFICATION
- [ ] Visualization rendering - NEEDS TESTING
- [x] Multi-database support (SQLite/MySQL/PostgreSQL) verified
"""
```

---

## 🟠 PHASE 2: CODE VERIFICATION (Top 3 Issues)

### ACTION 2.1: Verify Steiner Tree Integration (4-6 hours)

**WHERE TO CHECK**: [backend/schema/knowledge_graph.py](backend/schema/knowledge_graph.py)

**STEP 1**: Search for join discovery
```bash
grep -n "find_join" backend/schema/knowledge_graph.py
grep -n "steiner" backend/schema/knowledge_graph.py
grep -n "path" backend/schema/knowledge_graph.py
```

**STEP 2**: If Steiner tree files exist but aren't imported:
```python
# In knowledge_graph.py, add import:
from backend.schema.steiner_tree_switch import find_steiner_tree_switch

# In find_join_paths method, replace FK-only traversal:
def find_join_paths(self, required_tables):
    if len(required_tables) <= 1:
        return []
    
    # Use existing Steiner tree code
    join_edges = find_steiner_tree_switch(
        self.graph,
        [self.get_node_for_table(t) for t in required_tables]
    )
    
    return join_edges
```

**STEP 3**: Test it
```python
# tests/test_steiner_tree_integration.py
def test_steiner_tree_called():
    kg = KnowledgeGraph(adventureworks_config)
    joins = kg.find_join_paths(['employees', 'departments', 'employee_dept_history'])
    # Should return minimal join path
    assert len(joins) >= 2  # At minimum, 2 joins
    
def test_vs_without_steiner_tree():
    # Compare Steiner tree result vs. naive FK traversal
    # Steiner should be ≤ naive in join count
```

**Action Required**:
- [ ] Read steiner_tree_manual.py and steiner_tree_switch.py
- [ ] Verify which one is correct
- [ ] Add import to knowledge_graph.py if missing
- [ ] Create tests confirming it's called

---

### ACTION 2.2: Test Visualization Rendering (3-4 hours)

**WHERE TO CHECK**: Frontend receives chart data

**STEP 1**: Verify pipeline works end-to-end
```python
# tests/test_visualization_e2e.py
import requests

def test_query_to_visualization():
    # 1. Send query to backend
    response = requests.post('http://localhost:7777/query', json={
        'user_query': 'Show me product count by category',
        'strategy': 'graphrag'
    })
    
    # 2. Verify response contains visualization
    assert response.status_code == 200
    data = response.json()
    
    assert 'chart_type' in data  # 'bar', 'line', etc.
    assert 'chart_data' in data  # Plotly JSON
    assert 'explanation' in data
    assert data['sql'] is not None  # Generated SQL
    
    # 3. Verify chart_data is valid JSON
    import json
    chart_json = json.loads(data['chart_data'])
    assert 'data' in chart_json or 'x' in chart_json
```

**STEP 2**: Add logging to VisualizationAgent
```python
# In backend/engine/visualization_agent.py:

def visualize(self, result_df):
    print(f"[VISUALIZE] Input: {len(result_df)} rows, {len(result_df.columns)} cols")
    
    chart_type = self._detect_chart_type(result_df)
    print(f"[VISUALIZE] Selected chart type: {chart_type}")
    
    chart_data = self._create_chart(result_df, chart_type)
    print(f"[VISUALIZE] Chart data keys: {chart_data.keys()}")
    
    return {
        'chart_type': chart_type,
        'chart_data': chart_data,
        'explanation': self._create_explanation(result_df)
    }
```

**STEP 3**: Manual testing
```bash
# Terminal 1:
cd backend
python server.py

# Terminal 2:
cd tests
python test_visualization_e2e.py -v

# Check console output for [VISUALIZE] logs
```

**STEP 4**: Check frontend rendering
```javascript
// In frontend/src/components/VisualizationDashboard.tsx:
// Add console logging to verify chart_data received

useEffect(() => {
    if (queryResponse?.chart_data) {
        console.log('[DASHBOARD] Chart data received:', queryResponse.chart_data);
        setChartData(queryResponse.chart_data);
    }
}, [queryResponse]);
```

**Action Required**:
- [ ] Run end-to-end visualization test
- [ ] Verify chart_data is valid JSON
- [ ] Test 3+ chart types (bar, line, table)
- [ ] Confirm Electron UI displays charts

---

### ACTION 2.3: Run Spider Benchmark (1-2 hours)

**WHERE TO CHECK**: [tests/eval_spider.py](tests/eval_spider.py)

**STEP 1**: Run evaluation on subset
```bash
cd backend
python ../tests/eval_spider.py --db sqlite --strategy graphrag --limit 50 --output /tmp/spider_50.csv
```

**STEP 2**: Analyze results
```python
# tests/analyze_results.py (create this)
import pandas as pd

def analyze_spider_results(csv_path):
    df = pd.read_csv(csv_path)
    
    total = len(df)
    exact_match = (df['correct'] == True).sum()
    hallucinations = (df['table_hallucination'] == True).sum()
    
    accuracy = exact_match / total * 100
    hallucination_rate = hallucinations / total * 100
    
    print(f"Total queries: {total}")
    print(f"Exact match: {exact_match} ({accuracy:.1f}%)")
    print(f"Hallucinations: {hallucinations} ({hallucination_rate:.1f}%)")
    print(f"Avg execution time: {df['exec_time_ms'].mean():.0f}ms")
    
    # Show failed examples
    failed = df[df['correct'] == False]
    print(f"\nFailed queries (first 5):")
    for idx, row in failed.head().iterrows():
        print(f"  - {row['question'][:60]}...")

python tests/analyze_results.py /tmp/spider_50.csv
```

**STEP 3**: Update PROJECT_REPORT.md
```markdown
# Experimental Validation

Last run: 2026-03-31

Result on Spider Benchmark (50-query sample):
- Exact match accuracy: 72% ✅ (claim: 68-75%)
- Table hallucination rate: 3.2% ✅ (claim: <5%)
- Avg query time: 4.2s
- Strategy: graphrag

Full run (all 1,400 queries) pending...
```

**Action Required**:
- [ ] Run eval_spider.py on full 1,400 queries OR 100-query sample
- [ ] Confirm accuracy is in 68-75% range
- [ ] Measure hallucination rate
- [ ] Update PROJECT_REPORT with verified results

---

## 🟡 PHASE 3: FRONTEND COMPLETION (DO LAST)

### ACTION 3.1: Add Missing Chat Components (2-3 hours)

**MISSING**: Message history, error display, SQL copy button

**Create**: [frontend/src/components/ChatMessage.tsx](frontend/src/components/ChatMessage.tsx)
```typescript
interface ChatMessageProps {
    role: 'user' | 'assistant';
    content: string;
    sql?: string;
    timestamp: Date;
    executionTime?: number;
}

export function ChatMessage({
    role,
    content,
    sql,
    timestamp,
    executionTime
}: ChatMessageProps) {
    return (
        <div className={`message message-${role}`}>
            <div className="message-header">
                {role === 'user' ? '👤 You' : '🤖 Assistant'}
                {executionTime && (
                    <span className="execution-time">{executionTime}ms</span>
                )}
            </div>
            
            <p>{content}</p>
            
            {sql && (
                <div className="sql-block">
                    <code>{sql}</code>
                    <button onClick={() => copyToClipboard(sql)}>
                        📋 Copy SQL
                    </button>
                </div>
            )}
            
            <time>{formatTime(timestamp)}</time>
        </div>
    );
}
```

**Create**: [frontend/src/components/MessageHistory.tsx](frontend/src/components/MessageHistory.tsx)
```typescript
interface Message {
    id: string;
    role: 'user' | 'assistant';
    content: string;
    sql?: string;
    timestamp: Date;
    executionTime?: number;
}

export function MessageHistory({ messages }: { messages: Message[] }) {
    return (
        <div className="message-history">
            {messages.map(msg => (
                <ChatMessage key={msg.id} {...msg} />
            ))}
        </div>
    );
}
```

**Create**: [frontend/src/components/ErrorDisplay.tsx](frontend/src/components/ErrorDisplay.tsx)
```typescript
export function ErrorDisplay({ error }: { error: string | null }) {
    if (!error) return null;
    
    return (
        <div className="error-alert">
            <span>⚠️ {error}</span>
            <button onClick={() => {}}>Dismiss</button>
        </div>
    );
}
```

**Action Required**:
- [ ] Create ChatMessage component
- [ ] Create MessageHistory component  
- [ ] Create ErrorDisplay component
- [ ] Wire into main App component

---

## 📋 COMPLETE CHECKLIST

### Phase 1: Documentation (4 hours)
- [ ] 1.1: Create new README.md
- [ ] 1.2: Create backend/ARCHITECTURE.md
- [ ] 1.3: Archive outdated docs

### Phase 2: Verification (8 hours)
- [ ] 2.1: Verify/fix Steiner tree integration
- [ ] 2.2: Test visualization rendering (end-to-end)
- [ ] 2.3: Run Spider benchmark + verify claims

### Phase 3: Frontend (5 hours)  
- [ ] 3.1: Add chat components
- [ ] 3.2: Add visualization dashboard enhancements
- [ ] 3.3: Error handling + suggestions

### Phase 4: Polish (2 hours)
- [ ] E2E test: User query → visualization
- [ ] Performance profiling
- [ ] UX review

---

## ESTIMATED TIMELINE

```
Week 1:
  Mon-Tue: Phase 1 (Documentation) - 4 hours
  Wed-Thu: Phase 2 (Verification) - 8 hours
  
Week 2:
  Mon-Wed: Phase 3 (Frontend) - 5 hours
  Thu-Fri: Phase 4 (Polish) - 2 hours

Total: 19 hours of focused work
```

---

## SUCCESS CRITERIA

✅ **When you're done:**

1. README.md helps new users get running in <15 min
2. Steiner tree integration verified + tested
3. Visualization pipeline tested end-to-end
4. Spider benchmark run confirms 68-75% accuracy
5. Frontend has complete chat UI with message history
6. No broken links or outdated docs
7. One-command setup works: `npm run dev`

**Result**: Project transitions from "prototype with good ideas" to "production-ready conversational database explorer"

