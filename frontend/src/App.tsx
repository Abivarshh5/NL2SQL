// frontend/src/App.tsx
import React, { useState, useMemo } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { ResizableBox } from 'react-resizable';
import 'react-resizable/css/styles.css';
import {
    MessageSquare,
    Settings,
    LineChart,
    Network,
    Code2,
    Send,
    Search,
    ChevronRight,
    Loader2,
    Menu,
    X as CloseIcon,
    Download,
    Eye,
    ChevronDown,
    WrapText,
    Sun,
    Moon,
    Sparkles,
    TrendingUp,
} from 'lucide-react';
import axios from 'axios';
import DatabaseStatusCard from './components/DatabaseStatusCard';
import DatabaseConfigPanel from './components/DatabaseConfigPanel';
import VisualizationDashboard from './components/VisualizationDashboard';

// Utility: Get recommended chart type based on data characteristics
function getRecommendedChart(data: any[]): string {
    if (!data || data.length === 0) return "Table";
    const firstRow = data[0];
    const colNames = Object.keys(firstRow || {}).map(k => k.toLowerCase());
    const rowCount = data.length;

    if (colNames.some(k => k.includes('date') || k.includes('time') || k.includes('month') || k.includes('year'))) {
        return "Line";
    }
    if (rowCount <= 8) return "Pie";
    if (rowCount > 20) return "Bar";
    return "Bar";
}

// Utility: Export data to CSV
function exportToCSV(data: any[], filename = 'export.csv') {
    if (!data || data.length === 0) return;
    const headers = Object.keys(data[0]);
    const csv = [
        headers.join(','),
        ...data.map(row =>
            headers.map(h => {
                const val = row[h];
                const str = String(val ?? '');
                return str.includes(',') || str.includes('"') ? `"${str.replace(/"/g, '""')}"` : str;
            }).join(',')
        )
    ].join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = filename; a.click();
    window.URL.revokeObjectURL(url);
}

// Utility: Export data to JSON
function exportToJSON(data: any[], filename = 'export.json') {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = filename; a.click();
    window.URL.revokeObjectURL(url);
}

