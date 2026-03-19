# tests/test_visualization_agent.py
"""
Comprehensive tests for the visualization_agent module.

Covers all 7 public functions and all chart-type selection paths.
"""

import sys
from pathlib import Path

# Ensure project root is on sys.path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
import pandas as pd

from backend.engine.visualization_agent import (
    create_dataframe,
    analyze_dataframe,
    select_chart_type,
    prepare_chart_data,
    generate_visualization,
    generate_explanation,
    visualize_sql_result,
)


# ── 1. create_dataframe ──────────────────────────────────────────────

class TestCreateDataframe:
    def test_basic(self):
        df = create_dataframe(["a", "b"], [[1, 2], [3, 4]])
        assert list(df.columns) == ["a", "b"]
        assert len(df) == 2

    def test_empty_rows(self):
        df = create_dataframe(["x"], [])
        assert len(df) == 0
        assert list(df.columns) == ["x"]

    def test_raises_on_empty_columns(self):
        with pytest.raises(ValueError):
            create_dataframe([], [[1]])

    def test_raises_on_none_rows(self):
        with pytest.raises(ValueError):
            create_dataframe(["a"], None)


# ── 2. analyze_dataframe ─────────────────────────────────────────────

class TestAnalyzeDataframe:
    def test_time_column(self):
        df = pd.DataFrame({"year": [2021, 2022], "sales": [100, 200]})
        info = analyze_dataframe(df)
        assert info["year"] == "time"
        assert info["sales"] == "numeric"

    def test_categorical_column(self):
        df = pd.DataFrame({"product": ["A", "B"], "count": [5, 10]})
        info = analyze_dataframe(df)
        assert info["product"] == "categorical"
        assert info["count"] == "numeric"

    def test_date_keyword(self):
        df = pd.DataFrame({"created_date": ["2021-01-01"], "value": [42]})
        info = analyze_dataframe(df)
        assert info["created_date"] == "time"

    def test_month_keyword(self):
        df = pd.DataFrame({"month": ["Jan", "Feb"], "revenue": [1, 2]})
        info = analyze_dataframe(df)
        assert info["month"] == "time"


# ── 3. select_chart_type ─────────────────────────────────────────────

class TestSelectChartType:
    def test_time_numeric_gives_line(self):
        df = pd.DataFrame({"year": [2021, 2022], "sales": [100, 200]})
        info = {"year": "time", "sales": "numeric"}
        assert select_chart_type(df, info) == "line"

    def test_categorical_numeric_gives_bar(self):
        df = pd.DataFrame({"product": ["A", "B"], "count": [5, 10]})
        info = {"product": "categorical", "count": "numeric"}
        assert select_chart_type(df, info) == "bar"

    def test_single_numeric_gives_histogram(self):
        df = pd.DataFrame({"score": [1, 2, 3, 4, 5]})
        info = {"score": "numeric"}
        assert select_chart_type(df, info) == "histogram"

    def test_two_numerics_gives_scatter(self):
        df = pd.DataFrame({"height": [170, 180], "weight": [65, 80]})
        info = {"height": "numeric", "weight": "numeric"}
        assert select_chart_type(df, info) == "scatter"

    def test_categorical_distribution_gives_pie(self):
        df = pd.DataFrame({"status": ["active", "inactive"]})
        info = {"status": "categorical"}
        assert select_chart_type(df, info) == "pie"


# ── 4. prepare_chart_data ────────────────────────────────────────────

class TestPrepareChartData:
    def test_line_chart_data(self):
        df = pd.DataFrame({"year": [2021, 2022], "sales": [100, 200]})
        data = prepare_chart_data(df, "line")
        assert data["labels"] == [2021, 2022]
        assert data["values"] == [100, 200]

    def test_bar_chart_data(self):
        df = pd.DataFrame({"product": ["A", "B"], "count": [5, 10]})
        data = prepare_chart_data(df, "bar")
        assert data["labels"] == ["A", "B"]
        assert data["values"] == [5, 10]

    def test_pie_chart_data(self):
        df = pd.DataFrame({"category": ["X", "Y"], "amount": [30, 70]})
        data = prepare_chart_data(df, "pie")
        assert data["labels"] == ["X", "Y"]
        assert data["values"] == [30, 70]

    def test_scatter_chart_data(self):
        df = pd.DataFrame({"height": [170, 180], "weight": [65, 80]})
        data = prepare_chart_data(df, "scatter")
        assert data["x"] == [170, 180]
        assert data["y"] == [65, 80]

    def test_table_fallback(self):
        df = pd.DataFrame({"a": [1], "b": [2], "c": [3], "d": [4]})
        data = prepare_chart_data(df, "table")
        assert "columns" in data
        assert "rows" in data


