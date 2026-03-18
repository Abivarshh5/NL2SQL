# Text-to-SQL Implementation Status & Update Plan

# 🧠 RAM & Memory Guide (How it works)

When you run an LLM "locally," the model must be copied from your **SSD** into your **RAM** (Random Access Memory) so the computer can access the data instantly for "thinking."

### **1. How much RAM do you actually need?**

| Model Size | Quantization | Model File Size | **Minimum RAM Recommended** |
| :--- | :--- | :--- | :--- |
| Qwen 7B | **Q4_K_M** | ~4.7 GB | **8 GB RAM** |
| Qwen 7B | **Q8_0** | ~7.7 GB | **16 GB RAM** |
| Qwen 32B | **Q4_K_M** | ~20 GB | **32 GB RAM** |

### **2. What if your RAM capacity is "too low"?**
- **"Swapping":** If you have 8GB RAM and try to run the 7.7GB **Q8_0** model, Windows will move parts of the model back and forth to your SSD constantly. This makes it **10x to 50x slower** (hitting 2-5 minutes per query).
- **Crashing:** If both your RAM and your SSD "swap" file are full, the Python script will simply crash with an `Out of Memory` error.

### **3. Understanding "Model Loading" (The First Query Delay)**
- **Cold Boot:** The very first question you ask takes longer (**10-20s**) because it copies the ~8GB file from your SSD to your RAM.
- **Warm Boot:** Every question *after* the first one is instant to start because the model "stays" in your RAM as long as the script is running.

### **4. Final Recommendation based on your PC:**
- **If you have 16GB RAM:** You can safely run the **7B-Instruct-Q8_0** model (it uses 8GB, leaving 8GB for Windows/VS Code).
- **If you have 8GB RAM:** Use the **7B-Instruct-Q5_K_M** model. It is smaller (**~5GB**) and will leave enough room for your computer to breathe.

---

# ⚡ Performance & Inference Speed (GGUF Benchmarks)

If your goal is **30 to 45 seconds** per query, you are in a great position! Even the highest quality models run much faster than that on modern hardware.

### **1. Estimated Time per Query (Inference)**

| Model Size | Quantization | Est. Time (CPU) | Est. Time (GPU/CUDA) | Recommended? |
| :--- | :--- | :--- | :--- | :--- |
| **Qwen 7B** | **Q8_0** | 10 - 20 seconds | **2 - 5 seconds** | ✅ **BEST** (Fits your 45s limit easily) |
| **Qwen 32B** | **Q4_K_M** | 40 - 60 seconds | **10 - 15 seconds** | ⚠️ Only if you have 16GB VRAM |
| **Qwen 72B** | **Q3_K_L** | 3 - 5 minutes | 30 - 60 seconds | ❌ Too slow / too large |

### **2. Why it fits your 45s limit:**
- **In-process Inference:** No network delay like Ollama or OpenAI.
- **Short SQL Length:** SQL queries are only 50-200 tokens. The model doesn't have to write a long text, which is what usually makes it take long.
- **Efficiency:** The `Q8_0` (8-bit) model is exceptionally fast for its quality.

### **3. Does anything make it slower?**
1. **First Load:** The very first query of the session will take ~10-15 seconds longer to read the ~8GB model from your SSD to RAM.
2. **Context Window:** If you have 50 tables, it takes longer. Our **TableSelector** prevents this by only picking 3-5 relevant tables.

### **Final Verdict:**
Go with **Qwen2.5-Coder-7B-Instruct-Q8_0**. 
- It is **5x to 10x faster** than your 45-second limit.
- Accurate enough for research.
- Leaves "room" in your 45s limit for **ValueRAG** (scanning DB) and **GraphRAG** (computing joins).

---

## Current Codebase State

### ✅ Implemented & Working

#### 1. **llama.cpp LLM Integration** (`backend/agents/llm_client.py`)
- `LlamaCppClient` class fully functional
- Model: `qwen2.5-coder-7b-instruct-q5_k_m.gguf` (GGUF quantization)
- Uses `llama-cpp-python` library for local inference
- Faster cold start than Ollama (no separate server process needed)
- Supports GPU offloading via `n_gpu_layers` parameter
- Default path: `C:\Users\avant\models\qwen2.5-coder-7b-instruct-q5_k_m.gguf`
- Three alternative implementations also present: `OllamaClient`, `LlamaServerClient`

