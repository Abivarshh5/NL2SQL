import React, { useState, useMemo, useCallback } from 'react';
import {
    LineChart, Line, BarChart, Bar, PieChart, Pie,
    ScatterChart, Scatter, AreaChart, Area,
    XAxis, YAxis, CartesianGrid, Tooltip, Legend,
    ResponsiveContainer, Cell
} from 'recharts';
import {
    BarChart3, PieChart as PieIcon, TrendingUp,
    ScatterChart as ScatterIcon, AreaChart as AreaIcon,
    Table, ChevronDown, Sigma, Hash, ArrowUpDown
} from 'lucide-react';

// ─── Types ────────────────────────────────────────────────────────────
type ChartKind = 'bar' | 'line' | 'pie' | 'scatter' | 'area';
type AggFn = 'sum' | 'count' | 'avg' | 'min' | 'max';

interface VisualizationDashboardProps {
    chartType?: string;
    chartData?: any;
    explanation?: string;
    rawResults?: any[];
    columnTypes?: Record<string, string>;
    colorPalette?: 'blue' | 'cyan' | 'lavender';
}

// ─── Palettes ─────────────────────────────────────────────────────────
const PALETTES: Record<string, string[]> = {
    blue: [
        '#4d96ff', '#5fa3ff', '#71b0ff', '#83bdff',
        '#00d4ff', '#00b8e6', '#009ccc', '#0080b3',
        '#0099cc', '#1aadff', '#33bbff', '#4db8ff'
    ],
    cyan: [
        '#00f2fe', '#00e8f7', '#00ddf0', '#00d3e9',
        '#00c9e2', '#00bfd9', '#00b5d0', '#00abc8',
        '#00a1bf', '#0097b6', '#008dad', '#0083a4'
    ],
    lavender: [
        '#c2a3c9', '#d4b6da', '#d9bfe1', '#dfc8e8',
        '#e5d1ef', '#ead9f6', '#c084fc', '#b770f0',
        '#ae5ce4', '#a548d8', '#9c34cc', '#9b2ac5'
    ]
};

const PALETTE = PALETTES.blue;

const CHART_ICONS: Record<ChartKind, React.ReactNode> = {
    bar:     <BarChart3    size={16} />,
    line:    <TrendingUp   size={16} />,
    pie:     <PieIcon      size={16} />,
    scatter: <ScatterIcon  size={16} />,
    area:    <AreaIcon     size={16} />,
};

const AGG_LABELS: Record<AggFn, string> = {
    sum: 'Sum', count: 'Count', avg: 'Average', min: 'Min', max: 'Max'
};

// ─── Helpers ──────────────────────────────────────────────────────────
function classifyColumns(rows: any[], serverTypes?: Record<string, string>) {
    if (!rows || rows.length === 0) return { numeric: [] as string[], categorical: [] as string[], all: [] as string[] };
    const keys = Object.keys(rows[0]);
    const numeric: string[] = [];
    const categorical: string[] = [];

    for (const col of keys) {
        if (serverTypes && serverTypes[col]) {
            if (serverTypes[col] === 'numeric' || serverTypes[col] === 'time') numeric.push(col);
            else categorical.push(col);
            continue;
        }
        // Fallback: sample 20 rows
        let numCount = 0;
        const sample = rows.slice(0, 20);
        for (const row of sample) {
            const v = row[col];
            if (v !== null && v !== undefined && !isNaN(Number(v))) numCount++;
        }
        if (numCount > sample.length * 0.5) numeric.push(col);
        else categorical.push(col);
    }
    return { numeric, categorical, all: keys };
}

function getValidChartTypes(numericCols: string[], categoricalCols: string[]): ChartKind[] {
    const types: ChartKind[] = [];
    if (categoricalCols.length >= 1 && numericCols.length >= 1) {
        types.push('bar', 'line', 'pie', 'area');
    }
    if (numericCols.length >= 2) {
        types.push('scatter');
    }
    // If we only have numeric, allow bar/line/area with index as label
    if (categoricalCols.length === 0 && numericCols.length >= 1 && !types.includes('bar')) {
        types.push('bar', 'line', 'area');
    }
    return types;
}

