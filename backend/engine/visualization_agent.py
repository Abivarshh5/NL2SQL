# backend/engine/visualization_agent.py
"""
Visualization Module for Text-to-SQL Results.

Converts SQL query results into meaningful charts and natural-language
explanations.  Uses pandas for data manipulation, plotly for interactive
visualizations, and simple heuristics for chart-type selection.

Public API
----------
visualize_sql_result(columns, rows) -> dict
    End-to-end pipeline that returns chart_type, chart_data, figure, and
    explanation.
"""

import logging
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import plotly.express as px

logger = logging.getLogger(__name__)

# ── Time-related keywords used for column-name heuristics ──────────────
_TIME_KEYWORDS = {"year", "date", "month", "time", "day", "quarter", "week",
                  "period", "timestamp", "datetime", "created", "updated"}


# ───────────────────────────────────────────────────────────────────────
# 1. Convert SQL Results to DataFrame
# ───────────────────────────────────────────────────────────────────────

def create_dataframe(columns: List[str], rows: List[list]) -> pd.DataFrame:
    """Convert raw SQL result columns and rows into a pandas DataFrame.

    Parameters
    ----------
    columns : list[str]
        Column names returned by the SQL query.
    rows : list[list]
        Row data; each inner list corresponds to one result row.

    Returns
    -------
    pd.DataFrame
        A DataFrame with the given columns and rows.

    Raises
    ------
    ValueError
        If *columns* is empty or *rows* is ``None``.
    """
    if not columns:
        raise ValueError("Column list must not be empty.")
    if rows is None:
        raise ValueError("Row data must not be None.")

    try:
        df = pd.DataFrame(rows, columns=columns)
        logger.debug("Created DataFrame with shape %s", df.shape)
        return df
    except Exception as exc:
        logger.error("Failed to create DataFrame: %s", exc)
        raise


# ───────────────────────────────────────────────────────────────────────
# 2. Analyze Data Semantics
# ───────────────────────────────────────────────────────────────────────

def analyze_dataframe(df: pd.DataFrame) -> Dict[str, str]:
    """Infer the semantic type of each column in *df*.

    Semantic types
    ~~~~~~~~~~~~~~
    * ``"time"``        – column name contains a time-related keyword.
    * ``"categorical"`` – string / object dtype.
    * ``"numeric"``     – integer or float dtype.

    Parameters
    ----------
    df : pd.DataFrame

    Returns
    -------
    dict[str, str]
        Mapping of column name → semantic type.
    """
    schema_info: Dict[str, str] = {}

    for col in df.columns:
        col_lower = str(col).lower()

        # Time heuristic (name-based)
        if any(kw in col_lower for kw in _TIME_KEYWORDS):
            schema_info[col] = "time"
        # Categorical
        elif df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
            schema_info[col] = "categorical"
        # Numeric
        elif pd.api.types.is_numeric_dtype(df[col]):
            schema_info[col] = "numeric"
        else:
            schema_info[col] = "categorical"  # safe default

    logger.debug("Column semantics: %s", schema_info)
    return schema_info


# ───────────────────────────────────────────────────────────────────────
# 3. Chart Type Selection
# ───────────────────────────────────────────────────────────────────────

def select_chart_type(df: pd.DataFrame, schema_info: Dict[str, str]) -> str:
    """Choose the most appropriate chart type for the data.

    Selection rules (evaluated in order):

    1. **time + numeric** → ``"line"``
    2. **categorical + numeric** → ``"bar"``
    3. **single numeric column** → ``"histogram"``
    4. **two numeric columns** → ``"scatter"``
    5. **categorical only (1-2 cols)** → ``"pie"``  (category distribution)
    6. **fallback** → ``"table"``

    Parameters
    ----------
    df : pd.DataFrame
    schema_info : dict[str, str]
        Output of :func:`analyze_dataframe`.

    Returns
    -------
    str
        One of ``"line"``, ``"bar"``, ``"pie"``, ``"scatter"``,
        ``"histogram"``, ``"table"``.
    """
    try:
        types = list(schema_info.values())
        num_cols = len(df.columns)

        has_time = "time" in types
        has_numeric = "numeric" in types
        has_categorical = "categorical" in types

        numeric_count = types.count("numeric")

        # Rule 1: time + numeric → line
        if has_time and has_numeric:
            return "line"

        # Rule 2: categorical + numeric → bar
        if has_categorical and has_numeric:
            return "bar"

        # Rule 3: single numeric column → histogram
        if num_cols == 1 and has_numeric:
            return "histogram"

        # Rule 4: two numeric columns → scatter
        if numeric_count >= 2:
            return "scatter"

        # Rule 5: category distribution → pie
        if has_categorical and num_cols <= 2:
            return "pie"

        # Fallback
        return "table"

    except Exception as exc:
        logger.warning("Chart selection failed (%s); falling back to table.", exc)
        return "table"


# ───────────────────────────────────────────────────────────────────────
# 4. Prepare Chart Data
# ───────────────────────────────────────────────────────────────────────

