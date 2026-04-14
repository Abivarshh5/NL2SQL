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
    Sparkles,
    ChevronDown,
    WrapText,
    Sun,
    Moon
} from 'lucide-react';
import axios from 'axios';
import DatabaseStatusCard from './components/DatabaseStatusCard';
import DatabaseConfigPanel from './components/DatabaseConfigPanel';
import VisualizationDashboard from './components/VisualizationDashboard';

// Utility: Get recommended chart type based on data characteristics
function getRecommendedChart(data: any[]): string {
    if (!data || data.length === 0) return "Table";
    const rowCount = data.length;
    const firstRow = data[0];
    const colCount = Object.keys(firstRow || {}).length;
    const colNames = Object.keys(firstRow || {}).map(k => k.toLowerCase());
    
    if (colNames.some(k => k.includes('date') || k.includes('time') || k.includes('timestamp'))) {
        return "Line";
    }
    if (rowCount <= 8 && colCount <= 3) {
        return "Pie";
    }
    if (rowCount > 20) {
        return "Table";
    }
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
    a.href = url;
    a.download = filename;
    a.click();
    window.URL.revokeObjectURL(url);
}

// Utility: Export data to JSON
function exportToJSON(data: any[], filename = 'export.json') {
    const json = JSON.stringify(data, null, 2);
    const blob = new Blob([json], { type: 'application/json' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    window.URL.revokeObjectURL(url);
}

const App: React.FC = () => {
    const [view, setView] = useState<'graph' | 'data'>('graph');
    const [isConfigOpen, setIsConfigOpen] = useState(true); // Open on start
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
        type: 'user' | 'bot',
        text: string,
        tables?: string[],
        sql?: string,
        rowCount?: number
    }[]>([]);
    const [isMenuOpen, setIsMenuOpen] = useState(false);
    const [isEditingSql, setIsEditingSql] = useState(false);
    const [editSql, setEditSql] = useState('');
    const [lastSql, setLastSql] = useState<string | null>(null);
    const [sqlInspectorHeight, setSqlInspectorHeight] = useState(48);
    const [useHistory, setUseHistory] = useState(true);
    const [historyLimit, setHistoryLimit] = useState(3);
    const [leftPanelWidth, setLeftPanelWidth] = useState(500);
    const [visibleColumns, setVisibleColumns] = useState<Set<string>>(new Set());
    const [tableWrapMode, setTableWrapMode] = useState<'normal' | 'wrap'>('normal');
    const [showColumnSelector, setShowColumnSelector] = useState(false);
    const [allColumns, setAllColumns] = useState<string[]>([]);
    const [isDarkMode, setIsDarkMode] = useState(true);
    const [colorPalette, setColorPalette] = useState<'blue' | 'cyan' | 'lavender'>('blue');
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

        // Start polling for system ready status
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
            } catch (err) {
                // If backend is restarting or unavailable, keep trying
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
                    text: response.data.relevant_tables && response.data.relevant_tables.length > 0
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
        /// Execute custom/edited SQL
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

    return (
        <div className="flex h-screen w-screen bg-background text-text overflow-hidden relative">
            {/* Hamburger Menu Overlay */}
            <AnimatePresence>
                {isMenuOpen && (
                    <motion.div
                        initial={{ opacity: 0, x: -320 }}
                        animate={{ opacity: 1, x: 0 }}
                        exit={{ opacity: 0, x: -320 }}
                        className="absolute inset-y-0 left-0 w-80 z-40 bg-background/95 shadow-2xl border-r-2 border-[#302833] p-6 backdrop-blur-xl"
                    >
                        <div className="flex justify-between items-center mb-8">
                            <h2 className="text-sm font-bold uppercase tracking-widest text-text/40">Settings</h2>
                            <button onClick={() => setIsMenuOpen(false)} className="p-2 hover:bg-[#c8acd5]/20 rounded-lg">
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
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        exit={{ opacity: 0 }}
                        onClick={() => setIsMenuOpen(false)}
                        className="absolute inset-0 bg-black/40 backdrop-blur-sm z-30"
                    />
                )}
            </AnimatePresence>

            {/* Left Panel: Chat Console - Resizable */}
            <ResizableBox
                width={leftPanelWidth}
                height={screenHeight}
                minConstraints={[350, 100]}
                maxConstraints={[800, screenHeight]}
                onResizeStop={(event: any, data: any) => setLeftPanelWidth(data.size.width)}
                resizeHandles={['e']}
                className="flex border-r-4 border-[#302833] bg-card/40 backdrop-blur-md z-10 relative overflow-visible"
            >
                <aside className="h-full flex flex-col flex-1 overflow-hidden">
                <div className="p-6 border-b-2 border-[#302833] flex items-center justify-between">
                    <div className="flex items-center space-x-3">
                        <button
                            onClick={() => setIsMenuOpen(true)}
                            className="p-2 hover:bg-[#c8acd5]/20 rounded-lg text-text/60 hover:text-text transition-colors"
                        >
                            <Menu size={20} />
                        </button>
                        <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-accent to-accent/50 shadow-lg shadow-accent/30 flex items-center justify-center">
                            <Code2 className="w-5 h-5 text-white" />
                        </div>
                        <h1 className="text-xl font-bold tracking-tight">Chat with your data</h1>
                    </div>
                    <div className="flex items-center space-x-4 px-3 py-1">
                        <button
                            onClick={() => setIsDarkMode(!isDarkMode)}
                            className="p-2 rounded-lg bg-slate-blue/10 hover:bg-[#c8acd5]/20 transition-colors text-text/60"
                            title={isDarkMode ? "Switch to Light Mode" : "Switch to Dark Mode"}
                        >
                            {isDarkMode ? <Sun size={18} /> : <Moon size={18} />}
                        </button>
                        <div className="flex items-center space-x-2 px-3 py-1 rounded-full bg-accent/10 border border-accent/20">
                            <div className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse" />
                            <span className="text-[10px] font-bold text-accent uppercase tracking-widest">Active</span>
                        </div>
                    </div>
                </div>

                {/* Chat Panel */}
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
                                <div className={`max-w-[85%] p-4 rounded-2xl text-[13px] leading-relaxed shadow-sm ${msg.type === 'user'
                                    ? 'bg-[#c2a3c9] text-[#151217] font-semibold rounded-tr-none shadow-lg shadow-[#c2a3c9]/20'
                                    : 'bg-[#d4b6da] text-[#151217] rounded-tl-none shadow-lg shadow-[#d4b6da]/20'
                                    }`}>
                                    {msg.text}

                                    {msg.tables && msg.tables.length > 0 && (
                                        <div className="mt-4 flex flex-wrap gap-2">
                                            {msg.tables.map(table => (
                                                <div key={table} className="group relative">
                                                    <div className="absolute -inset-0.5 bg-accent/20 rounded-lg blur opacity-0 group-hover:opacity-100 transition duration-300"></div>
                                                    <span className="relative px-3 py-1.5 rounded-lg bg-[#151217] border border-accent/40 text-[10px] font-bold text-white uppercase tracking-widest flex items-center">
                                                        <Search size={10} className="mr-1.5 opacity-50" />
                                                        {table}
                                                    </span>
                                                </div>
                                            ))}
                                        </div>
                                    )}

                                    {msg.sql && (
                                        <div className="mt-4 p-4 rounded-xl bg-[#151217] border-2 border-[#302833] font-mono text-[11px] text-text-muted overflow-hidden shadow-inner group/sql relative">
                                            <div className="flex justify-between items-center mb-2 border-b-2 border-[#302833] pb-2">
                                                <div className="flex items-center space-x-2">
                                                    <Code2 size={12} className="text-white/60" />
                                                    <span className="text-[9px] uppercase tracking-widest font-bold">Generated SQL Logic</span>
                                                </div>
                                            </div>
                                            <div className="whitespace-pre-wrap break-all text-white/80 leading-relaxed font-medium">
                                                {msg.sql}
                                            </div>
                                        </div>
                                    )}
                                </div>
                            </div>
                        ))}
                        {isQuerying && (
                            <div className="flex items-center space-x-3 text-text-muted text-[11px] font-medium p-2 italic bg-slate-blue/10 rounded-xl w-fit">
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                <span>Reasoning in progress...</span>
                            </div>
                        )}
                    </div>

                    <div className="mt-2 flex items-center justify-between px-1 mb-2 text-xs font-semibold text-text-muted">
                        <button 
                            onClick={() => setUseHistory(!useHistory)}
                            className={`flex items-center space-x-1.5 px-2.5 py-1 rounded-md transition-colors border-2 ${useHistory ? 'bg-[#d4b6da] border-[#302833] text-[#151217]' : 'bg-[#c2a3c9] border-[#302833] text-[#151217] hover:bg-[#d4b6da] hover:text-[#151217]'}`}
                            title="Toggle conversation history context"
                        >
                            <span className={`w-2 h-2 rounded-full ${useHistory ? 'bg-[#151217] animate-pulse' : 'bg-[#302833]'}`} />
                            <span>History: {useHistory ? 'ON' : 'OFF'}</span>
                        </button>
                        {useHistory && (
                            <div className="flex items-center space-x-2 bg-slate-blue/10 px-2 py-1 rounded-md border-2 border-[#302833]">
                                <span>Turns:</span>
                                <input 
                                    type="number" 
                                    min="1" 
                                    max="10" 
                                    value={historyLimit}
                                    onChange={(e) => setHistoryLimit(parseInt(e.target.value) || 3)}
                                    className="w-10 bg-transparent text-center focus:outline-none text-accent font-bold"
                                />
                            </div>
                        )}
                    </div>

                    <div className="relative group">
                        <div className="absolute -inset-1 bg-gradient-to-r from-border/20 to-accent/20 rounded-2xl blur opacity-0 group-focus-within:opacity-100 transition duration-500"></div>
                        <div className="relative">
                            <input
                                type="text"
                                value={query}
                                onChange={(e) => setQuery(e.target.value)}
                                onKeyDown={(e) => e.key === 'Enter' && handleQuery()}
                                placeholder="Ask about your schema..."
                                className="w-full bg-card/60 border-2 border-[#302833] rounded-xl p-4 pr-14 focus:outline-none focus:ring-2 focus:ring-accent/30 text-sm placeholder:text-text/20"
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
                </div>

                {/* Loading Overlay */}
                <AnimatePresence>
                    {isSystemLoading && (
                        <motion.div
                            initial={{ opacity: 0 }}
                            animate={{ opacity: 1 }}
                            exit={{ opacity: 0 }}
                            className="absolute inset-0 bg-deep-purple/90 backdrop-blur-md z-20 flex flex-col items-center justify-center pointer-events-none"
                        >
                            <Loader2 className="w-12 h-12 text-accent animate-spin mb-4" />
                            <h2 className="text-xl font-bold tracking-widest text-white uppercase text-center max-w-xs">
                                Please wait!
                            </h2>
                            <p className="text-accent/90 font-medium mt-2">
                                System is loading...
                            </p>
                        </motion.div>
                    )}
                </AnimatePresence>
                </aside>
            </ResizableBox>

            {/* Main Content */}
            <main className="flex-1 flex flex-col relative overflow-hidden bg-background transition-colors duration-300">
                {/* Header / Tabs */}
                <header className="h-16 border-b-2 border-[#302833] flex items-center justify-between px-8 bg-card/20">
                    <div className="flex space-x-6">
                        <button
                            onClick={() => setView('graph')}
                            className={`flex items-center space-x-2 text-sm font-semibold transition-colors ${view === 'graph' ? 'text-accent' : 'text-text/40'}`}
                        >
                            <Network className="w-4 h-4" />
                            <span>Results</span>
                        </button>
                        <button
                            onClick={() => setView('data')}
                            className={`flex items-center space-x-2 text-sm font-semibold transition-colors ${view === 'data' ? 'text-accent' : 'text-text/40'}`}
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
                            className="bg-deep-purple/80 border-b-2 border-[#302833] p-4 min-h-0 flex-shrink-0"
                        >
                            <div className="flex items-center justify-between mb-2">
                                <h3 className="text-sm font-bold uppercase text-accent tracking-wider">Edit SQL Query</h3>
                                <div className="flex gap-2">
                                    <button 
                                        onClick={() => setEditSql(lastSql || '')}
                                        className="btn-premium px-3 py-1.5 text-xs"
                                    >
                                        Reset
                                    </button>
                                    <button 
                                        onClick={() => setIsEditingSql(false)}
                                        className="btn-premium px-3 py-1.5 text-xs"
                                    >
                                        Close
                                    </button>
                                </div>
                            </div>
                            <textarea 
                                value={editSql}
                                onChange={(e) => setEditSql(e.target.value)}
                                className="w-full h-32 bg-deep-purple/60 border-2 border-[#302833] rounded-lg p-3 font-mono text-sm text-text/80 focus:outline-none focus:ring-2 focus:ring-accent/30 resize-none"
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
                    <div className="flex-1 relative overflow-auto p-8">
                        {currentError ? (
                            <div className="p-6 bg-red-950/40 border border-red-500/30 rounded-xl max-w-3xl mx-auto mt-8">
                                <h3 className="text-red-400 font-bold mb-2">Execute Error</h3>
                                <pre className="text-red-300/80 text-sm whitespace-pre-wrap">{currentError}</pre>
                                {lastSql && (
                                    <button 
                                        onClick={() => { setIsEditingSql(true); setEditSql(lastSql); }}
                                        className="mt-4 px-4 py-2 bg-red-600/20 hover:bg-red-600/40 text-red-300 border border-red-600/50 rounded-lg text-sm transition-all"
                                    >
                                        Edit & Retry
                                    </button>
                                )}
                            </div>
                        ) : view === 'data' && currentResults ? (
                            // Explorer View - Show Visualization with smart recommendations
                            <div className="w-full flex flex-col h-full">
                                {/* Chart Recommendation Badge + Controls */}
                                <div className="px-8 pt-6 pb-3 flex items-center gap-3 flex-wrap">
                                    {recommendedChartType && recommendedChartType !== chartType && (
                                    <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[#c2a3c9]/20 border-2 border-[#302833] text-xs text-white font-semibold">
                                            <Sparkles size={14} className="animate-pulse" />
                                            <span>Recommended: {recommendedChartType}</span>
                                            <button
                                                onClick={() => setChartType(recommendedChartType)}
                                                className="btn-premium ml-1 px-2 py-0.5 text-xs"
                                            >
                                                Use It
                                            </button>
                                        </div>
                                    )}
                                    
                                    {/* Chart Type Selector Dropdown */}
                                    <div className="relative group">
                                        <button className="btn-premium px-3 py-1.5 text-xs flex items-center gap-2">
                                            {chartType || recommendedChartType || 'Table'}
                                            <ChevronDown size={12} />
                                        </button>
                                        <div className="absolute top-full mt-1 left-0 bg-deep-purple/80 border-2 border-[#302833] rounded-lg shadow-2xl z-[100] overflow-hidden opacity-0 group-hover:opacity-100 pointer-events-none group-hover:pointer-events-auto transition-opacity min-w-[120px]">
                                            {['Table', 'Bar', 'Line', 'Pie'].map(ct => (
                                                <button
                                                    key={ct}
                                                    onClick={(e) => {
                                                        e.stopPropagation();
                                                        console.log("Setting chart type to:", ct);
                                                        setChartType(ct);
                                                    }}
                                                    className={`block w-full text-left px-4 py-2.5 text-xs transition-colors border-b-2 border-[#302833] last:border-0 ${
                                                        (chartType || recommendedChartType) === ct
                                                            ? 'bg-[#c8acd5] text-[#17153c] font-bold'
                                                            : 'text-[#17153c] hover:bg-[#c8acd5]/70 hover:text-[#17153c]'
                                                    }`}
                                                >
                                                    {ct}
                                                </button>
                                            ))}
                                        </div>
                                    </div>

                                    {/* Color Palette Selector */}
                                    <div className="relative group">
                                        <button className="btn-premium px-3 py-1.5 text-xs flex items-center gap-2">
                                            <div className="flex gap-1">
                                                {colorPalette === 'blue' && <div className="w-2 h-2 rounded-full bg-cyan-400" />}
                                                {colorPalette === 'cyan' && <div className="w-2 h-2 rounded-full bg-cyan-300" />}
                                                {colorPalette === 'lavender' && <div className="w-2 h-2 rounded-full bg-purple-400" />}
                                            </div>
                                            Palette
                                            <ChevronDown size={12} />
                                        </button>
                                        <div className="absolute top-full mt-1 left-0 bg-deep-purple/80 border-2 border-[#302833] rounded-lg shadow-2xl z-[100] overflow-hidden opacity-0 group-hover:opacity-100 pointer-events-none group-hover:pointer-events-auto transition-opacity min-w-[140px]">
                                            {(['blue', 'cyan', 'lavender'] as const).map(pal => (
                                                <button
                                                    key={pal}
                                                    onClick={(e) => {
                                                        e.stopPropagation();
                                                        setColorPalette(pal);
                                                    }}
                                                    className={`block w-full text-left px-4 py-2.5 text-xs transition-colors border-b-2 border-[#302833] last:border-0 flex items-center gap-2 ${
                                                        colorPalette === pal
                                                            ? 'bg-[#c8acd5] text-[#17153c] font-bold'
                                                            : 'text-[#17153c] hover:bg-[#c8acd5]/70 hover:text-[#17153c]'
                                                    }`}
                                                >
                                                    <div className={`w-2 h-2 rounded-full ${
                                                        pal === 'blue' ? 'bg-cyan-400' :
                                                        pal === 'cyan' ? 'bg-cyan-300' :
                                                        'bg-purple-400'
                                                    }`} />
                                                    <span className="capitalize">{pal}</span>
                                                </button>
                                            ))}
                                        </div>
                                    </div>
                                </div>
                                
                                {/* Visualization Component */}
                                <div className="flex-1 overflow-auto px-8 py-4">
                                    <VisualizationDashboard 
                                        chartType={chartType || recommendedChartType || undefined}
                                        chartData={chartData}
                                        explanation={explanation || undefined}
                                        rawResults={currentResults}
                                        columnTypes={columnTypes || undefined}
                                        colorPalette={colorPalette}
                                    />
                                </div>
                            </div>
                        ) : view === 'graph' && currentResults ? (
                            // Results View - Show Table with enhanced controls
                            <div className="w-full bg-slate-blue/20 border-2 border-[#302833] rounded-xl overflow-hidden shadow-2xl flex flex-col">
                                <div className="p-4 border-b-2 border-[#302833] flex items-center justify-between bg-deep-purple/40 flex-wrap gap-3">
                                    <span className="text-xs text-text-muted font-mono">{currentResults.length} rows returned</span>
                                    <div className="flex items-center gap-2 flex-wrap">
                                        {/* Wrap Toggle */}
                                        <button 
                                            onClick={() => setTableWrapMode(tableWrapMode === 'normal' ? 'wrap' : 'normal')}
                                            className="btn-premium px-2.5 py-1.5 text-xs flex items-center gap-1.5"
                                            title="Toggle text wrapping"
                                        >
                                            <WrapText size={14} />
                                        </button>
                                        
                                        {/* Column Visibility */}
                                        <div className="relative">
                                            <button 
                                                onClick={() => setShowColumnSelector(!showColumnSelector)}
                                                className="btn-premium px-2.5 py-1.5 text-xs flex items-center gap-1.5"
                                                title="Show/hide columns"
                                            >
                                                <Eye size={14} />
                                                {visibleColumns.size}/{allColumns.length}
                                            </button>
                                            {showColumnSelector && (
                                                <div className="absolute top-full mt-1 right-0 bg-deep-purple/80 border-2 border-[#302833] rounded-lg shadow-xl z-50 max-h-64 overflow-y-auto p-3 min-w-[200px]">
                                                    <div className="space-y-2">
                                                        {allColumns.map(col => (
                                                            <label key={col} className="flex items-center gap-2 text-xs text-text/80 hover:text-text cursor-pointer">
                                                                <input 
                                                                    type="checkbox" 
                                                                    checked={visibleColumns.has(col)}
                                                                    onChange={(e) => {
                                                                        const newVis = new Set(visibleColumns);
                                                                        if (e.target.checked) {
                                                                            newVis.add(col);
                                                                        } else {
                                                                            newVis.delete(col);
                                                                        }
                                                                        setVisibleColumns(newVis);
                                                                    }}
                                                                    className="rounded"
                                                                />
                                                                {col}
                                                            </label>
                                                        ))}
                                                    </div>
                                                </div>
                                            )}
                                        </div>
                                        
                                        {/* Export CSV */}
                                        <button 
                                            onClick={() => exportToCSV(currentResults, 'results.csv')}
                                            className="btn-premium px-2.5 py-1.5 text-xs flex items-center gap-1.5"
                                            title="Export as CSV"
                                        >
                                            <Download size={14} />
                                            CSV
                                        </button>
                                        
                                        {/* Export JSON */}
                                        <button 
                                            onClick={() => exportToJSON(currentResults, 'results.json')}
                                            className="btn-premium px-2.5 py-1.5 text-xs flex items-center gap-1.5"
                                            title="Export as JSON"
                                        >
                                            <Download size={14} />
                                            JSON
                                        </button>
                                        
                                        {/* Edit SQL */}
                                        <button 
                                            onClick={() => { setIsEditingSql(true); setEditSql(lastSql || ''); }}
                                            className="btn-premium px-3 py-1.5 text-xs"
                                        >
                                            Edit SQL
                                        </button>
                                    </div>
                                </div>
                                {currentResults.length === 0 ? (
                                    <div className="p-12 text-center text-white/50 flex-1 flex items-center justify-center">
                                        <p>Query returned 0 rows.</p>
                                    </div>
                                ) : (
                                    <div className="overflow-x-auto flex-1">
                                        <table className={`w-full text-sm text-left text-white/80 border-collapse ${tableWrapMode === 'wrap' ? '' : ''}`}>
                                            <thead className="text-xs text-white uppercase bg-slate-800/80 border-b border-white/10 sticky top-0 z-10">
                                                <tr>
                                                    <th scope="col" className="px-6 py-4 font-semibold tracking-wider w-16 bg-slate-800/80 sticky left-0 z-20">
                                                        #
                                                    </th>
                                                    {Object.keys(currentResults[0] || {}).map((key) => {
                                                        if (!visibleColumns.has(key)) return null;
                                                        return (
                                                            <th key={key} scope="col" className={`px-6 py-4 font-semibold tracking-wider ${tableWrapMode === 'wrap' ? 'whitespace-normal' : 'whitespace-nowrap'} bg-slate-800/80`}>
                                                                {key}
                                                            </th>
                                                        );
                                                    })}
                                                </tr>
                                            </thead>
                                            <tbody>
                                                {currentResults.slice(0, 1000).map((row, idx) => (
                                                    <tr key={idx} className="border-b border-white/5 last:border-0 hover:bg-white/5 transition-colors">
                                                        <td className={`px-6 py-4 text-white/50 font-mono text-xs sticky left-0 bg-slate-900/40 z-10 ${tableWrapMode === 'wrap' ? '' : 'whitespace-nowrap'}`}>
                                                            {idx + 1}
                                                        </td>
                                                        {Object.keys(row).map((key, j) => {
                                                            if (!visibleColumns.has(key)) return null;
                                                            const val = row[key];
                                                            return (
                                                                <td key={j} className={`px-6 py-4 ${tableWrapMode === 'wrap' ? 'whitespace-normal break-words max-w-xs' : 'whitespace-nowrap'}`}>
                                                                    {val === null ? <span className="text-white/30 italic">null</span> : String(val)}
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
                        <div className="w-full h-full flex items-center justify-center">
                            <div className="text-center">
                                <Search className="w-12 h-12 text-white/10 mx-auto mb-4" />
                                <p className="text-white/20 text-sm font-medium">Results will appear here</p>
                            </div>
                        </div>
                    )}
                    </div>  {/* Close Results Section */}
                </div>  {/* Close Canvas Area */}

                {/* SQL Inspector Panel */}
                <div className="h-12 border-t border-white/10 px-8 flex items-center justify-between bg-slate-900/60 transition-all group hover:h-56 cursor-pointer overflow-hidden">
                    {sqlInspectorHeight === 48 ? (
                        <div onClick={() => setSqlInspectorHeight(200)} className="flex items-center space-x-3 text-white/40 group-hover:text-accent-cyan w-full">
                            <Code2 className="w-4 h-4" />
                            <span className="text-xs font-bold uppercase tracking-tighter">Last SQL Query</span>
                            <ChevronRight className="w-4 h-4 text-white/20 -rotate-90" />
                        </div>
                    ) : (
                        <div className="w-full">
                            <div className="flex items-center justify-between mb-3">
                                <div className="flex items-center space-x-3 text-accent-cyan">
                                    <Code2 className="w-4 h-4" />
                                    <span className="text-xs font-bold uppercase tracking-tighter">Last SQL Query</span>
                                </div>
                                <div className="flex gap-2">
                                    <button 
                                        onClick={() => {
                                            if (lastSql) {
                                                navigator.clipboard.writeText(lastSql);
                                            }
                                        }}
                                        className="px-2 py-1 text-[10px] bg-white/5 hover:bg-accent-cyan/20 text-white/60 rounded transition-all"
                                    >
                                        Copy
                                    </button>
                                    <button 
                                        onClick={() => setSqlInspectorHeight(48)}
                                        className="px-2 py-1 text-[10px] bg-white/5 hover:bg-white/10 text-white/60 rounded transition-all"
                                    >
                                        Close
                                    </button>
                                </div>
                            </div>
                            <pre className="text-white/40 text-[11px] font-mono overflow-x-auto max-h-32 bg-slate-950/60 p-2 rounded border border-white/5">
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