#### 2. **Three Evaluation Strategies** (`backend/engine/query_context.py`)
All three strategies share the same pipeline with different prompting approaches:

**a) baseline**
- Standard keyword + semantic table selection (V1 + V2 union)
- Steiner tree join path computation from Knowledge Graph
- Compact schema format in prompt
- Standard join hints as SQL comments
- No extra optimization

**b) valuerag** (Value-aware Retrieval Augmented Generation)
- Same as baseline, but includes `ValueIndexer` hints
- `ValueIndexer` scans DB for descriptive string values
- Targets columns matching patterns: name, title, label, category, type, genre, artist, track, band, city, country
- Only indexes string-type columns
- Hints provided in prompt: actual values found in DB (e.g., Status values, Country names)
- Helps LLM use correct literal values in WHERE clauses

**c) graphrag** (Graph RAG)
- Same as baseline, but formats schema & joins as graph topology
- Schema lines prefixed with `Node [TableName]:` instead of just `TableName:`
- Join hints formatted as `Edge: JOIN source ON condition` instead of raw SQL
- Emphasizes graph structure to LLM

#### 3. **Value Indexer** (`backend/value_indexer.py`)
- Lightweight entity extraction for ValueRAG strategy
- Scans schema extractor results for string columns
- Builds index mapping values → (table, column) locations
- `get_hint(question)` returns relevant entity values based on question keywords
- Integrated into `QueryContext.initialize()`

#### 4. **Testing Infrastructure** (`tests/eval_spider.py`)
- Command-line argument: `--strategy baseline|valuerag|graphrag`
- Execution-based evaluation (SQL result set matching)
- Handles 30+ Spider databases
- Avoids re-initialization overhead by grouping questions by database
- Results saved to `results/spider_results_baseline.csv`, `...valuerag.csv`, `...graphrag.csv`

#### 5. **Schema & Knowledge Graph Engine**
- `SchemaExtractor`: Full extraction with cross-DB support
- `SchemaKnowledgeGraph`: NetworkX-based join path computation (Steiner tree)
- `DataSampler`: Intelligent row/value sampling for prompt inclusion
- `TableSelector`: Dual-mode (keyword V1 + semantic V2) with union
- `SQLExecutor`: Safe read-only query execution with auto LIMIT

---

## ⚠️ Issues Requiring Updates

### Code Issues (Need Fixes)

| File | Line(s) | Issue | Fix |
|------|---------|-------|-----|
| `backend/main.py` | 67 | `provider="ollama"` hardcoded | Change to `provider="llama_cpp"` |
| `tests/eval_spider.py` | (searchable around line 85) | `provider="ollama"` in LLM factory | Change to `provider="llama_cpp"` |
| `tests/adventureworks_eval.py` | (line 85-89) | Same Ollama reference | Change to `provider="llama_cpp"` |

### Documentation Issues (Need Updates)

| File | Section | Issue | What Should Change |
|------|---------|-------|-------------------|
| `docs/pipeline_stages.md` | Stage 4 (LLM SQL Generation) | Describes Ollama server on localhost:11434, Gemma 3 model | Update to llama.cpp architecture, GGUF model, local inference without server |
| `implementation_plan.md` | Entire document | Outdated (pre-llama.cpp, no strategies, incomplete status) | Add llama.cpp, document three strategies, update next steps, mark table selector/prompt builder as implemented |

---

## Architecture Differences: Ollama vs llama.cpp

### Ollama (Previous)
```
User Question → Prompt Assembly → [Network: localhost:11434] → Ollama Server 
  → Gemma3 Inference → SQL Response
```
- Separate process/service
- Network call (even if local)
- Model: gemma3:latest (7B or larger)
- Plus side: Server can stay warm between requests
- Minus: Extra process to manage, setup complexity

### llama.cpp (Current)
```
User Question → Prompt Assembly → LlamaCppClient (in-process) 
  → llama-cpp-python → GGUF Model → SQL Response
```
- In-process inference
- No network overhead
- Model: qwen2.5-coder-7b-instruct-q5_k_m.gguf (7B, quantized)
- Plus side: Simpler setup, faster iteration, direct Python API
- Minus: Slower first inference (model load), ties up Python process