def prepare_chart_data(df: pd.DataFrame, chart_type: str) -> Dict[str, Any]:
    """Transform *df* into a chart-ready JSON-serialisable structure.

    Returns
    -------
    dict
        Always contains ``"labels"`` and ``"values"`` keys.
        For scatter plots, returns ``"x"`` and ``"y"`` instead.
    """
    try:
        if chart_type in ("line", "bar"):
            return {
                "labels": df.iloc[:, 0].tolist(),
                "values": df.iloc[:, 1].tolist(),
            }

        if chart_type == "pie":
            return {
                "labels": df.iloc[:, 0].tolist(),
                "values": df.iloc[:, 1].tolist(),
            }

        if chart_type == "scatter":
            return {
                "x": df.iloc[:, 0].tolist(),
                "y": df.iloc[:, 1].tolist(),
            }

        if chart_type == "histogram":
            return {
                "labels": df.iloc[:, 0].tolist(),
                "values": df.iloc[:, 0].tolist(),
            }

        # table fallback – return full data
        return {
            "columns": df.columns.tolist(),
            "rows": df.values.tolist(),
        }

    except Exception as exc:
        logger.warning("prepare_chart_data failed (%s); returning raw data.", exc)
        return {
            "columns": df.columns.tolist(),
            "rows": df.values.tolist(),
        }


# ───────────────────────────────────────────────────────────────────────
# 5. Generate Visualization
# ───────────────────────────────────────────────────────────────────────

def generate_visualization(df: pd.DataFrame, chart_type: str):
    """Build a Plotly figure for *df* according to *chart_type*.

    Parameters
    ----------
    df : pd.DataFrame
    chart_type : str

    Returns
    -------
    plotly.graph_objs.Figure or None
        ``None`` when the chart type is ``"table"`` or an error occurs.
    """
    try:
        if chart_type == "line":
            fig = px.line(df, x=df.columns[0], y=df.columns[1],
                          title=f"{df.columns[1]} over {df.columns[0]}")
        elif chart_type == "bar":
            fig = px.bar(df, x=df.columns[0], y=df.columns[1],
                         title=f"{df.columns[1]} by {df.columns[0]}")
        elif chart_type == "pie":
            fig = px.pie(df, names=df.columns[0], values=df.columns[1],
                         title=f"Distribution of {df.columns[0]}")
        elif chart_type == "scatter":
            fig = px.scatter(df, x=df.columns[0], y=df.columns[1],
                             title=f"{df.columns[1]} vs {df.columns[0]}")
        elif chart_type == "histogram":
            fig = px.histogram(df, x=df.columns[0],
                               title=f"Distribution of {df.columns[0]}")
        else:
            # No figure for table view
            logger.info("Chart type is 'table'; skipping figure generation.")
            return None

        fig.update_layout(template="plotly_white")
        return fig

    except Exception as exc:
        logger.error("Visualization generation failed: %s", exc)
        return None


# ───────────────────────────────────────────────────────────────────────
# 6. Generate Natural Language Explanation
# ───────────────────────────────────────────────────────────────────────

def generate_explanation(chart_type: str, df: pd.DataFrame) -> str:
    """Return a concise one-line explanation of the chart.

    Parameters
    ----------
    chart_type : str
    df : pd.DataFrame

    Returns
    -------
    str
    """
    try:
        cols = df.columns.tolist()
        x_col = cols[0] if len(cols) >= 1 else "data"
        y_col = cols[1] if len(cols) >= 2 else "values"

        templates = {
            "line":      f"This chart shows how {y_col} changes over {x_col}.",
            "bar":       f"This chart compares {y_col} across different {x_col} categories.",
            "pie":       f"This pie chart shows the distribution of {x_col}.",
            "scatter":   f"This scatter plot shows the relationship between {x_col} and {y_col}.",
            "histogram": f"This histogram shows the distribution of {x_col}.",
            "table":     "The data is displayed as a table.",
        }

        return templates.get(chart_type, "The data is displayed as a table.")

    except Exception as exc:
        logger.warning("Explanation generation failed: %s", exc)
        return "The data is displayed as a table."


# ───────────────────────────────────────────────────────────────────────
# 7. Build Visualization Pipeline
# ───────────────────────────────────────────────────────────────────────

def visualize_sql_result(columns: List[str], rows: List[list]) -> Dict[str, Any]:
    """End-to-end pipeline: SQL result → chart + explanation.

    Parameters
    ----------
    columns : list[str]
        Column names from the SQL result set.
    rows : list[list]
        Row data from the SQL result set.

    Returns
    -------
    dict
        {
            "chart_type":  str,
            "chart_data":  dict,
            "figure":      plotly Figure or None,
            "explanation": str
        }

    Notes
    -----
    On any unrecoverable error the function falls back to a ``"table"``
    chart type with raw data.
    """
    try:
        # Step 1 – DataFrame
        df = create_dataframe(columns, rows)

        # Step 2 – Semantic analysis
        schema_info = analyze_dataframe(df)

        # Step 3 – Chart type
        chart_type = select_chart_type(df, schema_info)

        # Step 4 – Chart data
        chart_data = prepare_chart_data(df, chart_type)

        # Step 5 – Visualization
        figure = generate_visualization(df, chart_type)

        # Step 6 – Explanation
        explanation = generate_explanation(chart_type, df)

        logger.info("Pipeline complete → chart_type=%s", chart_type)

        return {
            "chart_type": chart_type,
            "chart_data": chart_data,
            "figure": figure,
            "explanation": explanation,
        }

    except Exception as exc:
        logger.error("visualize_sql_result pipeline failed: %s", exc)
        # Graceful fallback
        return {
            "chart_type": "table",
            "chart_data": {"columns": columns, "rows": rows},
            "figure": None,
            "explanation": "The data is displayed as a table.",
        }
