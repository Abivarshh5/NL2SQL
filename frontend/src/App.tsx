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
    ChevronRight
} from 'lucide-react';
import DatabaseStatusCard from './components/DatabaseStatusCard';
import DatabaseConfigPanel from './components/DatabaseConfigPanel';

const App: React.FC = () => {
    const [view, setView] = useState<'graph' | 'data'>('graph');
    const [isConfigOpen, setIsConfigOpen] = useState(false);
    const [refreshKey, setRefreshKey] = useState(0);

    const handleConfigSuccess = () => {
        setRefreshKey(prev => prev + 1);
    };

    return (
        <div className="flex h-screen w-screen bg-background text-white overflow-hidden">
            {/* Sidebar */}
            <aside className="w-80 h-full border-r border-white/10 flex flex-col bg-slate-900/40 backdrop-blur-md">
                <div className="p-6">
                    <div className="flex items-center space-x-2 mb-8">
                        <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-accent-cyan to-accent-purple shadow-lg shadow-accent-cyan/20 flex items-center justify-center">
                            <Code2 className="w-5 h-5 text-white" />
                        </div>
                        <h1 className="text-xl font-bold tracking-tight">AI Copilot</h1>
                    </div>

                    <div className="space-y-6">
                        <DatabaseStatusCard key={refreshKey} />

                        <div className="space-y-4">
                            <h3 className="text-xs font-bold uppercase tracking-widest text-white/40">Interface</h3>
                            <nav className="space-y-2">
                                <button className="w-full flex items-center space-x-3 p-3 rounded-xl bg-accent-cyan/10 text-accent-cyan font-medium">
                                    <MessageSquare className="w-5 h-5" />
                                    <span>Chat Console</span>
                                </button>
                                <button
                                    onClick={() => setIsConfigOpen(true)}
                                    className={`w-full flex items-center space-x-3 p-3 rounded-xl transition-colors ${isConfigOpen ? 'bg-accent-cyan/10 text-accent-cyan' : 'hover:bg-white/5 text-white/60'}`}
                                >
                                    <Settings className="w-5 h-5" />
                                    <span>DB Config</span>
                                </button>
                            </nav>
                        </div>
                    </div>
                </div>

                {/* Chat Panel */}
                <div className="flex-1 flex flex-col p-4">
                    <div className="flex-1 overflow-y-auto space-y-4 px-2">
                        <div className="p-4 rounded-2xl bg-white/5 border border-white/5 text-sm leading-relaxed text-white/80">
                            Hello! I'm your AI SQL Architect. Ask me anything about your database.
                        </div>
                    </div>

                    <div className="mt-4 relative">
                        <input
                            type="text"
                            placeholder="Ask a question..."
                            className="w-full bg-slate-900/60 border border-white/10 rounded-xl p-4 pr-12 focus:outline-none focus:ring-2 focus:ring-accent-cyan/30 text-sm"
                        />
                        <button className="absolute right-3 top-2.5 p-2 rounded-lg bg-accent-cyan text-slate-950 hover:bg-white transition-colors duration-200">
                            <Send className="w-4 h-4" />
                        </button>
                    </div>
                </div>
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
                            <span>Knowledge Graph</span>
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
                <div className="flex-1 relative overflow-hidden p-8">
                    <div className="w-full h-full glass-card overflow-hidden flex items-center justify-center border-dashed border-2 border-white/5">
                        <div className="text-center">
                            <Network className="w-12 h-12 text-white/10 mx-auto mb-4" />
                            <p className="text-white/20 text-sm font-medium">Visualization Canvas Ready</p>
                        </div>
                    </div>
                </div>

                {/* SQL Inspector (Minimized) */}
                <div className="h-12 border-t border-white/10 px-8 flex items-center justify-between bg-slate-900/60 transition-all hover:h-48 cursor-pointer group">
                    <div className="flex items-center space-x-3 text-white/40 group-hover:text-accent-cyan">
                        <Code2 className="w-4 h-4" />
                        <span className="text-xs font-bold uppercase tracking-tighter">SQL Inspector</span>
                    </div>
                    <ChevronRight className="w-4 h-4 text-white/20 -rotate-90" />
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