---

## Three-Strategy Ablation Study (For Paper)

### Hypothesis
- **Baseline**: Provides solid foundation. Expected ~Y% accuracy on Spider.
- **ValueRAG**: Adding literal value hints should improve accuracy on queries with specific WHERE clause values. Expected +X% over baseline.
- **GraphRAG**: Emphasizing join structure might help with multi-table queries. Expected +Z% over baseline.

### Evaluation Dataset
- Spider benchmark: 1,000+ complex SQL questions across 200+ databases
- Currently tested: 30 questions per strategy (results in `results/spider_results_*.csv`)
- Full benchmark: Need to run all three on 500+ questions for statistical significance

### Current Results Location
```
results/
  spider_results_baseline.csv      # (strategy: "baseline")
  spider_results_valuerag.csv      # (strategy: "valuerag")
  spider_results_graphrag.csv      # (strategy: "graphrag")
  spider_results.csv               # (legacy, unclear strategy)
```

---

## Next Immediate Steps

### 1. **Update Code Defaults** (Code Changes — ~5 min)
**Priority: 🔴 HIGH** — Blocking all tests

**Files to change:**
- `backend/main.py` line ~67
- `tests/eval_spider.py` (inline LLMFactory call)
- `tests/adventureworks_eval.py` line ~85

**Change pattern:**
```python
# OLD
llm_client = LLMFactory.get_client(provider="ollama", model="gemma3:latest")

# NEW
llm_client = LLMFactory.get_client(provider="llama_cpp")
# (uses default model_path from LlamaCppClient.__init__)
```

**Optional enhancement:** Make model_path configurable via environment variable or CLI arg

---

### 2. **Run Full Benchmark (Ablation Study)** (Testing — ~2-4 hours)
**Priority: 🔴 HIGH** — Core work for paper

**Commands:**
```bash
# Baseline: Keyword + semantic table selection + standard schema prompt
python tests/eval_spider.py --strategy baseline --num 500

# ValueRAG: Baseline + entity value hints
python tests/eval_spider.py --strategy valuerag --num 500

# GraphRAG: Baseline + graph topology in prompt
python tests/eval_spider.py --strategy graphrag --num 500
```

**Expected output:**
- Three CSV files with columns: question, gold_sql, predicted_sql, is_correct, time_taken, relevant_tables
- Summary metrics: accuracy (%), average inference time

**Analysis needed:**
- Compare accuracy across strategies
- Identify which strategy performs best on which types of queries
- Analyze false negatives (where did each strategy fail?)

---

### 3. **Improve Value RAG Entity Indexing** (Enhancement — ~1-2 hours)
**Priority: 🟡 MEDIUM** — Can improve accuracy

**Current limitations:**
- Only indexes string columns
- Pattern matching is basic (name, title, category, etc.)
- Does not index numeric ranges or date bounds

**Improvements:**
- Add support for numeric columns (capture value ranges: "BETWEEN X AND Y")
- Add support for date columns (capture date ranges in dataset)
- Improve pattern matching with regex or semantic similarity
- Test if broader indexing helps with "all employees making > $50k" type queries

**Implementation file:** `backend/value_indexer.py`

---

### 4. **Improve Graph RAG Prompt Formatting** (Enhancement — ~1-2 hours)
**Priority: 🟡 MEDIUM** — May improve multi-table queries

**Current approach:**
```
Schema:
Node [Table1]: col1 (TYPE) | col2 (TYPE)
Node [Table2]: col1 (TYPE) | col2 (TYPE)

Join hints (use ONLY if necessary):
  Edge: JOIN Table2 ON Table1.id = Table2.id
```

