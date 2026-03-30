// frontend/src/App.tsx
import React, { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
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
    X as CloseIcon
} from 'lucide-react';
import axios from 'axios';
import DatabaseStatusCard from './components/DatabaseStatusCard';
import DatabaseConfigPanel from './components/DatabaseConfigPanel';
import VisualizationDashboard from './components/VisualizationDashboard';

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
            const response = await axios.post('http://127.0.0.1:8001/query', { question: userMsg });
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
        <div className="flex h-screen w-screen bg-background text-white overflow-hidden relative">
            {/* Hamburger Menu Overlay */}
            <AnimatePresence>
                {isMenuOpen && (
                    <motion.div
                        initial={{ opacity: 0, x: -320 }}
                        animate={{ opacity: 1, x: 0 }}
                        exit={{ opacity: 0, x: -320 }}
                        className="absolute inset-y-0 left-0 w-80 z-40 bg-slate-900 shadow-2xl border-r border-white/10 p-6 backdrop-blur-xl"
                    >
                        <div className="flex justify-between items-center mb-8">
                            <h2 className="text-sm font-bold uppercase tracking-widest text-white/40">Settings</h2>
                            <button onClick={() => setIsMenuOpen(false)} className="p-2 hover:bg-white/5 rounded-lg">
                                <CloseIcon size={18} />
                            </button>
                        </div>
                        <div className="space-y-6">
                            <DatabaseStatusCard key={refreshKey} />
                            <button
                                onClick={() => { setIsConfigOpen(true); setIsMenuOpen(false); }}
                                className="w-full flex items-center space-x-3 p-4 rounded-2xl bg-white/5 hover:bg-accent-cyan/10 hover:text-accent-cyan transition-all border border-white/5"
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

            {/* Left Panel: Chat Console (Now 50% width) */}
            <aside className="w-1/2 h-full border-r border-white/10 flex flex-col bg-slate-900/40 backdrop-blur-md z-10">
                <div className="p-6 border-b border-white/10 flex items-center justify-between">
                    <div className="flex items-center space-x-3">
                        <button
                            onClick={() => setIsMenuOpen(true)}
                            className="p-2 hover:bg-white/5 rounded-lg text-white/60 hover:text-white transition-colors"
                        >
                            <Menu size={20} />
                        </button>
                        <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-accent-cyan to-accent-purple shadow-lg shadow-accent-cyan/20 flex items-center justify-center">
                            <Code2 className="w-5 h-5 text-white" />
                        </div>
                        <h1 className="text-xl font-bold tracking-tight">Chat with your data</h1>
                    </div>
                    <div className="flex items-center space-x-2 px-3 py-1 rounded-full bg-accent-cyan/10 border border-accent-cyan/20">
                        <div className="w-1.5 h-1.5 rounded-full bg-accent-cyan animate-pulse" />
                        <span className="text-[10px] font-bold text-accent-cyan uppercase tracking-widest">Chat Active</span>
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
                                    ? 'bg-accent-cyan text-slate-950 font-semibold rounded-tr-none'
                                    : 'bg-white/5 border border-white/10 text-white/90 rounded-tl-none'
                                    }`}>
                                    {msg.text}

                                    {msg.tables && msg.tables.length > 0 && (
                                        <div className="mt-4 flex flex-wrap gap-2">
                                            {msg.tables.map(table => (
                                                <div key={table} className="group relative">
                                                    <div className="absolute -inset-0.5 bg-accent-cyan/20 rounded-lg blur opacity-0 group-hover:opacity-100 transition duration-300"></div>
                                                    <span className="relative px-3 py-1.5 rounded-lg bg-slate-950/60 border border-accent-cyan/30 text-[10px] font-bold text-accent-cyan uppercase tracking-widest flex items-center">
                                                        <Search size={10} className="mr-1.5 opacity-50" />
                                                        {table}
                                                    </span>
                                                </div>
                                            ))}
                                        </div>
                                    )}

                                    {msg.sql && (
                                        <div className="mt-4 p-4 rounded-xl bg-slate-950/80 border border-white/5 font-mono text-[11px] text-white/40 overflow-hidden shadow-inner group/sql relative">
                                            <div className="flex justify-between items-center mb-2 border-b border-white/5 pb-2">
                                                <div className="flex items-center space-x-2">
                                                    <Code2 size={12} className="text-accent-cyan/50" />
                                                    <span className="text-[9px] uppercase tracking-widest font-bold">Generated SQL Logic</span>
                                                </div>
                                            </div>
                                            <div className="whitespace-pre-wrap break-all text-accent-cyan/60 leading-relaxed font-medium">
                                                {msg.sql}
                                            </div>
                                        </div>
                                    )}
                                </div>
                            </div>
                        ))}
                        {isQuerying && (
                            <div className="flex items-center space-x-3 text-white/30 text-[11px] font-medium p-2 italic bg-white/5 rounded-xl w-fit">
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                <span>Reasoning in progress...</span>
                            </div>
                        )}
                    </div>

                    <div className="mt-4 relative group">
                        <div className="absolute -inset-1 bg-gradient-to-r from-accent-cyan/20 to-accent-purple/20 rounded-2xl blur opacity-0 group-focus-within:opacity-100 transition duration-500"></div>
                        <div className="relative">
                            <input
                                type="text"
                                value={query}
                                onChange={(e) => setQuery(e.target.value)}
                                onKeyDown={(e) => e.key === 'Enter' && handleQuery()}
                                placeholder="Ask about your schema (e.g., 'show track info with artists')..."
                                className="w-full bg-slate-900/60 border border-white/10 rounded-xl p-4 pr-14 focus:outline-none focus:ring-2 focus:ring-accent-cyan/30 text-sm placeholder:text-white/20"
                            />
                            <button
                                onClick={handleQuery}
                                disabled={isQuerying}
                                className="absolute right-2.5 top-2.5 p-2.5 rounded-lg bg-accent-cyan text-slate-950 hover:bg-white transition-all duration-200 disabled:opacity-50 disabled:cursor-not-allowed shadow-lg"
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
                            className="absolute inset-0 bg-slate-950/80 backdrop-blur-md z-20 flex flex-col items-center justify-center pointer-events-none"
                        >
                            <Loader2 className="w-12 h-12 text-accent-cyan animate-spin mb-4" />
                            <h2 className="text-xl font-bold tracking-widest text-white uppercase text-center max-w-xs">
                                Please wait!
                            </h2>
                            <p className="text-accent-cyan/80 font-medium mt-2">
                                System is loading...
                            </p>
                        </motion.div>
                    )}
                </AnimatePresence>
            </aside>

            {/* Main Content */}
            <main className="flex-1 flex flex-col relative overflow-hidden">
                {/* Header / Tabs */}
                <header className="h-16 border-b border-white/10 flex items-center justify-between px-8 bg-slate-900/20">
                    <div className="flex space-x-6">
                        <button
                            onClick={() => setView('graph')}
                            className={`flex items-center space-x-2 text-sm font-semibold transition-colors ${view === 'graph' ? 'text-accent-cyan' : 'text-white/40'}`}
                        >
                            <Network className="w-4 h-4" />
                            <span>Results</span>
                        </button>
                        <button
                            onClick={() => setView('data')}
                            className={`flex items-center space-x-2 text-sm font-semibold transition-colors ${view === 'data' ? 'text-accent-cyan' : 'text-white/40'}`}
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
                            className="bg-slate-950/80 border-b border-accent-cyan/30 p-4 min-h-0 flex-shrink-0"
                        >
                            <div className="flex items-center justify-between mb-2">
                                <h3 className="text-sm font-bold uppercase text-accent-cyan tracking-wider">Edit SQL Query</h3>
                                <div className="flex gap-2">
                                    <button 
                                        onClick={() => setEditSql(lastSql || '')}
                                        className="px-3 py-1.5 text-xs bg-white/5 hover:bg-white/10 rounded-lg border border-white/10 transition-all"
                                    >
                                        Reset
                                    </button>
                                    <button 
                                        onClick={() => setIsEditingSql(false)}
                                        className="px-3 py-1.5 text-xs bg-white/5 hover:bg-white/10 rounded-lg border border-white/10 transition-all"
                                    >
                                        Close
                                    </button>
                                </div>
                            </div>
                            <textarea 
                                value={editSql}
                                onChange={(e) => setEditSql(e.target.value)}
                                className="w-full h-32 bg-slate-900 border border-white/10 rounded-lg p-3 font-mono text-sm text-white/80 focus:outline-none focus:ring-2 focus:ring-accent-cyan/30 resize-none"
                                placeholder="Edit your SQL query here..."
                            />
                            <button 
                                onClick={() => handleExecuteSql(editSql)}
                                disabled={isQuerying}
                                className="mt-2 px-4 py-2 bg-accent-cyan text-slate-950 font-semibold rounded-lg hover:bg-white transition-all disabled:opacity-50"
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
                            // Explorer View - Show Visualization
                            <div className="w-full">
                                <VisualizationDashboard 
                                    chartType={chartType || undefined}
                                    chartData={chartData}
                                    explanation={explanation || undefined}
                                    rawResults={currentResults}
                                    columnTypes={columnTypes || undefined}
                                />
                            </div>
                        ) : view === 'graph' && currentResults ? (
                            // Results View - Show Table with better scrolling
                            <div className="w-full bg-slate-900/40 border border-white/10 rounded-xl overflow-hidden shadow-2xl flex flex-col">
                                <div className="p-4 border-b border-white/10 flex items-center justify-between bg-slate-800/40">
                                    <span className="text-xs text-white/60 font-mono">{currentResults.length} rows returned</span>
                                    <button 
                                        onClick={() => { setIsEditingSql(true); setEditSql(lastSql || ''); }}
                                        className="px-3 py-1.5 text-xs bg-accent-cyan/10 hover:bg-accent-cyan/20 text-accent-cyan border border-accent-cyan/30 rounded-lg transition-all"
                                    >
                                        Edit SQL
                                    </button>
                                </div>
                                {currentResults.length === 0 ? (
                                    <div className="p-12 text-center text-white/50 flex-1 flex items-center justify-center">
                                        <p>Query returned 0 rows.</p>
                                    </div>
                                ) : (
                                    <div className="overflow-x-auto flex-1">
                                        <table className="w-full text-sm text-left text-white/80 border-collapse">
                                            <thead className="text-xs text-white uppercase bg-slate-800/80 border-b border-white/10 sticky top-0">
                                                <tr>
                                                    <th scope="col" className="px-6 py-4 font-semibold tracking-wider w-16 bg-slate-800/80">
                                                        #
                                                    </th>
                                                    {Object.keys(currentResults[0] || {}).map((key) => (
                                                        <th key={key} scope="col" className="px-6 py-4 font-semibold tracking-wider whitespace-nowrap bg-slate-800/80">
                                                            {key}
                                                        </th>
                                                    ))}
                                                </tr>
                                            </thead>
                                            <tbody>
                                                {currentResults.slice(0, 1000).map((row, idx) => (
                                                    <tr key={idx} className="border-b border-white/5 last:border-0 hover:bg-white/5 transition-colors">
                                                        <td className="px-6 py-4 whitespace-nowrap text-white/50 font-mono text-xs sticky left-0 bg-slate-900/40">
                                                            {idx + 1}
                                                    </td>
                                                    {Object.values(row).map((val: any, j) => (
                                                        <td key={j} className="px-6 py-4 whitespace-nowrap">
                                                            {val === null ? <span className="text-white/30 italic">null</span> : String(val)}
                                                        </td>
                                                    ))}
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