const App: React.FC = () => {
    const [view, setView] = useState<'graph' | 'data'>('graph');
    const [isConfigOpen, setIsConfigOpen] = useState(true);
    const [isConnected, setIsConnected] = useState(false);
    const [refreshKey, setRefreshKey] = useState(0);
    const [query, setQuery] = useState('');
    const [isQuerying, setIsQuerying] = useState(false);
    const [isSystemLoading, setIsSystemLoading] = useState(false);
    const [currentResults, setCurrentResults] = useState<any[] | null>(null);
    const [currentError, setCurrentError] = useState<string | null>(null);
    const [chartType, setChartType] = useState<string | null>(null);
    const [chartData, setChartData] = useState<any>(null);
    const [explanation, setExplanation] = useState<string | null>(null);
    const [columnTypes, setColumnTypes] = useState<Record<string, string> | null>(null);
    const [messages, setMessages] = useState<{
        type: 'user' | 'bot';
        text: string;
        tables?: string[];
        sql?: string;
        rowCount?: number;
    }[]>([]);
    const [isMenuOpen, setIsMenuOpen] = useState(false);
    const [isEditingSql, setIsEditingSql] = useState(false);
    const [editSql, setEditSql] = useState('');
    const [lastSql, setLastSql] = useState<string | null>(null);
    const [sqlInspectorHeight, setSqlInspectorHeight] = useState(48);
    // History disabled as per request
    const useHistory = false;
    const historyLimit = 0;
    const [leftPanelWidth, setLeftPanelWidth] = useState(500);
    const [visibleColumns, setVisibleColumns] = useState<Set<string>>(new Set());
    const [tableWrapMode, setTableWrapMode] = useState<'normal' | 'wrap'>('normal');
    const [showColumnSelector, setShowColumnSelector] = useState(false);
    const [allColumns, setAllColumns] = useState<string[]>([]);
    const [isDarkMode, setIsDarkMode] = useState(true);
    const [colorPalette, setColorPalette] = useState<'blue' | 'cyan' | 'lavender'>('lavender');
    const screenHeight = typeof window !== 'undefined' ? window.innerHeight : 1000;

    const recommendedChartType = useMemo(() => {
        return currentResults ? getRecommendedChart(currentResults) : null;
    }, [currentResults]);

    React.useEffect(() => {
        if (isDarkMode) {
            document.documentElement.classList.add('dark');
        } else {
            document.documentElement.classList.remove('dark');
        }
    }, [isDarkMode]);

    React.useEffect(() => {
        if (currentResults && currentResults.length > 0) {
            const cols = Object.keys(currentResults[0]);
            setAllColumns(cols);
            setVisibleColumns(new Set(cols));
        }
    }, [currentResults]);

    const handleConfigSuccess = () => {
        setIsConnected(true);
        setRefreshKey(prev => prev + 1);
        setMessages([{ type: 'bot', text: "Connection successful! What would you like to know?" }]);
        setCurrentResults(null);
        setCurrentError(null);
        pollSystemStatus();
    };

    const pollSystemStatus = async () => {
        setIsSystemLoading(true);
        const checkStatus = async () => {
            try {
                const response = await axios.get('http://127.0.0.1:8001/db/status');
                if (response.data.status === 'ready') {
                    setIsSystemLoading(false);
                } else {
                    setTimeout(checkStatus, 2000);
                }
            } catch {
                setTimeout(checkStatus, 3000);
            }
        };
        checkStatus();
    };

    const handleQuery = async () => {
        if (!query.trim() || isQuerying) return;
        const userMsg = query;
        setQuery('');
        setMessages(prev => [...prev, { type: 'user', text: userMsg }]);
        setIsQuerying(true);
        try {
            const response = await axios.post('http://127.0.0.1:8001/query', {
                question: userMsg,
                use_history: useHistory,
                history_limit: historyLimit
            });
            if (response.data.success) {
                setCurrentResults(response.data.results || []);
                setCurrentError(response.data.error || null);
                setChartType(response.data.chart_type || null);
                setChartData(response.data.chart_data || null);
                setExplanation(response.data.explanation || null);
                setColumnTypes(response.data.column_types || null);
                setLastSql(response.data.sql);
                setEditSql(response.data.sql || '');
                setMessages(prev => [...prev, {
                    type: 'bot',
                    text: response.data.relevant_tables?.length > 0
                        ? "I've analyzed your schema and generated the following SQL logic:"
                        : "I couldn't map that query to the schema, but I can attempt a general response:",
                    tables: response.data.relevant_tables,
                    sql: response.data.sql
                }]);
            } else {
                setCurrentError(response.data.error || 'Unknown error');
                setCurrentResults(null);
                setMessages(prev => [...prev, { type: 'bot', text: `Backend Logic Error: ${response.data.error || 'Unknown error'}` }]);
            }
        } catch (err: any) {
            const errorMsg = err.response?.data?.detail || err.message || "Network Error";
            setMessages(prev => [...prev, { type: 'bot', text: `Connectivity Error: ${errorMsg}` }]);
        } finally {
            setIsQuerying(false);
        }
    };

    const handleExecuteSql = async (sql: string) => {
        if (!sql.trim() || isQuerying) return;
        setIsQuerying(true);
        try {
            const response = await axios.post('http://127.0.0.1:8001/direct-sql', { sql });
            if (response.data.success) {
                setCurrentResults(response.data.results || []);
                setCurrentError(response.data.error || null);
                setChartType(response.data.chart_type || null);
                setChartData(response.data.chart_data || null);
                setExplanation(response.data.explanation || null);
                setColumnTypes(response.data.column_types || null);
                setMessages(prev => [...prev, {
                    type: 'bot',
                    text: `Executed custom SQL successfully (${(response.data.results || []).length} rows returned)`,
                    sql: sql
                }]);
                setIsEditingSql(false);
            } else {
                setCurrentError(response.data.error || 'Unknown error');
                setMessages(prev => [...prev, { type: 'bot', text: `SQL Error: ${response.data.error || 'Unknown error'}` }]);
            }
        } catch (err: any) {
            const errorMsg = err.response?.data?.detail || err.message || "Network Error";
            setMessages(prev => [...prev, { type: 'bot', text: `Execution Error: ${errorMsg}` }]);
        } finally {
            setIsQuerying(false);
        }
    };

    // Shared inline input style (inverted, theme-aware)
    const inputStyle: React.CSSProperties = {
        backgroundColor: 'var(--input-bg)',
        color: 'var(--input-text)',
        boxShadow: 'var(--input-shadow)',
        border: 'none',
        outline: 'none',
    };

    return (
        <div className="flex h-screen w-screen bg-background text-text overflow-hidden relative">

            {/* ── Hamburger Menu Overlay ───────────────────────────────── */}
            <AnimatePresence>
                {isMenuOpen && (
                    <motion.div
                        initial={{ opacity: 0, x: -320 }}
                        animate={{ opacity: 1, x: 0 }}
                        exit={{ opacity: 0, x: -320 }}
                        className="absolute inset-y-0 left-0 w-80 z-40 shadow-2xl p-6 backdrop-blur-xl"
                        style={{ backgroundColor: 'var(--dialog-bg)', borderRight: '1px solid var(--border)' }}
                    >
                        <div className="flex justify-between items-center mb-8">
                            <h2 className="text-sm font-bold uppercase tracking-widest opacity-40">Settings</h2>
                            <button
                                onClick={() => setIsMenuOpen(false)}
                                className="p-2 rounded-lg transition-colors opacity-60 hover:opacity-100"
                                style={{ backgroundColor: 'var(--card)' }}
                            >
                                <CloseIcon size={18} />
                            </button>
                        </div>
                        <div className="space-y-6">
                            <DatabaseStatusCard key={refreshKey} />
                            <button
                                onClick={() => { setIsConfigOpen(true); setIsMenuOpen(false); }}
                                className="btn-premium w-full flex items-center space-x-3 p-4 rounded-lg"
                            >
                                <Settings className="w-5 h-5" />
                                <span className="font-medium">Configure Database</span>
                            </button>
                        </div>
                    </motion.div>
                )}
            </AnimatePresence>

            {/* Backdrop for Menu */}
            <AnimatePresence>
                {isMenuOpen && (
                    <motion.div
                        initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                        onClick={() => setIsMenuOpen(false)}
                        className="absolute inset-0 bg-black/30 backdrop-blur-sm z-30"
                    />
                )}
            </AnimatePresence>

            {/* ── Left Panel: Chat Console ─────────────────────────────── */}
            <ResizableBox
                width={leftPanelWidth}
                height={screenHeight}
                minConstraints={[350, 100]}
                maxConstraints={[800, screenHeight]}
                onResizeStop={(_event: any, data: any) => setLeftPanelWidth(data.size.width)}
                resizeHandles={['e']}
                className="flex bg-card/40 backdrop-blur-md z-10 relative overflow-visible"
                style={{ borderRight: '1px solid var(--border)' }}
            >
                <aside className="h-full flex flex-col flex-1 overflow-hidden">

                    {/* Chat Header */}
                    <div className="p-5 flex items-center justify-between" style={{ borderBottom: '1px solid var(--border)' }}>
                        <div className="flex items-center space-x-3">
                            <button
                                onClick={() => setIsMenuOpen(true)}
                                className="p-2 rounded-lg transition-colors opacity-60 hover:opacity-100"
                            >
                                <Menu size={20} />
                            </button>
                            <Code2 className="w-6 h-6 opacity-80" />
                            <h1 className="text-xl font-bold tracking-tight">Chat with your data</h1>
                        </div>

                        <div className="flex items-center space-x-3">
                            {/* Theme toggle */}
                            <button
                                onClick={() => setIsDarkMode(!isDarkMode)}
                                className="p-2 rounded-lg transition-colors opacity-60 hover:opacity-100"
                                style={{ backgroundColor: 'var(--card)' }}
                                title={isDarkMode ? "Switch to Light Mode" : "Switch to Dark Mode"}
                            >
                                {isDarkMode ? <Sun size={17} /> : <Moon size={17} />}
                            </button>

                            {/* Live / Down status box */}
                            <div
                                className="flex items-center space-x-2 px-3 py-1.5 rounded-lg transition-all duration-300"
                                style={{
                                    backgroundColor: 'var(--input-bg)',
                                    color: 'var(--input-text)',
                                    boxShadow: 'var(--input-shadow)',
                                }}
                            >
                                <div className={`w-2 h-2 rounded-full animate-pulse ${isConnected ? 'bg-green-500' : 'bg-red-500'}`} />
                                <span className={`text-[11px] font-bold uppercase tracking-widest ${isConnected ? 'text-green-500' : 'text-red-500'}`}>
                                    {isConnected ? 'Live' : 'Down'}
                                </span>
                            </div>
                        </div>
                    </div>

                    {/* Messages */}
                    <div className="flex-1 flex flex-col p-4 min-h-0">
                        <div className="flex-1 overflow-y-auto space-y-4 px-2 custom-scrollbar">
                            {messages.length === 0 && (
                                <div className="h-full flex flex-col items-center justify-center opacity-20 transform -translate-y-8">
                                    <MessageSquare size={48} className="mb-4" />
                                    <p className="text-sm font-medium">Ready to map your data...</p>
                                </div>
                            )}
                            {messages.map((msg, i) => (
                                <div key={i} className={`flex flex-col ${msg.type === 'user' ? 'items-end' : 'items-start'}`}>
                                    <div
                                        className={`max-w-[85%] p-4 text-[13px] leading-relaxed shadow-sm ${
                                            msg.type === 'user'
                                                ? 'rounded-2xl rounded-tr-none shadow-lg font-semibold'
                                                : 'rounded-2xl rounded-tl-none shadow-lg'
                                        }`}
                                        style={{
                                            backgroundColor: 'var(--chat-user)',
                                            color: 'var(--chat-text)',
                                        }}
                                    >
                                        {msg.text}

                                        {/* Table pills */}
                                        {msg.tables && msg.tables.length > 0 && (
                                            <div className="mt-4 flex flex-wrap gap-2">
                                                {msg.tables.map(table => (
                                                    <span
                                                        key={table}
                                                        className="px-3 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-widest flex items-center"
                                                        style={{
                                                            backgroundColor: 'var(--sql-bg)',
                                                            color: 'var(--sql-text)',
                                                            border: '1px solid var(--border)',
                                                        }}
                                                    >
                                                        <Search size={10} className="mr-1.5 opacity-50" />
                                                        {table}
                                                    </span>
                                                ))}
                                            </div>
                                        )}

                                        {/* SQL block — fully theme-aware */}
                                        {msg.sql && (
                                            <div
                                                className="mt-3 p-3 rounded-xl font-mono text-[11px] overflow-hidden"
                                                style={{
                                                    backgroundColor: 'var(--sql-bg)',
                                                    color: 'var(--sql-text)',
                                                    border: '1px solid var(--border)',
                                                }}
                                            >
                                                <div
                                                    className="flex items-center space-x-2 mb-2 pb-2"
                                                    style={{ borderBottom: '1px solid var(--border)' }}
                                                >
                                                    <TrendingUp size={10} className="opacity-50" />
                                                    <span className="text-[9px] uppercase tracking-widest font-bold opacity-50">Generated SQL Logic</span>
                                                </div>
                                                <div className="whitespace-pre-wrap break-all leading-relaxed font-medium opacity-90">
                                                    {msg.sql}
                                                </div>
                                            </div>
                                        )}
                                    </div>
                                </div>
                            ))}
                            {isQuerying && (
                                <div className="flex items-center space-x-3 text-[11px] font-medium p-2 italic rounded-xl w-fit opacity-60">
                                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                    <span>Reasoning in progress...</span>
                                </div>
                            )}
                        </div>

                        {/* Query Input — inverted colors */}
                        <div className="mt-3 relative">
                            <input
                                type="text"
                                value={query}
                                onChange={(e) => setQuery(e.target.value)}
                                onKeyDown={(e) => e.key === 'Enter' && handleQuery()}
                                placeholder="Ask about your schema..."
                                className="w-full rounded-xl p-4 pr-14 text-sm transition-all duration-200"
                                style={inputStyle}
                                onFocus={(e) => (e.currentTarget.style.boxShadow = 'var(--input-focus-shadow)')}
                                onBlur={(e) => (e.currentTarget.style.boxShadow = 'var(--input-shadow)')}
                            />
                            <button
                                onClick={handleQuery}
                                disabled={isQuerying}
                                className="btn-premium absolute right-2.5 top-2.5 p-2.5 rounded-lg flex items-center justify-center disabled:opacity-50"
                            >
                                <Send className="w-4 h-4" />
                            </button>
                        </div>
                    </div>

                    {/* Loading Overlay */}
                    <AnimatePresence>
                        {isSystemLoading && (
                            <motion.div
                                initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                                className="absolute inset-0 backdrop-blur-md z-20 flex flex-col items-center justify-center pointer-events-none"
                                style={{ backgroundColor: 'rgba(21,18,23,0.88)' }}
                            >
                                <Loader2 className="w-12 h-12 animate-spin mb-4" style={{ color: 'var(--accent)' }} />
                                <h2 className="text-xl font-bold tracking-widest uppercase text-center max-w-xs" style={{ color: 'var(--text)' }}>
                                    Please wait!
                                </h2>
                                <p className="font-medium mt-2 opacity-70">System is loading...</p>
                            </motion.div>
                        )}
                    </AnimatePresence>
                </aside>
            </ResizableBox>

            {/* ── Main Content ─────────────────────────────────────────── */}
            <main className="flex-1 flex flex-col relative overflow-hidden bg-background transition-colors duration-300">

                {/* Header / Tabs */}
                <header className="h-14 flex items-center justify-between px-8" style={{ borderBottom: '1px solid var(--border)', backgroundColor: 'var(--card)' }}>
                    <div className="flex space-x-6">
                        <button
                            onClick={() => setView('graph')}
                            className={`flex items-center space-x-2 text-sm font-semibold transition-colors ${view === 'graph' ? '' : 'opacity-40'}`}
                            style={{ color: view === 'graph' ? 'var(--accent)' : 'var(--text)' }}
                        >
                            <Network className="w-4 h-4" />
                            <span>Results</span>
                        </button>
                        <button
                            onClick={() => setView('data')}
                            className={`flex items-center space-x-2 text-sm font-semibold transition-colors ${view === 'data' ? '' : 'opacity-40'}`}
                            style={{ color: view === 'data' ? 'var(--accent)' : 'var(--text)' }}
                        >
                            <LineChart className="w-4 h-4" />
                            <span>Explorer</span>
                        </button>
                    </div>
                </header>

                {/* Canvas Area */}
                <div className="flex-1 relative overflow-hidden flex flex-col">

                    {/* Edit SQL Mode */}
                    {isEditingSql && (
                        <motion.div
                            initial={{ opacity: 0, y: -20 }}
                            animate={{ opacity: 1, y: 0 }}
                            className="p-4 min-h-0 flex-shrink-0"
                            style={{ backgroundColor: 'var(--card)', borderBottom: '1px solid var(--border)' }}
                        >
                            <div className="flex items-center justify-between mb-2">
                                <h3 className="text-sm font-bold uppercase tracking-wider" style={{ color: 'var(--accent)' }}>Edit SQL Query</h3>
                                <div className="flex gap-2">
                                    <button onClick={() => setEditSql(lastSql || '')} className="btn-premium px-3 py-1.5 text-xs">Reset</button>
                                    <button onClick={() => setIsEditingSql(false)} className="btn-premium px-3 py-1.5 text-xs">Close</button>
                                </div>
                            </div>
                            <textarea
                                value={editSql}
                                onChange={(e) => setEditSql(e.target.value)}
                                className="w-full h-32 rounded-lg p-3 font-mono text-sm resize-none"
                                style={{ ...inputStyle, opacity: 1 }}
                                placeholder="Edit your SQL query here..."
                            />
                            <button
                                onClick={() => handleExecuteSql(editSql)}
                                disabled={isQuerying}
                                className="btn-premium mt-2 px-4 py-2 disabled:opacity-50"
                            >
                                {isQuerying ? 'Executing...' : 'Execute'}
                            </button>
                        </motion.div>
                    )}

                    {/* Results Section */}
                    <div className="flex-1 relative overflow-auto p-6">
                        {currentError ? (
                            <div className="p-6 rounded-xl max-w-3xl mx-auto mt-8" style={{ backgroundColor: 'rgba(239,68,68,0.08)', border: '1px solid rgba(239,68,68,0.25)' }}>
                                <h3 className="font-bold mb-2 text-red-400">Execute Error</h3>
                                <pre className="text-sm whitespace-pre-wrap text-red-300/80">{currentError}</pre>
                                {lastSql && (
                                    <button
                                        onClick={() => { setIsEditingSql(true); setEditSql(lastSql); }}
                                        className="mt-4 px-4 py-2 text-sm rounded-lg transition-all text-red-300"
                                        style={{ backgroundColor: 'rgba(239,68,68,0.15)', border: '1px solid rgba(239,68,68,0.35)' }}
                                    >
                                        Edit &amp; Retry
                                    </button>
                                )}
                            </div>

                        ) : view === 'data' && currentResults ? (
                            // Explorer — VisualizationDashboard handles chart routing + dropdown
                            <div className="w-full flex flex-col h-full">
                                {/* Recommendation badge */}
                                {recommendedChartType && recommendedChartType !== chartType && (
                                    <div className="mb-4 flex items-center gap-2 px-3 py-2 rounded-lg w-fit text-xs font-semibold"
                                         style={{ backgroundColor: 'var(--card)', border: '1px solid var(--border)', color: 'var(--text)' }}>
                                        <Sparkles size={13} className="opacity-60" style={{ color: 'var(--accent)' }} />
                                        <span>Recommended: <strong>{recommendedChartType}</strong></span>
                                        <button onClick={() => setChartType(recommendedChartType)} className="btn-premium ml-1 px-2 py-0.5 text-[10px]">
                                            Use it
                                        </button>
                                    </div>
                                )}
                                <div className="flex-1 overflow-auto">
                                    <VisualizationDashboard
                                        chartType={chartType || undefined}
                                        chartData={chartData}
                                        explanation={explanation || undefined}
                                        rawResults={currentResults}
                                        columnTypes={columnTypes || undefined}
                                        colorPalette={colorPalette}
                                    />
                                </div>
                            </div>

                        ) : view === 'graph' && currentResults ? (
                            // Results Table
                            <div className="w-full rounded-xl overflow-hidden flex flex-col"
                                 style={{ backgroundColor: 'var(--card)', border: '1px solid var(--border)' }}>
                                {/* Table Controls */}
                                <div className="p-4 flex items-center justify-between flex-wrap gap-3"
                                     style={{ borderBottom: '1px solid var(--border)' }}>
                                    <span className="text-xs font-mono opacity-50">{currentResults.length} rows returned</span>
                                    <div className="flex items-center gap-2 flex-wrap">
                                        <button onClick={() => setTableWrapMode(tableWrapMode === 'normal' ? 'wrap' : 'normal')}
                                                className="btn-premium px-2.5 py-1.5 text-xs flex items-center gap-1.5" title="Toggle text wrapping">
                                            <WrapText size={14} />
                                        </button>
                                        {/* Column visibility */}
                                        <div className="relative">
                                            <button onClick={() => setShowColumnSelector(!showColumnSelector)}
                                                    className="btn-premium px-2.5 py-1.5 text-xs flex items-center gap-1.5" title="Show/hide columns">
                                                <Eye size={14} />
                                                {visibleColumns.size}/{allColumns.length}
                                            </button>
                                            {showColumnSelector && (
                                                <div className="absolute top-full mt-1 right-0 rounded-lg shadow-xl z-50 max-h-64 overflow-y-auto p-3 min-w-[200px]"
                                                     style={{ backgroundColor: 'var(--dialog-bg)', border: '1px solid var(--border)' }}>
                                                    <div className="space-y-2">
                                                        {allColumns.map(col => (
                                                            <label key={col} className="flex items-center gap-2 text-xs cursor-pointer opacity-80 hover:opacity-100">
                                                                <input type="checkbox" checked={visibleColumns.has(col)}
                                                                    onChange={(e) => {
                                                                        const newVis = new Set(visibleColumns);
                                                                        if (e.target.checked) newVis.add(col); else newVis.delete(col);
                                                                        setVisibleColumns(newVis);
                                                                    }} className="rounded" />
                                                                {col}
                                                            </label>
                                                        ))}
                                                    </div>
                                                </div>
                                            )}
                                        </div>
                                        <button onClick={() => exportToCSV(currentResults, 'results.csv')}
                                                className="btn-premium px-2.5 py-1.5 text-xs flex items-center gap-1.5" title="Export as CSV">
                                            <Download size={14} /> CSV
                                        </button>
                                        <button onClick={() => exportToJSON(currentResults, 'results.json')}
                                                className="btn-premium px-2.5 py-1.5 text-xs flex items-center gap-1.5" title="Export as JSON">
                                            <Download size={14} /> JSON
                                        </button>
                                        <button onClick={() => { setIsEditingSql(true); setEditSql(lastSql || ''); }}
                                                className="btn-premium px-3 py-1.5 text-xs">
                                            Edit SQL
                                        </button>
                                    </div>
                                </div>

                                {currentResults.length === 0 ? (
                                    <div className="p-12 text-center flex-1 flex items-center justify-center">
                                        <p className="text-sm font-medium opacity-30">Query returned 0 rows.</p>
                                    </div>
                                ) : (
                                    <div className="overflow-x-auto flex-1">
                                        <table className={`w-full text-sm text-left border-collapse ${tableWrapMode === 'wrap' ? '' : ''}`}>
                                            <thead className="text-xs uppercase sticky top-0 z-10"
                                                   style={{ backgroundColor: 'var(--card-raised)', color: 'var(--text-muted)' }}>
                                                <tr>
                                                    <th scope="col" className="px-6 py-4 font-semibold tracking-wider w-16 sticky left-0 z-20"
                                                        style={{ backgroundColor: 'var(--card-raised)' }}>#</th>
                                                    {Object.keys(currentResults[0] || {}).map(key => {
                                                        if (!visibleColumns.has(key)) return null;
                                                        return (
                                                            <th key={key} scope="col"
                                                                className={`px-6 py-4 font-semibold tracking-wider ${tableWrapMode === 'wrap' ? 'whitespace-normal' : 'whitespace-nowrap'}`}
                                                                style={{ backgroundColor: 'var(--card-raised)' }}>
                                                                {key}
                                                            </th>
                                                        );
                                                    })}
                                                </tr>
                                            </thead>
                                            <tbody>
                                                {currentResults.slice(0, 1000).map((row, idx) => (
                                                    <tr key={idx} className="transition-colors"
                                                        style={{ borderBottom: '1px solid var(--border)' }}
                                                        onMouseEnter={e => (e.currentTarget.style.backgroundColor = 'var(--card)')}
                                                        onMouseLeave={e => (e.currentTarget.style.backgroundColor = 'transparent')}>
                                                        <td className={`px-6 py-4 opacity-40 font-mono text-xs sticky left-0 z-10 ${tableWrapMode === 'wrap' ? '' : 'whitespace-nowrap'}`}
                                                            style={{ backgroundColor: 'var(--background)' }}>
                                                            {idx + 1}
                                                        </td>
                                                        {Object.keys(row).map((key, j) => {
                                                            if (!visibleColumns.has(key)) return null;
                                                            const val = row[key];
                                                            return (
                                                                <td key={j} className={`px-6 py-4 ${tableWrapMode === 'wrap' ? 'whitespace-normal break-words max-w-xs' : 'whitespace-nowrap'}`}>
                                                                    {val === null ? <span className="opacity-30 italic">null</span> : String(val)}
                                                                </td>
                                                            );
                                                        })}
                                                    </tr>
                                                ))}
                                            </tbody>
                                        </table>
                                    </div>
                                )}
                            </div>

                        ) : (
                            // Empty state
                            <div className="w-full h-full flex items-center justify-center">
                                <div className="text-center">
                                    <Search className="w-12 h-12 mx-auto mb-4 opacity-10" />
                                    <p className="text-sm font-medium opacity-20">Results will appear here</p>
                                </div>
                            </div>
                        )}
                    </div>  {/* /Results Section */}
                </div>  {/* /Canvas Area */}

                {/* ── SQL Inspector ─────────────────────────────────── */}
                <div
                    className="h-12 px-8 flex items-center justify-between transition-all group hover:h-56 cursor-pointer overflow-hidden"
                    style={{ borderTop: '1px solid var(--border)', backgroundColor: 'var(--card)' }}
                >
                    {sqlInspectorHeight === 48 ? (
                        <div onClick={() => setSqlInspectorHeight(200)} className="flex items-center space-x-3 w-full opacity-40 group-hover:opacity-80 transition-opacity">
                            <Code2 className="w-4 h-4" />
                            <span className="text-xs font-bold uppercase tracking-tighter">Last SQL Query</span>
                            <ChevronRight className="w-4 h-4 -rotate-90" />
                        </div>
                    ) : (
                        <div className="w-full">
                            <div className="flex items-center justify-between mb-3">
                                <div className="flex items-center space-x-3" style={{ color: 'var(--accent)' }}>
                                    <Code2 className="w-4 h-4" />
                                    <span className="text-xs font-bold uppercase tracking-tighter">Last SQL Query</span>
                                </div>
                                <div className="flex gap-2">
                                    <button onClick={() => lastSql && navigator.clipboard.writeText(lastSql)}
                                            className="btn-premium px-2 py-1 text-[10px]">Copy</button>
                                    <button onClick={() => setSqlInspectorHeight(48)}
                                            className="btn-premium px-2 py-1 text-[10px]">Close</button>
                                </div>
                            </div>
                            <pre className="text-[11px] font-mono overflow-x-auto max-h-32 p-3 rounded-xl opacity-70"
                                 style={{ backgroundColor: 'var(--sql-bg)', color: 'var(--sql-text)' }}>
                                {lastSql || 'No SQL executed yet'}
                            </pre>
                        </div>
                    )}
                </div>
            </main>

            {/* Database Config Modal */}
            <AnimatePresence>
                {isConfigOpen && (
                    <DatabaseConfigPanel
                        onClose={() => setIsConfigOpen(false)}
                        onSuccess={handleConfigSuccess}
                    />
                )}
            </AnimatePresence>
        </div>
    );
};

export default App;