function aggregate(rows: any[], labelCol: string, valueCol: string, fn: AggFn): any[] {
    if (fn === 'count') {
        const counts: Record<string, number> = {};
        for (const row of rows) {
            const label = String(row[labelCol] ?? 'null');
            counts[label] = (counts[label] || 0) + 1;
        }
        return Object.entries(counts).map(([name, value]) => ({ name, value }));
    }
    // Group by labelCol
    const groups: Record<string, number[]> = {};
    for (const row of rows) {
        const label = String(row[labelCol] ?? 'null');
        const val = Number(row[valueCol]) || 0;
        if (!groups[label]) groups[label] = [];
        groups[label].push(val);
    }
    return Object.entries(groups).map(([name, vals]) => {
        let value: number;
        switch (fn) {
            case 'sum': value = vals.reduce((a, b) => a + b, 0); break;
            case 'avg': value = vals.reduce((a, b) => a + b, 0) / vals.length; break;
            case 'min': value = Math.min(...vals); break;
            case 'max': value = Math.max(...vals); break;
            default: value = vals.reduce((a, b) => a + b, 0);
        }
        return { name, value: Math.round(value * 100) / 100 };
    });
}

// ─── Dropdown Component ───────────────────────────────────────────────
const Dropdown: React.FC<{
    label: string;
    value: string;
    options: { value: string; label: string }[];
    onChange: (v: string) => void;
    icon?: React.ReactNode;
}> = ({ label, value, options, onChange, icon }) => (
    <div className="flex flex-col gap-1">
        <label className="text-[9px] uppercase tracking-widest font-bold text-white/30">{label}</label>
        <div className="relative">
            {icon && <div className="absolute left-2.5 top-1/2 -translate-y-1/2 text-white/30">{icon}</div>}
            <select
                value={value}
                onChange={e => onChange(e.target.value)}
                className={`w-full appearance-none bg-white/5 border border-white/10 rounded-lg py-2 pr-8 text-xs text-white/80 font-medium focus:outline-none focus:ring-1 focus:ring-accent-cyan/40 focus:border-accent-cyan/30 cursor-pointer hover:bg-white/[0.08] transition-colors ${icon ? 'pl-8' : 'pl-3'}`}
            >
                {options.map(o => <option key={o.value} value={o.value} className="bg-slate-900 text-white">{o.label}</option>)}
            </select>
            <ChevronDown size={12} className="absolute right-2.5 top-1/2 -translate-y-1/2 text-white/30 pointer-events-none" />
        </div>
    </div>
);