# ── 5. generate_visualization ────────────────────────────────────────

class TestGenerateVisualization:
    def test_line_figure(self):
        df = pd.DataFrame({"year": [2021, 2022], "sales": [100, 200]})
        fig = generate_visualization(df, "line")
        assert fig is not None

    def test_bar_figure(self):
        df = pd.DataFrame({"product": ["A", "B"], "count": [5, 10]})
        fig = generate_visualization(df, "bar")
        assert fig is not None

    def test_pie_figure(self):
        df = pd.DataFrame({"category": ["X", "Y"], "amount": [30, 70]})
        fig = generate_visualization(df, "pie")
        assert fig is not None

    def test_scatter_figure(self):
        df = pd.DataFrame({"h": [170, 180], "w": [65, 80]})
        fig = generate_visualization(df, "scatter")
        assert fig is not None

    def test_histogram_figure(self):
        df = pd.DataFrame({"score": [1, 2, 3, 4, 5]})
        fig = generate_visualization(df, "histogram")
        assert fig is not None

    def test_table_returns_none(self):
        df = pd.DataFrame({"a": [1]})
        fig = generate_visualization(df, "table")
        assert fig is None


# ── 6. generate_explanation ──────────────────────────────────────────

class TestGenerateExplanation:
    def test_line_explanation(self):
        df = pd.DataFrame({"year": [2021], "sales": [100]})
        exp = generate_explanation("line", df)
        assert "sales" in exp and "year" in exp

    def test_bar_explanation(self):
        df = pd.DataFrame({"product": ["A"], "count": [5]})
        exp = generate_explanation("bar", df)
        assert "count" in exp and "product" in exp

    def test_pie_explanation(self):
        df = pd.DataFrame({"category": ["X"], "amount": [30]})
        exp = generate_explanation("pie", df)
        assert "category" in exp

    def test_scatter_explanation(self):
        df = pd.DataFrame({"h": [170], "w": [65]})
        exp = generate_explanation("scatter", df)
        assert "h" in exp and "w" in exp

    def test_histogram_explanation(self):
        df = pd.DataFrame({"score": [1]})
        exp = generate_explanation("histogram", df)
        assert "score" in exp


# ── 7. visualize_sql_result (full pipeline) ──────────────────────────

class TestVisualizeSqlResult:
    def test_spec_example(self):
        """Exact example from the specification."""
        columns = ["year", "sales"]
        rows = [[2021, 12000], [2022, 18000], [2023, 24000]]

        result = visualize_sql_result(columns, rows)

        assert result["chart_type"] == "line"
        assert result["chart_data"]["labels"] == [2021, 2022, 2023]
        assert result["chart_data"]["values"] == [12000, 18000, 24000]
        assert result["figure"] is not None
        assert "sales" in result["explanation"]
        assert "year" in result["explanation"]

    def test_bar_pipeline(self):
        columns = ["department", "headcount"]
        rows = [["Engineering", 50], ["Marketing", 30], ["Sales", 40]]

        result = visualize_sql_result(columns, rows)
        assert result["chart_type"] == "bar"
        assert result["figure"] is not None

    def test_scatter_pipeline(self):
        columns = ["height", "weight"]
        rows = [[170, 65], [175, 72], [180, 80]]

        result = visualize_sql_result(columns, rows)
        assert result["chart_type"] == "scatter"
        assert result["figure"] is not None

    def test_histogram_pipeline(self):
        columns = ["score"]
        rows = [[85], [90], [78], [92], [88]]

        result = visualize_sql_result(columns, rows)
        assert result["chart_type"] == "histogram"
        assert result["figure"] is not None

    def test_graceful_fallback_on_bad_input(self):
        """Pipeline should not crash; falls back to table."""
        result = visualize_sql_result([], [])
        assert result["chart_type"] == "table"
        assert result["explanation"] == "The data is displayed as a table."