**Potential improvements:**
- Draw actual ASCII graph art to show structure
- Use directional edges (→) to show FK direction
- Highlight "bridge" tables that connect otherwise disconnected components
- Add node metadata (# rows, # columns) to help LLM scope queries

**Implementation file:** `backend/engine/query_context.py` method `assemble_prompt()`

---

### 5. **Fix Any Failing Tests** (Debugging)
**Priority: 🟡 MEDIUM** — Error handling

**Known issues to check:**
- Does llama.cpp model load correctly? (Verify file path exists)
- Do joins compute correctly for all three strategies? (Check KG output)
- Are SQL results being compared accurately? (Set matching vs order sensitivity)
- Does ValueIndexer work on all DB types (SQLite, MySQL, PostgreSQL)?

**Testing approach:**
- Run single question through each strategy with detailed logging
- Verify SQL generation differs appropriately per strategy
- Check result set matching logic

---

### 6. **Conduct Full Benchmark** (Final Testing — ~6-12 hours)
**Priority: 🟢 LOW** — Final publication step

**Once the above steps are working:**
- Run all 1,000+ Spider questions through all three strategies
- Generate comparison plots: accuracy vs # tables, vs query complexity, vs other metrics
- Document findings for paper

---

## Documentation to Update (3 files)

### File 1: `docs/pipeline_stages.md`
**Section to update:** Stage 4 (Lines 195-207, "LLM SQL Generation")

**Current (Ollama-focused):**
```markdown
- **Technology:** Ollama (local LLM server running on `localhost:11434`), 
  Gemma 3 model, `ollama` Python library, `backoff` library for retry logic.
- **Input:** The system prompt and user prompt from Stage 3.
- **What happens:**
  1. `OllamaClient.generate()` is called...
  2. ...
  3. `ollama.chat(model="gemma3:latest", messages=messages)` sends the request 
     to the locally running Ollama server.
  ...
```

**Should be (llama.cpp-focused):**
```markdown
- **Technology:** llama.cpp (local LLM inference via llama-cpp-python), 
  Qwen2.5-Coder-7B model (GGUF quantized Q5_K_M), supports GPU offloading.
- **Input:** The system prompt and user prompt from Stage 3.
- **What happens:**
  1. `LlamaCppClient.generate()` is called with the user prompt and system prompt.
  2. The method constructs a `messages` list in OpenAI-style chat format.
  3. `llama-cpp-python` runs inference locally in-process (no network call).
  4. The GGUF model is loaded once at initialization; subsequent calls reuse it.
  5. Response is extracted from `response["choices"][0]["message"]["content"]`.
  6. Everything happens **locally** — no external API calls or cloud services.
  7. Optional GPU offloading available via `n_gpu_layers` parameter.
- **Output:** A raw string containing the LLM's generated SQL.
- **File:** `backend/agents/llm_client.py` (class `LlamaCppClient`)
```

**Also add new section after Stage 4:** Strategy Variations (baseline, valuerag, graphrag)

---

### File 2: `implementation_plan.md` 
**Replace entire document** with updated status

**Key sections:**
1. Update "✅ Implemented" section to include llama.cpp, ValueIndexer, three strategies
2. Remove "⏸️ Paused" section (mark as complete)
3. Add "📊 Three Strategies (Ablation Study)" section
4. Add comprehensive "Next Steps" with priority & effort estimation
5. Add "Known Limitations" section

---

### File 3: New file (Optional) `docs/EVALUATION_GUIDE.md`
Could create a new guide for running the three-strategy evaluation:
- How to run each strategy
- How to interpret results
- Tips for benchmarking
- Expected baseline performance

---

## Summary Table

| Component | Status | Code Ready? | Docs Ready? | Tests Pass? |
|-----------|--------|-------------|------------|------------|
| llama.cpp integration | ✅ Working | ✅ Yes | ❌ No (Ollama docs) | ⚠️ Needs update in main.py |
| Three strategies (code) | ✅ Working | ✅ Yes | ❌ No | ✅ Yes |
| Spider benchmark suite | ✅ Working | ✅ Yes | ✅ Yes | ⚠️ Uses Ollama default |
| Value indexing | ✅ Basic | ✅ Yes | ❌ No | ✅ Yes |
| Graph RAG formatting | ✅ Basic | ✅ Yes | ❌ No | ✅ Yes |
| Documentation | ❌ Outdated | N/A | ❌ No | N/A |

---

## Success Criteria

By completion, you should have:

1. ✅ All code defaults using llama.cpp (not Ollama)
2. ✅ Three strategies tested on 500+ Spider questions each
3. ✅ Accuracy comparison plot/table (baseline vs valuerag vs graphrag)
4. ✅ Documentation updated to reflect llama.cpp + strategies
5. ✅ Clear findings for paper (which strategy works best and why)
6. ✅ Performance metrics (inference time, accuracy, precision)