// ─── Main Component ──────────────────────────────────────────────────
const VisualizationDashboard: React.FC<VisualizationDashboardProps> = ({
    explanation,
    rawResults,
    columnTypes,
    colorPalette = 'blue'
}) => {
    const { numeric, categorical, all } = useMemo(
        () => classifyColumns(rawResults || [], columnTypes),
        [rawResults, columnTypes]
    );

    const validCharts = useMemo(
        () => getValidChartTypes(numeric, categorical),
        [numeric, categorical]
    );

    // Get palette based on selection
    const activePalette = PALETTES[colorPalette] || PALETTES.blue;

    // Smart defaults
    const defaultLabel = categorical[0] || all[0] || '';
    const defaultValue = numeric[0] || (all.length > 1 ? all[1] : all[0] || '');
    const defaultChart: ChartKind = validCharts.includes('bar') ? 'bar' : validCharts[0] || 'bar';

    const [selectedChart, setSelectedChart] = useState<ChartKind>(defaultChart);
    const [labelCol, setLabelCol] = useState(defaultLabel);
    const [valueCol, setValueCol] = useState(defaultValue);
    const [aggFn, setAggFn] = useState<AggFn>('sum');
    const [scatterX, setScatterX] = useState(numeric[0] || '');
    const [scatterY, setScatterY] = useState(numeric.length > 1 ? numeric[1] : numeric[0] || '');

    // When rawResults/columns change, reset to smart defaults
    const prevResultsRef = React.useRef(rawResults);
    React.useEffect(() => {
        if (prevResultsRef.current !== rawResults) {
            prevResultsRef.current = rawResults;
            const newInfo = classifyColumns(rawResults || [], columnTypes);
            const newValid = getValidChartTypes(newInfo.numeric, newInfo.categorical);
            setLabelCol(newInfo.categorical[0] || newInfo.all[0] || '');
            setValueCol(newInfo.numeric[0] || (newInfo.all.length > 1 ? newInfo.all[1] : newInfo.all[0] || ''));
            setSelectedChart(newValid.includes('bar') ? 'bar' : newValid[0] || 'bar');
            setScatterX(newInfo.numeric[0] || '');
            setScatterY(newInfo.numeric.length > 1 ? newInfo.numeric[1] : newInfo.numeric[0] || '');
            setAggFn('sum');
        }
    }, [rawResults, columnTypes]);

    // Build chart data
    const chartData = useMemo(() => {
        if (!rawResults || rawResults.length === 0) return [];
        if (selectedChart === 'scatter') {
            return rawResults.map(row => ({
                x: Number(row[scatterX]) || 0,
                y: Number(row[scatterY]) || 0,
                name: row[categorical[0]] || ''
            }));
        }
        return aggregate(rawResults, labelCol, valueCol, aggFn);
    }, [rawResults, selectedChart, labelCol, valueCol, aggFn, scatterX, scatterY, categorical]);

    // No data guard
    if (!rawResults || rawResults.length === 0 || validCharts.length === 0) {
        return (
            <div className="flex flex-col items-center justify-center p-16 text-white/25 space-y-4">
                <Table size={48} />
                <p className="text-sm font-medium">No chartable data in this result set.</p>
                <p className="text-xs text-white/15">Try a query that returns categories with numeric columns.</p>
            </div>
        );
    }

    // Ensure selected chart is valid
    const activeChart = validCharts.includes(selectedChart) ? selectedChart : validCharts[0];

    // ─── Render chart ─────────────────────────────────────────────────
    const renderChart = () => {
        if (chartData.length === 0) return <p className="text-center text-white/20 p-8">No data to display.</p>;

        const tooltipStyle = {
            contentStyle: { backgroundColor: '#0f172a', border: '1px solid rgba(255,255,255,0.1)', borderRadius: '12px', boxShadow: '0 8px 32px rgba(0,0,0,0.5)' },
            labelStyle: { color: '#94a3b8', fontWeight: 600, marginBottom: 4 },
            itemStyle: { color: '#e2e8f0' }
        };

        switch (activeChart) {
            case 'bar':
                return (
                    <ResponsiveContainer width="100%" height={400}>
                        <BarChart data={chartData} margin={{ top: 10, right: 30, left: 10, bottom: 50 }}>
                            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                            <XAxis dataKey="name" stroke="#64748b" fontSize={11} angle={-30} textAnchor="end" interval={0} tick={{ fill: '#94a3b8' }} />
                            <YAxis stroke="#64748b" fontSize={11} tick={{ fill: '#94a3b8' }} />
                            <Tooltip {...tooltipStyle} />
                            <Bar dataKey="value" radius={[5, 5, 0, 0]} animationDuration={600}>
                                {chartData.map((_: any, i: number) => <Cell key={i} fill={activePalette[i % activePalette.length]} />)}
                            </Bar>
                        </BarChart>
                    </ResponsiveContainer>
                );
            case 'line':
                return (
                    <ResponsiveContainer width="100%" height={400}>
                        <LineChart data={chartData} margin={{ top: 10, right: 30, left: 10, bottom: 50 }}>
                            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                            <XAxis dataKey="name" stroke="#64748b" fontSize={11} angle={-30} textAnchor="end" interval={0} tick={{ fill: '#94a3b8' }} />
                            <YAxis stroke="#64748b" fontSize={11} tick={{ fill: '#94a3b8' }} />
                            <Tooltip {...tooltipStyle} />
                            <Line type="monotone" dataKey="value" stroke={activePalette[0]} strokeWidth={3} dot={{ fill: activePalette[0], r: 4, strokeWidth: 2, stroke: '#0f172a' }} activeDot={{ r: 7, fill: '#fff', stroke: activePalette[0], strokeWidth: 2 }} animationDuration={600} />
                        </LineChart>
                    </ResponsiveContainer>
                );
            case 'area':
                return (
                    <ResponsiveContainer width="100%" height={400}>
                        <AreaChart data={chartData} margin={{ top: 10, right: 30, left: 10, bottom: 50 }}>
                            <defs>
                                <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
                                    <stop offset="0%" stopColor={activePalette[0]} stopOpacity={0.3} />
                                    <stop offset="100%" stopColor={activePalette[0]} stopOpacity={0.02} />
                                </linearGradient>
                            </defs>
                            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                            <XAxis dataKey="name" stroke="#64748b" fontSize={11} angle={-30} textAnchor="end" interval={0} tick={{ fill: '#94a3b8' }} />
                            <YAxis stroke="#64748b" fontSize={11} tick={{ fill: '#94a3b8' }} />
                            <Tooltip {...tooltipStyle} />
                            <Area type="monotone" dataKey="value" stroke={activePalette[0]} strokeWidth={2} fill="url(#areaGrad)" animationDuration={600} />
                        </AreaChart>
                    </ResponsiveContainer>
                );
            case 'pie':
                return (
                    <ResponsiveContainer width="100%" height={400}>
                        <PieChart>
                            <Pie data={chartData} cx="50%" cy="50%" outerRadius={130} innerRadius={55} dataKey="value" paddingAngle={2} stroke="rgba(15,23,42,0.6)" strokeWidth={2}
                                label={({ name, percent }: any) => `${name ?? ''} (${((percent ?? 0) * 100).toFixed(0)}%)`}
                                animationDuration={600}
                            >
                                {chartData.map((_: any, i: number) => <Cell key={i} fill={activePalette[i % activePalette.length]} />)}
                            </Pie>
                            <Tooltip {...tooltipStyle} />
                            <Legend />
                        </PieChart>
                    </ResponsiveContainer>
                );
            case 'scatter':
                return (
                    <ResponsiveContainer width="100%" height={400}>
                        <ScatterChart margin={{ top: 10, right: 30, left: 10, bottom: 10 }}>
                            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                            <XAxis type="number" dataKey="x" name={scatterX} stroke="#64748b" tick={{ fill: '#94a3b8' }} label={{ value: scatterX, position: 'insideBottom', offset: -5, fill: '#64748b' }} />
                            <YAxis type="number" dataKey="y" name={scatterY} stroke="#64748b" tick={{ fill: '#94a3b8' }} label={{ value: scatterY, angle: -90, position: 'insideLeft', fill: '#64748b' }} />
                            <Tooltip cursor={{ strokeDasharray: '3 3' }} {...tooltipStyle} />
                            <Scatter name="Data" data={chartData} fill={activePalette[0]} animationDuration={600} />
                        </ScatterChart>
                    </ResponsiveContainer>
                );
        }
    };

    return (
        <div className="flex flex-col h-full gap-4">
            {/* ── Toolbar ────────────────────────────────────── */}
            <div className="bg-slate-900/60 border border-white/5 rounded-2xl p-4 backdrop-blur-sm">
                <div className="flex flex-wrap items-end gap-4">
                    {/* Chart type selector */}
                    <div className="flex flex-col gap-1">
                        <label className="text-[9px] uppercase tracking-widest font-bold text-white/30">Chart Type</label>
                        <div className="flex gap-1">
                            {validCharts.map(type => (
                                <button
                                    key={type}
                                    onClick={() => setSelectedChart(type)}
                                    title={type.charAt(0).toUpperCase() + type.slice(1)}
                                    className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold transition-all duration-200 ${
                                        activeChart === type
                                            ? 'bg-accent-cyan/20 text-accent-cyan border border-accent-cyan/30 shadow-lg shadow-accent-cyan/10'
                                            : 'bg-white/5 text-white/40 border border-transparent hover:bg-white/10 hover:text-white/70'
                                    }`}
                                >
                                    {CHART_ICONS[type]}
                                    <span className="hidden sm:inline">{type.charAt(0).toUpperCase() + type.slice(1)}</span>
                                </button>
                            ))}
                        </div>
                    </div>

                    {/* Divider */}
                    <div className="w-px h-10 bg-white/10 hidden sm:block" />

                    {/* Column selectors */}
                    {activeChart !== 'scatter' ? (
                        <>
                            <Dropdown
                                label="Category (X-Axis)"
                                value={labelCol}
                                options={all.map(c => ({ value: c, label: c }))}
                                onChange={setLabelCol}
                                icon={<Hash size={12} />}
                            />
                            <Dropdown
                                label="Value (Y-Axis)"
                                value={valueCol}
                                options={all.map(c => ({ value: c, label: c }))}
                                onChange={setValueCol}
                                icon={<Sigma size={12} />}
                            />
                            <Dropdown
                                label="Aggregation"
                                value={aggFn}
                                options={Object.entries(AGG_LABELS).map(([k, v]) => ({ value: k, label: v }))}
                                onChange={v => setAggFn(v as AggFn)}
                                icon={<ArrowUpDown size={12} />}
                            />
                        </>
                    ) : (
                        <>
                            <Dropdown
                                label="X-Axis"
                                value={scatterX}
                                options={numeric.map(c => ({ value: c, label: c }))}
                                onChange={setScatterX}
                                icon={<Hash size={12} />}
                            />
                            <Dropdown
                                label="Y-Axis"
                                value={scatterY}
                                options={numeric.map(c => ({ value: c, label: c }))}
                                onChange={setScatterY}
                                icon={<Sigma size={12} />}
                            />
                        </>
                    )}
                </div>
            </div>

            {/* ── Explanation ─────────────────────────────────── */}
            {explanation && (
                <div className="flex items-center gap-2 px-4 py-2.5 bg-accent-cyan/5 border border-accent-cyan/10 rounded-xl text-xs text-accent-cyan/80 font-medium">
                    <Sigma size={14} className="flex-shrink-0 opacity-60" />
                    {explanation}
                </div>
            )}

            {/* ── Chart canvas ───────────────────────────────── */}
            <div className="flex-1 min-h-[420px] bg-slate-900/40 border border-white/5 rounded-2xl p-4 backdrop-blur-sm shadow-inner">
                {renderChart()}
            </div>

            {/* ── Footer with stats and export ─────────────── */}
            <div className="flex justify-between items-center px-2">
                <div className="flex items-center gap-2 text-[10px] text-white/30 font-medium">
                    <div className="w-1.5 h-1.5 rounded-full bg-green-400 animate-pulse" />
                    {chartData.length} data points · {activeChart} chart
                </div>
                <div className="flex items-center gap-2">
                    <button 
                        onClick={() => {
                            const csv = [
                                Object.keys(chartData[0] || {}).join(','),
                                ...chartData.map(row => Object.values(row).join(','))
                            ].join('\n');
                            const blob = new Blob([csv], { type: 'text/csv' });
                            const url = URL.createObjectURL(blob);
                            const a = document.createElement('a');
                            a.href = url;
                            a.download = `chart-data-${Date.now()}.csv`;
                            a.click();
                        }}
                        className="px-2.5 py-1.5 text-[9px] bg-white/5 hover:bg-white/10 text-white/60 rounded border border-white/10 transition-all"
                        title="Export data as CSV"
                    >
                        CSV
                    </button>
                    <button 
                        onClick={() => {
                            const json = JSON.stringify(chartData, null, 2);
                            const blob = new Blob([json], { type: 'application/json' });
                            const url = URL.createObjectURL(blob);
                            const a = document.createElement('a');
                            a.href = url;
                            a.download = `chart-data-${Date.now()}.json`;
                            a.click();
                        }}
                        className="px-2.5 py-1.5 text-[9px] bg-white/5 hover:bg-white/10 text-white/60 rounded border border-white/10 transition-all"
                        title="Export data as JSON"
                    >
                        JSON
                    </button>
                    <div className="text-[10px] text-white/20">
                        {rawResults?.length || 0} rows · {all.length} cols
                    </div>
                </div>
            </div>
        </div>
    );
};

export default VisualizationDashboard;
